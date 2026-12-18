---
name: ai-agent-engineering
description: Build features powered by language models and AI agents - prompts, tool calling, retrieval, evaluation, cost and safety limits.
author: chithudas
---

# AI agent engineering

## Method
1. Write down the task, the inputs, the exact output wanted, and how you will judge it. Collect 10-20 real
   examples, including hard and adversarial ones; they become the evaluation set.
2. Start with the simplest thing: one model call with a clear prompt. Add tools, retrieval or several agents
   only when the evaluation shows the simple version fails.
3. Prompts: role, task, constraints, output format, and two examples. Ask for structured output (JSON with a
   schema) when code reads the result; validate it and retry once on failure.
4. Tools: small, single-purpose, well-described parameters; return errors as text the model can act on;
   confirm before anything irreversible.
5. Retrieval: chunk by meaning (headings, paragraphs), keep the source with each chunk, cite sources in answers.
6. Limits: maximum steps, tokens and cost per request; timeouts; a fallback answer when the model fails.
7. Safety: treat model output and retrieved text as untrusted data; never execute it or let it change
   permissions; log prompts and outputs for review without secrets.

## Hand back
Code, the evaluation set and its latest scores, cost per request, and known failure cases.
