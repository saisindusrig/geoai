# Gate 2S pricing evidence and limitations

Research date: **24 October 2026 (Asia/Calcutta)**. No databases/code/tests/services accessed for verification. Only existing documentation was read and this planning folder written. Public vendor research and calculator estimation do not grant cloud permissions.

## Public calculator work performed

Visited [Google Cloud Pricing Calculator](https://cloud.google.com/products/calculator), selected INR using the public currency control, added PostgreSQL/Redis/GCS/Run/Registry and selected exact public parameters recorded in the quotation. Chose no billing-account linking, negotiated pricing, sales quote, Console, user provisioning or deployment. No login, credential reading/entry or private account-pricing request was performed. An ambient browser account badge was not used for account actions and its identity is excluded from retained evidence.

[Populated public summary](https://cloud.google.com/products/calculator/estimate-preview/CiRjMmZlNDQ0Yi03NWM5LTQxNWQtYTM2Ni04NmRlNDdmN2U3NTEQAQ%3D%3D) showed INR14,007.65/month. [Duplicate parameters](https://cloud.google.com/products/calculator?dl=CjhDaVJqTW1abE5EUTBZaTAzTldNNUxUUXhOV1F0WVRNMk5pMDRObVJsTkRkbU4yVTNOVEVRQVE9PRA0GiQ1ODE2NEIwMi1CQzkxLTREMzYtQUQ2Qi0wQ0QwNjg1NUI1RDE) can help replay public inputs; link persistence and future prices are not guaranteed. No Share/Publish/sales submission or estimate CSV download was needed. Sanitized local facts remain if the public link expires.

The monthly subtotal uses the calculator's 730h convention, rounded INR values, default free allowances where applied and no account negotiated price. Currency choice is verified; exact underlying INR SKU IDs, conversion basis, seller and invoiced discounts were NOT exported/verified. Hence native public selections are verified while a binding commercial quote is unavailable. Public estimation itself does not require billing activation; account-specific rates would require separately approved authenticated access, which was not used.

Evidence:

- [calculator-summary.txt](calculator-summary.txt): curated factual summary, no profile/account identifiers.
- [calculator-storage.txt](calculator-storage.txt): precise0.03-million Class A/B UI input and settled ₹34.08 subtotal. Public summary renders those fractional counts as0 million; do not misread that as no operations.
- [calculator-run.txt](calculator-run.txt): settled UI parameters/subtotal. Public summary's traffic shape differs from the historical edited preset, so no measured traffic/latency simulation is claimed.
- [calculator-registry.txt](calculator-registry.txt):2GiB and ₹14.40 subtotal with other component summaries.
- [estimate-facts.json](estimate-facts.json): numeric planning facts and interval totals; not executable code, not a test output or cloud resource manifest.

## Official sources and applicability

| Official source | Fact verified / limitation |
|---|---|
| [Calculator](https://cloud.google.com/products/calculator) | Public INR product selections and nonbinding estimate; billing-linked rates are distinct |
| [Cloud SQL pricing](https://cloud.google.com/sql/pricing) | Public price page references regional pricing; text retrieval exceeded4MiB, so Mumbai INR evidence is the actual calculator, not search/Iowa defaults |
| [Redis pricing](https://cloud.google.com/memorystore/docs/redis/pricing) | Standard tier replicated/failover service, capacity/region/time billing. Calculator explicitly used Redis, not Cluster or Basic |
| [Cloud Storage pricing](https://cloud.google.com/storage/pricing) | Regional Standard capacity and operation charges; exact all-network INR charges/retention not qualified |
| [Run pricing](https://cloud.google.com/run/pricing) | Mumbai Tier1 request pricing and account-wide monthly free usage behavior; no-cost assumptions not guaranteed |
| [Registry pricing](https://cloud.google.com/artifact-registry/pricing) | Regional storage uniform rate, account-wide0.5GiB allowance and same-location transfer; scanning/extra transfer excluded |
| [Observability](https://cloud.google.com/products/observability/pricing) | $0.50/GiB logs, first50GiB/project allowance, $0.01/GiB-month beyond30d retention; paid alert/custom metrics still allowance, not exact regional quote |
| [Secret Manager](https://cloud.google.com/secret-manager/pricing) | Active versions/access and free tiers; one gross version provision reserved, no real secret viewed |
| [VPC networking](https://cloud.google.com/vpc/network-pricing) | Example interzone $0.01/GiB; actual source/destination egress needs final confirmation |
| [Direct VPC](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc) | Connector can be omitted with Direct VPC; not universal free egress/NAT or domain allowlist |
| [Tax guidance](https://docs.cloud.google.com/billing/docs/resources/vat-overview) | India seller/GSTIN distinction;18% reserve used without account inspection |
| [Budgets](https://docs.cloud.google.com/billing/docs/how-to/budgets) | Alert-only versus service-supported spend-cap behavior; no proven whole-basket cap |
| [Build](https://cloud.google.com/build/pricing) | Optional build-minute rate example; not enabled/budgeted as baseline |

## Still missing before an executable spending decision

Firebase Authentication incremental charges are excluded pending confirmation of actual product tier, no-charge eligibility, provider/recovery quotas and the restricted synthetic-user count. [Firebase pricing](https://firebase.google.com/pricing) is the required final reference; no verified zero-charge promise is made. No phone/SMS or paid identity feature is included.

Actual account seller/GSTIN treatment and INR SKUs/discounts; exact private network/admin path and egress destination; real upload/request sizes, measured latency, logging/alert policy and retention volume; PITR implementation/accumulation; actual Redis/TLS capacity/ACL compatibility; recovery-clone lifetime and workload image size. An authenticated quote cannot be invented from defaults. Basic product price does not prove IAM, regional capacity/quota, privacy, recovery or application compatibility.

No full architecture/audit was repeated; Gate 2O is referenced and only its cost assumptions corrected/qualified. Gate 2R/2R-I incident status is preserved solely from their documents. **No new hashes or content inspection of dev.db were performed.** No code changes, tests, migrations, website restart, Git, credentials, cloud/billing/IAM/resource/users/deploy/inference/solver activity.
