"""CLI script to purge expired memory pointers."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Ensure backend root is importable when invoked as `python scripts/purge_expired_pointers.py`
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings  # noqa: E402
from app.database import Database  # noqa: E402
from app.services.pointer_service import purge_expired_pointers  # noqa: E402


async def main() -> int:
    settings = get_settings()
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            deleted = await purge_expired_pointers(session)
        print(f"Purged {deleted} expired pointer(s).")
        return 0
    finally:
        await db.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
