package com.commerce.catalog.ask;

import java.util.UUID;

import com.fasterxml.jackson.annotation.JsonProperty;

public record InternalAskCitation(
		@JsonProperty("product_id") UUID productId,
		String sku,
		String title,
		@JsonProperty("price_cents") long priceCents,
		String currency,
		@JsonProperty("in_stock") boolean inStock,
		String reason) {
}
