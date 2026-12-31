package com.commerce.catalog.config;

import java.time.Duration;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

@Configuration(proxyBeanMethods = false)
public class AiSearchClientConfig {

	@Bean("aiSearchRestClient")
	RestClient aiSearchRestClient(
			RestClient.Builder restClientBuilder,
			@Value("${app.ai-search.base-url}") String baseUrl,
			@Value("${app.ai-search.connect-timeout-ms}") long connectTimeoutMs,
			@Value("${app.ai-search.read-timeout-ms}") long readTimeoutMs) {
		return createRestClient(restClientBuilder, baseUrl, connectTimeoutMs, readTimeoutMs);
	}

	@Bean("aiAskRestClient")
	RestClient aiAskRestClient(
			RestClient.Builder restClientBuilder,
			@Value("${app.ai-search.base-url}") String baseUrl,
			@Value("${app.ai-search.connect-timeout-ms}") long connectTimeoutMs,
			@Value("${app.ai-search.ask-read-timeout-ms}") long readTimeoutMs) {
		return createRestClient(restClientBuilder, baseUrl, connectTimeoutMs, readTimeoutMs);
	}

	private RestClient createRestClient(
			RestClient.Builder restClientBuilder,
			String baseUrl,
			long connectTimeoutMs,
			long readTimeoutMs) {
		SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
		requestFactory.setConnectTimeout(Duration.ofMillis(connectTimeoutMs));
		requestFactory.setReadTimeout(Duration.ofMillis(readTimeoutMs));

		return restClientBuilder.clone()
				.baseUrl(baseUrl)
				.requestFactory(requestFactory)
				.build();
	}
}
