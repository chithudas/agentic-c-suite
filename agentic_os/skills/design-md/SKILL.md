---
name: design-md
description: Give a product a finished visual language by starting from a proven design system - pick the best fit from 134 DESIGN.md files (awesome-design-md), adapt its tokens and rules into the project's own DESIGN.md, and build every screen to it.
author: chithudas
---

# Design from a DESIGN.md

A DESIGN.md is a design system written for coding agents: colour, type, spacing, radius and shadow tokens in its
front matter, then rules for components and layout. Starting from a proven one gives a consistent, finished look
instead of generic defaults.

## Method
1. Read the product requirements, the brief (brief/brief.md) and any attached mockups. Note the audience, the
   mood the product needs (calm, dense, playful, premium, technical) and whether it is a marketing site, an app
   or both.
2. Open the catalog with read_talent: `skills/design-md/references/catalog.md`. Shortlist two or three designs
   whose audience and density fit (a data-heavy B2B dashboard suits a quiet SaaS system; a consumer app suits a
   warm, roomy one). Open each shortlisted DESIGN.md with read_talent (the link is at the top of the catalog)
   and pick one. If the client named a design or attached their own DESIGN.md, use that.
3. Save `DESIGN.md` in the project root, adapted, not copied:
   - Keep the system: token scale, type ramp, spacing rhythm, component rules, states, motion.
   - Make it this product's own: its name, its brand colour where the client has one (re-derive the hover,
     pressed and subdued shades from it), and fonts that are free to use (proprietary fonts like Sohne or SF Pro
     get the closest free font or the system stack).
   - Never reproduce another company's name, logo, wordmark, illustrations or product imagery.
   - Add what the source lacks for this product: empty, loading and error states, form validation, focus rings,
     and contrast of at least 4.5:1 for body text (check every text-on-surface pair you define).
   - Note at the top which design it was adapted from and why it fits.
4. Build to it. Put the tokens in one place (CSS custom properties in a tokens/theme file, or the framework's
   theme config) and use only tokens in components: no stray hex values, font sizes or spacings.
5. Check every screen against DESIGN.md before handing over: tokens only, one primary action per view,
   type ramp respected, states covered, keyboard focus visible, works at 375 px and 1440 px wide.

## Handing over
Say which design you started from, what you changed and why, and where the tokens live. When someone else
builds the screens (Frontend Dev), point them at DESIGN.md and the tokens file; they follow it, they don't
redesign.
