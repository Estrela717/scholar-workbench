import hashlib

import pytest

from app import rerank, retrieval


def test_mixed_questions_keep_multilingual_route():
    assert rerank.eligible("How many GPUs were used?")
    for q in (" ", "transformer gpt", "模型中 GPU batch size 是多少？"):
        assert not rerank.eligible(q)
    with pytest.raises(ValueError, match="policy"):
        retrieval.retrieve("x", rank_policy="unknown")


def test_fusion_uses_rank_and_not_score_scale():
    dense = [(11, 0.6), (12, 0.55), (13, 0.3)]
    lexical = [(12, -2000), (15, -0.5)]
    scores = rerank.combine(dense, lexical)
    assert max(scores, key=scores.get) == 12
    assert scores[11] == pytest.approx(0.85 / 9)
    assert scores[12] == pytest.approx(0.85 / 10 + 0.15 / 9)
    assert scores[15] == pytest.approx(0.15 / 10)
    assert rerank.blend([1, 2, 3], [0.1, 9, -1]) == [1, 2, 3]
    with pytest.raises(ValueError):
        rerank.blend([1, 2, 3], [0, 1])


def test_checksum_failure(tmp_path):
    p = tmp_path / "model"
    p.write_bytes(b"test")
    assert rerank.checked(p, hashlib.sha256(b"test").hexdigest()) == str(p)
    with pytest.raises(ValueError, match="checksum"):
        rerank.checked(p, "00")


def test_fallback_and_strict_mode(tmp_path, monkeypatch):
    passages = [{"id": n, "text": str(n), "signals": {}} for n in range(8)]
    monkeypatch.setenv("SCHOLAR_RERANK_DIR", str(tmp_path))
    monkeypatch.setenv("SCHOLAR_RERANK", "auto")

    def missing(*a):
        raise ValueError("bad checksum")

    monkeypatch.setattr(rerank, "logits", missing)
    assert rerank.refine("x", passages, "auto") == passages
    for f in rerank.FILES:
        (tmp_path / f).write_bytes(b"abc")
    assert rerank.refine("x", passages, "auto") == passages
    with pytest.raises(ValueError):
        rerank.refine("x", passages, "required")
    assert not any(p["signals"] for p in passages)


def test_rerank_is_bounded_and_never_creates_evidence(monkeypatch):
    passages = [{"id": n, "text": str(n), "signals": {"bm25": 2.1}} for n in range(24)]

    def logits(question, candidates):
        assert len(candidates) == 16
        return [0, 100] + list(range(14))

    monkeypatch.setattr(rerank, "logits", logits)
    result = rerank.refine("x", passages, "required")
    assert result[0]["id"] == 1
    assert result[0]["signals"] == {"bm25": 2.1, "refined_rank": 1, "cross_encoder": 100}
    assert result[16:] == passages[16:]
    assert set(p["id"] for p in result) == set(range(24))
