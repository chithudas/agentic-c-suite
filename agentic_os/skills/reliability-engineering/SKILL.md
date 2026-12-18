---
name: reliability-engineering
description: Keep a service up and fast - SLOs, monitoring, alerting, incident response, capacity and safe deploys.
author: chithudas
---

# Reliability engineering

## Method
1. Define service level objectives with users in mind: availability and latency for the key journeys, with an
   error budget.
2. Instrument: metrics (rate, errors, duration), structured logs with request ids, traces across services,
   health and readiness endpoints.
3. Alert on symptoms users feel (SLO burn), not on every cause; every alert has a runbook and an owner.
4. Deploy safely: automated tests, staged or canary rollout, quick rollback, database migrations that are
   backward compatible.
5. Plan capacity: load test the key journeys, know the first bottleneck, autoscale or document the limits.
6. Incidents: one lead, a timeline, communication to users, and a blameless review with actions.
7. Backups that are tested by restoring; disaster recovery with a target recovery time.
Hand back: SLOs, dashboards and alerts config, runbooks, and the load-test result.
