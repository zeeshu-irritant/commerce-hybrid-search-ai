[<- README](../README.md) | [Architecture](ARCHITECTURE.md) | [Prev: Architecture](ARCHITECTURE.md) | [Next: Search & Ranking](SEARCH_AND_RANKING.md)

# Data Model & Indexing

## Catalog schema

Flyway V1 creates `products` and `product_embeddings`. Products have a UUID primary key, unique parent `sku`, JSONB `attributes`, integer-cent price, and a stored generated `search_vector`. The vector weights title as A, brand/category as B, and description as C; a GIN index supports lexical search. B-tree indexes cover category/stock/price and brand.

`product_embeddings.product_id` is both primary key and cascading foreign key to `products.id`, enforcing at most one 384-dimensional embedding per parent product. The HNSW index uses cosine distance (`vector_cosine_ops`) with `m = 16` and `ef_construction = 64`. Each embedding stores its model version, canonical-text SHA-256 hash, and update time.

Flyway V2 adds `product_variants`: unique child `variant_sku`, parent foreign key, nullable size/color, price, nonnegative stock quantity, and JSONB attributes. `in_stock` is a stored generated column (`stock_qty > 0`). Indexes cover parent ID, parent plus availability, and case-insensitive size/color expressions.

```mermaid
erDiagram
    PRODUCTS ||--o| PRODUCT_EMBEDDINGS : "one parent vector"
    PRODUCTS ||--o{ PRODUCT_VARIANTS : "child SKUs"
    PRODUCTS {
        uuid id PK
        string sku UK
        string title
        string brand
        string category
        text description
        jsonb attributes
        bigint price_cents
        string currency
        boolean in_stock
        tsvector search_vector
    }
    PRODUCT_EMBEDDINGS {
        uuid product_id PK, FK
        vector_384 embedding
        string model_version
        string content_hash
        timestamptz updated_at
    }
    PRODUCT_VARIANTS {
        uuid id PK
        uuid product_id FK
        string variant_sku UK
        string size
        string color
        bigint price_cents
        integer stock_qty
        boolean in_stock "generated"
    }
```

### Parent-only embedding economics

Embeddings represent the parent style, not each size/color SKU. The requested **20,122 parents / 963 child variants** figures are an illustrative scale example: that catalog stores 20,122 vectors rather than duplicating vectors for each child. They are not the checked-in benchmark totals: [`BENCHMARKS.md`](BENCHMARKS.md) reports 20,001 products and 20,001 embeddings. The separate apparel seeder defaults to 120 parent styles and creates 6–10 variants per style (960 child rows for its complete default run).

## Asynchronous indexing

```mermaid
sequenceDiagram
    participant Client
    participant Java as "catalog-java"
    participant DB as "PostgreSQL"
    participant Queue as "SQS product events"
    participant DLQ as "SQS dead-letter queue"
    participant Worker as "Python embedding worker"
    participant Model as "BAAI/bge-small-en-v1.5"
    Client->>Java: "POST /api/v1/products"
    Java->>DB: "Upsert parent and variants in transaction"
    DB-->>Java: "Commit"
    Java->>Queue: "Publish one parent event after commit"
    Queue->>Worker: "Deliver event at least once"
    Worker->>DB: "Load current parent fields and embedding hash"
    Worker->>Model: "Embed changed canonical parent text"
    Model-->>Worker: "384-dimensional normalized vector"
    Worker->>DB: "Idempotent product_embeddings upsert"
    Worker->>Queue: "Delete successful message"
    Queue-->>DLQ: "Redrive after maxReceiveCount = 5"
```

Java publishes only after the product transaction commits, so rolled-back writes do not create events. Events identify the parent; the worker loads current product fields instead of embedding potentially stale event data. The worker skips matching content hashes/model versions and uses `ON CONFLICT (product_id) DO UPDATE`. Publishing is not transactional with the database: a post-commit SQS failure can leave a product unindexed until a later upsert or reconciliation.

The worker receives up to 10 messages per call, builds micro-batches up to 64, and deletes successful messages in batches of 10. Terraform configures a 120-second queue visibility timeout and `maxReceiveCount = 5`; the DLQ retains messages for 14 days.

## LocalStack and AWS credentials

For Compose, Java receives `AWS_SQS_ENDPOINT` (with `AWS_ENDPOINT_URL` as fallback); Python accepts `AWS_ENDPOINT_URL` or `SQS_ENDPOINT_URL`. A non-empty endpoint activates LocalStack endpoint override and local test credentials by default (`test`/`test`), unless explicit local keys are supplied.

In AWS the endpoint is empty. Java uses the AWS SDK default credentials provider and Python uses boto3's default credential chain; ECS task roles grant queue access. Terraform sets the endpoint variables empty, so production does not require static AWS credentials.
