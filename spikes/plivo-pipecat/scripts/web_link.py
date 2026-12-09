"""Print the browser call page link (it carries SPIKE_SECRET, so don't share it).

docker compose exec spike python scripts/web_link.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spike.config import SPIKE_SECRET  # noqa: E402

if not SPIKE_SECRET:
    raise SystemExit("SPIKE_SECRET is empty in .env")
print(f"http://localhost:7860/web?k={SPIKE_SECRET}")
