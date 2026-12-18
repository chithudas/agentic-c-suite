---
name: database-design
description: Design and tune databases - schema, constraints, indexes, migrations, queries and backups.
author: chithudas
---

# Database design

## Method
1. Model from the domain: entities, relations, cardinality, and which data must always be consistent.
2. Enforce rules in the database: primary and foreign keys, not-null, unique and check constraints.
3. Normalise first; denormalise only for a measured read problem, and keep it in sync by design.
4. Index for the real queries: look at the query list and plans; composite indexes in the order used; no
   unused indexes.
5. Migrations: versioned, reversible, safe on large tables (add, backfill, switch, drop), never destructive
   without a backup.
6. Queries: parameterised, no N+1, pagination by key for large lists, transactions as short as possible.
7. Backups and restore tested; retention and personal-data deletion defined.
Hand back: the schema, migrations, index decisions with reasons, and slow-query fixes.
