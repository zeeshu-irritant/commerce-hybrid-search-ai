package com.commerce.catalog.ask;

import java.util.List;

import com.commerce.catalog.search.PublicSearchResponse;
import com.commerce.catalog.search.SearchService;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.circuitbreaker.CircuitBreakerRegistry;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

@Service
public class AskService {

	private static final Logger logger = LoggerFactory.getLogger(AskService.class);

	private final RestClient restClient;
	private final CircuitBreaker circuitBreaker;
	private final SearchService searchService;

	public AskService(
			@Qualifier("aiAskRestClient") RestClient restClient,
			CircuitBreakerRegistry circuitBreakerRegistry,
			SearchService searchService) {
		this.restClient = restClient;
		this.circuitBreaker = circuitBreakerRegistry.circuitBreaker("aiAsk");
		this.searchService = searchService;
	}

	public PublicAskResponse ask(AskRequest request) {
		InternalAskRequest internalRequest = new InternalAskRequest(
				request.question().strip(),
				request.topK(),
				normalizeOptionalText(request.category()),
				normalizeOptionalText(request.brand()),
				request.inStock(),
				request.minPriceCents(),
				request.maxPriceCents());

		try {
			InternalAskResponse response = circuitBreaker.executeSupplier(() -> {
				InternalAskResponse askResponse = restClient.post()
						.uri("/internal/ask")
						.body(internalRequest)
						.retrieve()
						.body(InternalAskResponse.class);
				if (askResponse == null) {
					throw new RestClientException("AI ask service returned an empty response");
				}
				return askResponse;
			});
			return new PublicAskResponse(
					response.question(),
					response.answer(),
					response.hasSufficientInfo(),
					response.grounded(),
					false,
					"ai-rag",
					response.model(),
					response.citations() == null
							? List.of()
							: response.citations().stream().map(PublicAskCitation::from).toList(),
					response.retrievedProducts() == null ? List.of() : response.retrievedProducts());
		} catch (Exception exception) {
			logger.warn("AI ask request failed; using search fallback", exception);
			PublicSearchResponse searchResponse = searchService.search(
					request.question(),
					request.topK(),
					request.category(),
					request.brand(),
					request.inStock(),
					request.minPriceCents(),
					request.maxPriceCents(),
					"hybrid",
					true);
			return new PublicAskResponse(
					request.question().strip(),
					"The AI shopping assistant is temporarily unavailable. Matching products are listed below.",
					false,
					false,
					true,
					"search-fallback",
					"fallback",
					List.of(),
					searchResponse.results());
		}
	}

	private String normalizeOptionalText(String value) {
		if (value == null || value.isBlank()) {
			return null;
		}
		return value.strip();
	}
}
