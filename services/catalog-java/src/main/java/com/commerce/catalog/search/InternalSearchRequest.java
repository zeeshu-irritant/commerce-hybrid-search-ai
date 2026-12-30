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
		@JsonProperty("enable_rerank") boolean enableRerank,
		@JsonProperty("size") String size,
		@JsonProperty("color") String color) {

	public InternalSearchRequest {
		size = normalizeOptionalText(size);
		color = normalizeOptionalText(color);
	}

	public InternalSearchRequest(
			String query,
			int limit,
			String category,
			String brand,
			Boolean inStock,
			Long minPriceCents,
			Long maxPriceCents,
			String mode,
			boolean enableRerank) {
		this(query, limit, category, brand, inStock, minPriceCents, maxPriceCents, mode, enableRerank, null, null);
	}

	private static String normalizeOptionalText(String value) {
		return value == null || value.isBlank() ? null : value.strip();
	}
}
