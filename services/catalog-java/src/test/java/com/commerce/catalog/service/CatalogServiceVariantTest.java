package com.commerce.catalog.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.lang.reflect.Field;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;
import java.util.Optional;
import java.util.UUID;

import com.commerce.catalog.api.ProductResponse;
import com.commerce.catalog.api.ProductUpsertRequest;
import com.commerce.catalog.api.VariantRequest;
import com.commerce.catalog.domain.Product;
import com.commerce.catalog.domain.ProductRepository;
import com.commerce.catalog.domain.ProductVariant;
import com.commerce.catalog.domain.ProductVariantRepository;
import com.commerce.catalog.events.CatalogEventPublication;
import org.junit.jupiter.api.Test;
import org.springframework.context.ApplicationEventPublisher;

class CatalogServiceVariantTest {

	@Test
	void createsParentWithVariantStockRollupAndOneParentEvent() throws Exception {
		ProductRepository productRepository = mock(ProductRepository.class);
		ProductVariantRepository variantRepository = mock(ProductVariantRepository.class);
		ApplicationEventPublisher eventPublisher = mock(ApplicationEventPublisher.class);
		UUID productId = UUID.randomUUID();
		AtomicReference<Product> savedProduct = new AtomicReference<>();
		when(productRepository.findBySku("STYLE-1")).thenReturn(Optional.empty());
		when(productRepository.save(any(Product.class))).thenAnswer(invocation -> {
			Product product = invocation.getArgument(0);
			setId(product, productId);
			savedProduct.set(product);
			return product;
		});
		when(variantRepository.findByVariantSkuIn(List.of("STYLE-1-M", "STYLE-1-L")))
				.thenReturn(List.of());
		when(variantRepository.findByProductIdOrderByVariantSkuAsc(productId)).thenAnswer(invocation -> {
			Product product = savedProduct.get();
			return List.of(
					new ProductVariant(product, "STYLE-1-M", "M", "Black", 10000, 4, Map.of()),
					new ProductVariant(product, "STYLE-1-L", "L", "Black", 11000, 0, Map.of()));
		});

		CatalogService service = new CatalogService(productRepository, variantRepository, eventPublisher);
		ProductUpsertRequest request = new ProductUpsertRequest(
				"STYLE-1",
				"Merino Travel Henley",
				"Merino wool for office and travel.",
				"Apparel",
				"Northloom",
				null,
				"USD",
				false,
				Map.of(),
				List.of(
						new VariantRequest("STYLE-1-M", "M", "Black", 10000L, 4, Map.of()),
						new VariantRequest("STYLE-1-L", "L", "Black", 11000L, 0, Map.of())));

		ProductResponse response = service.upsertProduct(request);

		assertEquals(10000L, response.priceCents());
		assertTrue(response.inStock());
		verify(variantRepository).saveAll(any());
		var eventCaptor = org.mockito.ArgumentCaptor.forClass(CatalogEventPublication.class);
		verify(eventPublisher).publishEvent(eventCaptor.capture());
		assertEquals(1, eventCaptor.getValue().events().size());
		assertEquals("PRODUCT_UPSERTED", eventCaptor.getValue().events().getFirst().eventType());
	}

	private void setId(Product product, UUID productId) throws ReflectiveOperationException {
		Field id = Product.class.getDeclaredField("id");
		id.setAccessible(true);
		id.set(product, productId);
	}
}
