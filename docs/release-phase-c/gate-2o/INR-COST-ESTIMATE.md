# INR staging cost estimate — provisional, not a quote

24 October 2026. **No billing account, credits, quota, pricing API or private account data was accessed.** Official public pricing pages were researched. Their region selectors/default tables did not establish a reproducible Mumbai INR SKU quote for every service. Every unit rate below is therefore an explicit **planning assumption**, not a verified Mumbai tariff. Confirm exact `asia-south1` SKUs, machine eligibility and billed INR rates in a saved official calculator/export before gate 1 approval. Do not substitute Iowa prices and label them Mumbai.

## Common assumptions and reproducible quantities

Use ₹90/USD as an owner-review planning conversion, NOT a current FX quote or Google's contractual conversion. Reserve 18% GST, with no input-credit deduction: `INR = USD × 90 × 1.18 = USD × 106.2`. India's billing terms/tax invoice may alter the final amount. [Google tax guidance](https://docs.cloud.google.com/billing/docs/resources/vat-overview). Cloud INR billing is not necessarily a spot-FX conversion.

No commitments, credits or free tiers deducted. 48 hours = 2 days, 7 days = 168 hours, 30 days = 720 hours. Monthly storage amounts prorated over 720h for this estimate, while actual provider billing uses its own time/SKU rules. One SQL instance, one Redis instance, one max Run instance. No AI/solver usage. Daily workload: 1,000 backend requests; 600 billable active instance-seconds at 1 CPU/2 GiB; 0.1 GiB internet egress; 1,000 class-A and 1,000 class-B object operations. Volumes: 20 GiB SQL SSD, 10 GiB backup/PITR allowance, 10 GiB objects, 2 GiB image, 1 GiB/month logs. SQL disk auto-growth, PITR accumulation and new object versions are not actually hard-capped by these estimates.

| Line | Assumed USD unit and quantity | Official price source | Billing character |
|---|---|---|---|
| SQL CPU+RAM | $0.060/vCPU-h + $0.010/GiB-h; 1 CPU +3.75 GiB = $0.0975/h | [Cloud SQL](https://cloud.google.com/sql/pricing) | Always on while instance runs; dedicated Enterprise zonal assumed |
| SQL SSD | $0.20/GiB-month ×20 | [SQL storage](https://cloud.google.com/sql/pricing) | Residual even when compute stops |
| Backups/PITR | $0.10/GiB-month ×10 | [SQL backup pricing](https://cloud.google.com/sql/pricing) | Retained/transaction-log volume can exceed allowance |
| Redis | $0.11/GiB-hour ×1 GiB Standard | [Memorystore](https://cloud.google.com/memorystore/docs/redis/pricing) | Always on, no scale-to-zero; quote must confirm current Mumbai capacity/feature price |
| Run | $0.0000336/vCPU-second; $0.0000035/GiB-second; $0.40/million requests | [Cloud Run](https://cloud.google.com/run/pricing) | Usage; intentionally conservative assumed rates, not a regional SKU assertion |
| GCS | $0.023/GiB-month ×10 | [Storage](https://cloud.google.com/storage/pricing) | Residual storage |
| Object operations | $0.005/1,000 class A + $0.0004/1,000 class B | [Storage operations](https://cloud.google.com/storage/pricing) | $0.0054/day assumed |
| Network | $0.12/GiB internet ×0.1/day; additional $0.01/day regional network allowance | [Network](https://cloud.google.com/vpc/network-pricing), [Run](https://cloud.google.com/run/pricing) | Private cross-zone SQL/Redis traffic must be measured; not a guarantee all regional bytes are free |
| Registry | $0.10/GiB-month ×2 | [Artifact Registry](https://cloud.google.com/artifact-registry/pricing) | Residual image storage |
| Logs | $0.50/GiB ingestion ×1/month; no free allowance deducted | [Observability](https://cloud.google.com/products/observability/pricing) | Extra retention beyond default and paid metrics/alerts separately quote |

## Totals and components

Tax-inclusive INR, rounded to nearest rupee; minor rounding differences are possible. Included metrics are ordinary free platform metrics only; no paid custom metric, uptime probe, SIEM or premium support assumed.

| Charge | 48h | 7d | 30d |
|---|---:|---:|---:|
| SQL CPU/RAM | ₹497 | ₹1,740 | ₹7,455 |
| Redis Standard 1 GiB | ₹561 | ₹1,963 | ₹8,411 |
| SQL SSD | ₹28 | ₹99 | ₹425 |
| Backup/PITR allowance | ₹7 | ₹25 | ₹106 |
| GCS objects | ₹2 | ₹6 | ₹24 |
| Registry image | ₹1 | ₹5 | ₹21 |
| Logs | ₹4 | ₹12 | ₹53 |
| Run compute+requests | ₹5 | ₹18 | ₹79 |
| Network allowance | ₹5 | ₹16 | ₹70 |
| GCS operations | ₹1 | ₹4 | ₹17 |
| **Total** | **₹1,111** | **₹3,888** | **₹16,662** |
| **30% uncertainty reserve included** | **₹1,444** | **₹5,054** | **₹21,661** |

Underlying USD totals: **$10.4596533 / $36.6087867 / $156.8948**. Fixed/residual component: $10.3553333 / $36.2436667 / $155.33. Daily variable component = `$0.02476 Run + $0.022 network + $0.0054 operations = $0.05216/day`. Shared tier rates, actual storage/network and revocation-check latency can increase costs. These estimates do not certify zero-cost Firebase usage.

## Optional costs, free allowances and sizing decisions

- Optional Cloud Build: current public e2-standard-2 example $0.006/build-minute; assume 20 minutes = $0.12 (₹12.74 including tax). Mumbai build availability, chosen pool, billed regional price and Artifact Registry transfer must be reviewed. Baseline assumes a later-approved local build/upload, not a build service. [Build pricing](https://cloud.google.com/build/pricing).
- SQL regional HA roughly doubles CPU/RAM and can increase disk/network charges. Using twice the baseline SQL compute+disk allowance adds about ₹525 / ₹1,839 / ₹7,880 for these periods, provisional. Reject single-zone if approved recovery targets cannot be met; HA is not a substitute for tested backups.
- A 5-GiB Redis resize at the same assumed unit rate adds ₹2,243 / ₹7,850 / ₹33,644; actual M2 rate differs and must be requoted. Do not silently resize for memory pressure. Current small synthetic workload should first be qualified on 1 GiB with snapshot/TLS overhead.
- NAT, VPC connector, external load balancer, public frontend hosting/CDN, DNS, email/SMS, paid support, Secret Manager versions/access and custom monitoring are **excluded**, not assumed free. A requirement for one reopens cost approval. No SMS provider is proposed.
- Possible Run free CPU/memory/request grants, registry's small storage allowance, logging ingestion allowance and eligible build credits are account/billing-model/location dependent. They are deliberately not subtracted. SQL and provisioned Redis should be budgeted as paid throughout. No committed-use purchase for a short trial.
- Google/Email Firebase Authentication may fit no-cost allowances at small scale; Identity Platform status, provider quotas and any upgrade/MAU rules require exact verification. Firebase Authentication is not the cost of Cloud Run/SQL/Redis. [Firebase plans](https://firebase.google.com/pricing), [billing plans](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans).

## Worst-case exposure — no false hard cap

At continuous one-instance Run occupancy, assumed CPU+2-GiB rate is $0.0000406/sec, adding up to **₹745 / ₹2,608 / ₹11,176** for 48h/7d/30d instead of the small workload compute allowance. One million requests add ₹42.48; each additional 100 GiB internet egress adds ₹1,274.40 under the assumed egress rate. Add to always-on costs and actual request/operation/log/backup charges. Deployment overlap or transient scaling can exceed the nominal maximum instance count. Upload/request concurrency limits and restricted invocation reduce exposure but do not prove a finite total invoice bound.

There is **no defensible total worst-case hard maximum** without enforceable quotas, bounded retention/traffic, tested denial on budget-control outages and an operator stop plan. Budget alerts are notifications, not hard caps. [Budget guidance](https://docs.cloud.google.com/billing/docs/how-to/budgets). No automated billing-disable script is proposed; it can interrupt recovery and services. Owner must approve an operational spend threshold after current regional quotes, alerts at 25/50/75/90/100%, named on-call operator and maximum 48h first run. No alert implies permission to continue.

## Residual charges and stop checklist — future approval only

Scaling Run to zero leaves SQL compute, Redis, files, backups, registry and logs billable. Stop test admission at deadline; capture sanitized acceptance evidence; remove invocation permission/disable service traffic through an approved reversible procedure. Stop SQL compute only after backup/export verification; storage, backup and possible reserved-IP charges remain. Redis has no scale-to-zero; deletion/recreation is a separate explicit action requiring evidence/recovery approval. Preserve needed synthetic records and restrict access during review.

Inventory remaining registry images, SQL backups/PITR, object versions, log retention, network reservations and optional service charges. Do not delete any resource just because a budget alert fires. A later resource-deletion request must enumerate cloud-only resource IDs, retention/legal holds and restore prerequisites; it never includes the original local data. This gate executes none of these steps.
