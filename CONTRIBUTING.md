# Contributing

Contributions, bug reports, and architecture improvements are welcome.

## Development Setup

1. Fork and clone the repository.
2. Copy `.env.example` to `.env` (set `GEMINI_API_KEY` if testing `/api/v1/ask` live; search and unit tests run without an LLM key).
3. Start the full stack locally:

```bash
docker compose up -d --build
```

## Required Checks Before Opening a Pull Request

All three GitHub Actions CI jobs must pass locally before submitting a PR:

* **Java unit tests (`catalog-java`):**

```bash
cd services/catalog-java && ./mvnw test -B
```

* **Python unit tests (`ai-search-python`):**

```bash
cd services/ai-search-python && uv run --group dev pytest -v
```

* **Terraform formatting & validation (`infra/terraform`):**

```bash
cd infra/terraform && terraform fmt -check -recursive && terraform init -backend=false && terraform validate
```

If your change affects retrieval or ranking behavior, re-run the deterministic offline benchmark (`scripts/eval/run_benchmark.py`) and include the `NDCG@10` / `MRR@10` delta in your PR description.

## Pull Request Guidelines

* Keep commits focused and follow Conventional Commits (`feat(...)`, `fix(...)`, `perf(...)`, `docs(...)`, `infra(...)`, `test(...)`).
* Never commit `.env` files, real API keys, or Terraform state files (`*.tfstate*`).
* Update relevant docs under `docs/` when changing API contracts, database migrations, or ranking parameters.