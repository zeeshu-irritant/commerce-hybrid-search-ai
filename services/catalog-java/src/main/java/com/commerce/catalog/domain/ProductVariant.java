package com.commerce.catalog.domain;

import java.time.Instant;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "product_variants")
public class ProductVariant {

	@Id
	@GeneratedValue(strategy = GenerationType.UUID)
	private UUID id;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "product_id", nullable = false)
	private Product product;

	@Column(name = "variant_sku", nullable = false, unique = true, length = 64)
	private String variantSku;

	@Column(length = 32)
	private String size;

	@Column(length = 64)
	private String color;

	@Column(name = "price_cents", nullable = false)
	private long priceCents;

	@Column(name = "stock_qty", nullable = false)
	private int stockQty;

	@Column(name = "in_stock", insertable = false, updatable = false)
	private boolean inStock;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(nullable = false, columnDefinition = "jsonb")
	private Map<String, Object> attributes = new HashMap<>();

	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;

	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;

	protected ProductVariant() {
	}

	public ProductVariant(
			Product product,
			String variantSku,
			String size,
			String color,
			long priceCents,
			int stockQty,
			Map<String, Object> attributes) {
		this.product = product;
		this.variantSku = variantSku;
		updateDetails(size, color, priceCents, stockQty, attributes);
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

	public Product getProduct() {
		return product;
	}

	public String getVariantSku() {
		return variantSku;
	}

	public String getSize() {
		return size;
	}

	public String getColor() {
		return color;
	}

	public long getPriceCents() {
		return priceCents;
	}

	public int getStockQty() {
		return stockQty;
	}

	public boolean isInStock() {
		return inStock;
	}

	public Map<String, Object> getAttributes() {
		return attributes;
	}

	public void updateDetails(
			String size,
			String color,
			long priceCents,
			int stockQty,
			Map<String, Object> attributes) {
		this.size = size;
		this.color = color;
		this.priceCents = priceCents;
		this.stockQty = stockQty;
		this.inStock = stockQty > 0;
		this.attributes = attributes == null ? new HashMap<>() : new HashMap<>(attributes);
	}
}
