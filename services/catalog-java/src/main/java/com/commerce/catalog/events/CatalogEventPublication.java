package com.commerce.catalog.events;

import java.util.List;

public record CatalogEventPublication(List<CatalogEvent> events, boolean batch) {
}
