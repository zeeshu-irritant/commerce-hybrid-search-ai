package com.commerce.catalog.search;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import tools.jackson.core.JacksonException;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.RowCallbackHandler;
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
			  /* VARIANT_FILTER */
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
			  /* VARIANT_FILTER */
			ORDER BY ts_rank(p.search_vector, q.query) DESC, p.id ASC
			LIMIT :limit
			""";

	private static final String PARENT_FILTERS = """
			  AND (CAST(:inStock AS boolean) IS NULL OR p.in_stock = CAST(:inStock AS boolean))
			  AND (CAST(:minPriceCents AS bigint) IS NULL OR p.price_cents >= CAST(:minPriceCents AS bigint))
			  AND (CAST(:maxPriceCents AS bigint) IS NULL OR p.price_cents <= CAST(:maxPriceCents AS bigint))
			""";

	private static final String VARIANT_FILTERS = """
			  AND EXISTS (
			      SELECT 1
			      FROM product_variants pv
			      WHERE pv.product_id = p.id
			        AND (CAST(:size AS text) IS NULL OR lower(pv.size) = lower(CAST(:size AS text)))
			        AND (CAST(:color AS text) IS NULL OR lower(pv.color) = lower(CAST(:color AS text)))
			        AND (CAST(:inStock AS boolean) IS NULL OR pv.in_stock = CAST(:inStock AS boolean))
			        AND (CAST(:minPriceCents AS bigint) IS NULL OR pv.price_cents >= CAST(:minPriceCents AS bigint))
			        AND (CAST(:maxPriceCents AS bigint) IS NULL OR pv.price_cents <= CAST(:maxPriceCents AS bigint))
			  )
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
			Long maxPriceCents,
			String size,
			String color) {
		String normalizedSize = normalizeOptionalText(size);
		String normalizedColor = normalizeOptionalText(color);
		boolean hasVariantFilters = normalizedSize != null || normalizedColor != null;
		MapSqlParameterSource parameters = new MapSqlParameterSource()
				.addValue("query", query)
				.addValue("limit", limit)
				.addValue("category", category)
				.addValue("brand", brand)
				.addValue("size", normalizedSize)
				.addValue("color", normalizedColor)
				.addValue("inStock", inStock)
				.addValue("minPriceCents", minPriceCents)
				.addValue("maxPriceCents", maxPriceCents);
		String filters = hasVariantFilters ? VARIANT_FILTERS : PARENT_FILTERS;
		List<SearchResultItem> results = jdbcTemplate.query(
				SEARCH_SQL.replace("/* VARIANT_FILTER */", filters),
				parameters,
				this::mapResult);
		if (!results.isEmpty()) {
			return hydrateVariants(results, hasVariantFilters, normalizedSize, normalizedColor, inStock,
					minPriceCents, maxPriceCents);
		}
		results = jdbcTemplate.query(
				RELAXED_SEARCH_SQL.replace("/* VARIANT_FILTER */", filters),
				parameters,
				this::mapResult);
		return hydrateVariants(results, hasVariantFilters, normalizedSize, normalizedColor, inStock,
				minPriceCents, maxPriceCents);
	}

	public List<SearchResultItem> search(
			String query,
			int limit,
			String category,
			String brand,
			Boolean inStock,
			Long minPriceCents,
			Long maxPriceCents) {
		return search(query, limit, category, brand, inStock, minPriceCents, maxPriceCents, null, null);
	}

	private List<SearchResultItem> hydrateVariants(
			List<SearchResultItem> products,
			boolean hasVariantFilters,
			String size,
			String color,
			Boolean inStock,
			Long minPriceCents,
			Long maxPriceCents) {
		if (products.isEmpty()) {
			return products;
		}

		List<UUID> productIds = products.stream().map(SearchResultItem::id).toList();
		String variantPredicates = hasVariantFilters
				? """
				      AND (CAST(:size AS text) IS NULL OR lower(pv.size) = lower(CAST(:size AS text)))
				      AND (CAST(:color AS text) IS NULL OR lower(pv.color) = lower(CAST(:color AS text)))
				      AND (CAST(:inStock AS boolean) IS NULL OR pv.in_stock = CAST(:inStock AS boolean))
				      AND (CAST(:minPriceCents AS bigint) IS NULL OR pv.price_cents >= CAST(:minPriceCents AS bigint))
				      AND (CAST(:maxPriceCents AS bigint) IS NULL OR pv.price_cents <= CAST(:maxPriceCents AS bigint))
				  """
				: "";
		String variantSql = """
				WITH variant_counts AS (
				    SELECT product_id, count(*) AS variant_count
				    FROM product_variants
				    WHERE product_id IN (:ids)
				    GROUP BY product_id
				)
				SELECT counts.product_id, counts.variant_count,
				       pv.variant_sku, pv.size, pv.color, pv.price_cents, pv.stock_qty, pv.in_stock
				FROM variant_counts counts
				LEFT JOIN product_variants pv
				  ON pv.product_id = counts.product_id
				"""
				+ variantPredicates
				+ """
				ORDER BY counts.product_id,
				         pv.in_stock DESC NULLS LAST,
				         pv.price_cents ASC NULLS LAST,
				         pv.variant_sku ASC NULLS LAST
				""";
		MapSqlParameterSource parameters = new MapSqlParameterSource()
				.addValue("ids", productIds)
				.addValue("size", size)
				.addValue("color", color)
				.addValue("inStock", inStock)
				.addValue("minPriceCents", minPriceCents)
				.addValue("maxPriceCents", maxPriceCents);
		Map<UUID, List<MatchedVariantResponse>> matchedVariants = new HashMap<>();
		Map<UUID, Integer> variantCounts = new HashMap<>();
		jdbcTemplate.query(variantSql, parameters, (RowCallbackHandler) resultSet -> {
			UUID productId = resultSet.getObject("product_id", UUID.class);
			variantCounts.put(productId, resultSet.getInt("variant_count"));
			String variantSku = resultSet.getString("variant_sku");
			if (variantSku != null) {
				matchedVariants.computeIfAbsent(productId, ignored -> new ArrayList<>())
						.add(new MatchedVariantResponse(
								variantSku,
								resultSet.getString("size"),
								resultSet.getString("color"),
								resultSet.getLong("price_cents"),
								resultSet.getInt("stock_qty"),
								resultSet.getBoolean("in_stock")));
			}
		});

		return products.stream()
				.map(product -> new SearchResultItem(
						product.id(),
						product.sku(),
						product.title(),
						product.brand(),
						product.category(),
						product.priceCents(),
						product.currency(),
						product.inStock(),
						product.attributes(),
						product.lexicalRank(),
						product.vectorRank(),
						product.rrfScore(),
						product.rerankScore(),
						matchedVariants.getOrDefault(product.id(), List.of()),
						variantCounts.getOrDefault(product.id(), 0)))
				.toList();
	}

	private String normalizeOptionalText(String value) {
		if (value == null || value.isBlank()) {
			return null;
		}
		return value.strip();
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
