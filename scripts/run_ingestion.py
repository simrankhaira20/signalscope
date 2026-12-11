"""Run all six connectors once, against real APIs, and print a
per-source status report. Each connector's failure is isolated — one
dead source must not stop the others from running. Every run's result
(including latency) is appended to data/operations/pipeline_runs.jsonl
— real execution history for the Data Operations page, not simulated."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv

load_dotenv()

from ingestion.connectors.arxiv import ArxivConnector
from ingestion.connectors.bluesky import BlueskyConnector
from ingestion.connectors.gdelt import GdeltConnector
from ingestion.connectors.github import GitHubConnector
from ingestion.connectors.hackernews import HackerNewsConnector
from ingestion.connectors.huggingface import HuggingFaceConnector
from ingestion.connectors.openalex import OpenAlexConnector

OPERATIONS_ROOT = REPO_ROOT / "data" / "operations"

CONNECTORS = [
    GdeltConnector(),
    HuggingFaceConnector(),
    GitHubConnector(),
    HackerNewsConnector(),
    OpenAlexConnector(),
    ArxivConnector(),
    BlueskyConnector(),
]


def _log_run(result: dict, latency_seconds: float) -> None:
    OPERATIONS_ROOT.mkdir(parents=True, exist_ok=True)
    entry = {**result, "latency_seconds": round(latency_seconds, 3), "logged_at": datetime.now(timezone.utc).isoformat()}
    with (OPERATIONS_ROOT / "pipeline_runs.jsonl").open("a") as f:
        f.write(json.dumps(entry, default=str) + "\n")


def main() -> None:
    results = []
    for connector in CONNECTORS:
        print(f"Running {connector.source_id}...", file=sys.stderr)
        start = time.monotonic()
        result = connector.run()
        latency = time.monotonic() - start
        _log_run(result, latency)
        results.append(result)
        print(json.dumps(result, indent=2), file=sys.stderr)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
