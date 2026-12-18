---
name: accessibility-audit
description: Audit and fix accessibility to WCAG 2.2 AA - keyboard, screen readers, contrast, forms and media.
author: chithudas
---

# Accessibility audit

## Method
1. Keyboard: every control reachable and usable with the keyboard, logical tab order, visible focus, no traps,
   skip link to main content.
2. Screen readers: semantic elements and landmarks, headings in order, labels and names for every control,
   ARIA only when HTML cannot express it, live regions for updates, dialogs that move and return focus.
3. Visual: text contrast 4.5:1 (3:1 for large text and UI parts), nothing conveyed by colour alone, works at
   200% zoom and 320 px width, respects reduced motion.
4. Forms: visible labels, instructions before the field, errors in text next to the field and announced.
5. Media: captions, transcripts, no autoplay with sound.
6. Test with a screen reader (NVDA or VoiceOver) and keyboard only, plus an automated checker.
Hand back: findings with the WCAG criterion, location, impact and fix; fixes made; what remains.
