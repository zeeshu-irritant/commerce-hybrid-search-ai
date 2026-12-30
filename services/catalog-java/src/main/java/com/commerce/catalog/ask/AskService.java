package com.commerce.catalog.ask;

import java.io.EOFException;
import java.net.ConnectException;
import java.net.NoRouteToHostException;
import java.net.SocketException;
import java.net.SocketTimeoutException;
import java.net.UnknownHostException;
import java.net.http.HttpTimeoutException;
import java.util.List;
import java.util.Set;

import com.commerce.catalog.search.PublicSearchResponse;
import com.commerce.catalog.search.InternalSearchResultItem;
import com.commerce.catalog.search.SearchService;
import io.github.resilience4j.circuitbreaker.CallNotPermittedException;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.circuitbreaker.CircuitBreakerRegistry;
import io.micrometer.core.instrument.MeterRegistry;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.HttpHeaders;
import org.springframework.stereotype.Service;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

@Service
public class AskService {

	private static final Logger logger = LoggerFactory.getLogger(AskService.class);
	private static final String LLM_ERROR_CODE_HEADER = "X-LLM-Error-Code";
	private static final Set<String> ALERT_REASONS = Set.of(
			"LLM_QUOTA_EXCEEDED",
			"LLM_BILLING_EXHAUSTED",
			"LLM_AUTH_ERROR");

	private final RestClient restClient;
	private final CircuitBreaker circuitBreaker;
	private final SearchService searchService;
	private final MeterRegistry meterRegistry;

	public AskService(
			@Qualifier("aiAskRestClient") RestClient restClient,
			CircuitBreakerRegistry circuitBreakerRegistry,
			SearchService searchService,
			MeterRegistry meterRegistry) {
		this.restClient = restClient;
		this.circuitBreaker = circuitBreakerRegistry.circuitBreaker("aiAsk");
		this.searchService = searchService;
		this.meterRegistry = meterRegistry;
	}

	public PublicAskResponse ask(AskRequest request) {
		InternalAskRequest internalRequest = new InternalAskRequest(
				request.question().strip(),
				request.topK(),
				normalizeOptionalText(request.category()),
				normalizeOptionalText(request.brand()),
				request.inStock(),
				request.minPriceCents(),
				request.maxPriceCents(),
				request.size(),
				request.color());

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

			String safeProvider = (response.provider() == null || response.provider().isBlank())
					? "unknown"
					: response.provider().strip();
			String safeModel = (response.model() == null || response.model().isBlank())
					? "unknown"
					: response.model().strip();
			meterRegistry.counter(
					"rag.llm.success.total",
					"provider", safeProvider,
					"model", safeModel)
					.increment();

			return new PublicAskResponse(
					response.question(),
					response.answer(),
					response.hasSufficientInfo(),
					response.grounded(),
					false,
					"ai-rag",
					response.model(),
					response.provider(),
					null,
					response.citations() == null
							? List.of()
							: response.citations().stream().map(PublicAskCitation::from).toList(),
					response.retrievedProducts() == null
							? List.of()
							: response.retrievedProducts().stream()
									.map(InternalSearchResultItem::toPublicResponse)
									.toList());
		} catch (Exception exception) {
			String reason = classifyFailure(exception);
			if (ALERT_REASONS.contains(reason)) {
				logger.error(
						"AI ask request failed with reason={} ({}); using search fallback",
						reason,
						exception.getClass().getSimpleName());
			} else {
				logger.warn(
						"AI ask request failed with reason={} ({}); using search fallback",
						reason,
						exception.getClass().getSimpleName());
			}
			meterRegistry.counter("rag.llm.fallback.total", "reason", reason).increment();

			PublicSearchResponse searchResponse = searchService.search(
					request.question(),
					request.topK(),
					request.category(),
					request.brand(),
					request.inStock(),
					request.minPriceCents(),
					request.maxPriceCents(),
					"hybrid",
					true,
					request.size(),
					request.color());
			return new PublicAskResponse(
					request.question().strip(),
					"The AI shopping assistant is temporarily unavailable. Matching products are listed below.",
					false,
					false,
					true,
					"search-fallback",
					"fallback",
					null,
					reason,
					List.of(),
					searchResponse.results());
		}
	}

	String classifyFailure(Exception exception) {
		boolean sawResourceAccess = false;
		boolean sawUnreachableIo = false;

		Throwable current = exception;
		int depth = 0;
		while (current != null && depth < 10) {
			if (current instanceof CallNotPermittedException) {
				return "CIRCUIT_OPEN";
			}
			if (current instanceof RestClientResponseException responseException) {
				return classifyHttpError(responseException);
			}
			if (current instanceof SocketTimeoutException || current instanceof HttpTimeoutException) {
				return "LLM_TIMEOUT";
			}
			if (current instanceof ResourceAccessException) {
				sawResourceAccess = true;
			}
			if (current instanceof ConnectException
					|| current instanceof UnknownHostException
					|| current instanceof NoRouteToHostException
					|| current instanceof SocketException
					|| current instanceof EOFException) {
				sawUnreachableIo = true;
			}
			Throwable next = current.getCause();
			if (next == current) {
				break;
			}
			current = next;
			depth++;
		}

		if (sawResourceAccess || sawUnreachableIo) {
			return "AI_SERVICE_UNREACHABLE";
		}
		return "LLM_UNAVAILABLE";
	}

	private String classifyHttpError(RestClientResponseException responseException) {
		HttpHeaders headers = responseException.getResponseHeaders();
		if (headers != null) {
			String headerValue = headers.getFirst(LLM_ERROR_CODE_HEADER);
			if (headerValue != null && !headerValue.isBlank()) {
				return headerValue.strip();
			}
		}
		return switch (responseException.getStatusCode().value()) {
			case 429 -> "LLM_QUOTA_EXCEEDED";
			case 402 -> "LLM_BILLING_EXHAUSTED";
			case 401, 403 -> "LLM_AUTH_ERROR";
			case 504 -> "LLM_TIMEOUT";
			default -> "LLM_UNAVAILABLE";
		};
	}

	private String normalizeOptionalText(String value) {
		if (value == null || value.isBlank()) {
			return null;
		}
		return value.strip();
	}
}
