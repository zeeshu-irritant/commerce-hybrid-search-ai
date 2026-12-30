package com.commerce.catalog.search;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.circuitbreaker.CircuitBreakerRegistry;

@Service
public class SearchService {

	private static final Logger logger = LoggerFactory.getLogger(SearchService.class);

	private final RestClient restClient;
	private final PostgresLexicalSearchRepository fallbackRepository;
	private final SearchCacheService searchCacheService;
	private final CircuitBreaker circuitBreaker;

	public SearchService(
			@Qualifier("aiSearchRestClient")
			RestClient aiSearchRestClient,
			PostgresLexicalSearchRepository fallbackRepository,
			SearchCacheService searchCacheService,
			CircuitBreakerRegistry circuitBreakerRegistry) {
		this.restClient = aiSearchRestClient;
		this.fallbackRepository = fallbackRepository;
		this.searchCacheService = searchCacheService;
		this.circuitBreaker = circuitBreakerRegistry.circuitBreaker("aiSearch");
	}

	public PublicSearchResponse search(
			String query,
			int limit,
			String category,
			String brand,
			Boolean inStock,
			Long minPriceCents,
			Long maxPriceCents,
			String mode,
			boolean enableRerank) {
		return search(
				query,
				limit,
				category,
				brand,
				inStock,
				minPriceCents,
				maxPriceCents,
				mode,
				enableRerank,
				null,
				null);
	}

	public PublicSearchResponse search(
			String query,
			int limit,
			String category,
			String brand,
			Boolean inStock,
			Long minPriceCents,
			Long maxPriceCents,
			String mode,
			boolean enableRerank,
			String size,
			String color) {
		String normalizedQuery = query.strip();
		String normalizedCategory = normalizeOptionalText(category);
		String normalizedBrand = normalizeOptionalText(brand);
		String normalizedSize = normalizeOptionalText(size);
		String normalizedColor = normalizeOptionalText(color);
		String cacheKey = searchCacheService.cacheKey(
				normalizedQuery,
				limit,
				normalizedCategory,
				normalizedBrand,
				inStock,
				minPriceCents,
				maxPriceCents,
				mode,
				enableRerank,
				normalizedSize,
				normalizedColor);
		var cachedResponse = searchCacheService.get(cacheKey);
		if (cachedResponse.isPresent()) {
			PublicSearchResponse response = cachedResponse.get();
			return new PublicSearchResponse(
					response.query(),
					response.mode(),
					response.reranked(),
					response.degraded(),
					response.source(),
					true,
					response.totalCandidates(),
					response.results());
		}

		InternalSearchRequest request = new InternalSearchRequest(
				normalizedQuery,
				limit,
				normalizedCategory,
				normalizedBrand,
				inStock,
				minPriceCents,
				maxPriceCents,
				mode,
				enableRerank,
				normalizedSize,
				normalizedColor);

		try {
			PublicSearchResponse response = circuitBreaker.executeSupplier(() -> {
				InternalSearchResponse aiResponse = restClient.post()
						.uri("/internal/search")
						.body(request)
						.retrieve()
						.body(InternalSearchResponse.class);
				if (aiResponse == null) {
					throw new RestClientException("AI search service returned an empty response");
				}
				return new PublicSearchResponse(
						aiResponse.query(),
						aiResponse.mode(),
						aiResponse.reranked(),
						false,
						"ai-hybrid",
						false,
						aiResponse.totalCandidates(),
						aiResponse.results().stream()
								.map(InternalSearchResultItem::toPublicResponse)
								.toList());
			});
			searchCacheService.put(cacheKey, response);
			return response;
		} catch (Exception exception) {
			logger.warn("AI search request failed; using PostgreSQL lexical fallback", exception);
			var results = fallbackRepository.search(
					normalizedQuery,
					limit,
					normalizedCategory,
					normalizedBrand,
					inStock,
					minPriceCents,
					maxPriceCents,
					normalizedSize,
					normalizedColor);
			return new PublicSearchResponse(
					normalizedQuery,
					"lexical",
					false,
					true,
					"postgres-fallback",
					false,
					results.size(),
					results);
		}
	}

	private String normalizeOptionalText(String value) {
		if (value == null || value.isBlank()) {
			return null;
		}
		return value.strip();
	}
}
