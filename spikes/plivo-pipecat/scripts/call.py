"""Place ONE outbound test call via the Plivo REST API.

Safety: only dials numbers listed in TEST_TO_NUMBER (comma-separated allowlist of your
own consenting numbers). There is no option to dial anything else.

Usage (inside the container):
  python scripts/call.py                          # defaults from .env
  python scripts/call.py --lang te --stt sarvam --tts cartesia --fmt mulaw8k
  python scripts/call.py --to 2                    # 2nd number in TEST_TO_NUMBER
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import urlencode

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from spike.config import (  # noqa: E402
    AUDIO_FORMATS,
    LANGUAGES,
    LLM_PROVIDERS,
    SPIKE_SECRET,
    STT_PROVIDERS,
    TTS_PROVIDERS,
    default_config,
    env,
    mask,
    normalize_in_number,
    with_overrides,
)


def main() -> int:
    p = argparse.ArgumentParser(description="Place one Plivo test call")
    p.add_argument("--lang", choices=LANGUAGES)
    p.add_argument("--stt", choices=STT_PROVIDERS)
    p.add_argument("--tts", choices=TTS_PROVIDERS)
    p.add_argument("--llm", choices=LLM_PROVIDERS)
    p.add_argument("--model", help="LLM model override")
    p.add_argument("--fmt", choices=list(AUDIO_FORMATS))
    p.add_argument("--turn", choices=["timeout", "smart"], help="turn detection strategy")
    p.add_argument("--to", type=int, default=1, help="index into TEST_TO_NUMBER list (1-based)")
    args = p.parse_args()

    required = ("PLIVO_AUTH_ID", "PLIVO_AUTH_TOKEN", "PLIVO_FROM_NUMBER", "TEST_TO_NUMBER")
    missing = [n for n in (*required, "PUBLIC_HOST") if not env(n)]
    if not SPIKE_SECRET:
        missing.append("SPIKE_SECRET")
    if missing:
        print(f"Missing in .env: {', '.join(missing)}", file=sys.stderr)
        return 2

    allowlist = [normalize_in_number(n) for n in env("TEST_TO_NUMBER").split(",") if n.strip()]
    if not 1 <= args.to <= len(allowlist):
        print(f"--to must be between 1 and {len(allowlist)}", file=sys.stderr)
        return 2
    to_number = allowlist[args.to - 1]
    from_number = normalize_in_number(env("PLIVO_FROM_NUMBER"))

    cfg = with_overrides(
        default_config(),
        language=args.lang,
        stt=args.stt,
        tts=args.tts,
        llm=args.llm,
        llm_model=args.model,
        audio_format=args.fmt,
        turn=args.turn,
    )

    host = env("PUBLIC_HOST")
    secret_q = urlencode({"k": SPIKE_SECRET})
    body = {
        "from": from_number,
        "to": to_number,
        "answer_url": f"https://{host}/answer?{secret_q}&{urlencode({'c': cfg.encode()})}",
        "answer_method": "POST",
        "hangup_url": f"https://{host}/hangup?{secret_q}",
        "hangup_method": "POST",
        "ring_timeout": 30,
        "time_limit": 300,
    }
    auth_id = env("PLIVO_AUTH_ID")
    resp = httpx.post(
        f"https://api.plivo.com/v1/Account/{auth_id}/Call/",
        json=body,
        auth=(auth_id, env("PLIVO_AUTH_TOKEN")),
        timeout=20,
    )
    if resp.status_code != 201:
        print(f"Plivo error {resp.status_code}: {resp.text}", file=sys.stderr)
        return 1
    data = resp.json()
    print(f"Calling {mask(to_number)} from {mask(from_number)}  combo={cfg.label}")
    print(f"request_uuid={data.get('request_uuid')}  message={data.get('message')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
