"""Synthetic-only regression suite. Never invokes systemd or native qualification."""

import copy
import json
from pathlib import Path
import tempfile
import unittest

import cutoff_helper_v4 as helper


RUN = "struvocivil-b2i-20261105-04b-r4-review"
BOOT = "1923a2c1-e504-411d-85bb-798134928b0e"
DEADLINE = helper.utc_epoch("2026-11-05T09:45:00Z")
UNITS = (RUN + "-acl.service", RUN + "-prep.service")
CONFIG = {"schema": 2, "run": RUN, "boot_id": BOOT, "schedule_sha256": "a" * 64,
          "work_stop_utc": "2026-11-05T09:45:00Z", "max_late_seconds": 5,
          "finish_by_utc": "2026-11-05T09:45:30Z"}
REGISTRY = {"schema": 2, "run": RUN, "boot_id": BOOT, "schedule_sha256": "a" * 64, "units": {
    name: {"invocation_id": f"{i+1:032x}", "cgroup": "/system.slice/" + name,
           "pids": [{"pid": 100 + i, "start_ticks": 1000 + i}]}
    for i, name in enumerate(UNITS)}}


def unit(name, active=True):
    return {"Id": name, "LoadState": "loaded" if active else "not-found",
            "ActiveState": "active" if active else "inactive",
            "MainPID": REGISTRY["units"][name]["pids"][0]["pid"] if active else 0,
            "ControlGroup": REGISTRY["units"][name]["cgroup"] if active else "",
            "InvocationID": REGISTRY["units"][name]["invocation_id"] if active else ""}


class FakeAdapter:
    def __init__(self, active=()):
        self.states = {name: unit(name, name in active) for name in UNITS}
        self.clock = DEADLINE
        self.end_clock = DEADLINE + 1
        self.calls = []
        self.stop_result = {"returncode": 0, "stdout": "", "stderr": ""}
        self.cgroups = {name: {"exists": False, "pids": []} for name in UNITS}
        self.procs = []
        self.current_boot = BOOT

    def now(self):
        self.calls.append("time")
        return self.end_clock if self.calls.count("time") > 1 else self.clock

    def boot_id(self):
        self.calls.append("boot")
        return self.current_boot

    def unit(self, name):
        self.calls.append("unit:" + name)
        return copy.deepcopy(self.states[name])

    def stop(self, name):
        self.calls.append("stop:" + name)
        if self.stop_result["returncode"] == 0:
            self.states[name] = unit(name, False)
        return copy.deepcopy(self.stop_result)

    def cgroup(self, name):
        self.calls.append("cgroup:" + name)
        return copy.deepcopy(self.cgroups[name.removeprefix("/system.slice/")])

    def processes(self):
        self.calls.append("processes")
        return copy.deepcopy(self.procs)


class CutoffHelperTests(unittest.TestCase):
    def run_case(self, adapter, config=None, registry=None, writer=None):
        receipts = []
        if writer is None:
            def writer(value):
                receipts.append(value)
                return "a" * 64
        result = helper.execute(copy.deepcopy(CONFIG if config is None else config),
                                copy.deepcopy(REGISTRY if registry is None else registry),
                                adapter, writer)
        return result, receipts

    def test_both_active_stopped_and_independently_checked(self):
        adapter = FakeAdapter(UNITS)
        result, receipts = self.run_case(adapter)
        self.assertEqual(result["status"], "CUTOFF_QUIESCENCE_PASS")
        self.assertEqual(len(receipts), 1)
        self.assertEqual(sum(call.startswith("stop:") for call in adapter.calls), 2)
        self.assertEqual(sum(call.startswith("cgroup:") for call in adapter.calls), 2)
        self.assertIn("processes", adapter.calls)

    def test_both_unloaded_with_registry_are_quiescent(self):
        adapter = FakeAdapter()
        result, receipts = self.run_case(adapter)
        self.assertEqual(set(result["stops"].values()), {"NO_ACTIVE_UNIT"})
        self.assertFalse(any(call.startswith("stop:") for call in adapter.calls))
        self.assertEqual(result["process_check"]["registered"], 2)

    def test_one_active_and_one_unloaded(self):
        adapter = FakeAdapter((UNITS[0],))
        result, _ = self.run_case(adapter)
        self.assertEqual(result["stops"][UNITS[1]], "NO_ACTIVE_UNIT")
        self.assertEqual([x for x in adapter.calls if x.startswith("stop:")], ["stop:" + UNITS[0]])

    def test_failed_stop_retains_stderr_and_fails(self):
        adapter = FakeAdapter(UNITS)
        adapter.stop_result = {"returncode": 5, "stdout": "", "stderr": "Unit not loaded"}
        receipts = []
        with self.assertRaisesRegex(helper.CutoffFailure, "systemd stop failed"):
            self.run_case(adapter, writer=lambda value: receipts.append(value) or "a" * 64)
        self.assertEqual(receipts[0]["status"], "FAIL")
        self.assertEqual(receipts[0]["stops"][UNITS[0]]["stderr"], "Unit not loaded")

    def test_unloaded_unit_with_registered_survivor_fails(self):
        adapter = FakeAdapter()
        adapter.procs = [{"pid": 100, "start_ticks": 1000, "cmdline": "worker", "cgroup": "/other"}]
        with self.assertRaisesRegex(helper.CutoffFailure, "surviving"):
            self.run_case(adapter)

    def test_pid_reuse_is_not_treated_as_quiescence(self):
        adapter = FakeAdapter()
        adapter.procs = [{"pid": 100, "start_ticks": 7777, "cmdline": "unrelated",
                          "cgroup": "/other"}]
        with self.assertRaisesRegex(helper.CutoffFailure, "PID reused"):
            self.run_case(adapter)

    def test_schedule_binding_mismatch_fails(self):
        bad = copy.deepcopy(REGISTRY)
        bad["schedule_sha256"] = "b" * 64
        with self.assertRaisesRegex(helper.CutoffFailure, "registry"):
            self.run_case(FakeAdapter(), registry=bad)

    def test_unloaded_unit_with_cgroup_survivor_fails(self):
        adapter = FakeAdapter()
        adapter.cgroups[UNITS[1]] = {"exists": True, "pids": [900]}
        with self.assertRaisesRegex(helper.CutoffFailure, "surviving cgroup"):
            self.run_case(adapter)

    def test_descendant_cgroup_process_fails(self):
        adapter = FakeAdapter()
        adapter.procs = [{"pid": 901, "start_ticks": 9, "cmdline": "detached-worker",
                          "cgroup": REGISTRY["units"][UNITS[0]]["cgroup"] + "/child"}]
        with self.assertRaisesRegex(helper.CutoffFailure, "surviving"):
            self.run_case(adapter)

    def test_escaped_process_with_run_marker_fails(self):
        adapter = FakeAdapter()
        adapter.procs = [{"pid": 900, "start_ticks": 7, "cmdline": "python " + RUN,
                          "cgroup": "/user.slice"}]
        with self.assertRaisesRegex(helper.CutoffFailure, "surviving"):
            self.run_case(adapter)

    def test_missing_registry_and_wrong_boot_fail_with_receipt(self):
        for change in (lambda r: r["units"].pop(UNITS[1]),
                       lambda r: r["units"][UNITS[0]].update(pids=[])):
            registry = copy.deepcopy(REGISTRY)
            change(registry)
            receipts = []
            with self.assertRaises(helper.CutoffFailure):
                self.run_case(FakeAdapter(), registry=registry,
                              writer=lambda value: receipts.append(value) or "a" * 64)
            self.assertEqual(receipts[0]["status"], "FAIL")
        adapter = FakeAdapter()
        adapter.current_boot = "00000000-0000-0000-0000-000000000000"
        with self.assertRaisesRegex(helper.CutoffFailure, "boot changed"):
            self.run_case(adapter)

    def test_missing_or_ambiguous_systemd_identity_fails(self):
        for alter in (lambda s: s.pop("Id"),
                      lambda s: s.update(Id="unrelated.service"),
                      lambda s: s.update(InvocationID="0" * 32)):
            adapter = FakeAdapter(UNITS)
            alter(adapter.states[UNITS[0]])
            with self.assertRaises(helper.CutoffFailure):
                self.run_case(adapter)

    def test_unit_disappearing_during_stop_is_checked(self):
        adapter = FakeAdapter(UNITS)
        result, _ = self.run_case(adapter)
        self.assertEqual(result["post"][UNITS[0]]["LoadState"], "not-found")

    def test_early_late_and_finish_deadlines_fail(self):
        for fired, finished in ((DEADLINE - 1, DEADLINE), (DEADLINE + 6, DEADLINE + 7),
                                (DEADLINE, DEADLINE + 31)):
            adapter = FakeAdapter()
            adapter.clock, adapter.end_clock = fired, finished
            receipts = []
            with self.assertRaisesRegex(helper.CutoffFailure, "deadline"):
                self.run_case(adapter, writer=lambda value: receipts.append(value) or "a" * 64)
            self.assertEqual(receipts[0]["status"], "FAIL")

    def test_missing_durable_evidence_is_not_success(self):
        def broken_writer(_value):
            raise OSError("evidence volume full")
        with self.assertRaisesRegex(OSError, "evidence volume full"):
            self.run_case(FakeAdapter(), writer=broken_writer)
        with self.assertRaisesRegex(helper.CutoffFailure, "receipt not acknowledged"):
            self.run_case(FakeAdapter(), writer=lambda _value: None)

    def test_old_run_and_unbounded_schedule_rejected(self):
        for change in (lambda c: c.update(run="struvocivil-b2i-20261031-04b-r3-1400"),
                       lambda c: c.update(max_late_seconds=3600),
                       lambda c: c.update(finish_by_utc="2026-11-05T10:45:00Z")):
            config = copy.deepcopy(CONFIG)
            change(config)
            with self.assertRaises(helper.CutoffFailure):
                self.run_case(FakeAdapter(), config=config)

    def test_pinned_json_rejects_wrong_hash(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            path.write_text(json.dumps(CONFIG))
            with self.assertRaisesRegex(helper.CutoffFailure, "SHA-256 mismatch"):
                helper.pinned_json(path, "0" * 64)


if __name__ == "__main__":
    unittest.main()
