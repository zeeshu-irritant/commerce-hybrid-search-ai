package com.commerce.catalog.search;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.util.HexFormat;
import java.util.List;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;

@Service
public class SearchCacheService {

	private static final Logger logger = LoggerFactory.getLogger(SearchCacheService.class);

	private final StringRedisTemplate redisTemplate;
	private final ObjectMapper objectMapper;
	private final Duration ttl;

	public SearchCacheService(
			StringRedisTemplate redisTemplate,
			ObjectMapper objectMapper,
			@Value("${app.search.cache-ttl-seconds}") long ttlSeconds) {
		this.redisTemplate = redisTemplate;
		this.objectMapper = objectMapper;
		this.ttl = Duration.ofSeconds(ttlSeconds);
	}

	public String cacheKey(
			String query,
			int limit,
			String category,
			String brand,
			Boolean inStock,
			Long minPriceCents,
			Long maxPriceCents,
			String mode,
			boolean enableRerank) {
		return cacheKey(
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

	public String cacheKey(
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
		List<String> components = List.of(
				encode(query.strip().toLowerCase(java.util.Locale.ROOT)),
				encode(Integer.toString(limit)),
				encode(category),
				encode(brand),
				encode(inStock == null ? null : inStock.toString()),
				encode(minPriceCents == null ? null : minPriceCents.toString()),
				encode(maxPriceCents == null ? null : maxPriceCents.toString()),
				encode(mode),
				encode(Boolean.toString(enableRerank)),
				encode(normalizeVariantFilter(size)),
				encode(normalizeVariantFilter(color)));
		String canonicalKey = String.join("|", components);

		try {
			byte[] digest = MessageDigest.getInstance("SHA-256")
					.digest(canonicalKey.getBytes(StandardCharsets.UTF_8));
			return "search:v1:" + HexFormat.of().formatHex(digest);
		} catch (NoSuchAlgorithmException exception) {
			throw new IllegalStateException("SHA-256 is unavailable", exception);
		}
	}

	public Optional<PublicSearchResponse> get(String key) {
		try {
			String value = redisTemplate.opsForValue().get(key);
			if (value == null) {
				return Optional.empty();
			}
			return Optional.ofNullable(objectMapper.readValue(value, PublicSearchResponse.class));
		} catch (DataAccessException | JacksonException exception) {
			logger.warn("Failed to read search response from Redis; continuing without cache", exception);
			return Optional.empty();
		}
	}

	public void put(String key, PublicSearchResponse response) {
		try {
			String value = objectMapper.writeValueAsString(response);
			redisTemplate.opsForValue().set(key, value, ttl);
		} catch (DataAccessException | JacksonException exception) {
			logger.warn("Failed to write search response to Redis; continuing without cache", exception);
		}
	}

	private String encode(String value) {
		return value == null ? "-1:" : value.length() + ":" + value;
	}

	private String normalizeVariantFilter(String value) {
		if (value == null || value.isBlank()) {
			return null;
		}
		return value.strip().toLowerCase(java.util.Locale.ROOT);
	}
}
