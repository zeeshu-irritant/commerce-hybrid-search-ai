package com.commerce.catalog.ask;

import java.util.List;

import com.commerce.catalog.search.InternalSearchResultItem;
import com.fasterxml.jackson.annotation.JsonProperty;

public record InternalAskResponse(
		String question,
		String answer,
		@JsonProperty("has_sufficient_info") boolean hasSufficientInfo,
		boolean grounded,
		String model,
		@JsonProperty("provider") String provider,
		List<InternalAskCitation> citations,
		@JsonProperty("retrieved_products") List<InternalSearchResultItem> retrievedProducts,
		@JsonProperty("timings_ms") InternalAskTimings timingsMs) {
}
