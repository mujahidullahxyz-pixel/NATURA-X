"""Container health check: exit 0 when a worker heartbeat is recent."""

from __future__ import annotations

import sys

from .worker import active_workers


def main(max_age_seconds: int = 30) -> int:
    workers = active_workers(max_age_seconds=max_age_seconds)
    if not workers:
        print("no active worker heartbeat", file=sys.stderr)
        return 1
    print(f"{len(workers)} active worker(s): " + ", ".join(w["id"] for w in workers))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
