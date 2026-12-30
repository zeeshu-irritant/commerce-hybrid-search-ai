import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg import Error as PsycopgError
from psycopg_pool import AsyncConnectionPool

from app.config import get_settings
from app.db import create_pool
from app.embeddings import EmbeddingService
from app.llm import GeminiLLMProvider, LLMProvider
from app.rag import AskRequest, AskResponse, execute_ask
from app.reranker import RerankerService
from app.search import SearchRequest, SearchResponse, execute_search
from app.worker import run_embedding_worker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    pool = create_pool(settings.database_url)
    await pool.open(wait=True)

    embedder = EmbeddingService(settings.embedding_model_name)
    reranker = RerankerService(
        settings.reranker_model_name,
        max_length=settings.rerank_max_length,
    )
    stop_event = asyncio.Event()
    worker_task: asyncio.Task[None] | None = None

    app.state.settings = settings
    app.state.db_pool = pool
    app.state.embedder = embedder
    app.state.reranker = reranker
    llm_provider: LLMProvider | None = None
    if settings.llm_provider.lower() == "gemini" and settings.gemini_api_key:
        llm_provider = GeminiLLMProvider(settings)
    elif settings.llm_provider.lower() == "gemini":
        logger.warning("GEMINI_API_KEY is not configured; /internal/ask will return 503")
    app.state.llm_provider = llm_provider

    await asyncio.gather(
        asyncio.to_thread(embedder.load),
        asyncio.to_thread(reranker.load),
    )

    if settings.enable_embedding_worker:
        worker_task = asyncio.create_task(
            run_embedding_worker(pool, embedder, stop_event, settings),
            name="embedding-worker",
        )

    try:
        yield
    finally:
        stop_event.set()
        if worker_task is not None:
            worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await worker_task
        await pool.close()


app = FastAPI(title="AI Search Service", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health(request: Request) -> JSONResponse:
    pool: AsyncConnectionPool = request.app.state.db_pool
    try:
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT
                        (SELECT COUNT(*) FROM products) AS products_count,
                        (SELECT COUNT(*) FROM product_embeddings) AS embeddings_count
                    """
                )
                row = await cur.fetchone()
    except PsycopgError:
        logger.exception("Database health check failed")
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": "down"},
        )

    products_count = int(row[0]) if row else 0
    embeddings_count = int(row[1]) if row else 0
    return JSONResponse(
        status_code=200,
        content={
            "status": "ok",
            "database": "up",
            "products_count": products_count,
            "embeddings_count": embeddings_count,
        },
    )


@app.post("/internal/search", response_model=SearchResponse)
async def internal_search(payload: SearchRequest, request: Request) -> SearchResponse:
    pool: AsyncConnectionPool = request.app.state.db_pool
    embedder: EmbeddingService = request.app.state.embedder
    reranker: RerankerService = request.app.state.reranker
    settings = request.app.state.settings
    return await execute_search(
        pool,
        embedder,
        reranker,
        payload,
        rerank_candidates=settings.rerank_candidates,
    )


@app.post("/internal/ask", response_model=AskResponse)
async def internal_ask(payload: AskRequest, request: Request) -> AskResponse:
    pool: AsyncConnectionPool = request.app.state.db_pool
    embedder: EmbeddingService = request.app.state.embedder
    reranker: RerankerService = request.app.state.reranker
    llm_provider: LLMProvider | None = request.app.state.llm_provider
    settings = request.app.state.settings
    return await execute_ask(
        pool,
        embedder,
        reranker,
        llm_provider,
        settings,
        payload,
    )
