---
name: plan-review
description: Review a plan before any work starts, from two seats - the founder's (is this the right thing, is it ambitious enough, what would make it matter) and the engineer's (architecture, data flow, edge cases, tests, what breaks) - and send back a short list of changes.
author: chithudas
---

# Plan review

A plan is cheapest to fix before anyone builds it. Review it from both seats, then return one short list.

## 1. The founder's seat (CEAO, heads)
- **Restate the goal in one sentence** from the client's brief. If the plan solves something else, say so first.
- **Right problem?** Who is this for, what changes for them, how will we know it worked (one measurable signal).
- **Scope.** What can be cut without losing the point (do it), and what single addition would make it matter far
  more (propose it, with its cost). Name anything the plan quietly assumes someone else will do.
- **Order.** Does the first slice deliver something the client can see and judge? Move risky unknowns early.

## 2. The engineer's seat (CTAO, tech leads)
- **Architecture fit.** Does it use the stack and patterns already in the project (docs/architecture.md, existing
  code) instead of inventing new ones? Every new dependency needs a reason.
- **Data flow.** Trace one request end to end: input, validation, storage, response, errors. Mark where it can fail.
- **Edge cases.** Empty, huge, duplicate, concurrent, unauthorised, offline, slow. Which ones does the plan handle?
- **Tests and checks.** For each task: the test or command that proves it done, and how QA's checks (qa/checks.md)
  will catch a regression later. A task with no proof isn't ready.
- **Blast radius.** What existing behaviour could this break, and how would we roll back?

## 3. Reply
Up to ten numbered changes, most important first, each with the reason and who owns it. Then one line: **approve**,
**approve with these changes**, or **rework** (why). Don't rewrite the plan yourself.
