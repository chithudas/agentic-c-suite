---
name: ui-ux-design
description: Design and build clear, accessible product interfaces - layout, visual system, states and copy - and check them against a usability checklist before handing over.
author: chithudas
---

# UI and UX design

## Method
1. Read the product requirements and any attached mockups or brief (brief/brief.md). List the user's top
   three tasks; every screen must make one of them faster.
2. Write `DESIGN.md` in the project root first, the one design system everyone builds to: start it from a proven
   system with the design-md skill (or keep the project's DESIGN.md if one exists). It must define colour tokens
   (background, surface, text, muted, accent, success, warning, danger) with contrast of at least 4.5:1 for text,
   a type scale (4-5 sizes), spacing on a 4 or 8 px grid, corner radius, shadows, and the components you will reuse
   (button, input, select, card, table, modal, toast).
3. For each screen, sketch the layout in words before coding: what is primary, what is secondary, what can wait.
   One primary action per screen.
4. Build with semantic HTML first (header, nav, main, form, label, button, table), then style from the tokens.
   No colours or sizes outside the system.
5. Design every state, not just the happy one: empty, loading, error, partial data, long text, many items,
   no permission, and mobile width (360 px).

## Checklist before handing over
- Keyboard: every action reachable with Tab, visible focus ring, Escape closes dialogs.
- Labels: every input has a visible label; errors say what to do, next to the field.
- Copy: verbs on buttons ("Save invoice", not "OK"); no jargon; numbers formatted for the locale.
- Feedback: every action shows a result within 100 ms (spinner, toast, inline change).
- Consistency: same component looks and behaves the same everywhere.

## Hand back
The files you saved, a short list of design decisions with the reason for each, and any open question for the
product owner.
