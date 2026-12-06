"""Apply database migrations, then exit. Used by container entrypoints."""

from __future__ import annotations

import logging
import sys

from .migrations_runner import current_revision, run_migrations


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    run_migrations()
    print(f"migrations applied; current revision = {current_revision()}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
