package com.commerce.catalog.events;

import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

@Component
public class CatalogEventPublicationListener {

	private final EventPublisher eventPublisher;

	public CatalogEventPublicationListener(EventPublisher eventPublisher) {
		this.eventPublisher = eventPublisher;
	}

	@TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
	public void publish(CatalogEventPublication publication) {
		if (publication.batch()) {
			eventPublisher.publishBatch(publication.events());
		} else {
			publication.events().forEach(eventPublisher::publish);
		}
	}
}
