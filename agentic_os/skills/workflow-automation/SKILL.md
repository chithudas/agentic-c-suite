---
name: workflow-automation
description: Design and build workflow and business-process automation - process models, a state machine or BPMN-style engine, human tasks, timers, retries and audit history.
author: chithudas
---

# Workflow automation

## Model the process first
- Write the process as steps with an owner (person, role, system) for each, the data each step needs and
  produces, and every decision with its exact rule.
- Draw it as states and transitions. Every state has a way out, including cancel and timeout.
- Decide what is a human task (assigned, has a due date, can be reassigned) and what is automatic.

## Build the engine
- Store definitions (versioned: running instances keep the version they started on) separately from instances.
- An instance records current state, variables, and an append-only history (who, what, when, before/after).
- Automatic steps are idempotent and retried with backoff; after the last retry they raise an incident a person
  can resolve and resume.
- Timers (due dates, escalations, SLAs) survive restarts: store the due time, poll or schedule from storage.
- Expose: start instance, list my tasks, claim, complete with data, cancel, history, metrics per step.

## Quality bar
Tests for every transition, including invalid ones; a test that restarts mid-process and resumes; a test that a
failed automatic step retries and then raises an incident. Document how to add a new process definition.
