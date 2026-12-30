package com.commerce.catalog.search;

import java.util.List;
import java.util.Map;
import java.util.UUID;

import com.fasterxml.jackson.annotation.JsonProperty;

public record InternalSearchResultItem(
		UUID id,
		String sku,
		String title,
		String brand,
		String category,
		@JsonProperty("price_cents") long priceCents,
		String currency,
		@JsonProperty("in_stock") boolean inStock,
		Map<String, Object> attributes,
		@JsonProperty("lexical_rank") Integer lexicalRank,
		@JsonProperty("vector_rank") Integer vectorRank,
		@JsonProperty("rrf_score") Double rrfScore,
		@JsonProperty("rerank_score") Double rerankScore,
		@JsonProperty("matched_variants") List<InternalMatchedVariantItem> matchedVariants,
		@JsonProperty("variant_count") Integer variantCount) {

	public SearchResultItem toPublicResponse() {
		return new SearchResultItem(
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
				matchedVariants == null
						? List.of()
						: matchedVariants.stream().map(InternalMatchedVariantItem::toPublicResponse).toList(),
				variantCount == null ? 0 : variantCount);
	}
}
