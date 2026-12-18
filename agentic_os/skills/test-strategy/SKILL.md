---
name: test-strategy
description: Plan and write tests that catch real regressions - unit, API, end-to-end and edge cases - and report quality honestly.
author: chithudas
---

# Test strategy

## Method
1. Read the requirements and API list. For each feature write the cases first: normal, boundary (empty, one,
   maximum, too long), invalid input, permission denied, concurrent use, and failure of a dependency.
2. Test at the lowest level that can catch the bug: pure logic in unit tests, contracts in API tests, a few
   end-to-end tests for the main user journeys only.
3. Each test sets up its own data and cleans up; no test depends on another's order.
4. Assert on behaviour the user cares about (status, body, saved state), not on implementation details.
5. Run everything. A test that cannot fail is removed; a flaky test is fixed or quarantined with a reason.

## Report
Save `qa/test-report.md`: what is covered, what is not and why, every failure with steps to reproduce,
expected and actual result, and severity (blocker, major, minor). Never mark something as passing that you did
not run.
