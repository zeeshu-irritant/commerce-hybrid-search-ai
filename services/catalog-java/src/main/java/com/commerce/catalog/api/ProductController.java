package com.commerce.catalog.api;

import java.util.UUID;

import jakarta.validation.Valid;

import com.commerce.catalog.service.CatalogService;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/products")
public class ProductController {

	private final CatalogService catalogService;

	public ProductController(CatalogService catalogService) {
		this.catalogService = catalogService;
	}

	@PostMapping
	public ResponseEntity<ProductResponse> upsertProduct(
			@Valid @RequestBody ProductUpsertRequest request) {
		return ResponseEntity.ok(catalogService.upsertProduct(request));
	}

	@PostMapping("/batch")
	public ResponseEntity<BatchUpsertResponse> upsertBatch(
			@Valid @RequestBody BatchUpsertRequest request) {
		return ResponseEntity.ok(catalogService.upsertBatch(request.products()));
	}

	@GetMapping("/{id}")
	public ResponseEntity<ProductResponse> getProduct(@PathVariable UUID id) {
		return ResponseEntity.ok(catalogService.getProduct(id));
	}
}
