package com.commerce.catalog.search;

public record MatchedVariantResponse(
		String variantSku,
		String size,
		String color,
		long priceCents,
		int stockQty,
		boolean inStock) {
}
