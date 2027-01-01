"""Offline invariants for the two comparison arms."""

from backend.model import Model
from backend.model_config import PROFILES, selected


def test_pinned_qwen_profile(monkeypatch):
    monkeypatch.setenv("PANA_MODEL", "qwen3_4b_2507")
    b = selected()
    a = PROFILES["qwen25"]
    assert b.filename == "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
    assert b.url == (
        "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/"
        "18727206c51467496bfba014368bd0a30e97f411/" + b.filename
    )
    assert (
        b.sha256 == "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"
    )
    assert a.weight != b.weight and a.sha256 != b.sha256
    for key in ("runtime", "threads", "context", "batch", "temperature", "max_tokens"):
        assert getattr(a, key) == getattr(b, key)


def test_no_implicit_fallback_when_selected_weight_is_missing(tmp_path, monkeypatch):
    from backend import model

    monkeypatch.setattr(model, "WEIGHT", tmp_path / "absent.gguf")
    monkeypatch.setattr(model, "SERVER", tmp_path / "server")
    model.SERVER.touch()
    engine = Model()
    engine.start()
    assert engine.status() == "missing" and engine.process is None
