from app.reranker import RerankerService


class FakeCrossEncoder:
    def __init__(self, scores):
        self.scores = scores

    def predict(self, _pairs, **_kwargs):
        return self.scores


def _rerank(scores, ce_weight):
    candidates = [
        {"sku": "stage1-first", "title": "Stage 1 first"},
        {"sku": "stage2-first", "title": "Stage 2 first"},
        {"sku": "last", "title": "Last"},
    ]
    reranker = RerankerService("unused-model")
    reranker._model = FakeCrossEncoder(scores)
    return reranker.rerank(
        "query",
        candidates,
        top_k=3,
        ce_weight=ce_weight,
        blend_k=10,
    )


def test_rank_blend_keeps_stage_one_and_two_consensus_at_rank_one():
    results = _rerank([0.90, 0.95, 0.10], ce_weight=0.45)

    assert [item["sku"] for item in results] == [
        "stage1-first",
        "stage2-first",
        "last",
    ]


def test_full_cross_encoder_weight_uses_logit_order():
    results = _rerank([0.90, 0.95, 0.10], ce_weight=1.0)

    assert [item["sku"] for item in results] == [
        "stage2-first",
        "stage1-first",
        "last",
    ]


def test_zero_cross_encoder_weight_preserves_stage_one_rrf_order():
    results = _rerank([0.10, 0.95, 0.90], ce_weight=0.0)

    assert [item["sku"] for item in results] == [
        "stage1-first",
        "stage2-first",
        "last",
    ]
