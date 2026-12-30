package com.commerce.catalog.api;

import java.util.Map;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

public record VariantRequest(
		@NotBlank String variantSku,
		String size,
		String color,
		@NotNull @Min(0) Long priceCents,
		@Min(0) Integer stockQty,
		Map<String, Object> attributes) {

	public VariantRequest {
		stockQty = stockQty == null ? 0 : stockQty;
	}
}
