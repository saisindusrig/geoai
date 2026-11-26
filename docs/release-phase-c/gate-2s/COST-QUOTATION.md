# Gate 2S — public Mumbai INR quotation and provisional supplements

24 October 2026. Public calculator estimate, not a contractual offer. Price validity: recheck immediately before any approved paid action; no purchase/price guarantee. No billing account was linked and no negotiated prices were requested.

## Sourced calculator core

[Official populated public summary](https://cloud.google.com/products/calculator/estimate-preview/CiRjMmZlNDQ0Yi03NWM5LTQxNWQtYTM2Ni04NmRlNDdmN2U3NTEQAQ%3D%3D). INR currency was selected in the UI; Mumbai was explicitly selected independently for SQL, Redis, GCS and Run. No resource was provisioned. No CUD/free-trial credit assumed. The summary states estimates are nonbinding; account/contract/currency changes can affect billing.

| Item | Verified public calculator inputs | Displayed INR / month, before tax | Status |
|---|---|---:|---|
| SQL CPU/RAM | PostgreSQL, Enterprise General purpose db-standard-1, 1 vCPU /3.75 GiB, 1 instance, Mumbai, 730h, zonal (HA false), no extended-support or CUD | ₹5,682.82 | Native-INR calculator line, bundled CPU+RAM; individual unit SKU split not exported |
| SQL SSD | Same instance, provisioned 20 GiB SSD, 730h | ₹391.63 | Native-INR calculator line |
| SQL backup | 10 GiB, 730h | ₹92.15 | Native-INR calculator line; actual PITR/log growth separate |
| **SQL subtotal** | Above | **₹6,166.61** | Rounded calculator subtotal |
| Redis | Memorystore **for Redis**, not Redis Cluster; Standard, 1 GiB, Mumbai, 730h, no CUD | **₹7,707.90** | Native-INR calculator line |
| GCS capacity | Regional Standard, Mumbai, 10 GiB | ₹22.08 | Native-INR calculator line |
| GCS operations | UI Class A=0.03 million, B=0.03 million/month | ₹12.00 A /₹0.00 B | Includes calculator free-usage effects; summary rounds input to 0 million, precise UI inputs preserved in calculator-storage.txt |
| **GCS subtotal** | Above, no interregion/internet bytes in this item | **₹34.08** | Native-INR subtotal |
| Run | Custom service, Mumbai Tier1, 1CPU/2GiB, min0, 30,417 requests/month (1,000/day on calculator's 730h convention), 1s/request, serial cost assumption, request billing, no GPU/CUD/internet bytes | **₹84.67** | CPU ₹70.07, RAM ₹14.60, requests ₹0 in public summary; allowance caveat below |
| Registry | 2 GiB storage, no paid transfer | **₹14.40** | Calculator apparently includes 0.5-GiB free allowance; all-regions pricing, proposed repository remains Mumbai |
| **Calculator displayed total** | Five products | **₹14,007.65** | Sum of rounded component lines may differ by ₹0.01 |

Official rate references: [SQL](https://cloud.google.com/sql/pricing), [Redis](https://cloud.google.com/memorystore/docs/redis/pricing), [GCS](https://cloud.google.com/storage/pricing), [Run](https://cloud.google.com/run/pricing), [Registry](https://cloud.google.com/artifact-registry/pricing). The SQL pricing page exceeded the text fetch limit, so the calculator's visible Mumbai INR selections/subtotal, not a default Iowa table, supply its evidence.

Cloud Run's Mumbai Tier1 status is confirmed by [official regional pricing](https://cloud.google.com/run/pricing). Gate 2O conservatively used $0.0000336 CPU-second/$0.0000035 GiB-second; the current Tier1 request rates displayed publicly are $0.000024/$0.0000025 with $0.40/million requests. Do not derive invoice INR from those USD values when native-INR calculator values exist.

## Interval method and workload

48h /7d /30d mean **48 /168 /720 hours**, not a provider's default 730h month. Divide each selected monthly calculator line by 730 and multiply by the interval for a transparent proportional **planning estimate**. This is not three separately saved calculator quotes: free allowances, month boundaries, minimum charges, provisioned/used storage and operation timing are not necessarily linear. Margins below cover uncertainty; exact interval/account billing remains unverified.

Run's 30,417/month corresponds to 1,000/day on 730h. GCS 30,000 class A/B operations is approximately 1,000/day; interval proration is an allowance, not exact request scheduling. Runtime concurrency remains proposed 4, maximum instances 1, timeout60s; costing serial requests is conservative and does not claim the calculator enforced a max-instance cap. The public summary displays traffic shape steady while the editable preset had daily-peaks history; do not infer a tested traffic simulation. The estimate depends on one-second processing, not measured latency. Additional managed identity proof/revocation requests can increase it.

Auth-only uses the same guard-compatible infrastructure and workload ceiling but empty GCS/no object operations. Project-editing adds 10 GiB/new synthetic objects and existing editor/revision operations, no solver, AI or imported original data. If backend size/restore time is insufficient, STOP and reprice rather than silently resize. Single-zone SQL retains Gate 2O's staging-only RPO<=15m/RTO<=4h targets, pending actual restore qualification; it is not regional-HA production availability. No cheaper SQLite/shared-core/Basic Redis substitution meets the retained reviewed candidate's requirements.

## Provisional additions — not verified native-INR SKU quotes

These are outside the five-product calculator subtotal. USD-only planning conversions use **₹100/USD** for conservative reserve, not a spot rate or Google's invoice exchange rate. Missing exact source SKU/account eligibility must be confirmed before paid approval.

| Supplement | Quantity/rate assumption and official source | Monthly INR reserve (730h) |
|---|---|---:|
| Internet egress | 3 GiB at assumed $0.12/GiB; source/destination tiers unresolved. [VPC/egress](https://cloud.google.com/vpc/network-pricing) | ₹36 |
| Regional private networking | 30 GiB at official example $0.01/GiB interzone; actual Run/SQL/Redis applicability/volume unverified. [Network](https://cloud.google.com/vpc/network-pricing) | ₹30 |
| Logs | Gross 1 GiB at $0.50/GiB without relying on 50-GiB project grant; 30d included, later retention separately. [Observability](https://cloud.google.com/products/observability/pricing) | ₹50 |
| Redis secret delivery | 1 active secret version at $0.06/mo, low accesses; no free allowance deducted. [Secret Manager](https://cloud.google.com/secret-manager/pricing) | ₹6 |
| Monitoring/alert uncertainty | Three small monitored conditions, proposed allowance $0.30 total; **not a verified alert SKU rate**. Ordinary platform metrics may be free. [Observability](https://cloud.google.com/products/observability/pricing) | ₹30 |
| Extra PITR/backup growth | Additional 10 GiB at assumed $0.10/GiB-mo, beyond priced 10-GiB backup item; billing/storage implementation unverified. [SQL](https://cloud.google.com/sql/pricing) | ₹100 |
| Free-tier uncertainty | Approximate gross top-up for registry free slice, request/B-op grants; actual account usage unknown. Product sources above | ₹7 |
| **Recurring supplement total** | Proportional allowance | **₹259** |
| Restore drill | One extra 1CPU/3.75GiB/20GiB SQL candidate for 4h plus storage uncertainty; target about ₹34 at observed hourly equivalent, rounded up | **₹50 once per trial**, before tax |

The extra restore instance itself needs a separate resource approval; this allowance is not provisioning permission. If two drills, multi-day retention or longer natural recovery/reset expiry is required, reprice. No source builds in baseline: later-approved local image build/upload assumed. Optional 20 build minutes at current example $0.006/min reserve ₹12 before tax using assumed ₹100/USD; Mumbai pool/SKU/permissions need verification. [Build](https://cloud.google.com/build/pricing). Optional vulnerability scanning, HA SQL, NAT, VPC connector, public frontend hosting/load balancer, private operator access tunnel, paid support and premium/custom monitoring are not included; a requirement reopens budget review. Log/soft-delete retention must not be disabled for savings.

## Interval totals and proposed budget

| Item, INR | 48h | 7d | 30d (720h) |
|---|---:|---:|---:|
| SQL CPU/RAM | 373.66 | 1,307.83 | 5,604.97 |
| SQL SSD | 25.75 | 90.13 | 386.27 |
| SQL backup (10 GiB) | 6.06 | 21.21 | 90.89 |
| Standard Redis | 506.82 | 1,773.87 | 7,602.31 |
| GCS capacity | 1.45 | 5.08 | 21.78 |
| GCS operations | 0.79 | 2.76 | 11.84 |
| Run | 5.57 | 19.49 | 83.51 |
| Registry | 0.95 | 3.31 | 14.20 |
| **Sourced-core proportional subtotal** | **921.05** | **3,223.68** | **13,815.76** |
| Provisional supplements incl one restore allowance | 67.03 | 109.61 | 305.45 |
| **Before tax** | **988.08** | **3,333.28** | **14,121.22** |
| 18% GST reserve | 177.85 | 599.99 | 2,541.82 |
| **Editing total** | **1,165.94** | **3,933.27** | **16,663.04** |
| Auth-only total (empty GCS; other requirements retained) | 1,163.29 | 3,924.02 | 16,623.37 |
| Editing +30% uncertainty | 1,515.72 | 5,113.26 | 21,661.95 |
| **Proposed operational budget, rounded upward** | **₹1,600** | **₹5,200** | **₹22,000** |

Rounding can affect rows by paisa; formulas use unrounded hourly equivalents. These mixed estimates are **provisional overall**, even though the core public Mumbai INR selections are verified.

## Firebase Authentication cost boundary

No SMS, phone authentication, paid identity feature or live account operation is included. The trial assumes only a few separately approved synthetic Google/email-password identities. **No incremental Firebase Authentication charge has been reserved; eligibility for no-charge usage, project product tier, provider quotas, recovery-email limits and any Identity Platform charges remain unverified.** This is an excluded, explicitly unpriced exposure rather than a verified ₹0 quote. Confirm against [official Firebase pricing](https://firebase.google.com/pricing) and the project's actual approved product state before any live trial; revise this budget if a paid feature/tier is required. Cloud billing attachment, Firebase Blaze linkage and an Identity Platform upgrade are separate decisions. Nebius remains disabled.

## GST qualification

Google's [current India tax guidance](https://docs.cloud.google.com/billing/docs/resources/vat-overview) distinguishes sellers: Google Cloud India Private Limited supplies to Indian billing addresses attract 18% GST regardless of GSTIN. For Google Asia Pacific contracts, valid GSTIN can result in 0% charged India GST; otherwise 18%. Actual seller/GSTIN was not inspected, so show both pretax and conservative 18% reserve. Do not treat a 0% provider tax invoice as no other Indian tax obligation; owner tax advisor must decide. No assumed input-tax credit deduction.

## Comparison with Gate 2O

| Total including 18% reserve | Gate 2O provisional | Gate 2S mixed estimate | Difference |
|---|---:|---:|---:|
| 48h | ₹1,110.82 | ₹1,165.94 | +₹55.12 (+5.0%) |
| 7d | ₹3,887.85 | ₹3,933.27 | +₹45.42 (+1.2%) |
| 30d | ₹16,662.23 | ₹16,663.04 | +₹0.81 (approximately unchanged) |

The near-equal 30d result is coincidental, not validation of the old rates. SQL native-INR equivalent is lower than Gate 2O's gross FX estimate; Redis native INR is higher. Run now uses verified Mumbai Tier1/native INR but 1s/request versus the old 600 busy-seconds/day assumption. New supplements explicitly cover secret delivery, extra PITR, monitoring uncertainty and a one-off restore drill. Registry/GCS/request free-tier effects and 730-to-720 normalization also differ. Gate 2O's 30% uncertainty totals were ₹1,444/₹5,054/₹21,661; recommended rounded budgets now ₹1,600/₹5,200/₹22,000. Scope and uncertainty, not false rate precision, drive approval.

## Residual and worst-case exposure

At quoted capacity, Run scale-to-zero still leaves SQL CPU/disk/backup, Redis, GCS capacity and images: **about ₹540/day including 18%**, excluding additional secret/log/PITR/network charges. SQL stop removes compute only after a separately approved safe procedure; disk/backups remain. Redis has no scale-zero stop. Objects, versions, soft-delete retention, registry, secrets (including disabled active versions) and extended logs outlive requests. A 1-GiB log retained five extra months at $0.01/GiB-month suggests another ₹5 before tax using the provisional conversion, not priced into first-month ingestion.

At continuous one-instance Run processing, Tier1 1CPU/2GiB gross CPU/RAM alone is $0.1044/hour: with the provisional ₹100/USD and 18% reserve, about ₹591/₹2,070/₹8,870 for 48/168/720h, replacing the tiny Run workload line. Add other services, requests, deployments/instance overlap and egress. Each extra 100 GiB at assumed $0.12/GiB adds ₹1,416 including tax. Max instances is not a universal hard financial ceiling.

Alerts can be delayed and cannot halt all charges. Current [budget documentation](https://docs.cloud.google.com/billing/docs/how-to/budgets) also mentions service-specific spend-cap support; applicability to all proposed services was not established and is not assumed. No finite total invoice maximum is proven. Named operator monitoring, restricted invocation, quotas and a bounded window reduce exposure; shutdown/removal and retention decisions are still required. No automated billing detachment or destructive deletion is authorized.
