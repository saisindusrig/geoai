"""R4 v2 launch registry. Unit workers register and wait before doing qualification work.

No registration, systemd query, workload or filesystem action occurs on import.
The future launcher must arm/verify the cutoff timer first, then start BOTH
transient workers, seal their fragments, and release them only after validation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
if __name__ == "__main__" and sys.flags.isolated:
    _source = Path(__file__).absolute()
    _file, _parent = _source.lstat(), _source.parent.lstat()
    if (not stat.S_ISREG(_file.st_mode) or _file.st_uid != 0 or
            stat.S_IMODE(_file.st_mode) != 0o600 or
            not stat.S_ISDIR(_parent.st_mode) or _parent.st_uid != 0 or
            stat.S_IMODE(_parent.st_mode) != 0o700):
        raise RuntimeError("untrusted isolated Python source directory")
    sys.path.insert(0, str(_source.parent))

import cutoff_helper_v4 as cutoff
import timer_binding_v1 as timer_binding


def need(value, message):
    cutoff.need(value, message)


def private_dir(path: Path) -> None:
    info = path.lstat()
    need(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and
         stat.S_IMODE(info.st_mode) == 0o700, "registry directory must be root-owned 0700")


def process_start_ticks(stat_line: str) -> int:
    # The comm field may itself contain spaces and closing parentheses.
    need(") " in stat_line, "malformed /proc stat")
    fields = stat_line.rsplit(") ", 1)[1].split()
    need(len(fields) > 19 and fields[19].isdigit(), "missing process start ticks")
    return int(fields[19])


def fragment(config: dict, unit_name: str, observed: dict) -> dict:
    run = config["run"]
    need(unit_name in (run + "-acl.service", run + "-prep.service"), "unexpected unit")
    need(isinstance(observed, dict) and set(observed) ==
         {"boot_id", "unit", "invocation_id", "cgroup", "pid", "start_ticks", "captured_epoch"},
         "incomplete launch observation")
    need(observed["boot_id"] == config["boot_id"] and observed["unit"] == unit_name
         and observed["cgroup"] == "/system.slice/" + unit_name
         and isinstance(observed["invocation_id"], str)
         and re.fullmatch(r"[0-9a-f]{32}", observed["invocation_id"]),
         "launch identity mismatch")
    need(type(observed["pid"]) is int and observed["pid"] > 1
         and type(observed["start_ticks"]) is int and observed["start_ticks"] > 0,
         "invalid observed PID/start ticks")
    deadline = cutoff.utc_epoch(config["work_stop_utc"])
    need(type(observed["captured_epoch"]) in (int, float)
         and observed["captured_epoch"] < deadline - 60, "registration too late")
    return {"schema": 1, "run": run, "boot_id": config["boot_id"],
            "schedule_sha256": config["schedule_sha256"], "unit": unit_name,
            "invocation_id": observed["invocation_id"], "cgroup": observed["cgroup"],
            "pid": observed["pid"], "start_ticks": observed["start_ticks"],
            "captured_epoch": observed["captured_epoch"]}


def seal(config: dict, fragments: dict, live_units: dict, boot_id: str, now: float) -> dict:
    need(boot_id == config["boot_id"] and now < cutoff.utc_epoch(config["work_stop_utc"]) - 60,
         "boot/deadline changed before registry seal")
    units = (config["run"] + "-acl.service", config["run"] + "-prep.service")
    need(isinstance(fragments, dict) and set(fragments) == set(units)
         and isinstance(live_units, dict) and set(live_units) == set(units),
         "missing unit registration")
    records = {}
    pids = set()
    for name in units:
        row = fragments[name]
        need(row == fragment(config, name, {
            "boot_id": row.get("boot_id"), "unit": row.get("unit"),
            "invocation_id": row.get("invocation_id"), "cgroup": row.get("cgroup"),
            "pid": row.get("pid"), "start_ticks": row.get("start_ticks"),
            "captured_epoch": row.get("captured_epoch")}), "fragment fields/binding mismatch")
        need(row["pid"] not in pids, "duplicate registered PID")
        pids.add(row["pid"])
        systemd = live_units[name]
        need(systemd == {"Id": name, "LoadState": "loaded", "ActiveState": "active",
                          "MainPID": row["pid"], "ControlGroup": row["cgroup"],
                          "InvocationID": row["invocation_id"]},
             "live systemd identity differs before release")
        records[name] = {"invocation_id": row["invocation_id"], "cgroup": row["cgroup"],
                         "pids": [{"pid": row["pid"], "start_ticks": row["start_ticks"]}]}
    result = {"schema": 2, "run": config["run"], "boot_id": boot_id,
              "schedule_sha256": config["schedule_sha256"], "units": records}
    cutoff.validate(config, result)
    return result


def verify_armed(config: dict, binding: dict, directory: Path) -> None:
    private_dir(directory)
    path = directory / "timer-armed.json"
    cutoff.private_regular(path)
    receipt = cutoff.pinned_json(path, hashlib.sha256(path.read_bytes()).hexdigest())
    timer_binding.validate_arm_receipt(
        binding, config, receipt, Path(__file__).with_name("cutoff_helper_v4.py").read_bytes())
    timer_binding.read_live(
        binding, config, Path(__file__).with_name("cutoff_helper_v4.py").read_bytes())


def capture_linux(config: dict, binding: dict, unit_name: str, directory: Path) -> dict:
    need(sys.platform == "linux" and os.geteuid() == 0, "requires disposable Linux root")
    verify_armed(config, binding, directory)
    pid = os.getpid()
    boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    invocation = os.environ.get("INVOCATION_ID", "")
    cgroups = [line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
               if line.startswith("0::")]
    need(len(cgroups) == 1, "missing process cgroup")
    observed = {"boot_id": boot_id, "unit": unit_name, "invocation_id": invocation,
                "cgroup": cgroups[0], "pid": pid,
                "start_ticks": process_start_ticks(Path("/proc/self/stat").read_text()),
                "captured_epoch": time.time()}
    row = fragment(config, unit_name, observed)
    live = cutoff.LinuxAdapter().unit(unit_name)
    cutoff.checked_unit(live, unit_name,
                        {"invocation_id": row["invocation_id"], "cgroup": row["cgroup"]})
    need(live["MainPID"] == pid, "worker is not actual unit MainPID")
    return row


def write_fragment(directory: Path, row: dict) -> str:
    private_dir(directory)
    return cutoff.durable_receipt(directory / (row["unit"] + ".fragment.json"), row)


def read_fragment(directory: Path, unit: str) -> dict:
    private_dir(directory)
    path = directory / (unit + ".fragment.json")
    cutoff.private_regular(path)
    raw = cutoff.pinned_json(path, hashlib.sha256(path.read_bytes()).hexdigest())
    return raw


def seal_linux(config: dict, binding: dict, directory: Path) -> dict:
    """External coordinator only. Requires timer arm receipt before calling this."""
    private_dir(directory)
    verify_armed(config, binding, directory)
    adapter = cutoff.LinuxAdapter()
    units = (config["run"] + "-acl.service", config["run"] + "-prep.service")
    rows = {name: read_fragment(directory, name) for name in units}
    states = {name: adapter.unit(name) for name in units}
    result = seal(config, rows, states, adapter.boot_id(), adapter.now())
    cgroups=[line.split(":",2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
             if line.startswith("0::")]
    need(len(cgroups)==1, "controller cgroup unavailable")
    marker="/srv/struvocivil-approved-"+config["run"]+"/trial_coordinator_v1.py"
    cmdline=Path("/proc/self/cmdline").read_bytes().replace(b"\0",b" ").decode("utf-8","replace")
    need(marker in cmdline,"sealing process is not approved coordinator")
    result["controller"]={"pid":os.getpid(),
        "start_ticks":process_start_ticks(Path("/proc/self/stat").read_text()),
        "cgroup":cgroups[0],"cmd_marker":marker}
    cutoff.validate(config,result)
    registry_path = directory / "launch-registry.json"
    digest = cutoff.durable_receipt(registry_path, result)
    # Sidecar is exclusive and fsynced. No workload is released by sealing.
    cutoff.durable_receipt(directory / "launch-registry.sha256", {"sha256": digest})
    return result


def release_unit(config: dict, binding: dict, directory: Path, unit_name: str,
                 prerequisite_receipt: dict | None, dummy_only: bool = False) -> str:
    """Coordinator releases ACL first, then prep after ACL functional readiness."""
    verify_armed(config, binding, directory)
    need(unit_name in (config["run"] + "-acl.service", config["run"] + "-prep.service"),
         "unapproved release unit")
    if unit_name.endswith("-prep.service"):
        if dummy_only:
            need(isinstance(prerequisite_receipt, dict) and
                 prerequisite_receipt == {"status":"DUMMY_ACL_READY_NOT_QUALIFIED",
                   "schedule_sha256":config["schedule_sha256"],
                   "boot_id":config["boot_id"],"dummy_workload":True},
                 "dummy ACL control receipt missing")
        else:
            need(isinstance(prerequisite_receipt, dict) and
                 set(prerequisite_receipt) == {"status", "schedule_sha256", "boot_id", "packages_sha256"} and
                 prerequisite_receipt["status"] == "BOOTSTRAP_NATIVE_FUNCTIONAL_READY" and
                 prerequisite_receipt["schedule_sha256"] == config["schedule_sha256"] and
                 prerequisite_receipt["boot_id"] == config["boot_id"] and
                 isinstance(prerequisite_receipt["packages_sha256"], str) and
                 re.fullmatch(r"[0-9a-f]{64}", prerequisite_receipt["packages_sha256"]),
                 "ACL functional readiness missing before prep release")
    for path in (directory / "launch-registry.sha256", directory / "launch-registry.json"):
        cutoff.private_regular(path)
    sidecar = json.loads((directory / "launch-registry.sha256").read_text())
    digest = sidecar.get("sha256", "")
    registry = cutoff.pinned_json(directory / "launch-registry.json", digest)
    cutoff.validate(config, registry)
    return cutoff.durable_receipt(directory / ("release-" + unit_name + ".json"),
        {"registry_sha256": digest, "run": config["run"],
         "schedule_sha256": config["schedule_sha256"], "unit": unit_name})


def wait_for_release(config: dict, unit_name: str, row: dict, directory: Path,
                     process_identity, now=time.time, sleep=time.sleep) -> dict:
    private_dir(directory)
    deadline = cutoff.utc_epoch(config["work_stop_utc"]) - 60
    while now() < deadline:
        release = directory / ("release-" + unit_name + ".json")
        if release.exists():
            for path in (release, directory / "launch-registry.sha256",
                         directory / "launch-registry.json"):
                cutoff.private_regular(path)
            sidecar = json.loads((directory / "launch-registry.sha256").read_text())
            digest = sidecar.get("sha256", "")
            need(re.fullmatch(r"[0-9a-f]{64}", digest) is not None, "invalid registry sidecar")
            registry = cutoff.pinned_json(directory / "launch-registry.json", digest)
            ticket = cutoff.pinned_json(release, hashlib.sha256(release.read_bytes()).hexdigest())
            need(ticket == {"registry_sha256": digest, "run": config["run"],
                            "schedule_sha256": config["schedule_sha256"],
                            "unit": unit_name}, "release mismatch")
            cutoff.validate(config, registry)
            expected = registry["units"][unit_name]
            need(expected["pids"] == [{"pid": row["pid"], "start_ticks": row["start_ticks"]}]
                 and expected["invocation_id"] == row["invocation_id"]
                 and expected["cgroup"] == row["cgroup"], "release does not name worker")
            need(process_identity() == (row["pid"], row["start_ticks"]),
                 "worker PID reused before release")
            return registry
        sleep(0.1)
    raise cutoff.CutoffFailure("registry release deadline exceeded")


def worker(config: dict, binding: dict, unit_name: str, directory: Path,
           workload_argv: list[str], approved_argv_sha256: str) -> None:
    """First process in each transient unit. Call only with SHA-pinned argv."""
    need(isinstance(workload_argv, list) and workload_argv and
         all(isinstance(x, str) and x for x in workload_argv)
         and (workload_argv[0].startswith("/srv/") or
              (workload_argv[:3] == ["/usr/bin/python3", "-I", "-B"]
               and len(workload_argv) >= 4 and workload_argv[3].startswith("/srv/")))
         and not any("\x00" in x for x in workload_argv),
         "untrusted workload argv")
    argv_bytes = (json.dumps(workload_argv, separators=(",", ":")) + "\n").encode()
    need(hashlib.sha256(argv_bytes).hexdigest() == approved_argv_sha256,
         "workload argv differs from approved pin")
    row = capture_linux(config, binding, unit_name, directory)
    write_fragment(directory, row)
    wait_for_release(config, unit_name, row, directory,
                     lambda: (os.getpid(), process_start_ticks(Path("/proc/self/stat").read_text())))
    verify_armed(config, binding, directory)
    need(time.time() < cutoff.utc_epoch(config["work_stop_utc"]) - 60,
         "workload release too late")
    os.execv(workload_argv[0], workload_argv)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("worker", "seal", "release"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--config-sha256", required=True)
    parser.add_argument("--binding", type=Path, required=True)
    parser.add_argument("--binding-sha256", required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--unit")
    parser.add_argument("--workload-json", type=Path)
    parser.add_argument("--workload-sha256")
    parser.add_argument("--prerequisite", type=Path)
    parser.add_argument("--prerequisite-sha256")
    args = parser.parse_args()
    need(sys.platform == "linux" and os.geteuid() == 0, "requires disposable Linux root")
    private_dir(args.directory)
    need(args.config.parent == args.directory and args.binding.parent == args.directory,
         "admission files outside private directory")
    for path in (args.config, args.binding):
        cutoff.private_regular(path)
    config = cutoff.pinned_json(args.config, args.config_sha256)
    binding = cutoff.pinned_json(args.binding, args.binding_sha256)
    timer_binding.validate(binding, config,
                           Path(__file__).with_name("cutoff_helper_v4.py").read_bytes())
    if args.mode == "seal":
        need(not args.unit and not args.workload_json and not args.workload_sha256 and
             not args.prerequisite and not args.prerequisite_sha256,
             "seal command has worker arguments")
        seal_linux(config, binding, args.directory)
    elif args.mode == "release":
        need(args.unit and not args.workload_json and not args.workload_sha256,
             "release command has invalid arguments")
        prerequisite = None
        if args.unit == config["run"] + "-prep.service":
            need(args.prerequisite and args.prerequisite_sha256 and
                 args.prerequisite == args.directory / "bootstrap-ready.json",
                 "prep prerequisite missing/outside private directory")
            cutoff.private_regular(args.prerequisite)
            prerequisite = cutoff.pinned_json(args.prerequisite, args.prerequisite_sha256)
        else:
            need(not args.prerequisite and not args.prerequisite_sha256,
                 "unexpected ACL prerequisite")
        release_unit(config, binding, args.directory, args.unit, prerequisite)
    else:
        need(args.unit and args.workload_json and args.workload_sha256 and
             args.workload_json.parent == args.directory and
             not args.prerequisite and not args.prerequisite_sha256,
             "worker admission input missing")
        cutoff.private_regular(args.workload_json)
        argv = cutoff.pinned_json(args.workload_json, args.workload_sha256)
        worker(config, binding, args.unit, args.directory, argv, args.workload_sha256)


if __name__ == "__main__":
    main()
