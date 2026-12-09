-- DuckDB views over Gold/Silver Parquet. DuckDB reads Parquet directly,
-- so these views are just named pointers at files the Gold pipeline
-- (processing/gold/build_gold.py) produces — no copy/load step needed.
-- Run via: duckdb data/signalscope.duckdb < database/schemas/duckdb_views.sql

CREATE OR REPLACE VIEW signals AS
    SELECT * FROM read_parquet('data/silver/signals.parquet');

CREATE OR REPLACE VIEW signal_entities AS
    SELECT * FROM read_parquet('data/silver/signal_entities.parquet');

CREATE OR REPLACE VIEW gold_signal_daily AS
    SELECT * FROM read_parquet('data/gold/gold_signal_daily.parquet');

CREATE OR REPLACE VIEW gold_source_distribution AS
    SELECT * FROM read_parquet('data/gold/gold_source_distribution.parquet');

CREATE OR REPLACE VIEW gold_entity_attention AS
    SELECT * FROM read_parquet('data/gold/gold_entity_attention.parquet');
