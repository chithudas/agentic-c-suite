---
name: cloud-architecture
description: Design cloud infrastructure that is secure, affordable and reproducible - networking, compute, data, IaC and cost.
author: chithudas
---

# Cloud architecture

## Method
1. Start from the requirements: users and regions, traffic, data size, uptime target, compliance, budget.
2. Choose the simplest fitting compute (managed platform, containers, functions) and managed data services.
3. Network: private subnets for data, least-privilege security groups, TLS everywhere, a single way in.
4. Identity: no long-lived keys, roles per service, secrets in a secret manager, audit logging on.
5. Everything as code (Terraform or the provider's tool), reviewed and applied by a pipeline; environments
   identical except size.
6. Resilience: multiple zones for production, backups with tested restores, documented recovery.
7. Cost: estimate before building, tag every resource, budgets and alerts, right-size after launch.
Hand back: the architecture document with a diagram, the IaC, the cost estimate and the runbook.
