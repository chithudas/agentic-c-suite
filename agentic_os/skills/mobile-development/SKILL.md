---
name: mobile-development
description: Build mobile apps that feel native - navigation, offline use, push notifications and store-ready releases.
author: chithudas
---

# Mobile development

## Method
1. Pick the approach from the requirements: native (Swift/Kotlin) for device-heavy features, a cross-platform
   framework (React Native, Flutter) when one codebase matters more. Write the reason down.
2. Follow platform conventions: navigation patterns, back behaviour, safe areas, system fonts and dark mode.
3. Design for bad networks: cache what the user saw, queue writes offline, sync with conflict rules, show state.
4. Keep the app fast: lists virtualised, images sized and cached, work off the main thread, cold start under 2 s.
5. Permissions asked only when needed, with a reason; secrets never in the app bundle.
6. Push notifications: opt-in, deep link to the right screen, respect quiet hours.
7. Release: version and build numbers, icons and screenshots, privacy labels, crash reporting, staged rollout.
Hand back: code, how to build and run on a device, and what the store review needs.
