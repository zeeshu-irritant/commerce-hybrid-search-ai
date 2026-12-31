package com.commerce.catalog.config;

import java.net.URI;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import software.amazon.awssdk.auth.credentials.AwsBasicCredentials;
import software.amazon.awssdk.auth.credentials.DefaultCredentialsProvider;
import software.amazon.awssdk.auth.credentials.StaticCredentialsProvider;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.sqs.SqsClient;
import software.amazon.awssdk.services.sqs.SqsClientBuilder;

@Configuration(proxyBeanMethods = false)
public class SqsConfig {

	@Bean
	SqsClient sqsClient(
			@Value("${app.aws.region}") String region,
			@Value("${app.aws.sqs.endpoint:}") String endpoint,
			@Value("${AWS_ACCESS_KEY_ID:}") String accessKeyId,
			@Value("${AWS_SECRET_ACCESS_KEY:}") String secretAccessKey) {
		SqsClientBuilder builder = SqsClient.builder().region(Region.of(region));

		if (endpoint != null && !endpoint.isBlank()) {
			builder.endpointOverride(URI.create(endpoint));
			String keyId = accessKeyId == null || accessKeyId.isBlank() ? "test" : accessKeyId;
			String secretKey = secretAccessKey == null || secretAccessKey.isBlank() ? "test" : secretAccessKey;
			builder.credentialsProvider(StaticCredentialsProvider.create(
					AwsBasicCredentials.create(keyId, secretKey)));
		} else {
			builder.credentialsProvider(DefaultCredentialsProvider.create());
		}

		return builder.build();
	}
}
