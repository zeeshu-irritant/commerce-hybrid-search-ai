package com.commerce.catalog.api;

import java.util.Map;
import java.util.UUID;

import com.commerce.catalog.domain.ProductVariant;

public record VariantResponse(
		UUID id,
		String variantSku,
		String size,
		String color,
		long priceCents,
		int stockQty,
		boolean inStock,
		Map<String, Object> attributes) {

	public static VariantResponse from(ProductVariant variant) {
		return new VariantResponse(
				variant.getId(),
				variant.getVariantSku(),
				variant.getSize(),
				variant.getColor(),
				variant.getPriceCents(),
				variant.getStockQty(),
				variant.isInStock(),
				variant.getAttributes());
	}
}
