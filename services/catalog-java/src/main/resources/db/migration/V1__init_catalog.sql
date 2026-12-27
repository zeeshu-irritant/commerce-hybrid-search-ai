CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE products (
    id            UUID PRIMARY KEY,
    sku           VARCHAR(64)  NOT NULL UNIQUE,
    title         VARCHAR(255) NOT NULL,
    description   TEXT         NOT NULL,
    category      VARCHAR(100) NOT NULL,
    brand         VARCHAR(100) NOT NULL,
    price_cents   BIGINT       NOT NULL CHECK (price_cents >= 0),
    currency      VARCHAR(3)   NOT NULL DEFAULT 'INR',
    in_stock      BOOLEAN      NOT NULL DEFAULT TRUE,
    attributes    JSONB        NOT NULL DEFAULT '{}'::jsonb,
    search_vector TSVECTOR GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(brand, '') || ' ' || coalesce(category, '')), 'B') ||
        setweight(to_tsvector('english', coalesce(description, '')), 'C')
    ) STORED,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_products_search_vector ON products USING GIN (search_vector);
CREATE INDEX idx_products_category_instock_price ON products (category, in_stock, price_cents);
CREATE INDEX idx_products_brand ON products (brand);

CREATE TABLE product_embeddings (
    product_id    UUID         PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    embedding     vector(384)  NOT NULL,
    model_version VARCHAR(100) NOT NULL,
    content_hash  VARCHAR(64)  NOT NULL,
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_product_embeddings_hnsw
    ON product_embeddings
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);