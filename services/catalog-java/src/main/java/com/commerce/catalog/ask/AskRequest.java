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
		@PositiveOrZero Long maxPriceCents) {

	public AskRequest {
		topK = topK == null ? 5 : topK;
	}
}
