"""Regression test for a real secrets leak found by inspection and
reproduced for real: OpenAlexConnector passes OPENALEX_API_KEY as a URL
query param (OpenAlex's API has no header-based auth), and a
network-level failure (not an HTTP status code -- a real connection
error/timeout) embeds the full request URL, query string included, in
requests' own exception message:

    requests.get(url, params={"api_key": "SECRET", ...}) against an
    unreachable host raises "...Max retries exceeded with url:
    /works?api_key=SECRET&..." (reproduced directly against a real
    nonexistent host during this session).

That message flows straight through Connector.run()'s "error" field
into data/operations/pipeline_runs.jsonl (scripts/run_ingestion.py),
which /api/operations/runs (api/main.py) serves verbatim to the
frontend's Data Operations page -- so a failed OpenAlex run with an API
key configured would have displayed that key in the web UI.
"""
from __future__ import annotations

import pytest
import requests

from ingestion.common.base import ConnectorError, _redact_secrets, http_get_with_backoff


def test_api_key_in_connection_error_message_is_redacted():
    msg = (
        "Exhausted retries for https://api.openalex.org/works: "
        "HTTPSConnectionPool(host='api.openalex.org', port=443): Max retries exceeded "
        "with url: /works?api_key=sk-real-secret-value&search=llm (Caused by NewConnectionError(...))"
    )
    redacted = _redact_secrets(msg)
    assert "sk-real-secret-value" not in redacted
    assert "api_key=***REDACTED***" in redacted
    # Everything else about the message -- including that it WAS an
    # api_key-bearing OpenAlex request -- stays legible for debugging.
    assert "api.openalex.org" in redacted
    assert "search=llm" in redacted


@pytest.mark.parametrize("param", ["api_key", "token", "password", "app_password", "secret", "key", "API_KEY"])
def test_every_known_secret_param_name_is_redacted(param):
    msg = f"GET https://example.com/x?{param}=supersecretvalue&other=1 failed"
    redacted = _redact_secrets(msg)
    assert "supersecretvalue" not in redacted


def test_http_get_with_backoff_redacts_a_real_connection_error(monkeypatch):
    """End-to-end through the real retry loop, not just the regex in
    isolation -- against an address that can never resolve, so this
    exercises the exact requests.RequestException path the bug was in."""
    with pytest.raises(ConnectorError) as exc_info:
        http_get_with_backoff(
            "https://nonexistent-domain-xyz123.invalid/works",
            params={"api_key": "sk-real-secret-value", "search": "llm"},
            max_retries=0,
            base_delay_seconds=0.01,
        )
    assert "sk-real-secret-value" not in str(exc_info.value)
