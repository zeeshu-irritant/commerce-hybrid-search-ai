package com.commerce.catalog.search;

import com.fasterxml.jackson.annotation.JsonProperty;

public record InternalMatchedVariantItem(
		@JsonProperty("variant_sku") String variantSku,
		String size,
		String color,
		@JsonProperty("price_cents") long priceCents,
		@JsonProperty("stock_qty") int stockQty,
		@JsonProperty("in_stock") boolean inStock) {

	public MatchedVariantResponse toPublicResponse() {
		return new MatchedVariantResponse(
				variantSku,
				size,
				color,
				priceCents,
				stockQty,
				inStock);
	}
}
