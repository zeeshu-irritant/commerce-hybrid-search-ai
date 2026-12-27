package com.commerce.catalog.api;

import java.util.List;
import java.util.UUID;

public record BatchUpsertResponse(int processedCount, List<UUID> productIds) {
}
