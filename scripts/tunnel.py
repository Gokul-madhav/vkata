"""Start ngrok for the api (HTTPS) and voice-engine (WSS) and print the .env lines to use.

Usage: python scripts/tunnel.py              (or `make tunnel`): print the .env lines
       python scripts/tunnel.py --write-env  write them into .env and restart the stack to apply
                                             (used by start-vakta.bat)

Fixed address: put your free ngrok domain in .env as NGROK_API_DOMAIN (dashboard.ngrok.com →
Domains), e.g. NGROK_API_DOMAIN=calm-otter-12.ngrok-free.app. Then one fixed public address
serves both: call audio (/ws/plivo) goes to the voice-engine, everything else to the api. It
stays the same on every start, so Plivo, lead-page links and website forms never need
updating. (A free account has one domain, and every endpoint on it shares it, so the
voice-engine sits behind an internal ngrok endpoint instead of its own address.)

If ngrok stops on its own, it is started again after a few seconds.
Stop with Ctrl+C. Standard library only, so it runs on the host without installing anything.
See docs/runbooks/local-tunnel.md.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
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


def wait_for_tunnels(timeout_s: float = 20, *, fatal: bool = True) -> dict[str, str] | None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(AGENT_API, timeout=2) as resp:
                tunnels = json.load(resp)["tunnels"]
            urls = {
                t["name"]: t["public_url"] for t in tunnels if t["public_url"].startswith("https")
            }
            if fixed_domain() and "api" in urls:
                return {"api": urls["api"], "voice": urls["api"]}  # same address, routed by path
            if {"api", "voice"} <= urls.keys():
                return urls
        except OSError:
            pass
        time.sleep(0.5)
    if not fatal:
        return None
    sys.exit("ngrok did not report both tunnels. Check the ngrok output above.")


ENV_FILE = ROOT / ".env"
DOMAIN_KEY = "NGROK_API_DOMAIN"
_DOMAIN = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")


def env_value(key: str) -> str:
    if not ENV_FILE.exists():
        return ""
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        k, _, v = line.partition("=")
        if k.strip() == key and not line.lstrip().startswith("#"):
            return v.split("#", 1)[0].strip().strip("\"'")
    return ""


VOICE_INTERNAL = "https://vkata-voice.internal"
FIXED_CONFIG = """# Written by scripts/tunnel.py for NGROK_API_DOMAIN. One public address:
# call audio (/ws/plivo) -> voice-engine (internal endpoint), everything else -> api.
version: "3"
endpoints:
  - name: api
    url: https://{domain}
    upstream:
      url: 8000
    traffic_policy:
      on_http_request:
        - expressions:
            - "req.url.path.startsWith('/ws/plivo')"
          actions:
            - type: forward-internal
              config:
                url: {voice}
  - name: voice
    url: {voice}
    upstream:
      url: 8001
"""


def fixed_domain() -> str:
    raw = env_value(DOMAIN_KEY).lower().removeprefix("https://").rstrip("/")
    if raw and not _DOMAIN.match(raw):
        sys.exit(f"{DOMAIN_KEY} in .env is not a domain name: {raw!r}")
    return raw


def project_config() -> str:
    """The project tunnels; with NGROK_API_DOMAIN, one fixed address that serves both."""
    domain = fixed_domain()
    if not domain:
        return str(PROJECT_CONFIG)
    out = Path(tempfile.gettempdir()) / "vkata-ngrok.yml"
    out.write_text(FIXED_CONFIG.format(domain=domain, voice=VOICE_INTERNAL), encoding="utf-8")
    return str(out)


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


def start(cmd: list[str]) -> subprocess.Popen[bytes]:
    return subprocess.Popen(cmd)  # noqa: S603 - fixed argv


def main() -> int:
    write = "--write-env" in sys.argv[1:]
    if not shutil.which("ngrok"):
        sys.exit("ngrok is not installed: https://ngrok.com/download")
    fixed = bool(env_value(DOMAIN_KEY))
    cmd = [
        NGROK,
        "start",
        "--all",
        "--config",
        default_config(),
        "--config",
        project_config(),
        "--log",
        "stdout",
        "--log-level",
        "warn",
    ]
    proc = start(cmd)
    try:
        urls = wait_for_tunnels()
        assert urls is not None  # noqa: S101 - fatal=True exits instead
        voice_ws = "wss://" + urls["voice"].removeprefix("https://")
        values = {"PUBLIC_API_URL": urls["api"], "PUBLIC_VOICE_WS_URL": voice_ws}
        if write:
            write_env(values)
            print(
                "\nTunnels are up. .env updated; restarting the services that use these URLs...\n"
            )
            subprocess.run(["docker", "compose", "up", "-d", "--wait"], cwd=ROOT, check=False)  # noqa: S607
            print("\nReady for real phone calls:")
        else:
            print("\nTunnels are up. Put these in .env, then `make up` to apply:\n")
        for key, value in values.items():
            print(f"{key}={value}")
        if fixed:
            print(f"\nThe api address is fixed ({DOMAIN_KEY}).")
            print("Keep this window open; Ctrl+C to stop.\n")
        else:
            print(
                f"\nFree ngrok URLs change on every restart. Set {DOMAIN_KEY} in .env for a fixed "
                "api address.\nKeep this window open; Ctrl+C to stop.\n"
            )
        # Keep the tunnel up: ngrok sometimes drops (network change, laptop sleep).
        while True:
            code = proc.wait()
            print(f"\nngrok stopped (exit {code}). Starting it again in 5 seconds; Ctrl+C to quit.")
            time.sleep(5)
            proc = start(cmd)
            new = wait_for_tunnels(30, fatal=False)
            if new is None:  # no network yet, or the domain is still held: try again
                proc.terminate()
                continue
            if (new["api"], new["voice"]) != (urls["api"], urls["voice"]):
                urls = new
                values = {
                    "PUBLIC_API_URL": urls["api"],
                    "PUBLIC_VOICE_WS_URL": "wss://" + urls["voice"].removeprefix("https://"),
                }
                if write:
                    write_env(values)
                    subprocess.run(
                        ["docker", "compose", "up", "-d", "--wait"],  # noqa: S607
                        cwd=ROOT,
                        check=False,
                    )
                print("New addresses:", *(f"{k}={v}" for k, v in values.items()), sep="\n  ")
            print("Tunnel is back up.")
    except KeyboardInterrupt:
        proc.terminate()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
