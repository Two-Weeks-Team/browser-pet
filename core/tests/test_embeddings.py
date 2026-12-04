import math
import os
from pathlib import Path

import pytest


def test_embeddinggemma_finds_a_related_page_without_keyword_overlap():
    model_path = os.environ.get("MIB_TEST_MODEL_PATH")
    if not model_path:
        pytest.skip("set MIB_TEST_MODEL_PATH to a local EmbeddingGemma 2 MLX snapshot")
    from memex_in_browser.embeddings import LocalEmbedder

    embedder = LocalEmbedder(Path(model_path))
    query = embedder.query("세입자가 지금 사는 집에 더 머물려면 어떻게 해야 하나요?")
    relevant = embedder.document("임대차 안내", "주택 임대차계약의 계약갱신청구권 행사 기간과 요건을 안내합니다.")
    distractor = embedder.document("커피 추출", "드립 커피의 원두 분쇄도와 물의 온도에 관한 설명입니다.")

    assert len(query) == len(relevant) == len(distractor) == 256
    assert math.isclose(sum(value * value for value in query), 1, rel_tol=1e-5)
    similarity = lambda doc: sum(left * right for left, right in zip(query, doc, strict=True))
    assert similarity(relevant) > similarity(distractor)
