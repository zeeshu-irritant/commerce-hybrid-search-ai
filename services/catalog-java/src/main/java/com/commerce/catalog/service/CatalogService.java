package com.commerce.catalog.service;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;

import com.commerce.catalog.api.BatchUpsertResponse;
import com.commerce.catalog.api.ProductResponse;
import com.commerce.catalog.api.ProductUpsertRequest;
import com.commerce.catalog.domain.Product;
import com.commerce.catalog.domain.ProductRepository;
import com.commerce.catalog.events.CatalogEvent;
import com.commerce.catalog.events.CatalogEventPublication;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class CatalogService {

	private final ProductRepository productRepository;
	private final ApplicationEventPublisher applicationEventPublisher;

	public CatalogService(
			ProductRepository productRepository,
			ApplicationEventPublisher applicationEventPublisher) {
		this.productRepository = productRepository;
		this.applicationEventPublisher = applicationEventPublisher;
	}

	@Transactional
	public ProductResponse upsertProduct(ProductUpsertRequest request) {
		Product product = productRepository.findBySku(request.sku())
				.map(existing -> updateProduct(existing, request))
				.orElseGet(() -> createProduct(request));
		Product savedProduct = productRepository.save(product);

		applicationEventPublisher.publishEvent(new CatalogEventPublication(
				List.of(createEvent(savedProduct)), false));
		return ProductResponse.from(savedProduct);
	}

	@Transactional
	public BatchUpsertResponse upsertBatch(List<ProductUpsertRequest> requests) {
		Collection<String> skus = requests.stream()
				.map(ProductUpsertRequest::sku)
				.distinct()
				.toList();
		Map<String, Product> productsBySku = productRepository.findAllBySkuIn(skus).stream()
				.collect(Collectors.toMap(Product::getSku, Function.identity()));

		List<Product> productsToSave = new ArrayList<>(requests.size());
		for (ProductUpsertRequest request : requests) {
			Product product = productsBySku.compute(
					request.sku(),
					(sku, existing) -> existing == null
							? createProduct(request)
							: updateProduct(existing, request));
			productsToSave.add(product);
		}

		List<Product> savedProducts = productRepository.saveAll(productsToSave);
		List<CatalogEvent> events = savedProducts.stream()
				.map(this::createEvent)
				.toList();
		applicationEventPublisher.publishEvent(new CatalogEventPublication(events, true));

		return new BatchUpsertResponse(
				savedProducts.size(),
				savedProducts.stream().map(Product::getId).toList());
	}

	@Transactional(readOnly = true)
	public ProductResponse getProduct(UUID id) {
		Product product = productRepository.findById(id)
				.orElseThrow(() -> new ResponseStatusException(
						HttpStatus.NOT_FOUND, "Product not found: " + id));
		return ProductResponse.from(product);
	}

	private Product createProduct(ProductUpsertRequest request) {
		return new Product(
				request.sku(),
				request.title(),
				request.description(),
				request.category(),
				request.brand(),
				request.priceCents(),
				request.currency(),
				request.inStock(),
				request.attributes());
	}

	private Product updateProduct(Product product, ProductUpsertRequest request) {
		product.updateDetails(
				request.title(),
				request.description(),
				request.category(),
				request.brand(),
				request.priceCents(),
				request.currency(),
				request.inStock(),
				request.attributes());
		return product;
	}

	private CatalogEvent createEvent(Product product) {
		return new CatalogEvent(
				UUID.randomUUID(),
				"PRODUCT_UPSERTED",
				product.getId(),
				product.getSku(),
				Instant.now());
	}
}
