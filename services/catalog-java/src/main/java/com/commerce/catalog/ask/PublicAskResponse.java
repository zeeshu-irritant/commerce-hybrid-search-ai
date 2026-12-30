package com.commerce.catalog.ask;

import java.util.List;

import com.commerce.catalog.search.SearchResultItem;

public record PublicAskResponse(
		String question,
		String answer,
		boolean hasSufficientInfo,
		boolean grounded,
		boolean degraded,
		String source,
		String model,
		String provider,
		String degradedReason,
		List<PublicAskCitation> citations,
		List<SearchResultItem> retrievedProducts) {
}
