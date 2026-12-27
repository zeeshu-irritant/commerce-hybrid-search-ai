package com.commerce.catalog.search;

import com.fasterxml.jackson.annotation.JsonProperty;

public record InternalSearchRequest(
		String query,
		int limit,
		String category,
		String brand,
		@JsonProperty("in_stock") Boolean inStock,
		@JsonProperty("min_price_cents") Long minPriceCents,
		@JsonProperty("max_price_cents") Long maxPriceCents,
		String mode,
		@JsonProperty("enable_rerank") boolean enableRerank) {
}
