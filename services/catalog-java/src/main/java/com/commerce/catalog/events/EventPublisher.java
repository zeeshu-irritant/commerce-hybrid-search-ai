package com.commerce.catalog.events;

import java.util.List;

public interface EventPublisher {

	void publish(CatalogEvent event);

	void publishBatch(List<CatalogEvent> events);
}
