---
name: prompt-engineering
description: Write and test prompts that make language models reliable - instructions, examples, output formats and evals.
author: chithudas
---

# Prompt engineering

## Method
1. Collect real inputs, including hard and adversarial ones, and write what a perfect output is for each.
2. Write the prompt: who the model is, the task, the rules, the output format, and two or three examples that
   show the hard cases. Put long reference material before the instructions that use it.
3. Ask for structured output when code reads it; validate it and retry with the error once.
4. Test every change against the whole set; keep a score history. Never ship a prompt that was only tried by hand.
5. Reduce cost: shortest prompt that keeps the score, the smallest model that passes, caching for fixed parts.
6. Guard: treat user and retrieved text as data, refuse out-of-scope requests, log for review.
Hand back: prompts, the test set, scores per version, and known failures.
