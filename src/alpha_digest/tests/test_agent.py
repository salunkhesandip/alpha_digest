"""Tests for the alpha_digest agent."""

import asyncio
import pytest
from alpha_digest.config import DEFAULT_LLM_MODEL
from alpha_digest.prompts import get_summary_prompt
from alpha_digest.states import AgentState
from alpha_digest.tools import format_data_for_llm
from alpha_digest.agent import graph
from alpha_digest.utils.email import send_summary_email_oauth


@pytest.fixture
def sample_data():
    """Sample data items for testing."""
    return [
        {
            "id": "1",
            "title": "First Item",
            "text": "This is the content of the first item for testing.",
            "score": 42,
        },
        {
            "id": "2",
            "title": "Second Item",
            "text": "This is the content of the second item for testing.",
            "score": 120,
        },
    ]


def test_format_data_for_llm(sample_data):
    """Test formatting data for LLM."""
    formatted = format_data_for_llm(sample_data)

    assert "Stock Market News" in formatted
    assert "Ticker: UNKNOWN" in formatted
    assert formatted.count("Headline: No headline") == 2
    assert formatted.count("Source:   Unknown source") == 2


def test_format_data_for_llm_includes_price_header():
    """Price and change should appear beside the ticker in the formatted LLM input."""
    formatted = format_data_for_llm([
        {
            "symbol": "RCI",
            "_price": 42.15,
            "_price_change_pct": 1.75,
            "headline": "Rogers expands sports ownership",
            "source": "Reuters",
            "summary": "A deal closes.",
            "url": "https://example.com/rci",
            "datetime": 1700000000,
        }
    ])

    assert "Ticker: RCI  $42.15  (+1.75%)" in formatted


def test_summary_prompt_mentions_price():
    """The summary prompt should tell the model to include the current price and daily move."""
    prompt = get_summary_prompt("content", ["RCI"])
    assert "current price" in prompt.lower()
    assert "day change" in prompt.lower()


def test_format_empty_data():
    """Test formatting empty data list."""
    formatted = format_data_for_llm([])
    assert "No news articles found for the requested tickers." in formatted


def test_default_llm_model_is_available():
    """The default model should match the API's documented replacement."""
    assert DEFAULT_LLM_MODEL == "models/gemini-3.8-flash"


def test_agent_state():
    """Test AgentState initialization."""
    state: AgentState = {"query": "test query"}

    assert state["query"] == "test query"
    assert "summary" not in state
    assert "error" not in state


def test_agent_state_with_data(sample_data):
    """Test AgentState with data."""
    state: AgentState = {"data": sample_data}

    assert len(state["data"]) == 2
    assert state["data"][0]["id"] == "1"


def test_gmail_oauth_flag_accepts_whitespace_and_case(monkeypatch, tmp_path):
    """OAuth enablement should not be skipped due to harmless formatting."""
    monkeypatch.setenv("GMAIL_OAUTH_ENABLED", "  TRUE  ")
    monkeypatch.setenv("SUMMARY_EMAIL_TO", "test@example.com")
    monkeypatch.setenv("GMAIL_CREDENTIALS_FILE", str(tmp_path / "missing.json"))

    with pytest.raises(FileNotFoundError):
        send_summary_email_oauth("summary")


def test_llm_invocation_retries_once(monkeypatch):
    """Gemini failures should produce one initial call and one retry."""
    calls = 0
    response = type("Response", (), {"content": "summary"})()

    class FakeLLM:
        async def ainvoke(self, _messages):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("503 UNAVAILABLE")
            return response

    monkeypatch.setattr(graph, "_get_llm", lambda _model=None: FakeLLM())

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)

    result = asyncio.run(graph._invoke_llm([]))

    assert result is response
    assert calls == 2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
