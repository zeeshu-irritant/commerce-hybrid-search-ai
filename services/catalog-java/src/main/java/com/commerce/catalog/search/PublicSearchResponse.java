package com.commerce.catalog.search;

import java.util.List;

public record PublicSearchResponse(
		String query,
		String mode,
		boolean reranked,
		boolean degraded,
		String source,
		boolean cached,
		int totalCandidates,
		List<SearchResultItem> results) {
}
