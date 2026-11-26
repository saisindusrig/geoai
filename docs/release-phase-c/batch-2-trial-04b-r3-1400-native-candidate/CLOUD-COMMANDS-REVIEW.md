# Trial 04B r3 cloud commands — review only, never run from this packet

**No cloud authorization.** These commands are proposed for a later, separately approved run. They have not been executed. The proposed window is **31 October 2026 14:00–16:00 IST**. `cloud_admission_gate.py` permits a new create decision only from 14:00 through 14:15 IST after owner, packet, cost, offline-copy and external-ledger receipts pass. Recheck live cloud policy/identity immediately before each create and record each resource immediately afterward. Admission, quota, network, immutable image and gross cost are still open. The changed native probe requires independent genuine Linux Bash syntax evidence before owner admission; native Ubuntu function remains pending. If any gate is unresolved at 14:00 IST, this window expires. Never shift any deadline in place.

Run all `gcloud` commands from the operator workstation, never from the VM. Set `PROJECT=struvocivil-918c9`, `ZONE=asia-south1-a`, `REGION=asia-south1`, `VM=struvocivil-b2i-20261031-04b-r3-1400`, `DISK=${VM}-boot`, `IAP_RULE=${VM}-iap22`, `DENY_RULE=${VM}-deny-in`. `NETWORK`, `SUBNET` and `IMAGE` have **no admitted value**; obtain the exact existing network/subnet and an immutable Ubuntu 24.04 amd64 image name and numeric image ID through separate review. The code below is Bash for the future operator workstation; no shell in this candidate calls `gcloud`.

## Read-only preflight

```bash
PROJECT=struvocivil-918c9
ZONE=asia-south1-a
REGION=asia-south1
VM=struvocivil-b2i-20261031-04b-r3-1400
DISK="${VM}-boot"
IAP_RULE="${VM}-iap22"
DENY_RULE="${VM}-deny-in"
gcloud auth list --filter='status:ACTIVE' --format='value(account)'
gcloud compute regions describe "$REGION" --project="$PROJECT" --format=json
gcloud compute project-info describe --project="$PROJECT" --format=json
gcloud compute machine-types describe e2-standard-8 --zone="$ZONE" --project="$PROJECT" --format=json
gcloud compute disk-types describe pd-balanced --zone="$ZONE" --project="$PROJECT" --format=json
gcloud compute networks list --project="$PROJECT" --format=json
gcloud compute networks subnets list --regions="$REGION" --project="$PROJECT" --format=json
gcloud compute firewall-rules list --project="$PROJECT" --format=json
gcloud compute instances list --project="$PROJECT" --filter="name=$VM" --format=json
gcloud compute disks list --project="$PROJECT" --filter="name=$DISK" --format=json
gcloud compute firewall-rules describe "$IAP_RULE" --project="$PROJECT" --format=json
gcloud compute firewall-rules describe "$DENY_RULE" --project="$PROJECT" --format=json
```

The last two `describe` calls must return genuine NOT_FOUND before creation; authentication or transport errors are STOP. Also review hierarchical firewall policies, effective ingress priorities, IAP tunnel permission, OS Login IAM, billing status and API enablement through the account's read-only views. Require >=8 free regional vCPUs, one free VM slot and 100 GiB relevant disk quota **after current usage**; quota does not prove zone capacity. Inspect the chosen subnet and its route to IAP. Reject an existing non-IAP SSH allow that would supersede the target deny. Do not enable APIs, grant roles or alter firewall settings during readiness.

Before any future create command, use the account's current Billing SKUs or signed estimate to compute **gross INR before credits, including applicable taxes**, e2-standard-8 for 120 minutes, 100 GiB pd-balanced for 120 minutes, IAP/transfer/egress and any ancillary charge plus contingency. A public list price or exchange-rate estimate alone cannot confirm the ₹500 ceiling. Record the exact quote timestamp, SKU rates, FX and tax basis, projected gross and owner-approved cap outside the VM. STOP unless projected gross including contingency is <=₹500.

## Future create sequence, after separate owner approval only

The following shell variables must be filled from the admitted image and network ledger; these are deliberately unset in the packet. Verify `gcloud compute images describe "$IMAGE" --project=ubuntu-os-cloud --format=json` gives the admitted immutable name, numeric ID and x86_64 Ubuntu 24.04 image. Verify `gcloud compute networks subnets describe "$SUBNET" --region="$REGION" --project="$PROJECT" --format=json` binds the admitted `NETWORK`.

```bash
test -n "${NETWORK:?admitted network required}"
test -n "${SUBNET:?admitted subnet required}"
test -n "${IMAGE:?admitted immutable Ubuntu 24.04 image required}"
gcloud compute images describe "$IMAGE" --project=ubuntu-os-cloud --format=json
gcloud compute networks subnets describe "$SUBNET" --region="$REGION" --project="$PROJECT" --format=json
gcloud compute firewall-rules create "$DENY_RULE" --project="$PROJECT" --network="$NETWORK" --direction=INGRESS --action=DENY --rules=all --source-ranges=0.0.0.0/0 --target-tags="$VM" --priority=900
gcloud compute firewall-rules create "$IAP_RULE" --project="$PROJECT" --network="$NETWORK" --direction=INGRESS --action=ALLOW --rules=tcp:22 --source-ranges=35.235.240.0/20 --target-tags="$VM" --priority=800
gcloud compute instances create "$VM" --project="$PROJECT" --zone="$ZONE" --machine-type=e2-standard-8 --subnet="$SUBNET" --no-address --stack-type=IPV4_ONLY --no-service-account --no-scopes --tags="$VM" --metadata=enable-oslogin=TRUE,block-project-ssh-keys=TRUE --shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring --no-restart-on-failure --create-disk="name=$DISK,boot=yes,auto-delete=yes,image=$IMAGE,image-project=ubuntu-os-cloud,size=100GB,type=pd-balanced"
```

Before creating the VM, recheck time, cap, exact firewall effects, quota and IAP/OS Login readiness. Create no resource if the fixed start or cleanup budget is already too close. No `--termination-time` or automatic instance delete is claimed: this is manual-only and the operator alone must delete it. If a firewall creation or VM creation fails, record any successfully created exact resources and clean them using the same identity ledger; never retry by overwriting a partial run.

Immediately after EACH resource creation, run the matching `operator_ledger.py record` command as specified in `START-HERE.md` so that even partially created resources are bound. After final creation, verify the complete 4-resource ledger. In addition, immediately after creation, record `gcloud compute instances describe "$VM" --zone="$ZONE" --project="$PROJECT" --format=json`, `gcloud compute disks describe "$DISK" --zone="$ZONE" --project="$PROJECT" --format=json` and both exact firewall `describe` outputs outside the VM. Bind numeric IDs, self-links, creation timestamps, image ID, tag, network, disk autoDelete, absence of external IP/service account, operator and deadlines in the external ledger. Recheck effective firewall rules on the new VM and prove IAP SSH access before transferring any artifact. Any unexpected field is STOP and exact cleanup.

## Evidence export by 15:30 IST

On the future approved VM, after stopping the named trial units or on failure, collect the three exact owned evidence/control directories and exact journals. Keep credentials and unrelated files out of the archive. This staging archive is private and temporary:

```bash
sudo tar --acls --xattrs --numeric-owner -C /srv -czf /tmp/struvocivil-04b-r3-1400-evidence.tgz struvocivil-evidence-b2i-20261031-04b-r3-1400-bootstrap struvocivil-evidence-b2i-20261031-04b-r3-1400-apt struvocivil-control-b2i-20261031-04b-r3-1400
sudo chmod 0600 /tmp/struvocivil-04b-r3-1400-evidence.tgz
sudo chown "$(id -un)" /tmp/struvocivil-04b-r3-1400-evidence.tgz
sha256sum /tmp/struvocivil-04b-r3-1400-evidence.tgz
```

From the operator workstation, in a private local evidence directory, copy over IAP and verify against the VM-reported digest. The output directory and expected digest must be recorded in the external ledger before download. A failed copy/hash is not an excuse to extend deletion deadlines:

```bash
gcloud compute scp --project="$PROJECT" --zone="$ZONE" --tunnel-through-iap "$VM:/tmp/struvocivil-04b-r3-1400-evidence.tgz" "./struvocivil-04b-r3-1400-evidence.tgz"
sha256sum ./struvocivil-04b-r3-1400-evidence.tgz
```

## Manual exact-resource cleanup

At **15:45 IST** start cleanup; by **15:55 IST** manually delete the VM; by **16:00 IST** verify VM, disk and both rules genuinely absent. Immediately before EACH individual deletion, run `operator_ledger.py guard-delete KIND` with the exact ledger and require PASS, then re-describe all four resources and compare **project, zone/network, names, numeric IDs, self-links, creation timestamps, tag and disk attachment** with the immutable external ledger. Do not run delete on a mismatch, a failed describe, an inherited name, or a guessed ID. The commands below are authorized only after that comparison; `--quiet` suppresses prompts, not the identity gate.

```bash
gcloud compute instances describe "$VM" --zone="$ZONE" --project="$PROJECT" --format=json
gcloud compute disks describe "$DISK" --zone="$ZONE" --project="$PROJECT" --format=json
gcloud compute firewall-rules describe "$IAP_RULE" --project="$PROJECT" --format=json
gcloud compute firewall-rules describe "$DENY_RULE" --project="$PROJECT" --format=json
gcloud compute instances delete "$VM" --zone="$ZONE" --project="$PROJECT" --delete-disks=boot --quiet
gcloud compute firewall-rules delete "$IAP_RULE" --project="$PROJECT" --quiet
gcloud compute firewall-rules delete "$DENY_RULE" --project="$PROJECT" --quiet
```

Re-describe the exact VM, disk and rules. Require four explicit NOT_FOUND results; permission/transport errors are not proof of absence. If the boot disk survives, recheck its recorded numeric ID/self-link/creation timestamp and detachment before `gcloud compute disks delete "$DISK" --zone="$ZONE" --project="$PROJECT" --quiet`. Preserve all command stdout/stderr, exits and cleanup receipts outside the VM. Never use name filters or wildcards as a deletion target.

## Sources for command syntax

- [Compute instance creation](https://docs.cloud.google.com/sdk/gcloud/reference/compute/instances/create)
- [VPC firewall creation](https://docs.cloud.google.com/sdk/gcloud/reference/compute/firewall-rules/create)
- [IAP TCP forwarding source range and access](https://docs.cloud.google.com/iap/docs/using-tcp-forwarding)
- [Regional and project quota checks](https://docs.cloud.google.com/compute/quotas-limits)
- [IAP SCP](https://docs.cloud.google.com/sdk/gcloud/reference/compute/scp)
- [Instance deletion](https://docs.cloud.google.com/sdk/gcloud/reference/compute/instances/delete)

**Important: historical review-only examples.** Never run the raw create/delete commands as an unguarded sequence; follow the preflight, external ledger and separate approval gates in `START-HERE.md`. Actual Ubuntu runtime staging/transfer still needs independent evidence.
