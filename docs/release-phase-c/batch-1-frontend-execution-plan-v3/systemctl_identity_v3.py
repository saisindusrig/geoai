"""Review-only systemd identity callback for the unchanged v2 native gate.

No service is queried on import. A future admitted launcher may pass
read_identity as the v2 run_bound_probe(systemctl_show=...) callback.
"""
import re
import subprocess

PROPERTIES = ("InvocationID", "ControlGroup", "MainPID")
UNIT = re.compile(r"batch1-qualification-[a-zA-Z0-9_.-]+\.service\Z")
HEX32 = re.compile(r"[0-9a-fA-F]{32}\Z")


def parse_show(output, unit):
    """Parse exact named `systemctl show` lines, in any order, fail closed."""
    if not isinstance(output, str) or not UNIT.fullmatch(unit):
        raise ValueError("Invalid unit or systemctl output")
    if not output or len(output) > 4096 or "\r" in output or "\x00" in output:
        raise ValueError("Missing or malformed systemctl output")
    values = {}
    for line in output.splitlines():
        if not line or line.count("=") != 1:
            raise ValueError("Malformed named systemctl property")
        key, value = line.split("=", 1)
        if key not in PROPERTIES or key in values or not value:
            raise ValueError("Unexpected, duplicate or empty systemctl property")
        values[key] = value
    if set(values) != set(PROPERTIES):
        raise ValueError("Incomplete systemctl identity")
    if not HEX32.fullmatch(values["InvocationID"]):
        raise ValueError("Malformed systemd invocation ID")
    if (not values["MainPID"].isascii() or not values["MainPID"].isdecimal()
            or not values["MainPID"].startswith(tuple("123456789"))):
        raise ValueError("Invalid systemd MainPID")
    if values["ControlGroup"] != "/system.slice/" + unit:
        raise ValueError("Unexpected systemd control group")
    values["InvocationID"] = values["InvocationID"].lower()
    return values


def read_identity(unit, run=subprocess.run):
    """Read live named properties; no `--value` and no shell expansion."""
    if not isinstance(unit, str) or not UNIT.fullmatch(unit):
        raise ValueError("Unadmitted unit name")
    argv = ["systemctl", "show", "--no-pager", "--all",
            "--property=InvocationID,ControlGroup,MainPID", unit]
    result = run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                 stderr=subprocess.PIPE, text=True, encoding="utf-8",
                 errors="strict", timeout=10, check=False)
    if result.returncode != 0:
        raise RuntimeError("systemctl show failed")
    return parse_show(result.stdout, unit)
