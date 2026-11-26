# Gate 2T — billing decision and remaining approval boundary

24 October 2026. **No spend, billing linkage, trial, Blaze upgrade, IAM change, activation, provisioning or deployment is authorized by this document.**

## Actual state versus Gate 2S

| Item | Status | Finding |
|---|---|---|
| Correct candidate project | **Verified** | struvocivil-918c9 /811049052914, live dashboard E01. |
| Spark plan | **Verified** | Live Firebase overview E03. Earlier assumed/reported Spark is now observed. |
| No linked billing account | **Verified** | Explicit project Billing text E02. No account selected or linked. |
| Current operator billing-account administration | **Verified, limited** | Redis redirect prompt says operator is not administrator of any billing accounts (E09). This is not proof that the owner has no billing account, no ability to request one or no credit eligibility. |
| Trial eligibility / credits / commercial approval | **Not verified** | Start free promotion is not an eligibility or zero-charge guarantee. No trial flow entered. |
| No active costs anywhere | **Not verified** | Empty Run Services/GCS lists and displayed _Default 0B do not cover gated products, jobs, other resources, historical liabilities or all usage. No invoice/billing-ledger review. |
| Visible API use | **Verified, limited** | API dashboard Gemini for Google Cloud row reports20 requests/0 errors. Period/origin/cost not established; no inference was initiated by this gate. API enablement alone is not a charge. |
| Retained full staging eligibility | **Blocked** | SQL/Redis billing gates, registry activation gate, absent dedicated identity, VPC load failure and independent application/incident requirements. |

**Verified — official documentation:** linking Cloud Billing to this Firebase project automatically changes Spark to Blaze; they cannot be treated as independent harmless settings. Identity Platform upgrade is a separate product decision. [Firebase plan transitions](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans). No linkage or upgrade was performed.

## Cost position

**Not verified as an actual account quote:** Gate 2S's provisional 48h project-editing estimate approximately ₹1,166 (18% GST reserve included), operational proposal **₹1,600** (including uncertainty). See [quotation](../gate-2s/COST-QUOTATION.md). No new calculator quote/account price export, tax identity, contract discount or invoice reviewed here. Regional documentation support does not validate account-specific prices.

**Not verified:** actual seller/GSTIN treatment, currency SKUs, free allowance already consumed, credits, project quotas, Internet destination/volume, interzone traffic, recovery/PITR growth, retention, operator network path, build/scanning needs, monitoring policy and Firebase identity-tier/recovery quotas. Keep these qualified; reprice a changed configuration. No paid Nebius, solver, phone/SMS, production traffic or public hosting is included.

**Verified — service billing principles, not current resources:** Run request-based billing charges processing/start/shutdown rather than proving zero total project cost. [Run billing](https://docs.cloud.google.com/run/docs/configuring/billing-settings). SQL CPU/disk/backups and provisioned Redis, retained GCS objects/versions/soft-delete, images, secrets and extended log retention can continue after Run scales to zero. Gate 2S's approximate ₹540/day retained-core exposure is a planning scenario, **not a currently observed bill**. SQL compute stop still retains storage/backup liabilities; Redis has no scale-to-zero pause. No stop/delete operation is authorized here.

**Verified — documentation:** budget notifications are not a guaranteed total-cost cap; service-specific cap coverage cannot be assumed for this entire basket. [Budget documentation](https://docs.cloud.google.com/billing/docs/how-to/budgets). The ₹1,600 proposal is neither authorization nor guaranteed maximum. Credits and free allowances must not be used as an implicit billing approval.

## Owner decisions still required

**Blocked pending separate approval**, in sequence:

1. Resolve Gate 2R-I investigation/isolation decisions; original DB content remains unverified. No read/copy/restore/test of it is included.
2. Review partial Console inventory and missing policy/quota/network evidence. A further read-only review is distinct from pressing Enable or changing permissions; visibility failures are not bypass authorization.
3. Confirm named billing owner/operator, privately reviewed tax/payment/credit terms, exact billing-link action and its automatic Blaze consequence, bounded window, residual retention and shutdown responsibilities. **No billing action approved now.**
4. Separately scope dedicated SA creation/immutable identity, least-privilege IAM, API activation and new-only private infrastructure. Do not reuse the broad Firebase SDK principal as runtime.
5. Approve reviewed integration qualification, image/deployment and synthetic Firebase users/UID links/live F01–F07 actions only after all independent protected-startup, recovery and data-isolation gates pass. No account creation or real login granted by this review.

**Recommended immediate action:** owner review of this packet; no resource or payment action. If later choosing the 48h trial, return an exact scoped approval rather than an open-ended “proceed.” No automatic continuation to provisioning.

## Preservation

**Verified — actions performed:** read existing Gate 2S and incident Markdown; observed authorized Console metadata/aggregate status and public official docs; wrote only new gate-2t reports. No original DB/file/store fingerprints collected because those accesses were prohibited. Thus there is **no new byte-for-byte preservation comparison** and no claim the unresolved incident disappeared. No original CAD, results, users, logs/accounting content or fresh store inspected. Website/normal launchers were not touched or restarted.

**STOP after Gate 2T. Public launch remains BLOCKED.**
