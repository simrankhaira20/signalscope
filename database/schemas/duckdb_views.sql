-- DuckDB views over Silver/Gold Parquet. DuckDB reads Parquet directly,
-- so these views are just named pointers at files the pipeline
-- (processing/silver/pipeline.py, processing/gold/build_gold.py)
-- produces. A view over a file that doesn't exist yet (e.g. before the
-- first pipeline run) is created lazily by DuckDB and only errors when
-- queried — api/main.py's health check doesn't depend on every file
-- existing at startup.

CREATE OR REPLACE VIEW signals AS
    SELECT * FROM read_parquet('data/silver/signals.parquet');

CREATE OR REPLACE VIEW signal_entities AS
    SELECT * FROM read_parquet('data/silver/signal_entities.parquet');

CREATE OR REPLACE VIEW signal_topics AS
    SELECT * FROM read_parquet('data/silver/signal_topics.parquet');

CREATE OR REPLACE VIEW signal_relationships AS
    SELECT * FROM read_parquet('data/silver/signal_relationships.parquet');

CREATE OR REPLACE VIEW entities AS
    SELECT * FROM read_parquet('data/silver/entities.parquet');

CREATE OR REPLACE VIEW signal_metrics_snapshots AS
    SELECT * FROM read_parquet('data/silver/signal_metrics_snapshots.parquet');

CREATE OR REPLACE VIEW gold_signal_daily AS
    SELECT * FROM read_parquet('data/gold/gold_signal_daily.parquet');

CREATE OR REPLACE VIEW gold_source_distribution AS
    SELECT * FROM read_parquet('data/gold/gold_source_distribution.parquet');

CREATE OR REPLACE VIEW gold_entity_attention AS
    SELECT * FROM read_parquet('data/gold/gold_entity_attention.parquet');

CREATE OR REPLACE VIEW gold_topic_trends AS
    SELECT * FROM read_parquet('data/gold/gold_topic_trends.parquet');

CREATE OR REPLACE VIEW gold_entity_momentum AS
    SELECT * FROM read_parquet('data/gold/gold_entity_momentum.parquet');

CREATE OR REPLACE VIEW gold_topic_momentum AS
    SELECT * FROM read_parquet('data/gold/gold_topic_momentum.parquet');

CREATE OR REPLACE VIEW gold_cross_source_signals AS
    SELECT * FROM read_parquet('data/gold/gold_cross_source_signals.parquet');

CREATE OR REPLACE VIEW gold_research_activity AS
    SELECT * FROM read_parquet('data/gold/gold_research_activity.parquet');

CREATE OR REPLACE VIEW gold_developer_activity AS
    SELECT * FROM read_parquet('data/gold/gold_developer_activity.parquet');
