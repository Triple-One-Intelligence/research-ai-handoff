# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Run the full silver chain: bronze -> staging -> gold -> embeddings -> CSVs.

This is the automation entry point: after a (re-)harvest refreshes bronze,
running this rebuilds every silver artifact deterministically. Embedding is
delta-only thanks to the bronze embed cache, so incremental runs are cheap.

  cd api && PYTHONPATH=. python3 -m app.scripts.silver.run_all [--skip-embed]

Then load Neo4j with:  sudo bash scripts/import_neo4j_staging.sh
"""
from __future__ import annotations

import sys
import time

from app.scripts.silver import build, cluster, embed, export_neo4j, extract, validate


def main():
    skip_embed = "--skip-embed" in sys.argv
    steps = [
        ("extract bronze -> staging", extract.main),
        ("cluster persons", cluster.main),
        ("build gold tables", build.main),
        ("validate gold", validate.main),          # exits non-zero on failure
    ]
    if not skip_embed:
        steps.append(("embed outputs", embed.main))
    steps.append(("export neo4j csvs", export_neo4j.main))

    t0 = time.time()
    for name, fn in steps:
        print(f"\n##### {name} #####", flush=True)
        try:
            fn()
        except SystemExit as e:                    # validate.main exits explicitly
            if e.code:
                print(f"ABORT: step '{name}' failed")
                raise
    print(f"\nsilver chain complete in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
