package com.commerce.catalog.events;

import java.util.ArrayList;
import java.util.List;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import software.amazon.awssdk.services.sqs.SqsClient;
import software.amazon.awssdk.services.sqs.model.SendMessageBatchRequest;
import software.amazon.awssdk.services.sqs.model.SendMessageBatchRequestEntry;
import software.amazon.awssdk.services.sqs.model.SendMessageRequest;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;

@Component
public class SqsEventPublisher implements EventPublisher {

	private static final int SQS_BATCH_SIZE = 10;

	private final SqsClient sqsClient;
	private final ObjectMapper objectMapper;
	private final String queueUrl;

	public SqsEventPublisher(
			SqsClient sqsClient,
			ObjectMapper objectMapper,
			@Value("${app.aws.sqs.catalog-events-queue-url}") String queueUrl) {
		this.sqsClient = sqsClient;
		this.objectMapper = objectMapper;
		this.queueUrl = queueUrl;
	}

	@Override
	public void publish(CatalogEvent event) {
		sqsClient.sendMessage(SendMessageRequest.builder()
				.queueUrl(queueUrl)
				.messageBody(toJson(event))
				.build());
	}

	@Override
	public void publishBatch(List<CatalogEvent> events) {
		if (events == null || events.isEmpty()) {
			return;
		}

		for (int start = 0; start < events.size(); start += SQS_BATCH_SIZE) {
			int end = Math.min(start + SQS_BATCH_SIZE, events.size());
			List<SendMessageBatchRequestEntry> entries = new ArrayList<>(end - start);

			for (int index = start; index < end; index++) {
				entries.add(SendMessageBatchRequestEntry.builder()
						.id(Integer.toString(index - start))
						.messageBody(toJson(events.get(index)))
						.build());
			}

			sqsClient.sendMessageBatch(SendMessageBatchRequest.builder()
					.queueUrl(queueUrl)
					.entries(entries)
					.build());
		}
	}

	private String toJson(CatalogEvent event) {
		try {
			return objectMapper.writeValueAsString(event);
		} catch (JacksonException exception) {
			throw new IllegalStateException("Failed to serialize catalog event", exception);
		}
	}
}
