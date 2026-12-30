package com.commerce.catalog.api;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import com.commerce.catalog.domain.Product;
import com.commerce.catalog.domain.ProductVariant;

public record ProductResponse(
		UUID id,
		String sku,
		String title,
		String description,
		String category,
		String brand,
		long priceCents,
		String currency,
		boolean inStock,
		Map<String, Object> attributes,
		Instant createdAt,
		Instant updatedAt,
		List<VariantResponse> variants) {

	public static ProductResponse from(Product product) {
		return from(product, List.of());
	}

	public static ProductResponse from(Product product, List<ProductVariant> variants) {
		return new ProductResponse(
				product.getId(),
				product.getSku(),
				product.getTitle(),
				product.getDescription(),
				product.getCategory(),
				product.getBrand(),
				product.getPriceCents(),
				product.getCurrency(),
				product.isInStock(),
				product.getAttributes(),
				product.getCreatedAt(),
				product.getUpdatedAt(),
				variants.stream().map(VariantResponse::from).toList());
	}
}
