---
name: localization
description: Prepare a product for other languages and regions - i18n in code, translation workflow and local formats.
author: chithudas
---

# Localization

## Method
1. Internationalise the code first: every user-facing string in message files with keys, no text in images,
   no strings joined from parts (use placeholders), plural and gender rules from the library.
2. Formats from the locale, never hand-built: dates, times and time zones, numbers, currency, addresses, names,
   phone numbers, sorting.
3. Layout that survives translation: 30-50% longer text, right-to-left languages mirrored, fonts that cover
   the scripts.
4. Translation workflow: context and screenshots for translators, a glossary of product terms, review by a
   native speaker, and a pseudo-locale build to catch missed strings.
5. Local rules: legal text, payment methods, tax display, units, holidays and cultural content.
Hand back: what was changed in code, the message files, the glossary and the checklist per new language.
