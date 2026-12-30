package com.commerce.catalog.ask;

import com.fasterxml.jackson.annotation.JsonProperty;

public record InternalAskRequest(
		String question,
		@JsonProperty("top_k") int topK,
		String category,
		String brand,
		@JsonProperty("in_stock") Boolean inStock,
		@JsonProperty("min_price_cents") Long minPriceCents,
		@JsonProperty("max_price_cents") Long maxPriceCents,
		@JsonProperty("size") String size,
		@JsonProperty("color") String color) {

	public InternalAskRequest {
		size = normalizeOptionalText(size);
		color = normalizeOptionalText(color);
	}

	public InternalAskRequest(
			String question,
			int topK,
			String category,
			String brand,
			Boolean inStock,
			Long minPriceCents,
			Long maxPriceCents) {
		this(question, topK, category, brand, inStock, minPriceCents, maxPriceCents, null, null);
	}

	private static String normalizeOptionalText(String value) {
		return value == null || value.isBlank() ? null : value.strip();
	}
}
