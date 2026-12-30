package com.commerce.catalog.ask;

import java.util.UUID;

public record PublicAskCitation(
		UUID productId,
		String sku,
		String title,
		long priceCents,
		String currency,
		boolean inStock,
		String reason) {

	public static PublicAskCitation from(InternalAskCitation citation) {
		return new PublicAskCitation(
				citation.productId(),
				citation.sku(),
				citation.title(),
				citation.priceCents(),
				citation.currency(),
				citation.inStock(),
				citation.reason());
	}
}
