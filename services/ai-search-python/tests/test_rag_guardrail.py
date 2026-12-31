from contextlib import asynccontextmanager
from uuid import UUID

import pytest

from app.config import Settings
from app.llm import LLMGeneratedAnswer, LLMProductCitation
from app.rag import AskRequest, execute_ask
from app.search import SearchResponse, SearchResultItem, SearchTimings

PRODUCT_ID = UUID("00000000-0000-0000-0000-000000000001")


class FakeCursor:
    async def execute(self, _query, _params):
        pass

    async def fetchall(self):
        return [(PRODUCT_ID, "Authoritative database description")]


class FakeConnection:
    @asynccontextmanager
    async def cursor(self):
        yield FakeCursor()


class FakePool:
    @asynccontextmanager
    async def connection(self):
        yield FakeConnection()


class FakeRouter:
    def __init__(self, generated):
        self.generated = generated
        self.calls = 0

    def default_model_name(self):
        return "test-model"

    async def generate_answer(self, _question, _products):
        self.calls += 1
        return self.generated, "test-provider", "test-model"


def _product():
    return SearchResultItem(
        id=PRODUCT_ID,
        sku="SKU-VALID",
        title="Authoritative product title",
        brand="Brand",
        category="Apparel",
        price_cents=2599,
        currency="USD",
        in_stock=True,
        attributes={},
    )


def _search_response(products):
    return SearchResponse(
        query="find a shirt",
        mode="hybrid",
        reranked=True,
        total_candidates=len(products),
        timings_ms=SearchTimings(),
        results=products,
    )


@pytest.mark.asyncio
async def test_rag_drops_uncatalogued_citations_and_uses_authoritative_fields(monkeypatch):
    product = _product()

    async def execute_search(*_args, **_kwargs):
        return _search_response([product])

    monkeypatch.setattr(
        "app.rag.execute_search",
        execute_search,
    )
    router = FakeRouter(
        LLMGeneratedAnswer(
            answer="Here is an option.",
            cited_skus=[
                LLMProductCitation(sku="SKU-VALID", reason="Matches the query"),
                LLMProductCitation(sku="SKU-HALLUCINATED", reason="Invented product"),
            ],
            has_sufficient_info=True,
        )
    )

    response = await execute_ask(
        FakePool(),
        embedder=None,
        reranker=None,
        llm_router=router,
        settings=Settings(database_url="postgresql://unused"),
        request=AskRequest(question="Find a shirt"),
    )

    assert [citation.sku for citation in response.citations] == ["SKU-VALID"]
    citation = response.citations[0]
    assert citation.product_id == PRODUCT_ID
    assert citation.title == "Authoritative product title"
    assert citation.price_cents == 2599
    assert citation.in_stock is True
    assert response.grounded is False


@pytest.mark.asyncio
async def test_empty_retrieval_returns_grounded_without_calling_llm(monkeypatch):
    async def execute_search(*_args, **_kwargs):
        return _search_response([])

    monkeypatch.setattr(
        "app.rag.execute_search",
        execute_search,
    )
    router = FakeRouter(
        LLMGeneratedAnswer(
            answer="unused",
            cited_skus=[],
            has_sufficient_info=False,
        )
    )

    response = await execute_ask(
        FakePool(),
        embedder=None,
        reranker=None,
        llm_router=router,
        settings=Settings(database_url="postgresql://unused"),
        request=AskRequest(question="Find a shirt"),
    )

    assert response.has_sufficient_info is False
    assert response.grounded is True
    assert response.citations == []
    assert router.calls == 0
