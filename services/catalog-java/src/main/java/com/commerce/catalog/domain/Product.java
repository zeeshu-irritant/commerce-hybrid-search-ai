package com.commerce.catalog.domain;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;

import java.time.Instant;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "products")
public class Product {

	@Id
	@GeneratedValue(strategy = GenerationType.UUID)
	private UUID id;

	@Column(nullable = false, unique = true, length = 64)
	private String sku;

	@Column(nullable = false, length = 255)
	private String title;

	@Column(nullable = false, columnDefinition = "text")
	private String description;

	@Column(nullable = false, length = 100)
	private String category;

	@Column(nullable = false, length = 100)
	private String brand;

	@Column(name = "price_cents", nullable = false)
	private long priceCents;

	@Column(nullable = false, length = 3)
	private String currency = "INR";

	@Column(name = "in_stock", nullable = false)
	private boolean inStock = true;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(nullable = false, columnDefinition = "jsonb")
	private Map<String, Object> attributes = new HashMap<>();

	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;

	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;

	protected Product() {
	}

	public Product(
			String sku,
			String title,
			String description,
			String category,
			String brand,
			long priceCents,
			String currency,
			boolean inStock,
			Map<String, Object> attributes) {
		this.sku = sku;
		this.title = title;
		this.description = description;
		this.category = category;
		this.brand = brand;
		this.priceCents = priceCents;
		this.currency = (currency == null || currency.isBlank()) ? "INR" : currency.toUpperCase();
		this.inStock = inStock;
		this.attributes = (attributes == null) ? new HashMap<>() : new HashMap<>(attributes);
	}

	@PrePersist
	void onCreate() {
		Instant now = Instant.now();
		this.createdAt = now;
		this.updatedAt = now;
	}

	@PreUpdate
	void onUpdate() {
		this.updatedAt = Instant.now();
	}

	public UUID getId() {
		return id;
	}

	public String getSku() {
		return sku;
	}

	public String getTitle() {
		return title;
	}

	public String getDescription() {
		return description;
	}

	public String getCategory() {
		return category;
	}

	public String getBrand() {
		return brand;
	}

	public long getPriceCents() {
		return priceCents;
	}

	public String getCurrency() {
		return currency;
	}

	public boolean isInStock() {
		return inStock;
	}

	public Map<String, Object> getAttributes() {
		return attributes;
	}

	public Instant getCreatedAt() {
		return createdAt;
	}

	public Instant getUpdatedAt() {
		return updatedAt;
	}

	public void updateDetails(
			String title,
			String description,
			String category,
			String brand,
			long priceCents,
			String currency,
			boolean inStock,
			Map<String, Object> attributes) {
		this.title = title;
		this.description = description;
		this.category = category;
		this.brand = brand;
		this.priceCents = priceCents;
		this.currency = (currency == null || currency.isBlank()) ? "INR" : currency.toUpperCase();
		this.inStock = inStock;
		this.attributes = (attributes == null) ? new HashMap<>() : new HashMap<>(attributes);
	}

	public void updateVariantStock(boolean inStock) {
		this.inStock = inStock;
	}
}