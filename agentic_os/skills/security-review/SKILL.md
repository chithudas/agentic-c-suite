---
name: security-review
description: Review an application's design and code for security problems - authentication, access control, injection, secrets, data protection - and report fixes by severity.
author: chithudas
---

# Security review

## Check, in this order
1. Access control: every endpoint checks who the user is and whether they may touch this record (not just
   whether they are logged in). Try another user's ids.
2. Authentication: passwords hashed with a slow algorithm (argon2, bcrypt), sessions expire, tokens are random
   and revocable, login is rate-limited.
3. Injection: database queries use parameters; no shell commands or file paths built from user input; HTML
   output is escaped; uploaded files are type- and size-checked and never executed.
4. Secrets: none in code, logs or the repository; loaded from the environment; example config uses placeholders.
5. Data: personal data minimised, encrypted in transit (TLS), sensitive fields encrypted at rest where
   required, retention and deletion defined.
6. Dependencies: pinned versions, no known critical vulnerabilities.
7. Headers and transport: CSRF protection for cookie sessions, CORS limited to known origins, security headers.

## Report
Save `security/review.md`: each finding with location (file and line), impact, how to reproduce, the fix, and
severity (critical, high, medium, low). Critical and high findings block launch.
