import sys
from contextlib import nullcontext
from types import ModuleType


torch = ModuleType("torch")
torch.inference_mode = nullcontext
sys.modules["torch"] = torch

sentence_transformers = ModuleType("sentence_transformers")


class _UnusedModel:
    def __init__(self, *_args, **_kwargs):
        raise AssertionError("Unit tests must not load ML models")


sentence_transformers.CrossEncoder = _UnusedModel
sentence_transformers.SentenceTransformer = _UnusedModel
sys.modules["sentence_transformers"] = sentence_transformers
