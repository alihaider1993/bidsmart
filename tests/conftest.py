import pytest


@pytest.fixture(autouse=True)
def no_real_claude(monkeypatch):
    """No test may spend money: without a key, Claude is never called."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
