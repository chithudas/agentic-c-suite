---
name: data-pipelines
description: Build reliable data pipelines - ingestion, transformation, quality checks and a warehouse model people can query.
author: chithudas
---

# Data pipelines

## Method
1. List each source (database, API, files), its volume, how often it changes and who owns it.
2. Model the destination first: fact and dimension tables (or clean domain tables), keys, grain, and the
   questions they must answer. Write it to docs/data-model.md.
3. Ingest incrementally (by updated-at or change log), never full reloads by default; land raw data unchanged.
4. Transform in steps you can rerun: raw -> cleaned -> modelled. Every step is idempotent.
5. Check quality at each step: row counts, nulls in required fields, unique keys, accepted values, freshness.
   A failed check stops the pipeline and says why.
6. Schedule with retries, log every run (rows in/out, duration), and alert on failure or staleness.
Hand back: code, data model, the quality checks, how to backfill, and how to add a new source.
