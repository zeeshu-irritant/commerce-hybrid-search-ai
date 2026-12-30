package com.commerce.catalog.domain;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;

public interface ProductVariantRepository extends JpaRepository<ProductVariant, UUID> {

	List<ProductVariant> findByProductIdOrderByVariantSkuAsc(UUID productId);

	List<ProductVariant> findByProductIdIn(Collection<UUID> productIds);

	Optional<ProductVariant> findByVariantSku(String variantSku);

	List<ProductVariant> findByVariantSkuIn(Collection<String> variantSkus);
}
