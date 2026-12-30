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
import com.commerce.catalog.api.VariantRequest;
import com.commerce.catalog.api.VariantResponse;
import com.commerce.catalog.domain.Product;
import com.commerce.catalog.domain.ProductRepository;
import com.commerce.catalog.domain.ProductVariant;
import com.commerce.catalog.domain.ProductVariantRepository;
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
	private final ProductVariantRepository productVariantRepository;
	private final ApplicationEventPublisher applicationEventPublisher;

	public CatalogService(
			ProductRepository productRepository,
			ProductVariantRepository productVariantRepository,
			ApplicationEventPublisher applicationEventPublisher) {
		this.productRepository = productRepository;
		this.productVariantRepository = productVariantRepository;
		this.applicationEventPublisher = applicationEventPublisher;
	}

	@Transactional
	public ProductResponse upsertProduct(ProductUpsertRequest request) {
		Product product = productRepository.findBySku(request.sku())
				.map(existing -> updateProduct(existing, request))
				.orElseGet(() -> createProduct(request));
		Product savedProduct = productRepository.save(product);

		if (hasVariants(request.variants())) {
			upsertVariantEntities(savedProduct, request.variants());
		}
		List<ProductVariant> variants = productVariantRepository
				.findByProductIdOrderByVariantSkuAsc(savedProduct.getId());
		applicationEventPublisher.publishEvent(new CatalogEventPublication(
				List.of(createEvent(savedProduct)), false));
		return ProductResponse.from(savedProduct, variants);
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
		Map<String, Product> savedProductsBySku = savedProducts.stream()
				.collect(Collectors.toMap(Product::getSku, Function.identity(), (first, latest) -> latest));
		for (ProductUpsertRequest request : requests) {
			if (hasVariants(request.variants())) {
				upsertVariantEntities(savedProductsBySku.get(request.sku()), request.variants());
			}
		}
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
		List<ProductVariant> variants = productVariantRepository.findByProductIdOrderByVariantSkuAsc(id);
		return ProductResponse.from(product, variants);
	}

	@Transactional(readOnly = true)
	public List<VariantResponse> getVariants(UUID productId) {
		requireProduct(productId);
		return productVariantRepository.findByProductIdOrderByVariantSkuAsc(productId).stream()
				.map(VariantResponse::from)
				.toList();
	}

	@Transactional
	public List<VariantResponse> upsertVariants(UUID productId, List<VariantRequest> requests) {
		Product product = requireProduct(productId);
		if (requests != null && !requests.isEmpty()) {
			upsertVariantEntities(product, requests);
		}
		return productVariantRepository.findByProductIdOrderByVariantSkuAsc(productId).stream()
				.map(VariantResponse::from)
				.toList();
	}

	private Product createProduct(ProductUpsertRequest request) {
		return new Product(
				request.sku(),
				request.title(),
				request.description(),
				request.category(),
				request.brand(),
				productPrice(request),
				request.currency(),
				parentInStock(request),
				request.attributes());
	}

	private Product updateProduct(Product product, ProductUpsertRequest request) {
		product.updateDetails(
				request.title(),
				request.description(),
				request.category(),
				request.brand(),
				productPrice(request),
				request.currency(),
				parentInStock(request),
				request.attributes());
		return product;
	}

	private List<ProductVariant> upsertVariantEntities(
			Product product,
			List<VariantRequest> requests) {
		List<String> variantSkus = requests.stream()
				.map(VariantRequest::variantSku)
				.distinct()
				.toList();
		Map<String, ProductVariant> variantsBySku = productVariantRepository
				.findByVariantSkuIn(variantSkus).stream()
				.collect(Collectors.toMap(ProductVariant::getVariantSku, Function.identity()));

		List<ProductVariant> variantsToSave = new ArrayList<>(requests.size());
		for (VariantRequest request : requests) {
			ProductVariant variant = variantsBySku.get(request.variantSku());
			if (variant != null && !variant.getProduct().getId().equals(product.getId())) {
				throw new ResponseStatusException(
						HttpStatus.CONFLICT,
						"Variant SKU is already assigned to another product: " + request.variantSku());
			}
			if (variant == null) {
				variant = new ProductVariant(
						product,
						request.variantSku(),
						request.size(),
						request.color(),
						request.priceCents(),
						request.stockQty(),
						request.attributes());
				variantsBySku.put(request.variantSku(), variant);
			} else {
				variant.updateDetails(
						request.size(),
						request.color(),
						request.priceCents(),
						request.stockQty(),
						request.attributes());
			}
			variantsToSave.add(variant);
		}

		productVariantRepository.saveAll(variantsToSave);
		List<ProductVariant> productVariants = productVariantRepository
				.findByProductIdOrderByVariantSkuAsc(product.getId());
		product.updateVariantStock(productVariants.stream().anyMatch(ProductVariant::isInStock));
		productRepository.save(product);
		return productVariants;
	}

	private Product requireProduct(UUID productId) {
		return productRepository.findById(productId)
				.orElseThrow(() -> new ResponseStatusException(
						HttpStatus.NOT_FOUND, "Product not found: " + productId));
	}

	private long productPrice(ProductUpsertRequest request) {
		if (request.priceCents() != null) {
			return request.priceCents();
		}
		if (hasVariants(request.variants())) {
			return request.variants().stream()
					.mapToLong(VariantRequest::priceCents)
					.min()
					.orElse(0);
		}
		return 0;
	}

	private boolean parentInStock(ProductUpsertRequest request) {
		if (hasVariants(request.variants())) {
			return request.variants().stream().anyMatch(variant -> variant.stockQty() > 0);
		}
		return Boolean.TRUE.equals(request.inStock());
	}

	private boolean hasVariants(List<VariantRequest> variants) {
		return variants != null && !variants.isEmpty();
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
