"""Gold-stage pipeline: reads Silver tables and writes the Gold tables
every chart in the frontend reads from. This is also usable as a script
(`python -m processing.gold.build_gold`) to run the whole Bronze->Gold
pipeline locally without Airflow — orchestration/dags/ wires the same
stage functions (processing/silver/pipeline.py + run_gold_analytics
below) into real DAG tasks for Phase 3.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from processing.analytics.growth import classify_growth
from processing.silver.pipeline import (
    _atomic_write_parquet,
    load_all_silver,
    run_entity_resolution,
    run_normalization,
    run_relationship_derivation,
    run_topic_classification,
)

GOLD_ROOT = REPO_ROOT / "data" / "gold"

EMPTY_GOLD_SCHEMAS = {
    "gold_signal_daily": ["published_date", "source_id", "signal_type", "signal_count"],
    "gold_source_distribution": ["source_id", "signal_count", "share"],
    "gold_entity_attention": ["published_date", "entity_id", "signal_count"],
    "gold_topic_trends": ["published_date", "topic", "signal_count"],
    "gold_source_freshness": ["source_id", "latest_published_date", "days_stale"],
    "gold_entity_momentum": [
        "entity_id",
        "current_period_count",
        "preceding_period_count",
        "earlier_period_count",
        "momentum_pct",
        "momentum_status",
        "entity_anchor_date",
        "growth_category",
        "growth_label",
        "growth_explanation",
        "low_baseline",
    ],
    "gold_topic_momentum": [
        "topic",
        "current_period_count",
        "preceding_period_count",
        "earlier_period_count",
        "momentum_pct",
        "momentum_status",
        "topic_anchor_date",
        "growth_category",
        "growth_label",
        "growth_explanation",
        "low_baseline",
    ],
    "gold_cross_source_signals": ["entity_id", "published_date", "source_count", "sources"],
    "gold_research_activity": ["published_date", "topic", "paper_count"],
    "gold_developer_activity": [
        "source_item_id",
        "repo_name",
        "metric_name",
        "first_value",
        "last_value",
        "delta",
        "status",
    ],
}


def _write_empty_gold() -> None:
    GOLD_ROOT.mkdir(parents=True, exist_ok=True)
    for name, cols in EMPTY_GOLD_SCHEMAS.items():
        _atomic_write_parquet(pd.DataFrame(columns=cols), GOLD_ROOT / f"{name}.parquet")


def _confirmed_links(links_df: pd.DataFrame) -> pd.DataFrame:
    """Alias/exact/fuzzy only — "candidate" links are pending manual
    review and must never count as confirmed attention/evidence."""
    if links_df.empty:
        return links_df
    return links_df[links_df["match_method"] != "candidate"]


def _compute_momentum_rows(daily: pd.DataFrame, group_col: str) -> list[dict]:
    """Shared current/preceding/earlier 7-day-window momentum computation,
    used identically for entities (grouped by entity_id) and topics
    (grouped by topic) -- the windowing math doesn't depend on what's
    being counted, only on its own daily series. Anchored to each
    group's OWN latest signal, not a shared cross-source max_date (see
    the entity-momentum comment this was lifted from): a group whose
    signals live mostly in a source that hasn't been re-ingested
    recently would otherwise show a false collapse purely from that
    source's staleness.

    Also computes a third ("earlier") window immediately before the
    preceding one, purely so classify_growth can tell a one-off bounce
    apart from an increase that already held across the prior window too
    ("sustained_growth") -- this third window is not itself validated or
    exposed as its own metric.
    """
    rows: list[dict] = []
    for group_value, group in daily.groupby(group_col):
        anchor_date = group["published_date"].max()
        current_start = anchor_date - timedelta(days=6)
        preceding_start = current_start - timedelta(days=7)
        preceding_end = current_start - timedelta(days=1)
        earlier_start = preceding_start - timedelta(days=7)
        earlier_end = preceding_start - timedelta(days=1)

        current = group[group["published_date"] >= current_start]["signal_count"].sum()
        preceding = group[
            (group["published_date"] >= preceding_start) & (group["published_date"] <= preceding_end)
        ]["signal_count"].sum()
        earlier = group[(group["published_date"] >= earlier_start) & (group["published_date"] <= earlier_end)][
            "signal_count"
        ].sum()
        earliest = group["published_date"].min()

        if preceding == 0:
            status = "new_or_insufficient_history" if earliest >= preceding_start else "insufficient_history"
        else:
            status = "measured"

        assessment = classify_growth(
            current_period_count=int(current),
            preceding_period_count=int(preceding),
            momentum_status=status,
            earlier_period_count=int(earlier) if earliest <= earlier_start else None,
        )

        rows.append(
            {
                group_col: group_value,
                "current_period_count": int(current),
                "preceding_period_count": int(preceding),
                "earlier_period_count": int(earlier) if earliest <= earlier_start else None,
                "momentum_pct": assessment.momentum_pct,
                "momentum_status": status,
                "anchor_date": anchor_date,
                "growth_category": assessment.category,
                "growth_label": assessment.category_label,
                "growth_explanation": assessment.explanation,
                "low_baseline": assessment.low_baseline,
            }
        )
    return rows


def run_gold_analytics() -> None:
    GOLD_ROOT.mkdir(parents=True, exist_ok=True)
    silver = load_all_silver()
    df = silver["signals"]
    if df.empty:
        _write_empty_gold()
        return

    df = df.copy()
    # Every Gold aggregate (daily volume, source distribution, entity/topic
    # attention, momentum) is meant to represent the SAME "canonical signal
    # volume" the rest of the product uses -- /api/overview/totals and
    # every /api/signals query already filter to is_primary=true, and the
    # Overview page explicitly describes its headline count as "duplicates
    # collapsed to one record each." Gold build previously aggregated the
    # full signals table instead, including non-primary duplicate-group
    # members -- found via a live audit (6 duplicate rows, mostly repeated
    # "Microsoft CEO..." reposts) that showed up as extra entity-attention
    # and source-distribution counts with no corresponding increase in the
    # canonical total, silently inflating whichever entity/topic/source
    # happened to be mentioned in the repost. Filtering here, once, before
    # every downstream aggregation, keeps all of Gold consistent with the
    # canonical definition instead of each chart needing its own filter.
    df = df[df["is_primary"]].copy()
    # format="ISO8601" is required, not optional: published_at mixes
    # date-only strings (openalex) with full ISO datetimes (every other
    # source). Without an explicit format, pandas infers one format from
    # the first value and silently coerces every non-matching row to NaT
    # instead of parsing it -- verified against this project's actual
    # data, this previously dropped ~half of all rows (every openalex,
    # huggingface, and bluesky record) out of every Gold table below.
    df["published_date"] = pd.to_datetime(df["published_at"], utc=True, errors="coerce", format="ISO8601").dt.date
    dated = df.dropna(subset=["published_date"])
    # A published_date after today is invalid for every signal_type this
    # pipeline tracks (news/model/repo/discussion/paper/social_post are
    # all retrospective) — seen in practice from OpenAlex's forthcoming-
    # issue cover dates. Left in, one such row pins max_date into the
    # future and silently empties every entity's rolling momentum window.
    today = datetime.now(timezone.utc).date()
    dated = dated[dated["published_date"] <= today]

    daily = dated.groupby(["published_date", "source_id", "signal_type"]).size().reset_index(name="signal_count")
    _atomic_write_parquet(daily, GOLD_ROOT / "gold_signal_daily.parquet")

    source_dist = df.groupby("source_id").size().reset_index(name="signal_count")
    source_dist["share"] = source_dist["signal_count"] / source_dist["signal_count"].sum()
    _atomic_write_parquet(source_dist, GOLD_ROOT / "gold_source_distribution.parquet")

    # Sources update on very different real-world cadences (3 of 7 can
    # only ever return a "live edge" with no backfill, so a source that
    # hasn't been re-ingested recently falls behind the others) --
    # surfaced here so staleness in one source is visible rather than
    # silently misread downstream as a drop in real-world attention.
    freshness_rows = []
    if not dated.empty:
        for source_id, latest_date in dated.groupby("source_id")["published_date"].max().items():
            freshness_rows.append(
                {
                    "source_id": source_id,
                    "latest_published_date": latest_date,
                    "days_stale": (today - latest_date).days,
                }
            )
    _atomic_write_parquet(
        pd.DataFrame(freshness_rows, columns=EMPTY_GOLD_SCHEMAS["gold_source_freshness"]),
        GOLD_ROOT / "gold_source_freshness.parquet",
    )

    confirmed = _confirmed_links(silver["signal_entities"])
    entity_daily = pd.DataFrame(columns=["published_date", "entity_id", "signal_count"])
    if not confirmed.empty:
        merged = confirmed.merge(dated[["signal_id", "published_date", "source_id"]], on="signal_id", how="inner")
        entity_daily = merged.groupby(["published_date", "entity_id"]).size().reset_index(name="signal_count")
    _atomic_write_parquet(entity_daily, GOLD_ROOT / "gold_entity_attention.parquet")

    topics_df = silver["signal_topics"]
    topic_daily = pd.DataFrame(columns=["published_date", "topic", "signal_count"])
    if not topics_df.empty:
        topic_merged = topics_df.merge(dated[["signal_id", "published_date"]], on="signal_id", how="inner")
        topic_daily = topic_merged.groupby(["published_date", "topic"]).size().reset_index(name="signal_count")
    _atomic_write_parquet(topic_daily, GOLD_ROOT / "gold_topic_trends.parquet")

    momentum_rows = _compute_momentum_rows(entity_daily, "entity_id") if not entity_daily.empty else []
    for row in momentum_rows:
        row["entity_anchor_date"] = row.pop("anchor_date")
    _atomic_write_parquet(
        pd.DataFrame(momentum_rows, columns=EMPTY_GOLD_SCHEMAS["gold_entity_momentum"]),
        GOLD_ROOT / "gold_entity_momentum.parquet",
    )

    topic_momentum_rows = _compute_momentum_rows(topic_daily, "topic") if not topic_daily.empty else []
    for row in topic_momentum_rows:
        row["topic_anchor_date"] = row.pop("anchor_date")
    _atomic_write_parquet(
        pd.DataFrame(topic_momentum_rows, columns=EMPTY_GOLD_SCHEMAS["gold_topic_momentum"]),
        GOLD_ROOT / "gold_topic_momentum.parquet",
    )

    cross_source_rows = []
    if not confirmed.empty:
        merged = confirmed.merge(dated[["signal_id", "published_date", "source_id"]], on="signal_id", how="inner")
        for (entity_id, date), group in merged.groupby(["entity_id", "published_date"]):
            sources = sorted(group["source_id"].unique().tolist())
            if len(sources) >= 2:
                cross_source_rows.append(
                    {"entity_id": entity_id, "published_date": date, "source_count": len(sources), "sources": ",".join(sources)}
                )
    _atomic_write_parquet(
        pd.DataFrame(cross_source_rows, columns=EMPTY_GOLD_SCHEMAS["gold_cross_source_signals"]),
        GOLD_ROOT / "gold_cross_source_signals.parquet",
    )

    research_rows = []
    papers = dated[dated["signal_type"] == "paper"]
    if not papers.empty and not topics_df.empty:
        paper_topics = topics_df.merge(papers[["signal_id", "published_date"]], on="signal_id", how="inner")
        research_rows_df = paper_topics.groupby(["published_date", "topic"]).size().reset_index(name="paper_count")
        research_rows = research_rows_df.to_dict("records")
    _atomic_write_parquet(
        pd.DataFrame(research_rows, columns=EMPTY_GOLD_SCHEMAS["gold_research_activity"]),
        GOLD_ROOT / "gold_research_activity.parquet",
    )

    dev_rows = []
    metrics_df = silver["signal_metrics_snapshots"]
    github_metrics = metrics_df[metrics_df["source_id"] == "github"] if not metrics_df.empty else metrics_df
    if not github_metrics.empty:
        repo_names = df[df["source_id"] == "github"].set_index("source_item_id")["title"].to_dict()
        for (source_item_id, metric_name), group in github_metrics.groupby(["source_item_id", "metric_name"]):
            ordered = group.sort_values("captured_at")
            first_value = ordered.iloc[0]["metric_value"]
            last_value = ordered.iloc[-1]["metric_value"]
            if len(ordered) >= 2:
                status, delta = "measured", last_value - first_value
            else:
                status, delta = "insufficient_history", None
            dev_rows.append(
                {
                    "source_item_id": source_item_id,
                    "repo_name": repo_names.get(source_item_id, source_item_id),
                    "metric_name": metric_name,
                    "first_value": first_value,
                    "last_value": last_value,
                    "delta": delta,
                    "status": status,
                }
            )
    _atomic_write_parquet(
        pd.DataFrame(dev_rows, columns=EMPTY_GOLD_SCHEMAS["gold_developer_activity"]),
        GOLD_ROOT / "gold_developer_activity.parquet",
    )


def main() -> None:
    signals_df = run_normalization()
    run_entity_resolution()
    run_topic_classification()
    run_relationship_derivation()
    run_gold_analytics()

    silver = load_all_silver()
    print(f"Silver signals: {len(signals_df)} rows")
    for name in ["signal_entities", "signal_topics", "signal_relationships", "signal_metrics_snapshots"]:
        print(f"Silver {name}: {len(silver[name])} rows")
    for path in sorted(GOLD_ROOT.glob("*.parquet")):
        print(f"Gold {path.name}: {len(pd.read_parquet(path))} rows")


if __name__ == "__main__":
    main()
