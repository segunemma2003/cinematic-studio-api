import pytest
from app.rag.service import _chunk_text
from app.services.creative_service import _safe_json


def test_chunk_text_splits_long_content():
    text = ("Scene one. " * 200) + "\n\n" + ("Scene two. " * 200)
    chunks = _chunk_text(text, max_chars=400, overlap=40)
    assert len(chunks) > 1
    assert all(len(c) <= 450 for c in chunks)


def test_safe_json_extracts_object():
    raw = 'Sure!\n{"title":"Night Drive","beats":[]}\nThanks'
    data = _safe_json(raw, fallback={})
    assert data["title"] == "Night Drive"
