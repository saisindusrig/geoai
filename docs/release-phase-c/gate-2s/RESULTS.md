# Gate 2S — Mumbai staging cost and approval review

24 October 2026, Asia/Calcutta. **PLANNING COMPLETE. No execution permission granted. Public launch remains BLOCKED.** Gate 2R's development-database incident remains unresolved; this phase did not access, hash, copy, restore or test `backend/dev.db` or any other database.

## Owner decision

Recommend planning for **one 48-hour restricted staging window with an operational budget of ₹1,600 including an 18% GST reserve and 30% uncertainty margin**. This is a proposed review threshold, not an enforced invoice cap or authorization to spend. Seven-day / 30-day alternatives require separate decisions: **₹5,200 / ₹22,000**. No automatic extension or commitment purchase.

The mixed sourced/provisional estimate for project-editing qualification is **₹1,166 / 48h, ₹3,933 / 7d, ₹16,663 / 30d**, including the stated tax reserve. The budget adds uncertainty; traffic, retention, failed shutdown, extra resources and pricing changes can exceed it. Do not approve billing/provisioning until the missing information and incident gates below are accepted.

## What is newly sourced

The official public Pricing Calculator was actually configured with **INR**, Mumbai, no committed use discount and no billing-account link. Its complete displayed estimate is **₹14,007.65 per 730-hour month before tax** for five items: PostgreSQL, Standard Redis, regional GCS/operations, Cloud Run and Artifact Registry. Component inputs/prices and a public estimate link are in [COST-QUOTATION.md](COST-QUOTATION.md). This is a reproducible public calculator estimate, **not a contractual quote, account-specific SKU export or actual bill**. Calculator discounts/free-tier behavior and supplementary services remain qualified explicitly.

The exact native-INR core replaces Gate 2O's assumed USD/₹90 conversion for those items. The fully loaded estimate remains mixed because direct networking, optional/custom monitoring, PITR growth, retention and a restore drill need allowances. New native INR prices were not inferred from USD spot FX. For remaining USD-only lines the estimate uses a conservative **assumed ₹100/USD**, not a verified Google billing conversion.

## Authentication-only versus editing

| Scope | 48h, 18% tax reserve | 7d | 30d | Readiness |
|---|---:|---:|---:|---|
| Restricted application authentication/ownership trial; no CAD/editor writes, empty private bucket | ₹1,163 | ₹3,924 | ₹16,623 | Still needs SQL UID/audit persistence, shared limiter and all existing admission requirements |
| Restricted synthetic project-editing qualification; 10 GiB object allowance | ₹1,166 | ₹3,933 | ₹16,663 | Additional data/restore/editor acceptance and missing integrations remain blocked |
| Proposed operational budget, either scope | **₹1,600** | **₹5,200** | **₹22,000** | Separate owner decision for each period; not a hard cap |

A stateless managed-verifier smoke test could consume much less but cannot establish approved internal linking, cross-user authorization, recovery or functional application login. It is not the authentication-only option quoted above, and no new auth-only service/bypass entry point is proposed. The current protected backend cannot start merely by paying for these resources. No configuration is yet demonstrated to satisfy **all** security/durability requirements; this is the smallest retained Gate 2O candidate, conditional on qualification, not a deployment-ready certification.

## Financial exposure and recommendation

Cloud Run min0 reduces idle compute only. SQL, Redis, storage, retained backups, registry, secrets and extended logs can keep charging. At the quoted volumes, the selected SQL/Redis/storage/registry residual basket alone is about **₹540/day including 18% GST**, excluding secret/log growth and other variable charges. There is no pause/scale-zero for provisioned Redis. A stopped SQL instance retains billable storage/backup obligations. Alerts-only budgets send notifications and do not enforce a total-cost ceiling. Service-specific spend-cap features must not be assumed to cover this whole basket. [Official budgets](https://docs.cloud.google.com/billing/docs/how-to/budgets).

## Packet

- [Cost quotation, rates, assumptions, comparison and residuals](COST-QUOTATION.md)
- [Exact proposed resource/IAM inventory and shutdown plan](INFRASTRUCTURE-IAM-INVENTORY.md)
- [Single owner-approval checklist](OWNER-APPROVAL-CHECKLIST.md)
- [Public source/calculator evidence and limitations](PRICING-EVIDENCE.md)

## Preservation and next action

Carried forward from [Gate 2R-I](../gate-2r-incident/RESULTS.md): dev.db changed from `95f74aaf97a357d7a8df10609ee6e7b02d79c180b7d18caf93dec73a21e110e5` to `1ba0d312a07dcb9c83fee680b41309ca04ce80fcedd7a175b8beb955dee7a6b0`. The normal development startup is strongly supported as the cause; exact rows remain unverified. These are historical recorded hashes, **not new reads**. Gate 2R is not relabeled passed.

**Smallest next action:** owner reviews this packet and resolves/accepts the incident's remaining investigation scope; no cloud access or spend is needed. If a cloud action is later separately approved, limit it first to a named operator's read-only project/region/IAM/billing-state review, expected incremental cost ₹0, with no credentials/key/user inventory or configuration changes. Billing/Blaze and each resource/IAM/deployment/live-user gate remain separate.

Only files under this Gate 2S documentation folder were created/updated. No application code, normal environment, service, launcher, data or account changed. No tests, database queries, Git, cloud CLI/credential use, resource/IAM/billing actions, website restart, deployment, inference or solver. Public calculator interaction is estimation only; account/billing linking, Console and sales/provisioning controls were not used. No private account identity is retained in this packet.

**STOP after Gate 2S.**
