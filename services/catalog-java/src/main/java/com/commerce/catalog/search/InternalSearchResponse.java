package com.commerce.catalog.search;

import java.util.List;

import com.fasterxml.jackson.annotation.JsonProperty;

public record InternalSearchResponse(
		String query,
		String mode,
		boolean reranked,
		@JsonProperty("total_candidates") int totalCandidates,
		@JsonProperty("timings_ms") SearchTimings timingsMs,
		List<InternalSearchResultItem> results) {
}
