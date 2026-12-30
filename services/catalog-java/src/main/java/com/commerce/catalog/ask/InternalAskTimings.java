package com.commerce.catalog.ask;

import com.fasterxml.jackson.annotation.JsonProperty;

public record InternalAskTimings(
		@JsonProperty("retrieval_ms") double retrievalMs,
		@JsonProperty("generation_ms") double generationMs,
		@JsonProperty("total_ms") double totalMs) {
}
