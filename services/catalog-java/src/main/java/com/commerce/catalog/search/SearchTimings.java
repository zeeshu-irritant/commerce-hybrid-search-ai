package com.commerce.catalog.search;

import com.fasterxml.jackson.annotation.JsonProperty;

public record SearchTimings(
		@JsonProperty("embed_ms") double embedMs,
		@JsonProperty("lexical_ms") double lexicalMs,
		@JsonProperty("vector_ms") double vectorMs,
		@JsonProperty("fusion_ms") double fusionMs,
		@JsonProperty("rerank_ms") double rerankMs,
		@JsonProperty("total_ms") double totalMs) {
}
