"""Local-only registry and timer binding tests; no systemd/VM action."""

import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import cutoff_helper_v4 as cutoff
import launch_registry_v1 as registry
import timer_binding_v1 as timer
from test_cutoff_helper_v4 import CONFIG, BOOT, DEADLINE, RUN, UNITS


HERE = Path(__file__).resolve().parent
HELPER = (HERE / "cutoff_helper_v4.py").read_bytes()
BINDING = {"schema": 1, "run": RUN, "schedule_sha256": CONFIG["schedule_sha256"],
           "config_sha256": hashlib.sha256((json.dumps(CONFIG, sort_keys=True,
           separators=(",", ":")) + "\n").encode()).hexdigest(),
           "helper_sha256": hashlib.sha256(HELPER).hexdigest(),
           "registry_generator_sha256": hashlib.sha256(
               (HERE / "launch_registry_v1.py").read_bytes()).hexdigest(),
           "helper_path": "/srv/struvocivil-approved-" + RUN + "/cutoff_helper_v4.py",
           "registry_dir": "/srv/struvocivil-control-" + RUN,
           "timer_unit": RUN + "-cutoff", "receipt_name": "cutoff-fire.json"}


def observation(unit, pid, invocation):
    return {"boot_id": BOOT, "unit": unit, "invocation_id": invocation,
            "cgroup": "/system.slice/" + unit, "pid": pid,
            "start_ticks": pid * 11, "captured_epoch": DEADLINE - 600}


def parts():
    rows = {name: registry.fragment(CONFIG, name, observation(name, 100 + i, f"{i+1:032x}"))
            for i, name in enumerate(UNITS)}
    live = {name: {"Id": name, "LoadState": "loaded", "ActiveState": "active",
                   "MainPID": row["pid"], "ControlGroup": row["cgroup"],
                   "InvocationID": row["invocation_id"]} for name, row in rows.items()}
    return rows, live


class RegistryTests(unittest.TestCase):
    def test_real_observation_fields_seal_both_before_release(self):
        rows, live = parts()
        value = registry.seal(CONFIG, rows, live, BOOT, DEADLINE - 500)
        self.assertEqual(set(value["units"]), set(UNITS))
        cutoff.validate(CONFIG, value)
        self.assertEqual(value["units"][UNITS[0]]["pids"][0]["start_ticks"], 1100)

    def test_missing_fragment_or_wrong_live_identity_fails(self):
        rows, live = parts()
        rows.pop(UNITS[1])
        with self.assertRaisesRegex(cutoff.CutoffFailure, "missing unit"):
            registry.seal(CONFIG, rows, live, BOOT, DEADLINE - 500)
        rows, live = parts()
        live[UNITS[0]]["InvocationID"] = "0" * 32
        with self.assertRaisesRegex(cutoff.CutoffFailure, "live systemd identity"):
            registry.seal(CONFIG, rows, live, BOOT, DEADLINE - 500)

    def test_pid_reuse_duplicate_pid_or_wrong_boot_fails(self):
        rows, live = parts()
        live[UNITS[0]]["MainPID"] = 777
        with self.assertRaises(cutoff.CutoffFailure):
            registry.seal(CONFIG, rows, live, BOOT, DEADLINE - 500)
        rows, live = parts()
        rows[UNITS[1]]["pid"] = rows[UNITS[0]]["pid"]
        live[UNITS[1]]["MainPID"] = rows[UNITS[1]]["pid"]
        with self.assertRaisesRegex(cutoff.CutoffFailure, "duplicate registered PID"):
            registry.seal(CONFIG, rows, live, BOOT, DEADLINE - 500)
        rows, live = parts()
        with self.assertRaisesRegex(cutoff.CutoffFailure, "boot/deadline"):
            registry.seal(CONFIG, rows, live, "0" * 36, DEADLINE - 500)

    def test_schedule_mismatch_and_late_registration_fail(self):
        rows, live = parts()
        rows[UNITS[0]]["schedule_sha256"] = "f" * 64
        with self.assertRaises(cutoff.CutoffFailure):
            registry.seal(CONFIG, rows, live, BOOT, DEADLINE - 500)
        with self.assertRaisesRegex(cutoff.CutoffFailure, "too late"):
            registry.fragment(CONFIG, UNITS[0],
                              {**observation(UNITS[0], 100, "1" * 32),
                               "captured_epoch": DEADLINE - 10})
        rows, live = parts()
        with self.assertRaisesRegex(cutoff.CutoffFailure, "boot/deadline"):
            registry.seal(CONFIG, rows, live, BOOT, DEADLINE - 30)

    def test_release_requires_exact_registry_and_worker_identity(self):
        rows, live = parts()
        sealed = registry.seal(CONFIG, rows, live, BOOT, DEADLINE - 500)
        self.assertEqual(sealed["schedule_sha256"], CONFIG["schedule_sha256"])
        self.assertNotEqual(rows[UNITS[0]]["pid"], rows[UNITS[1]]["pid"])

    def test_release_barrier_checks_hash_and_pid_start_ticks(self):
        rows, live = parts()
        sealed = registry.seal(CONFIG, rows, live, BOOT, DEADLINE - 500)
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            data = (json.dumps(sealed, sort_keys=True, separators=(",", ":")) + "\n").encode()
            digest = hashlib.sha256(data).hexdigest()
            (directory / "launch-registry.json").write_bytes(data)
            (directory / "launch-registry.sha256").write_text(json.dumps({"sha256": digest}))
            ticket = {"registry_sha256": digest, "run": RUN,
                      "schedule_sha256": CONFIG["schedule_sha256"], "unit": UNITS[0]}
            (directory / ("release-" + UNITS[0] + ".json")).write_text(json.dumps(ticket))
            with mock.patch.object(registry, "private_dir"), mock.patch.object(cutoff, "private_regular"):
                result = registry.wait_for_release(CONFIG, UNITS[0], rows[UNITS[0]], directory,
                    lambda: (rows[UNITS[0]]["pid"], rows[UNITS[0]]["start_ticks"]),
                    now=lambda: DEADLINE - 500)
                self.assertEqual(result, sealed)
                with self.assertRaisesRegex(cutoff.CutoffFailure, "PID reused"):
                    registry.wait_for_release(CONFIG, UNITS[0], rows[UNITS[0]], directory,
                        lambda: (rows[UNITS[0]]["pid"], 9999), now=lambda: DEADLINE - 500)
                (directory / "launch-registry.sha256").write_text(json.dumps({"sha256": "0" * 64}))
                with self.assertRaisesRegex(cutoff.CutoffFailure, "SHA-256 mismatch"):
                    registry.wait_for_release(CONFIG, UNITS[0], rows[UNITS[0]], directory,
                        lambda: (rows[UNITS[0]]["pid"], rows[UNITS[0]]["start_ticks"]),
                        now=lambda: DEADLINE - 500)

    def test_missing_release_evidence_or_deadline_prevents_work(self):
        rows, _ = parts()
        with tempfile.TemporaryDirectory() as td, mock.patch.object(registry, "private_dir"):
            with self.assertRaisesRegex(cutoff.CutoffFailure, "release deadline"):
                registry.wait_for_release(CONFIG, UNITS[0], rows[UNITS[0]], Path(td),
                    lambda: (100, 1100), now=lambda: DEADLINE - 59, sleep=lambda _: None)

    def test_prep_release_requires_acl_functional_receipt(self):
        rows, live = parts()
        sealed = registry.seal(CONFIG, rows, live, BOOT, DEADLINE - 500)
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            data = (json.dumps(sealed, sort_keys=True, separators=(",", ":")) + "\n").encode()
            digest = hashlib.sha256(data).hexdigest()
            (directory / "launch-registry.json").write_bytes(data)
            (directory / "launch-registry.sha256").write_text(json.dumps({"sha256": digest}))
            with mock.patch.object(registry, "verify_armed"), \
                 mock.patch.object(cutoff, "private_regular"), \
                 mock.patch.object(cutoff, "durable_receipt", return_value="a" * 64) as receipt:
                with self.assertRaisesRegex(cutoff.CutoffFailure, "ACL functional readiness"):
                    registry.release_unit(CONFIG, BINDING, directory, UNITS[1], None)
                receipt.assert_not_called()
                registry.release_unit(CONFIG, BINDING, directory, UNITS[0], None)
                registry.release_unit(CONFIG, BINDING, directory, UNITS[1],
                    {"status": "BOOTSTRAP_NATIVE_FUNCTIONAL_READY",
                     "schedule_sha256": CONFIG["schedule_sha256"],
                     "boot_id": CONFIG["boot_id"], "packages_sha256": "b" * 64})
                self.assertEqual(receipt.call_count, 2)


class TimerTests(unittest.TestCase):
    def test_timer_command_binds_helper_and_private_receipt(self):
        command = timer.timer_command(BINDING, CONFIG, HELPER)
        self.assertIn("--on-calendar=2026-11-05 09:45:00 UTC", command)
        self.assertIn("--property=ProtectSystem=strict", command)
        self.assertIn("--property=ReadWritePaths=" + BINDING["registry_dir"], command)
        self.assertIn(BINDING["helper_path"], command)
        self.assertIn(BINDING["config_sha256"], command)

    def test_bad_helper_config_schedule_or_path_rejected(self):
        for change in ({"helper_sha256": "0" * 64},
                       {"registry_generator_sha256": "0" * 64},
                       {"config_sha256": "0" * 64},
                       {"schedule_sha256": "0" * 64}, {"registry_dir": "/tmp"},
                       {"helper_path": "/tmp/helper.py"}):
            with self.assertRaises(cutoff.CutoffFailure):
                timer.timer_command({**BINDING, **change}, CONFIG, HELPER)

    def test_arm_receipt_requires_exact_fire_time_and_action(self):
        cmd = timer.timer_command(BINDING, CONFIG, HELPER)
        receipt = {"run": RUN, "schedule_sha256": CONFIG["schedule_sha256"],
                   "timer_unit": BINDING["timer_unit"],
                   "helper_sha256": BINDING["helper_sha256"],
                   "config_sha256": BINDING["config_sha256"],
                   "timer_state": "active/waiting",
                   "next_elapse_utc": CONFIG["work_stop_utc"],
                   "action_argv": cmd[cmd.index("/usr/bin/python3"): ]}
        timer.validate_arm_receipt(BINDING, CONFIG, receipt, HELPER)
        for bad in ({"timer_state": "inactive"}, {"next_elapse_utc": "2026-11-05T09:46:00Z"},
                    {"action_argv": ["/usr/bin/true"]}):
            with self.assertRaises(cutoff.CutoffFailure):
                timer.validate_arm_receipt(BINDING, CONFIG, {**receipt, **bad}, HELPER)

    def test_live_timer_recheck_rejects_disarm_or_action_change(self):
        command = timer.timer_command(BINDING, CONFIG, HELPER)
        state = {"LoadState": "loaded", "ActiveState": "active", "SubState": "waiting",
                 "Triggers": BINDING["timer_unit"] + ".service",
                 "NextElapseUSecRealtime": CONFIG["work_stop_utc"],
                 "AccuracyUSec": "1s", "RandomizedDelayUSec": "0"}
        action = {"LoadState": "loaded", "ActiveState": "inactive",
                  "ExecStartArgv": command[command.index("/usr/bin/python3"): ]}
        timer.verify_live(BINDING, CONFIG, state, action, HELPER)
        with self.assertRaisesRegex(cutoff.CutoffFailure, "live timer"):
            timer.verify_live(BINDING, CONFIG, {**state, "ActiveState": "inactive"}, action, HELPER)
        with self.assertRaisesRegex(cutoff.CutoffFailure, "live timer action"):
            timer.verify_live(BINDING, CONFIG, state,
                              {**action, "ExecStartArgv": ["/usr/bin/true"]}, HELPER)


if __name__ == "__main__":
    unittest.main()
