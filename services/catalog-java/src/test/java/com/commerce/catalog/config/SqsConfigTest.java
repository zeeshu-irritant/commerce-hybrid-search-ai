package com.commerce.catalog.config;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.net.URI;
import java.time.Instant;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

import com.commerce.catalog.events.CatalogEvent;
import com.commerce.catalog.events.SqsEventPublisher;

import software.amazon.awssdk.auth.credentials.DefaultCredentialsProvider;
import software.amazon.awssdk.auth.credentials.StaticCredentialsProvider;
import software.amazon.awssdk.services.sqs.SqsClient;
import software.amazon.awssdk.services.sqs.model.SendMessageRequest;
import tools.jackson.databind.ObjectMapper;

class SqsConfigTest {

	private final SqsConfig config = new SqsConfig();

	@Test
	void blankEndpointUsesDefaultAwsCredentialsAndNoEndpointOverride() {
		try (SqsClient client = config.sqsClient("ap-south-1", "  ", "", "")) {
			assertInstanceOf(
					DefaultCredentialsProvider.class,
					client.serviceClientConfiguration().credentialsProvider());
			assertTrue(client.serviceClientConfiguration().endpointOverride().isEmpty());
		}
	}

	@Test
	void endpointOverrideUsesStaticLocalCredentials() {
		try (SqsClient client = config.sqsClient(
				"ap-south-1", "http://localhost:4566", "", "")) {
			assertInstanceOf(
					StaticCredentialsProvider.class,
					client.serviceClientConfiguration().credentialsProvider());
			assertEquals(
					URI.create("http://localhost:4566"),
					client.serviceClientConfiguration().endpointOverride().orElseThrow());
		}
	}

	@Test
	void endpointOverrideUsesExplicitLocalCredentialsWhenProvided() {
		try (SqsClient client = config.sqsClient(
				"ap-south-1", "http://localhost:4566", "local-key", "local-secret")) {
			assertInstanceOf(
					StaticCredentialsProvider.class,
					client.serviceClientConfiguration().credentialsProvider());
		}
	}

	@Test
	void publisherUsesExplicitQueueUrlWithoutQueueDiscovery() {
		SqsClient client = mock(SqsClient.class);
		String queueUrl = "https://sqs.ap-south-1.amazonaws.com/123456789012/catalog-events";
		SqsEventPublisher publisher = new SqsEventPublisher(client, new ObjectMapper(), queueUrl);

		publisher.publish(new CatalogEvent(
				UUID.randomUUID(), "ProductUpserted", UUID.randomUUID(), "SKU-1", Instant.now()));

		ArgumentCaptor<SendMessageRequest> request = ArgumentCaptor.forClass(SendMessageRequest.class);
		verify(client).sendMessage(request.capture());
		assertEquals(queueUrl, request.getValue().queueUrl());
	}
}
