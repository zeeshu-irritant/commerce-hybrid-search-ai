CREATE TABLE product_variants (
    id          UUID         PRIMARY KEY,
    product_id  UUID         NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    variant_sku VARCHAR(64)  NOT NULL UNIQUE,
    size        VARCHAR(32),
    color       VARCHAR(64),
    price_cents BIGINT       NOT NULL CHECK (price_cents >= 0),
    stock_qty   INTEGER      NOT NULL DEFAULT 0 CHECK (stock_qty >= 0),
    in_stock    BOOLEAN      GENERATED ALWAYS AS (stock_qty > 0) STORED,
    attributes  JSONB        NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_product_variants_product_id
    ON product_variants (product_id);
CREATE INDEX idx_product_variants_product_in_stock
    ON product_variants (product_id, in_stock);
CREATE INDEX idx_product_variants_size_lower
    ON product_variants (lower(size)) WHERE size IS NOT NULL;
CREATE INDEX idx_product_variants_color_lower
    ON product_variants (lower(color)) WHERE color IS NOT NULL;
