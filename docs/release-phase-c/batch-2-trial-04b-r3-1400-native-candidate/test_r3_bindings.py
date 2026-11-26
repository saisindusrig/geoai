"""Schedule, native path and exact command-file bindings for the R3 proposal."""

import hashlib
import json
from pathlib import Path
import unittest

import cloud_admission_gate as admission
import cutoff_v2 as cutoff
import launch_bootstrap_v2 as launcher
import operator_ledger as ledger
import prep_unit_gate_v3 as unit_gate
import repair_layout


HERE = Path(__file__).resolve().parent
RUN = 'struvocivil-b2i-20261031-04b-r3-1400'
SCHEDULE_SHA = '0fcc9569eedcb04b64e9b911b03092ba74da6ab7fb36b15e8355ca197d10607c'


class R3Bindings(unittest.TestCase):
    def test_schedule_names_native_paths_and_deadlines(self):
        schedule = json.loads((HERE / 'schedule.json').read_text())
        self.assertEqual(hashlib.sha256((HERE / 'schedule.json').read_bytes()).hexdigest(), SCHEDULE_SHA)
        self.assertEqual(schedule, {
            'run': RUN,
            'start': '2026-10-31T08:30:00Z',
            'work_stop': '2026-10-31T09:45:00Z',
            'export_by': '2026-10-31T10:00:00Z',
            'cleanup_by': '2026-10-31T10:15:00Z',
            'vm_delete': '2026-10-31T10:25:00Z',
            'absence_by': '2026-10-31T10:30:00Z',
        })
        self.assertEqual((admission.RUN, cutoff.PREFIX, ledger.VM), (RUN, RUN, RUN))
        self.assertEqual((admission.SCHEDULE_SHA, ledger.SCHEDULE_SHA,
                          launcher.SCHEDULE_SHA256), (SCHEDULE_SHA,) * 3)
        self.assertEqual(unit_gate.UNIT, RUN + '-prep.service')
        self.assertEqual(repair_layout.DEST.as_posix(),
                         '/srv/struvocivil-apt-' + RUN.removeprefix('struvocivil-'))
        self.assertEqual(launcher.OVERLAY.as_posix(), '/srv/struvocivil-approved-04b-r3-1400')
        self.assertEqual(unit_gate.SOURCE,
                         '/srv/struvocivil-qualification-r3-1400/native-input/struvocivil-apt-fix-20261028')
        probe = (HERE / 'native_probe_v04b.sh').read_text()
        for line in (
            'O=' + launcher.OVERLAY.as_posix(),
            'N=' + unit_gate.SOURCE,
            'T=' + repair_layout.DEST.as_posix(),
            'E=/srv/struvocivil-evidence-' + RUN.removeprefix('struvocivil-') + '-apt',
        ):
            self.assertIn(line, probe)
        self.assertIn(SCHEDULE_SHA, probe)

    def test_all_eight_commands_have_fresh_identity_and_documented_hash(self):
        quick = (HERE / 'CLOUD-QUICK-STEPS.md').read_text()
        names = ('create-deny', 'create-iap', 'create-vm', 'delete-deny',
                 'delete-disk', 'delete-iap', 'delete-vm', 'export-evidence')
        for name in names:
            with self.subTest(name=name):
                path = HERE / (name + '.command.json')
                raw = path.read_bytes()
                command = json.loads(raw)
                self.assertIsInstance(command, list)
                self.assertIn(RUN, json.dumps(command))
                self.assertNotIn('20261030-04b-r2-1400', json.dumps(command))
                self.assertIn(hashlib.sha256(raw).hexdigest(), quick)
        self.assertIn('candidate-manifest-r3.json', quick)
        self.assertIn(SCHEDULE_SHA, (HERE / 'RUNBOOK.md').read_text())


if __name__ == '__main__':
    unittest.main()
