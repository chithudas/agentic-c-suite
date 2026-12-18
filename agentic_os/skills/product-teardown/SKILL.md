---
name: product-teardown
description: Study how an existing product or competitor feature works from the outside - screens, flows, data and rules - and turn it into a build-ready spec for our own version.
author: chithudas
---

# Product teardown

Use this when the client says "like X" or "similar to X". For deep inspection of an app's code or binaries, see
the bundled reverse-engineer-anything skill.

## Method
1. Name the feature precisely and why the client wants it (the job it does for the user).
2. Gather evidence only from public sources: product docs, help centre, changelogs, pricing pages, public API
   docs, demo videos, reviews. Note the source for every fact. Mark guesses as guesses.
3. Map it as the user sees it: entry points, each screen, each step, inputs, outputs, error cases, limits
   (sizes, counts, rate limits), roles and permissions.
4. Infer the model underneath: entities, fields, relations, states and transitions, background jobs,
   integrations, events.
5. Separate what is essential (the reason people use it) from what is incidental (their branding, legacy).
6. Design our version: keep the essentials, simplify the rest, and note where we can do better.

## Output
Save `product/teardown-<feature>.md` with: summary, user flows, data model, rules and limits, integrations,
what we will build (must / should / later), open questions, and sources. Never copy another product's text,
artwork or code: describe behaviour and design our own.
