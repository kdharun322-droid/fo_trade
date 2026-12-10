"""Install the recorder as a background job that survives logout and reboot.

    python -m agent.schedule install
    python -m agent.schedule status
    python -m agent.schedule uninstall

macOS, so launchd rather than cron. launchd restarts a job that dies and starts
it again at login, which cron does neither of.

The job runs continuously and decides for itself when the market is open,
instead of being woken at a fixed hour. A fixed hour is the obvious design and
the wrong one: a laptop asleep at 09:15 never fires the trigger and the session
is simply lost. A long-running job wakes with the machine, notices the market is
open and starts recording, and because each pass re-fetches a week, whatever was
missed while the lid was shut is backfilled rather than gone.

Nothing here touches the broker or places an order. It reads market data and
appends it to a directory.
"""

import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "com.fotrade.recorder"
BACKEND = Path(__file__).resolve().parents[1]
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOGS = BACKEND / "logs"


def _python():
    """The project's own interpreter, since the job needs its dependencies."""
    candidate = BACKEND / "venv" / "bin" / "python"
    return str(candidate if candidate.exists() else Path(sys.executable))


def definition():
    LOGS.mkdir(parents=True, exist_ok=True)
    return {
        "Label": LABEL,
        "ProgramArguments": [_python(), "-m", "agent.collect", "run"],
        "WorkingDirectory": str(BACKEND),
        "RunAtLoad": True,
        "KeepAlive": True,                 # Restart it if it dies.
        "ThrottleInterval": 60,            # But do not spin if it dies instantly.
        "StandardOutPath": str(LOGS / "recorder.log"),
        "StandardErrorPath": str(LOGS / "recorder.log"),
        "EnvironmentVariables": {"PYTHONUNBUFFERED": "1"},
    }


def _launchctl(*arguments):
    return subprocess.run(["launchctl", *arguments], capture_output=True, text=True)


def _domain():
    import os
    return f"gui/{os.getuid()}"


def install():
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps(definition()))
    _launchctl("bootout", f"{_domain()}/{LABEL}")          # Clear any earlier copy.
    result = _launchctl("bootstrap", _domain(), str(PLIST))
    if result.returncode != 0:
        fallback = _launchctl("load", "-w", str(PLIST))
        if fallback.returncode != 0:
            print(f"Could not start the job: {result.stderr.strip() or fallback.stderr.strip()}")
            print(f"The plist is written at {PLIST}; load it by hand to see the error.")
            return False
    print(f"Installed {LABEL}")
    print(f"  runs      {' '.join(definition()['ProgramArguments'])}")
    print(f"  from      {BACKEND}")
    print(f"  logs to   {LOGS / 'recorder.log'}")
    print(f"  plist at  {PLIST}")
    return True


def uninstall():
    result = _launchctl("bootout", f"{_domain()}/{LABEL}")
    if result.returncode != 0:
        _launchctl("unload", "-w", str(PLIST))
    if PLIST.exists():
        PLIST.unlink()
    print(f"Removed {LABEL}. Recorded data is untouched.")


def status():
    if not PLIST.exists():
        print(f"Not installed. No plist at {PLIST}")
        return
    result = _launchctl("print", f"{_domain()}/{LABEL}")
    if result.returncode != 0:
        print(f"Installed at {PLIST}, but launchd does not have it loaded.")
        return
    wanted = ("state =", "pid =", "last exit code")
    for line in result.stdout.splitlines():
        if any(field in line for field in wanted):
            print(line.strip())
    log = LOGS / "recorder.log"
    if log.exists():
        lines = log.read_text(errors="replace").splitlines()
        print(f"\nLast lines of {log}:")
        for line in lines[-6:]:
            print(f"  {line}")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "status"
    if command == "install":
        install()
    elif command == "uninstall":
        uninstall()
    elif command == "status":
        status()
    else:
        print(__doc__)
        sys.exit(1)
