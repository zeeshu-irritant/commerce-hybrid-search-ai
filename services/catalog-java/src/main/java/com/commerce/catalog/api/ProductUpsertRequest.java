package com.commerce.catalog.api;

import java.util.List;
import java.util.Map;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;

public record ProductUpsertRequest(
		@NotBlank String sku,
		@NotBlank String title,
		@NotBlank String description,
		@NotBlank String category,
		@NotBlank String brand,
		@Min(0) Long priceCents,
		String currency,
		Boolean inStock,
		Map<String, Object> attributes,
		List<@Valid VariantRequest> variants) {

	public ProductUpsertRequest {
		currency = currency == null || currency.isBlank() ? "INR" : currency;
		inStock = inStock == null ? Boolean.TRUE : inStock;
		variants = variants == null ? null : List.copyOf(variants);
	}
}
