package com.commerce.catalog.ask;

import com.fasterxml.jackson.annotation.JsonProperty;

public record InternalAskRequest(
		String question,
		@JsonProperty("top_k") int topK,
		String category,
		String brand,
		@JsonProperty("in_stock") Boolean inStock,
		@JsonProperty("min_price_cents") Long minPriceCents,
		@JsonProperty("max_price_cents") Long maxPriceCents) {
}
