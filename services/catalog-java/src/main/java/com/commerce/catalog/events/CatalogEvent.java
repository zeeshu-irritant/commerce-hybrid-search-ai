package com.commerce.catalog.events;

import java.time.Instant;
import java.util.UUID;

public record CatalogEvent(
		UUID eventId,
		String eventType,
		UUID productId,
		String sku,
		Instant occurredAt) {
}
