"""Run all Phase-1 connectors once, against real APIs, and print a
per-source status report. Each connector's failure is isolated — one
dead source must not stop the others from running."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

load_dotenv()

from ingestion.connectors.gdelt import GdeltConnector
from ingestion.connectors.github import GitHubConnector
from ingestion.connectors.hackernews import HackerNewsConnector
from ingestion.connectors.huggingface import HuggingFaceConnector

CONNECTORS = [
    GdeltConnector(),
    HuggingFaceConnector(),
    GitHubConnector(),
    HackerNewsConnector(),
]


def main() -> None:
    results = []
    for connector in CONNECTORS:
        print(f"Running {connector.source_id}...", file=sys.stderr)
        result = connector.run()
        results.append(result)
        print(json.dumps(result, indent=2), file=sys.stderr)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
