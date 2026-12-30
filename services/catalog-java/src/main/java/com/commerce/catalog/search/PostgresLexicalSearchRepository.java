package com.commerce.catalog.search;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Map;

import tools.jackson.core.JacksonException;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class PostgresLexicalSearchRepository {

	private static final String SEARCH_SQL = """
			WITH q AS (
			    SELECT websearch_to_tsquery('english', :query) AS query
			)
			SELECT p.id, p.sku, p.title, p.brand, p.category, p.price_cents,
			       p.currency, p.in_stock, p.attributes,
			       row_number() OVER (
			           ORDER BY ts_rank_cd(p.search_vector, q.query) DESC, p.id ASC
			       ) AS lexical_rank
			FROM products p
			CROSS JOIN q
			WHERE p.search_vector @@ q.query
			  AND (CAST(:category AS text) IS NULL OR p.category = CAST(:category AS text))
			  AND (CAST(:brand AS text) IS NULL OR p.brand = CAST(:brand AS text))
			  AND (CAST(:inStock AS boolean) IS NULL OR p.in_stock = CAST(:inStock AS boolean))
			  AND (CAST(:minPriceCents AS bigint) IS NULL OR p.price_cents >= CAST(:minPriceCents AS bigint))
			  AND (CAST(:maxPriceCents AS bigint) IS NULL OR p.price_cents <= CAST(:maxPriceCents AS bigint))
			ORDER BY ts_rank_cd(p.search_vector, q.query) DESC, p.id ASC
			LIMIT :limit
			""";

	private static final String RELAXED_SEARCH_SQL = """
			WITH q AS (
			    SELECT replace(
			        plainto_tsquery('english', :query)::text,
			        ' & ',
			        ' | '
			    )::tsquery AS query
			)
			SELECT p.id, p.sku, p.title, p.brand, p.category, p.price_cents,
			       p.currency, p.in_stock, p.attributes,
			       row_number() OVER (
			           ORDER BY ts_rank(p.search_vector, q.query) DESC, p.id ASC
			       ) AS lexical_rank
			FROM products p
			CROSS JOIN q
			WHERE q.query::text <> ''
			  AND p.search_vector @@ q.query
			  AND (CAST(:category AS text) IS NULL OR p.category = CAST(:category AS text))
			  AND (CAST(:brand AS text) IS NULL OR p.brand = CAST(:brand AS text))
			  AND (CAST(:inStock AS boolean) IS NULL OR p.in_stock = CAST(:inStock AS boolean))
			  AND (CAST(:minPriceCents AS bigint) IS NULL OR p.price_cents >= CAST(:minPriceCents AS bigint))
			  AND (CAST(:maxPriceCents AS bigint) IS NULL OR p.price_cents <= CAST(:maxPriceCents AS bigint))
			ORDER BY ts_rank(p.search_vector, q.query) DESC, p.id ASC
			LIMIT :limit
			""";

	private final NamedParameterJdbcTemplate jdbcTemplate;
	private final ObjectMapper objectMapper;

	public PostgresLexicalSearchRepository(
			NamedParameterJdbcTemplate jdbcTemplate,
			ObjectMapper objectMapper) {
		this.jdbcTemplate = jdbcTemplate;
		this.objectMapper = objectMapper;
	}

	public List<SearchResultItem> search(
			String query,
			int limit,
			String category,
			String brand,
			Boolean inStock,
			Long minPriceCents,
			Long maxPriceCents) {
		MapSqlParameterSource parameters = new MapSqlParameterSource()
				.addValue("query", query)
				.addValue("limit", limit)
				.addValue("category", category)
				.addValue("brand", brand)
				.addValue("inStock", inStock)
				.addValue("minPriceCents", minPriceCents)
				.addValue("maxPriceCents", maxPriceCents);
		List<SearchResultItem> results = jdbcTemplate.query(SEARCH_SQL, parameters, this::mapResult);
		if (!results.isEmpty()) {
			return results;
		}
		return jdbcTemplate.query(RELAXED_SEARCH_SQL, parameters, this::mapResult);
	}

	private SearchResultItem mapResult(ResultSet resultSet, int rowNumber) throws SQLException {
		try {
			Map<String, Object> attributes = objectMapper.readValue(
					resultSet.getString("attributes"),
					new TypeReference<>() {
					});
			return new SearchResultItem(
					resultSet.getObject("id", java.util.UUID.class),
					resultSet.getString("sku"),
					resultSet.getString("title"),
					resultSet.getString("brand"),
					resultSet.getString("category"),
					resultSet.getLong("price_cents"),
					resultSet.getString("currency"),
					resultSet.getBoolean("in_stock"),
					attributes,
					resultSet.getInt("lexical_rank"),
					null,
					null,
					null);
		} catch (JacksonException exception) {
			throw new SQLException("Failed to deserialize product attributes", exception);
		}
	}
}
