package com.commerce.catalog.search;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class SearchCacheServiceTest {

	private final SearchCacheService cacheService = new SearchCacheService(null, null, 60);

	@Test
	void cacheKeyIsDeterministicAndNormalizesQueryAndVariantFilters() {
		String first = cacheService.cacheKey(
				"  Merino Wool  ", 10, null, null, null, null, null, "hybrid", true, " M ", " Black ");
		String normalized = cacheService.cacheKey(
				"merino wool", 10, null, null, null, null, null, "hybrid", true, "m", "black");

		assertEquals(first, normalized);
		assertTrue(first.matches("search:v1:[0-9a-f]{64}"));
		assertEquals(first, cacheService.cacheKey(
				"  Merino Wool  ", 10, null, null, null, null, null, "hybrid", true, " M ", " Black "));
	}

	@Test
	void cacheKeySeparatesEverySearchAndVariantFilter() {
		String baseline = cacheService.cacheKey(
				"jacket", 10, null, null, true, null, null, "hybrid", true, "M", "Black");

		assertNotEquals(baseline, cacheService.cacheKey(
				"jacket", 10, null, null, true, null, null, "hybrid", true, "L", "Black"));
		assertNotEquals(baseline, cacheService.cacheKey(
				"jacket", 10, null, null, true, null, null, "hybrid", true, "M", "Navy"));
		assertNotEquals(baseline, cacheService.cacheKey(
				"jacket", 10, null, null, false, null, null, "hybrid", true, "M", "Black"));
		assertNotEquals(baseline, cacheService.cacheKey(
				"jacket", 10, null, null, true, null, null, "lexical", true, "M", "Black"));
		assertNotEquals(baseline, cacheService.cacheKey(
				"jacket", 10, null, null, true, null, null, "hybrid", false, "M", "Black"));
		assertNotEquals(baseline, cacheService.cacheKey(
				"jacket", 10, null, null, true, null, null, "hybrid", true, null, "Black"));
	}
}
