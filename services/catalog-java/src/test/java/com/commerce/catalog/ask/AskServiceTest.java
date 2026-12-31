package com.commerce.catalog.ask;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.nullable;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

import java.net.ConnectException;
import java.net.SocketTimeoutException;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import com.commerce.catalog.search.PublicSearchResponse;
import com.commerce.catalog.search.SearchResultItem;
import com.commerce.catalog.search.SearchService;
import io.github.resilience4j.circuitbreaker.CircuitBreakerRegistry;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

class AskServiceTest {

	private static final String SUCCESS_BODY = """
			{
			  "question": "warm jacket",
			  "answer": "The Northloom shell is waterproof.",
			  "has_sufficient_info": true,
			  "grounded": true,
			  "model": "test-model",
			  "provider": "gemini",
			  "citations": [],
			  "retrieved_products": [],
			  "timings_ms": {"retrieval_ms": 1.0, "generation_ms": 2.0, "total_ms": 3.0}
			}
			""";

	@Test
	void classifiesLlmErrorHeaders() {
		AskService service = service(RestClient.builder().baseUrl("http://localhost"), mock(SearchService.class),
				new SimpleMeterRegistry(), CircuitBreakerRegistry.ofDefaults());

		assertEquals("LLM_QUOTA_EXCEEDED", service.classifyFailure(responseException(
				HttpStatus.TOO_MANY_REQUESTS, "LLM_QUOTA_EXCEEDED")));
		assertEquals("LLM_AUTH_ERROR", service.classifyFailure(responseException(
				HttpStatus.UNAUTHORIZED, "LLM_AUTH_ERROR")));
	}

	@Test
	void classifiesOpenCircuitAndNestedUnreachableConnection() {
		CircuitBreakerRegistry registry = CircuitBreakerRegistry.ofDefaults();
		AskService service = service(RestClient.builder().baseUrl("http://localhost"),
				mock(SearchService.class), new SimpleMeterRegistry(), registry);
		registry.circuitBreaker("aiAsk").transitionToOpenState();

		assertEquals("CIRCUIT_OPEN", service.classifyFailure(
				io.github.resilience4j.circuitbreaker.CallNotPermittedException
						.createCallNotPermittedException(registry.circuitBreaker("aiAsk"))));
		assertEquals(
				"AI_SERVICE_UNREACHABLE",
				service.classifyFailure(new IllegalStateException(
						"wrapped", new ResourceAccessException("connect failed", new ConnectException()))));
		assertEquals(
				"LLM_TIMEOUT",
				service.classifyFailure(new IllegalStateException(
						"wrapped", new ResourceAccessException("read timed out", new SocketTimeoutException()))));
		assertEquals(
				"LLM_TIMEOUT",
				service.classifyFailure(new IllegalStateException("wrapped", new HttpTimeoutException("timed out"))));
	}

	@Test
	void incrementsSuccessCounterWhenAiAskSucceeds() {
		RestClient.Builder builder = RestClient.builder().baseUrl("http://localhost");
		MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
		server.expect(requestTo("http://localhost/internal/ask"))
				.andExpect(method(HttpMethod.POST))
				.andRespond(withSuccess(SUCCESS_BODY, MediaType.APPLICATION_JSON));
		SimpleMeterRegistry meters = new SimpleMeterRegistry();
		AskService service = service(builder, mock(SearchService.class), meters, CircuitBreakerRegistry.ofDefaults());

		PublicAskResponse response = service.ask(askRequest());

		assertFalse(response.degraded());
		assertEquals(1.0, meters.get("rag.llm.success.total")
				.tag("provider", "gemini")
				.tag("model", "test-model")
				.counter()
				.count());
		server.verify();
	}

	@Test
	void incrementsFallbackCounterAndReturnsSearchProducts() {
		RestClient.Builder builder = RestClient.builder().baseUrl("http://localhost");
		MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
		server.expect(requestTo("http://localhost/internal/ask"))
				.andRespond(withStatus(HttpStatus.SERVICE_UNAVAILABLE)
						.contentType(MediaType.APPLICATION_JSON)
						.body("{\"detail\":\"LLM down\"}"));
		SimpleMeterRegistry meters = new SimpleMeterRegistry();
		SearchService searchService = mock(SearchService.class);
		SearchResultItem item = new SearchResultItem(
				UUID.randomUUID(),
				"SKU-1",
				"Northloom Shell",
				"Northloom",
				"Outerwear",
				12000,
				"USD",
				true,
				Map.of(),
				1,
				null,
				null,
				null);
		when(searchService.search(
				anyString(),
				anyInt(),
				nullable(String.class),
				nullable(String.class),
				nullable(Boolean.class),
				nullable(Long.class),
				nullable(Long.class),
				anyString(),
				anyBoolean(),
				nullable(String.class),
				nullable(String.class)))
				.thenReturn(new PublicSearchResponse(
						"warm jacket", "hybrid", false, false, "ai-hybrid", false, 1, List.of(item)));
		AskService service = service(builder, searchService, meters, CircuitBreakerRegistry.ofDefaults());

		PublicAskResponse response = service.ask(askRequest());

		assertTrue(response.degraded());
		assertEquals(List.of(item), response.retrievedProducts());
		assertEquals(1.0, meters.get("rag.llm.fallback.total")
				.tag("reason", "LLM_UNAVAILABLE")
				.counter()
				.count());
		verify(searchService).search(
				"warm jacket", 5, null, null, null, null, null, "hybrid", true, null, null);
		server.verify();
	}

	private AskService service(
			RestClient.Builder builder,
			SearchService searchService,
			SimpleMeterRegistry meters,
			CircuitBreakerRegistry registry) {
		return new AskService(builder.build(), registry, searchService, meters);
	}

	private AskRequest askRequest() {
		return new AskRequest("warm jacket", 5, null, null, null, null, null);
	}

	private HttpClientErrorException responseException(HttpStatus status, String errorCode) {
		HttpHeaders headers = new HttpHeaders();
		headers.set("X-LLM-Error-Code", errorCode);
		return HttpClientErrorException.create(
				status,
				status.getReasonPhrase(),
				headers,
				new byte[0],
				StandardCharsets.UTF_8);
	}
}
