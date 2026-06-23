# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""CLI for the bronze raw-storage layer.

    python -m app.scripts.bronze stats      # summarise the raw store

Reads ``BRONZE_DIR`` (set by `make harvest` / `make bronze-stats`). The raw
store itself is populated transparently during a harvest — see
``harvesters/raw_store.py`` and ``docs/bronze-layer-spec.md``.
"""

import json
import sys

from .harvesters import raw_store


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "stats"
    if not raw_store.enabled():
        print("BRONZE_DIR is not set — raw store disabled. "
              "Run via `make harvest-raw` / `make bronze-stats`.")
        return
    if cmd == "stats":
        print(json.dumps(raw_store.stats(), indent=2))
    else:
        print(f"unknown command: {cmd!r} (supported: stats)")


if __name__ == "__main__":
    main()
