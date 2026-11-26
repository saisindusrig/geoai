# Gate 2R — private GCS readiness

24 October 2026. **Prepared SDK boundary; no live client, bucket, upload or download.** Installed official google-cloud-storage 3.17.1 reused without installation. Current S3/local development behavior remains intact.

## Code and explicit gate

`backend/app/services/private_gcs.py` defines owner-scoped PrivateGCS using an explicitly supplied official-SDK client and trusted backend authorization callback. Tests inject synthetic clients or an official client with explicit AnonymousCredentials solely for local shape inspection. This dependency injection is not a browser-controlled API or an authorized anonymous cloud credential.

`runtime_store()` always goes through Gate 2P's independent qualification guard and remains blocked. No generic ADC/credential discovery or key-file factory exists. Gate 2Q's Firebase identitytoolkit-scoped credential is not silently reused for object storage; a separately reviewed storage-scoped managed credential/IAM bridge is outstanding. No production qualified flag was added.

The old `storage.save_file(key,data,type)` lacks authenticated DB/user context and now refuses protected publication before path or SDK access. `/files/...` still checks existing owner authorization first, then refuses protected local download with sanitized 503. Cross-owner denial remains 404. No ambiguous URL-to-bucket bridge, new public upload route or insecure local fallback was introduced. Authorized read/write route wiring with saved generation/hash metadata and transactional publication is still pending.

## Prepared object controls

- Require explicit exact project `struvocivil-918c9`, fresh namespace and named private bucket. Each operation validates a bounded `projects/<exact project ID>/...` key, rejects traversal/encoding/backslashes/query/alternate streams and calls the existing server-side project owner check **before any bucket/object I/O**. User ID comes from the authenticated backend, never browser claims.
- Reload bucket policy per operation using bounded timeout/no retry; require exact bucket name, Mumbai location, uniform bucket-level access true and public-access prevention **enforced**. Missing/unsafe bucket/policy refuses service. No bucket creation, IAM mutation, ACL change or inherited-public-prevention assumption.
- No object-listing, deletion, public/signed URL or overwrite methods. Runtime should not receive storage.objects.list/delete/IAM/bucket-admin authority. Not having a list method is one API property; actual cloud IAM must independently deny listing.
- Write bounded bytes (16 MiB) as application/octet-stream using generation-match **0** (create only), CRC32C and SHA-256 metadata. User MIME never enables active browser content. Return a backend-relative file reference plus confirmed generation/hash only after SDK acknowledgment. No automatic retry or compensating delete after uncertain publication.
- Read requires an exact saved generation and SHA-256, bounded object size, generation-match precondition and byte-count/hash verification. Those values must eventually be loaded from server-authorized saved metadata; browser-provided hash alone is not evidence of an authoritative result. Bytes return to an authorized backend response, not a reusable public capability.

Existing parser/type/import limits, CAD provenance, revision/result/method/load-case freshness and approval mechanisms must remain at callers. This object boundary does not parse CAD, authenticate engineering calculations or authorize imports merely because a project is owned. The generic class is not yet wired to all existing upload/drawing/result writers; **protected file operations stay unavailable** until complete context-preserving integration and transaction review.

## Required IAM and qualification

Proposed runtime bucket-scoped custom role: storage.buckets.get, storage.objects.get and storage.objects.create only, constrained to the new bucket/prefix where supported. Exact multipart/checksum SDK permission needs must be tested; do not add broad Storage Admin to resolve an error. Bucket-policy operator separately controls uniform access, public prevention, retention, IAM, logging and rollback. Runtime must have no public ACL/IAM, bucket creation/update/delete, object listing/deletion, HMAC/key creation or private-key signing grant. [Official IAM permissions](https://docs.cloud.google.com/storage/docs/access-control/iam-roles), [uniform access](https://docs.cloud.google.com/storage/docs/uniform-bucket-level-access), [public access prevention](https://docs.cloud.google.com/storage/docs/public-access-prevention).

Bucket metadata flags do not prove runtime least privilege, organization policy, all IAM bindings, real account/revocation isolation or Indian residency for all Firebase/Google processing. These require separately approved actual-service checks. The current SDK injection path assumes a trusted explicit client; no application runtime can construct it until the keyless storage bridge is qualified.

Before admission: implement server-owned object receipt persistence/outbox, exact saved-generation/hash resolution, authorized streaming/download audit, idempotent conflict handling and orphan reconciliation after DB/object split failures. Keep create-only objects; never overwrite original results. Approve object version/soft-delete retention and coherent SQL/object restore tests. Existing seven-day S3 signed URLs are not carried into this GCS plan. No success claim from a bucket HEAD or mocked IAM flag.
