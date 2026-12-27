package com.commerce.catalog.search;

import java.util.Map;
import java.util.UUID;

import com.fasterxml.jackson.annotation.JsonAlias;

public record SearchResultItem(
		UUID id,
		String sku,
		String title,
		String brand,
		String category,
		@JsonAlias("price_cents") long priceCents,
		String currency,
		@JsonAlias("in_stock") boolean inStock,
		Map<String, Object> attributes,
		@JsonAlias("lexical_rank") Integer lexicalRank,
		@JsonAlias("vector_rank") Integer vectorRank,
		@JsonAlias("rrf_score") Double rrfScore,
		@JsonAlias("rerank_score") Double rerankScore) {
}
