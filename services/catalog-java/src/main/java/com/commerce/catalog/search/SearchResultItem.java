package com.commerce.catalog.search;

import java.util.List;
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
		@JsonAlias("rerank_score") Double rerankScore,
		List<MatchedVariantResponse> matchedVariants,
		int variantCount) {

	public SearchResultItem {
		matchedVariants = matchedVariants == null ? List.of() : List.copyOf(matchedVariants);
	}

	public SearchResultItem(
			UUID id,
			String sku,
			String title,
			String brand,
			String category,
			long priceCents,
			String currency,
			boolean inStock,
			Map<String, Object> attributes,
			Integer lexicalRank,
			Integer vectorRank,
			Double rrfScore,
			Double rerankScore) {
		this(
				id,
				sku,
				title,
				brand,
				category,
				priceCents,
				currency,
				inStock,
				attributes,
				lexicalRank,
				vectorRank,
				rrfScore,
				rerankScore,
				List.of(),
				0);
	}
}
