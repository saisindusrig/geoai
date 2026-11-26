"""Review-only R4 v2 cutoff helper. Historical R3 timer is not wired to this file.

The caller must provide a SHA-pinned future schedule and a launch-time registry
sealed before either transient service does work. No action occurs on import.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
if __name__ == "__main__" and sys.flags.isolated:
    _source = Path(__file__).absolute()
    _file, _parent = _source.lstat(), _source.parent.lstat()
    if (not stat.S_ISREG(_file.st_mode) or _file.st_uid != 0 or
            stat.S_IMODE(_file.st_mode) != 0o600 or
            not stat.S_ISDIR(_parent.st_mode) or _parent.st_uid != 0 or
            stat.S_IMODE(_parent.st_mode) != 0o700):
        raise RuntimeError("untrusted isolated Python source directory")
    sys.path.insert(0, str(_source.parent))
import systemd_show_v1 as codec


class CutoffFailure(RuntimeError):
    pass


def need(condition: bool, message: str) -> None:
    if not condition:
        raise CutoffFailure(message)


def utc_epoch(value: str) -> int:
    need(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value),
         "invalid absolute UTC timestamp")
    return int(dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
               .replace(tzinfo=dt.timezone.utc).timestamp())


def validate(config: dict, registry: dict) -> tuple[int, int, tuple[str, str]]:
    need(set(config) == {"schema", "run", "boot_id", "schedule_sha256", "work_stop_utc",
                         "max_late_seconds", "finish_by_utc"}
         and config["schema"] == 2 and isinstance(config["schedule_sha256"], str)
         and re.fullmatch(r"[0-9a-f]{64}", config["schedule_sha256"]), "cutoff config fields mismatch")
    run = config["run"]
    need(isinstance(run, str) and re.fullmatch(r"struvocivil-b2i-[a-z0-9-]{10,70}", run)
         and run != "struvocivil-b2i-20261031-04b-r3-1400", "invalid/reused run identity")
    boot = config["boot_id"]
    need(isinstance(boot, str) and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot),
         "invalid boot identity")
    deadline, finish = utc_epoch(config["work_stop_utc"]), utc_epoch(config["finish_by_utc"])
    late = config["max_late_seconds"]
    need(type(late) is int and 0 <= late <= 5 and 1 <= finish - deadline <= 60,
         "unbounded cutoff deadline")
    units = (run + "-acl.service", run + "-prep.service")
    need(set(registry) in ({"schema", "run", "boot_id", "schedule_sha256", "units"},
                           {"schema", "run", "boot_id", "schedule_sha256", "units", "controller"})
         and registry["schema"] == 2 and registry["schedule_sha256"] == config["schedule_sha256"]
         and registry["run"] == run and registry["boot_id"] == boot
         and isinstance(registry["units"], dict) and set(registry["units"]) == set(units),
         "missing/mismatched launch registry")
    if "controller" in registry:
        control=registry["controller"]
        need(isinstance(control,dict) and set(control)=={"pid","start_ticks","cgroup","cmd_marker"}
             and type(control["pid"]) is int and control["pid"]>1
             and type(control["start_ticks"]) is int and control["start_ticks"]>0
             and isinstance(control["cgroup"],str) and control["cgroup"].startswith("/")
             and control["cmd_marker"]=="/srv/struvocivil-approved-"+run+"/trial_coordinator_v1.py",
             "invalid controller exemption identity")
    for name in units:
        row = registry["units"][name]
        need(set(row) == {"invocation_id", "cgroup", "pids"}, "registry unit fields mismatch")
        need(isinstance(row["invocation_id"], str)
             and re.fullmatch(r"[0-9a-f]{32}", row["invocation_id"]), "missing invocation identity")
        need(row["cgroup"] == "/system.slice/" + name, "untrusted registered cgroup")
        need(isinstance(row["pids"], list) and len(row["pids"]) > 0,
             "missing registered process evidence")
        seen = set()
        for proc in row["pids"]:
            need(isinstance(proc, dict) and set(proc) == {"pid", "start_ticks"}
                 and type(proc["pid"]) is int and proc["pid"] > 1
                 and type(proc["start_ticks"]) is int and proc["start_ticks"] > 0
                 and proc["pid"] not in seen, "invalid/duplicate process registration")
            seen.add(proc["pid"])
    return deadline, finish, units


def checked_unit(row: dict, name: str, registration: dict) -> None:
    required = {"Id", "LoadState", "ActiveState", "MainPID", "ControlGroup", "InvocationID"}
    need(isinstance(row, dict) and set(row) == required and row["Id"] == name,
         "unavailable/wrong systemd unit identity")
    need(row["LoadState"] in ("loaded", "not-found")
         and row["ActiveState"] in ("active", "inactive")
         and isinstance(row["MainPID"], int) and row["MainPID"] >= 0,
         "unavailable/ambiguous systemd state")
    if row["LoadState"] == "not-found":
        need(row["ActiveState"] == "inactive" and row["MainPID"] == 0
             and row["ControlGroup"] == "" and row["InvocationID"] == "",
             "unloaded unit has active identity")
    elif row["ActiveState"] == "active":
        need(row["MainPID"] > 0 and row["ControlGroup"] == registration["cgroup"]
             and row["InvocationID"] == registration["invocation_id"],
             "active unit differs from launch registry")
    else:
        need(row["MainPID"] == 0 and row["ControlGroup"] in ("", registration["cgroup"])
             and row["InvocationID"] in ("", registration["invocation_id"]),
             "inactive unit differs from launch registry")


def execute(config: dict, registry: dict, adapter, persist) -> dict:
    """Run and durably persist PASS/FAIL evidence. Adapter is injectable for local tests."""
    receipt = {"schema": 2, "status": "FAIL", "run": config.get("run") if isinstance(config, dict) else None,
               "boot_id":config.get("boot_id") if isinstance(config,dict) else None,
               "schedule_sha256":config.get("schedule_sha256") if isinstance(config,dict) else None,
               "pre": {},
               "stops": {}, "post": {}, "cgroups": {}, "process_check": {}}
    failure = None
    try:
        deadline, finish, units = validate(config, registry)
        need(adapter.boot_id() == config["boot_id"], "boot changed since launch registration")
        fired = adapter.now()
        receipt["fired_utc_epoch"] = fired
        need(deadline <= fired <= deadline + config["max_late_seconds"],
             "cutoff fired outside absolute deadline")
        stop_failures = []
        for name in units:
            row = adapter.unit(name)
            checked_unit(row, name, registry["units"][name])
            receipt["pre"][name] = row
            if row["LoadState"] == "loaded" and row["ActiveState"] == "active":
                outcome = adapter.stop(name)
                need(isinstance(outcome, dict) and set(outcome) == {"returncode", "stdout", "stderr"},
                     "missing stop diagnostics")
                receipt["stops"][name] = outcome
                if outcome["returncode"] != 0:
                    stop_failures.append(name)
            else:
                receipt["stops"][name] = "NO_ACTIVE_UNIT"
        need(not stop_failures, "systemd stop failed: " + ",".join(stop_failures))
        for name in units:
            row = adapter.unit(name)
            checked_unit(row, name, registry["units"][name])
            receipt["post"][name] = row
            need(row["ActiveState"] == "inactive" and row["MainPID"] == 0,
                 "unit still active after cutoff: " + name)
            cg = adapter.cgroup(registry["units"][name]["cgroup"])
            need(isinstance(cg, dict) and set(cg) == {"exists", "pids"}
                 and type(cg["exists"]) is bool and isinstance(cg["pids"], list)
                 and all(type(pid) is int and pid > 0 for pid in cg["pids"]),
                 "cgroup evidence unavailable")
            receipt["cgroups"][name] = cg
            need(not cg["pids"], "surviving cgroup process: " + name)
        processes = adapter.processes()
        need(isinstance(processes, list), "process table unavailable")
        registered = {p["pid"]: p["start_ticks"] for name in units
                      for p in registry["units"][name]["pids"]}
        need(len(registered) == sum(len(registry["units"][name]["pids"]) for name in units),
             "duplicate PID across registered units")
        cgroups = tuple(registry["units"][name]["cgroup"] for name in units)
        controller=registry.get("controller")
        if controller:
            need(controller["pid"] not in registered and
                 not any(controller["cgroup"]==cg or
                         controller["cgroup"].startswith(cg+"/") for cg in cgroups),
                 "controller exemption overlaps registered workload")
        survivors = []
        for proc in processes:
            need(isinstance(proc, dict) and set(proc) == {"pid", "start_ticks", "cmdline", "cgroup"}
                 and type(proc["pid"]) is int and type(proc["start_ticks"]) is int
                 and isinstance(proc["cmdline"], str) and isinstance(proc["cgroup"], str),
                 "malformed process evidence")
            if proc["pid"] in registered and proc["start_ticks"] != registered[proc["pid"]]:
                raise CutoffFailure("registered PID reused before cutoff")
            if controller and proc["pid"]==controller["pid"]:
                need(proc["start_ticks"]==controller["start_ticks"] and
                     proc["cgroup"]==controller["cgroup"] and
                     controller["cmd_marker"] in proc["cmdline"] and
                     not any(proc["cgroup"]==cg or proc["cgroup"].startswith(cg+"/")
                             for cg in cgroups),
                     "controller PID reused or changed before cutoff")
                continue
            if proc["pid"] in registered or config["run"] in proc["cmdline"] or any(
                    proc["cgroup"] == cg or proc["cgroup"].startswith(cg + "/") for cg in cgroups):
                survivors.append(proc["pid"])
        receipt["process_check"] = {"scanned": len(processes), "survivors": survivors,
                                    "registered": len(registered)}
        need(not survivors, "surviving registered/run process")
        finished = adapter.now()
        receipt["finished_utc_epoch"] = finished
        need(finished <= finish, "cutoff verification exceeded absolute finish deadline")
        receipt["status"] = "CUTOFF_QUIESCENCE_PASS"
    except Exception as exc:
        failure = CutoffFailure(str(exc))
        receipt["error"] = str(exc)
    acknowledgement = persist(receipt)
    need(isinstance(acknowledgement, str) and re.fullmatch(r"[0-9a-f]{64}", acknowledgement),
         "durable cutoff receipt not acknowledged")
    receipt["receipt_sha256"] = acknowledgement
    if failure is not None:
        raise failure
    return receipt


class LinuxAdapter:
    """Read systemd, cgroup v2 and /proc directly; command execution uses no shell."""

    def __init__(self):
        need(sys.platform == "linux" and os.geteuid() == 0, "requires disposable Linux root")

    def now(self):
        return dt.datetime.now(dt.timezone.utc).timestamp()

    def boot_id(self):
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()

    def unit(self, name):
        fields = ("Id", "LoadState", "ActiveState", "MainPID", "ControlGroup", "InvocationID")
        result = subprocess.run(["/usr/bin/systemctl", "show", name, "--no-pager",
                                 *["--property=" + f for f in fields]], capture_output=True,
                                text=True, timeout=10, check=True,
                                env={"PATH":"/usr/bin:/bin", "LC_ALL":"C"})
        need(not result.stderr.strip(), "systemctl show diagnostics present")
        data = codec.properties(result.stdout, fields)
        try:
            data["MainPID"] = int(data["MainPID"])
        except ValueError as exc:
            raise CutoffFailure("invalid MainPID") from exc
        return data

    def stop(self, name):
        result = subprocess.run(["/usr/bin/systemctl", "stop", name], capture_output=True,
                                text=True, timeout=20, check=False)
        return {"returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr}

    def cgroup(self, name):
        root = Path("/sys/fs/cgroup") / name.lstrip("/")
        if not root.exists():
            return {"exists": False, "pids": []}
        need(root.is_dir() and not root.is_symlink(), "untrusted cgroup path")
        pids = set()
        visited = 0
        for directory, dirs, files in os.walk(root, followlinks=False):
            visited += 1
            need(not any((Path(directory) / entry).is_symlink() for entry in dirs + files),
                 "linked cgroup member")
            path = Path(directory) / "cgroup.procs"
            need(path.is_file(), "missing cgroup.procs")
            pids.update(int(value) for value in path.read_text().split())
        need(visited > 0, "cgroup disappeared during inspection")
        return {"exists": True, "pids": sorted(pids)}

    def processes(self):
        result = []
        for path in Path("/proc").iterdir():
            if not path.name.isdigit():
                continue
            pid = int(path.name)
            if pid == os.getpid():  # The helper's own argv necessarily contains the run ID.
                continue
            try:
                stat_text = (path / "stat").read_text()
                start = int(stat_text.rsplit(")", 1)[1].split()[19])
                cmd = (path / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
                cg = (path / "cgroup").read_text()
            except (FileNotFoundError, ProcessLookupError):
                continue  # Process ended during the snapshot.
            groups = [line.split(":", 2)[2] for line in cg.splitlines() if line.startswith("0::")]
            need(len(groups) == 1, "unavailable process cgroup")
            result.append({"pid": pid, "start_ticks": start, "cmdline": cmd, "cgroup": groups[0]})
        return result


def pinned_json(path: Path, expected_sha256: str) -> dict:
    need(re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is not None,
         "missing SHA-256 admission pin")
    need(path.is_file() and not path.is_symlink(), "missing/linked admission input")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        before = path.lstat()
        opened = os.fstat(stream.fileno())
        need(stat.S_ISREG(opened.st_mode) and (opened.st_dev, opened.st_ino) ==
             (before.st_dev, before.st_ino) and opened.st_nlink == 1,
             "admission input changed during open")
        raw = stream.read()
    need(hashlib.sha256(raw).hexdigest() == expected_sha256, "admission input SHA-256 mismatch")
    return json.loads(raw)


def private_regular(path: Path) -> None:
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink == 1
         and stat.S_IMODE(info.st_mode) == 0o600, "untrusted admission file permissions")


def durable_receipt(path: Path, value: dict) -> str:
    parent = path.parent
    raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    directory_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        mode = os.fstat(directory_fd)
        need(stat.S_ISDIR(mode.st_mode) and mode.st_uid == 0
             and stat.S_IMODE(mode.st_mode) == 0o700, "receipt parent is not private root-owned")
        need(path.name not in ("", ".", ".."), "unsafe receipt name")
        fd = os.open(path.name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                     0o600, dir_fd=directory_fd)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
    return hashlib.sha256(raw).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--config-sha256", required=True)
    parser.add_argument("--self-sha256", required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--registry-sha256-file", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    try:
        adapter = LinuxAdapter()
        need(hashlib.sha256(Path(__file__).read_bytes()).hexdigest() == args.self_sha256,
             "cutoff helper executable changed before firing")
        receipt_parent = args.receipt.parent
        need(args.config.parent == receipt_parent and args.registry.parent == receipt_parent
             and args.registry_sha256_file.parent == receipt_parent,
             "registry/receipt directories differ")
        parent = receipt_parent.lstat()
        need(stat.S_ISDIR(parent.st_mode) and parent.st_uid == 0 and
             stat.S_IMODE(parent.st_mode) == 0o700, "untrusted private evidence directory")
        for path in (args.config, args.registry, args.registry_sha256_file):
            private_regular(path)
        config = pinned_json(args.config, args.config_sha256)
        sidecar_path = args.registry_sha256_file
        sidecar = pinned_json(sidecar_path, hashlib.sha256(sidecar_path.read_bytes()).hexdigest())
        need(isinstance(sidecar, dict) and set(sidecar) == {"sha256"} and
             isinstance(sidecar["sha256"], str) and
             re.fullmatch(r"[0-9a-f]{64}", sidecar["sha256"]), "invalid registry hash sidecar")
        registry = pinned_json(args.registry, sidecar["sha256"])
        execute(config, registry, adapter, lambda value: durable_receipt(args.receipt, value))
    except Exception as exc:
        try:
            durable_receipt(args.receipt, {"schema": 2, "status": "FAIL", "error": str(exc)})
        except Exception:
            pass  # Nonzero timer service result and journal remain required evidence.
        raise


if __name__ == "__main__":
    main()
