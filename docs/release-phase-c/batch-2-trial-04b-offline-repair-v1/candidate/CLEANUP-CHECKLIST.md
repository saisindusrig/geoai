# Future sole-operator cleanup checklist

**No schedule or resource identity is admitted here.** The 30 October VM, boot disk and two firewall rules were reported absent by the external operator ledger at 11:51:09 IST. Do not recreate, delete or re-query them as part of this local repair.

For a separately authorized future run, record its unique project, zone, network, VM, 100-GB boot disk, IAP TCP/22 allow and ingress deny identities in an external private ledger **immediately after each successful create**. Record numeric IDs, self-links, creation timestamps, target tag, disk attachment and autoDelete, and the fixed manual deletion/absence deadlines. If any create partially fails, record what exists and proceed directly to guarded cleanup; never retry by name.

At the cleanup deadline, inspect the exact ledger and live descriptions. A deletion is allowed only when project, location, name, numeric ID, self-link, creation timestamp, tag, network and attachment all match. Delete only that VM, then each of the two exact rules. If the boot disk remains, require its original numeric identity and confirmed detachment before separate deletion. The single operator must verify four independent API NOT_FOUND results for VM, disk, IAP allow rule and ingress deny rule. A permission error, timeout or transport failure is **UNKNOWN**, never absence. Preserve each command, exit and receipt outside the VM.

If terminal access fails, use the external ledger and read-only `operator_step.py resume-assessment`; no resumed installation or blind cleanup command is authorized. The in-VM timer stops work cgroups only and cannot stop cloud billing. Missing evidence does not extend deadlines. If cleanup cannot be proven, escalate the exact resource identities and keep the incident open.
