package com.commerce.catalog.api;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.PositiveOrZero;

import com.commerce.catalog.search.PublicSearchResponse;
import com.commerce.catalog.search.SearchService;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

@Validated
@RestController
@RequestMapping("/api/v1/search")
public class SearchController {

	private final SearchService searchService;

	public SearchController(SearchService searchService) {
		this.searchService = searchService;
	}

	@GetMapping
	public ResponseEntity<PublicSearchResponse> search(
			@RequestParam("q") @NotBlank String query,
			@RequestParam(defaultValue = "10") @Min(1) @Max(50) int limit,
			@RequestParam(required = false) String category,
			@RequestParam(required = false) String brand,
			@RequestParam(required = false) String size,
			@RequestParam(required = false) String color,
			@RequestParam(required = false) Boolean inStock,
			@RequestParam(required = false) @PositiveOrZero Long minPriceCents,
			@RequestParam(required = false) @PositiveOrZero Long maxPriceCents,
			@RequestParam(defaultValue = "hybrid")
			@Pattern(regexp = "hybrid|lexical|vector") String mode,
			@RequestParam(defaultValue = "true") boolean enableRerank) {
		if (minPriceCents != null && maxPriceCents != null && minPriceCents > maxPriceCents) {
			throw new ResponseStatusException(
					HttpStatus.BAD_REQUEST,
					"minPriceCents must be less than or equal to maxPriceCents");
		}

		return ResponseEntity.ok(searchService.search(
				query,
				limit,
				category,
				brand,
				inStock,
				minPriceCents,
				maxPriceCents,
				mode,
				enableRerank,
				size,
				color));
	}
}
