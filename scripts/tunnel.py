"""Start ngrok for the api (HTTPS) and voice-engine (WSS) and print the .env lines to use.

Usage: python scripts/tunnel.py              (or `make tunnel`): print the .env lines
       python scripts/tunnel.py --write-env  write them into .env and restart the stack to apply
                                             (used by start-vakta.bat)
Stop with Ctrl+C. Standard library only, so it runs on the host without installing anything.
See docs/runbooks/local-tunnel.md.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT_CONFIG = ROOT / "infra" / "ngrok" / "ngrok.yml"
AGENT_API = "http://127.0.0.1:4040/api/tunnels"
NGROK = shutil.which("ngrok") or "ngrok"


def default_config() -> str:
    """Path of the user's own ngrok config (holds the authtoken)."""
    out = subprocess.run(  # noqa: S603 - fixed argv
        [NGROK, "config", "check"], capture_output=True, text=True, check=False
    ).stdout
    marker = "configuration file at "
    if marker not in out:
        sys.exit("ngrok has no valid config. Run: ngrok config add-authtoken <your-token>")
    return out.split(marker, 1)[1].strip()


def wait_for_tunnels(timeout_s: float = 20) -> dict[str, str]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(AGENT_API, timeout=2) as resp:
                tunnels = json.load(resp)["tunnels"]
            urls = {
                t["name"]: t["public_url"] for t in tunnels if t["public_url"].startswith("https")
            }
            if {"api", "voice"} <= urls.keys():
                return urls
        except OSError:
            pass
        time.sleep(0.5)
    sys.exit("ngrok did not report both tunnels. Check the ngrok output above.")


ENV_FILE = ROOT / ".env"


def write_env(values: dict[str, str]) -> None:
    """Replace (or add) KEY=value lines in .env; every other line is kept as it is."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    done: set[str] = set()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in values and not line.lstrip().startswith("#"):
            lines[i] = f"{key}={values[key]}"
            done.add(key)
    lines += [f"{k}={v}" for k, v in values.items() if k not in done]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    write = "--write-env" in sys.argv[1:]
    if not shutil.which("ngrok"):
        sys.exit("ngrok is not installed: https://ngrok.com/download")
    cmd = [
        NGROK,
        "start",
        "--all",
        "--config",
        default_config(),
        "--config",
        str(PROJECT_CONFIG),
        "--log",
        "stdout",
        "--log-level",
        "warn",
    ]
    proc = subprocess.Popen(cmd)  # noqa: S603 - fixed argv
    try:
        urls = wait_for_tunnels()
        voice_ws = "wss://" + urls["voice"].removeprefix("https://")
        values = {"PUBLIC_API_URL": urls["api"], "PUBLIC_VOICE_WS_URL": voice_ws}
        if write:
            write_env(values)
            print("\nTunnels are up. .env updated; restarting the services that use these URLs...\n")
            subprocess.run(["docker", "compose", "up", "-d", "--wait"], cwd=ROOT, check=False)  # noqa: S603,S607
            print("\nReady for real phone calls:")
        else:
            print("\nTunnels are up. Put these in .env, then `make up` to apply:\n")
        for key, value in values.items():
            print(f"{key}={value}")
        print("\nFree ngrok URLs change on every restart. Keep this window open; Ctrl+C to stop.\n")
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
