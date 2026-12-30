package com.commerce.catalog.ask;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.PositiveOrZero;
import jakarta.validation.constraints.Size;

public record AskRequest(
		@NotBlank @Size(min = 3, max = 500) String question,
		@Min(1) @Max(10) Integer topK,
		String category,
		String brand,
		Boolean inStock,
		@PositiveOrZero Long minPriceCents,
		@PositiveOrZero Long maxPriceCents,
		String size,
		String color) {

	public AskRequest {
		topK = topK == null ? 5 : topK;
		size = normalizeOptionalText(size);
		color = normalizeOptionalText(color);
	}

	public AskRequest(
			String question,
			Integer topK,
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
