"""Synthetic parsing tests. No systemctl invocation or service access."""
import subprocess
import unittest

from systemctl_identity_v3 import parse_show, read_identity

UNIT = "batch1-qualification-abc123.service"
VALID = ("InvocationID=0123456789abcdef0123456789ABCDEF\n"
         "ControlGroup=/system.slice/" + UNIT + "\nMainPID=12345\n")


class Parser(unittest.TestCase):
    def test_named_output_accepts_any_order(self):
        data = parse_show("MainPID=12345\nControlGroup=/system.slice/" + UNIT +
                          "\nInvocationID=0123456789abcdef0123456789ABCDEF\n", UNIT)
        self.assertEqual(data["MainPID"], "12345")
        self.assertEqual(data["InvocationID"], "0123456789abcdef0123456789abcdef")

    def test_value_only_output_rejected(self):
        with self.assertRaisesRegex(ValueError, "named"):
            parse_show(VALID.replace("InvocationID=", ""), UNIT)

    def test_duplicate_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            parse_show(VALID + "MainPID=12345\n", UNIT)

    def test_missing_rejected(self):
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            parse_show("InvocationID=0123456789abcdef0123456789abcdef\nMainPID=12345\n", UNIT)

    def test_unknown_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            parse_show(VALID + "ActiveState=active\n", UNIT)

    def test_empty_rejected(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            parse_show(VALID.replace("MainPID=12345", "MainPID="), UNIT)

    def test_bad_invocation_rejected(self):
        with self.assertRaisesRegex(ValueError, "invocation"):
            parse_show(VALID.replace("0123456789abcdef0123456789ABCDEF", "bad"), UNIT)

    def test_bad_pid_rejected(self):
        for pid in ("0", "001", "-1", "NaN", "１２"):
            with self.subTest(pid=pid), self.assertRaisesRegex(ValueError, "MainPID"):
                parse_show(VALID.replace("MainPID=12345", "MainPID=" + pid), UNIT)

    def test_foreign_cgroup_rejected(self):
        with self.assertRaisesRegex(ValueError, "control group"):
            parse_show(VALID.replace("/system.slice/" + UNIT, "/system.slice/other.service"), UNIT)

    def test_crlf_rejected(self):
        with self.assertRaisesRegex(ValueError, "malformed"):
            parse_show(VALID.replace("\n", "\r\n"), UNIT)

    def test_nonzero_exit_rejected_and_command_has_no_value(self):
        calls = []
        def fake(argv, **kwargs):
            calls.append((argv, kwargs))
            return subprocess.CompletedProcess(argv, 5, stdout=VALID, stderr="failed")
        with self.assertRaisesRegex(RuntimeError, "failed"):
            read_identity(UNIT, fake)
        self.assertNotIn("--value", calls[0][0])
        self.assertEqual(calls[0][0][-1], UNIT)
        self.assertFalse(calls[0][1].get("shell", False))

    def test_live_callback_parses_named_output(self):
        def fake(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 0, stdout=VALID, stderr="")
        self.assertEqual(read_identity(UNIT, fake)["MainPID"], "12345")

    def test_unit_injection_rejected_without_invocation(self):
        def fake(argv, **kwargs):
            self.fail("systemctl should not be called")
        with self.assertRaisesRegex(ValueError, "unit"):
            read_identity("bad.service;id", fake)


if __name__ == "__main__":
    unittest.main()
