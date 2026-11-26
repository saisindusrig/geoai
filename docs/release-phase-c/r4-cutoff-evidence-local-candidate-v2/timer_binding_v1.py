"""Pure R4 v2 timer-to-helper command builder; never arms a timer on import."""

from __future__ import annotations

import hashlib
import json
import datetime as dt
from pathlib import Path
import re
import subprocess

import cutoff_helper_v4 as cutoff


def need(value, message):
    cutoff.need(value, message)


def validate(binding: dict, config: dict, helper_bytes: bytes) -> None:
    required = {"schema", "run", "schedule_sha256", "config_sha256", "helper_sha256",
                "registry_generator_sha256", "helper_path", "registry_dir", "timer_unit", "receipt_name"}
    need(isinstance(binding, dict) and set(binding) == required and binding["schema"] == 1,
         "timer binding fields mismatch")
    need(isinstance(config, dict) and set(config) ==
         {"schema", "run", "boot_id", "schedule_sha256", "work_stop_utc",
          "max_late_seconds", "finish_by_utc"} and config["schema"] == 2,
         "invalid cutoff config binding")
    run = config["run"]
    need(isinstance(run, str) and
         re.fullmatch(r"struvocivil-b2i-[a-z0-9-]{10,70}", run) is not None
         and run != "struvocivil-b2i-20261031-04b-r3-1400",
         "invalid/reused run in timer binding")
    stop = cutoff.utc_epoch(config["work_stop_utc"])
    need(1 <= cutoff.utc_epoch(config["finish_by_utc"]) - stop <= 60 and
         type(config["max_late_seconds"]) is int and
         0 <= config["max_late_seconds"] <= 5,
         "invalid absolute cutoff budget")
    need(binding["run"] == run and binding["schedule_sha256"] == config["schedule_sha256"],
         "timer schedule/run mismatch")
    raw = (json.dumps(config, sort_keys=True, separators=(",", ":")) + "\n").encode()
    need(binding["config_sha256"] == hashlib.sha256(raw).hexdigest(), "config binding hash mismatch")
    need(binding["helper_sha256"] == hashlib.sha256(helper_bytes).hexdigest(),
         "helper executable hash mismatch")
    need(binding["registry_generator_sha256"] == hashlib.sha256(
         Path(__file__).with_name("launch_registry_v1.py").read_bytes()).hexdigest(),
         "registry generator hash mismatch")
    need(binding["helper_path"] == "/srv/struvocivil-approved-" + run + "/cutoff_helper_v4.py",
         "untrusted helper path")
    need(binding["registry_dir"] == "/srv/struvocivil-control-" + run,
         "untrusted private registry path")
    need(binding["timer_unit"] == run + "-cutoff" and binding["receipt_name"] == "cutoff-fire.json",
         "untrusted timer/receipt identity")
    need(re.fullmatch(r"[0-9a-f]{64}", binding["schedule_sha256"]) is not None,
         "schedule not SHA-pinned")


def timer_command(binding: dict, config: dict, helper_bytes: bytes) -> list[str]:
    validate(binding, config, helper_bytes)
    root = binding["registry_dir"]
    calendar = config["work_stop_utc"].replace("T", " ").replace("Z", " UTC")
    return ["/usr/bin/systemd-run", "--unit=" + binding["timer_unit"],
            "--service-type=exec", "--on-calendar=" + calendar,
            "--timer-property=AccuracySec=1s", "--timer-property=RandomizedDelaySec=0",
            "--timer-property=Persistent=false", "--property=User=root", "--property=Group=root",
            "--property=PrivateNetwork=yes", "--property=PrivateTmp=yes",
            "--property=ProtectHome=yes", "--property=ProtectSystem=strict",
            "--property=ReadWritePaths=" + root, "--property=NoNewPrivileges=yes",
            "--property=KillMode=control-group", "--property=SendSIGKILL=yes",
            "--property=RuntimeMaxSec=60", "--property=TimeoutStopSec=10",
            "/usr/bin/python3", "-I", "-B", binding["helper_path"],
            "--self-sha256", binding["helper_sha256"],
            "--config", root + "/cutoff-config.json", "--config-sha256", binding["config_sha256"],
            "--registry", root + "/launch-registry.json", "--registry-sha256-file",
            root + "/launch-registry.sha256", "--receipt", root + "/" + binding["receipt_name"]]


def validate_arm_receipt(binding: dict, config: dict, receipt: dict, helper_bytes: bytes) -> None:
    """Coordinator must capture this from live systemd before unit launch."""
    need(isinstance(receipt, dict) and set(receipt) ==
         {"run", "schedule_sha256", "timer_unit", "helper_sha256", "config_sha256",
          "timer_state", "action_argv", "next_elapse_utc"}, "missing timer arm receipt")
    need(receipt["run"] == binding["run"] and
         receipt["schedule_sha256"] == binding["schedule_sha256"] and
         receipt["timer_unit"] == binding["timer_unit"] and
         receipt["helper_sha256"] == binding["helper_sha256"] and
         receipt["config_sha256"] == binding["config_sha256"] and
         receipt["timer_state"] == "active/waiting" and
         receipt["next_elapse_utc"] == config["work_stop_utc"],
         "timer arm state/identity mismatch")
    command = timer_command(binding, config, helper_bytes)
    expected_action = command[command.index("/usr/bin/python3"):]
    need(receipt["action_argv"] == expected_action,
         "timer action differs from approved helper")


def verify_live(binding: dict, config: dict, timer_state: dict, action_state: dict,
                helper_bytes: bytes) -> None:
    command = timer_command(binding, config, helper_bytes)
    expected_action = command[command.index("/usr/bin/python3"):]
    need(timer_state == {"LoadState": "loaded", "ActiveState": "active",
                         "SubState": "waiting", "Triggers": binding["timer_unit"] + ".service",
                         "NextElapseUSecRealtime": config["work_stop_utc"],
                         "AccuracyUSec": "1s", "RandomizedDelayUSec": "0"},
         "live timer identity/deadline changed")
    need(action_state == {"LoadState": "loaded", "ActiveState": "inactive",
                          "ExecStartArgv": expected_action},
         "live timer action changed")


def read_live(binding: dict, config: dict, helper_bytes: bytes) -> None:
    """Read actual systemd state immediately before each worker/seal step."""
    def show(name, fields):
        result = subprocess.run(["/usr/bin/systemctl", "show", name, "--no-pager",
                                 *["--property=" + key for key in fields]],
                                capture_output=True, text=True, timeout=10, check=True)
        rows = result.stdout.splitlines()
        need(len(rows) == len(fields) and all("=" in row for row in rows),
             "live timer properties unavailable")
        data = dict(row.split("=", 1) for row in rows)
        need(set(data) == set(fields), "live timer duplicate/missing properties")
        return data
    timer = show(binding["timer_unit"] + ".timer",
                 ("LoadState", "ActiveState", "SubState", "Triggers",
                  "NextElapseUSecRealtime", "AccuracyUSec", "RandomizedDelayUSec"))
    try:
        timer["NextElapseUSecRealtime"] = dt.datetime.strptime(
            timer["NextElapseUSecRealtime"], "%a %Y-%m-%d %H:%M:%S UTC").strftime(
                "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise cutoff.CutoffFailure("invalid live timer deadline") from exc
    action = show(binding["timer_unit"] + ".service", ("LoadState", "ActiveState", "ExecStart"))
    command = action.pop("ExecStart")
    need(command.count("argv[]=") == 1 and "path=/usr/bin/python3 ;" in command,
         "ambiguous live timer action")
    match = re.search(r"argv\[\]=([^;]+) ;", command)
    need(match is not None, "missing live timer action argv")
    action["ExecStartArgv"] = match.group(1).strip().split()
    verify_live(binding, config, timer, action, helper_bytes)
