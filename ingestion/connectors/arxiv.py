"""arXiv API connector (research papers).

Verified: must use https://export.arxiv.org — the plain http:// form
returned an empty body in Phase 0 testing (docs/source_contracts.md).
Returns Atom/XML, not JSON. Incremental via `published` date.
"""
from __future__ import annotations

from typing import Any
from xml.etree import ElementTree

from ingestion.common.base import Connector, RawRecord, http_get_with_backoff, utc_now_iso

ARXIV_ENDPOINT = "https://export.arxiv.org/api/query"
DEFAULT_QUERY = 'all:"large language model" OR all:"AI agent" OR all:"foundation model"'
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


def _parse_entry(entry: ElementTree.Element) -> dict[str, Any]:
    def text(tag: str) -> str | None:
        el = entry.find(f"atom:{tag}", ATOM_NS)
        return el.text.strip() if el is not None and el.text else None

    authors = [
        a.find("atom:name", ATOM_NS).text
        for a in entry.findall("atom:author", ATOM_NS)
        if a.find("atom:name", ATOM_NS) is not None
    ]
    categories = [c.attrib.get("term") for c in entry.findall("atom:category", ATOM_NS)]
    link = next(
        (l.attrib.get("href") for l in entry.findall("atom:link", ATOM_NS) if l.attrib.get("rel") == "alternate"),
        None,
    )
    return {
        "id": text("id"),
        "title": text("title"),
        "summary": text("summary"),
        "published": text("published"),
        "updated": text("updated"),
        "authors": authors,
        "categories": categories,
        "link": link,
    }


class ArxivConnector(Connector):
    source_id = "arxiv"

    def __init__(self, search_query: str = DEFAULT_QUERY, max_results: int = 25):
        self.search_query = search_query
        self.max_results = max_results

    def fetch_since(self, checkpoint: dict[str, Any]) -> list[RawRecord]:
        resp = http_get_with_backoff(
            ARXIV_ENDPOINT,
            params={
                "search_query": self.search_query,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
                "max_results": self.max_results,
            },
            headers={"User-Agent": "SignalScopeBot/0.1 (research project)"},
        )
        root = ElementTree.fromstring(resp.text)
        entries = [_parse_entry(e) for e in root.findall("atom:entry", ATOM_NS)]

        last_seen = checkpoint.get("last_published_seen")
        records: list[RawRecord] = []
        for entry in entries:
            published = entry.get("published")
            if last_seen and published and published <= last_seen:
                continue
            arxiv_id = entry.get("id") or ""
            records.append(
                RawRecord(
                    source_id=self.source_id,
                    source_item_id=arxiv_id,
                    fetched_at=utc_now_iso(),
                    payload=entry,
                )
            )
        return records

    def next_checkpoint(
        self, checkpoint: dict[str, Any], records: list[RawRecord]
    ) -> dict[str, Any]:
        last_seen = checkpoint.get("last_published_seen")
        for r in records:
            pub = r.payload.get("published")
            if pub and (not last_seen or pub > last_seen):
                last_seen = pub
        return {"last_published_seen": last_seen, "last_run_at": utc_now_iso()}

    def fetch_range(self, start_date: str, end_date: str, max_results: int = 15) -> list[RawRecord]:
        """Backfill: real historical papers submitted within
        [start_date, end_date] (YYYY-MM-DD, inclusive), via arXiv's
        submittedDate range query syntax. Independent of fetch_since's
        checkpoint — scripts/run_backfill.py tracks which windows have
        already been fetched itself, so this can be called directly for
        any window without disturbing incremental ingestion's cursor."""
        start_ts = start_date.replace("-", "") + "000000"
        end_ts = end_date.replace("-", "") + "235959"
        ranged_query = f"({self.search_query}) AND submittedDate:[{start_ts} TO {end_ts}]"
        resp = http_get_with_backoff(
            ARXIV_ENDPOINT,
            params={
                "search_query": ranged_query,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
                "max_results": max_results,
            },
            headers={"User-Agent": "SignalScopeBot/0.1 (research project)"},
        )
        root = ElementTree.fromstring(resp.text)
        entries = [_parse_entry(e) for e in root.findall("atom:entry", ATOM_NS)]
        return [
            RawRecord(
                source_id=self.source_id,
                source_item_id=entry["id"],
                fetched_at=utc_now_iso(),
                payload=entry,
            )
            for entry in entries
            if entry.get("id")
        ]
