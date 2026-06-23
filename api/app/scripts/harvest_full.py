# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""
Full harvest orchestrator: run all sources in parallel, capture into bronze.

The harvest's durable product is the **bronze raw store** — every upstream HTTP
payload is captured transparently at the fetcher level (``harvesters/raw_store.py``).
Nothing is written to a live database here: the typed Neo4j graph is rebuilt
offline from bronze by the silver chain (``app/scripts/silver/run_all.py``) and
imported via ``scripts/import_neo4j_staging.sh``.

Re-running a harvest is incremental for free: cached responses are served from
bronze (set ``BRONZE_REFRESH=1`` to force fresh fetches of changing endpoints).

Run inside the API container::

    python -m app.scripts.harvest_full [--demo]

Or via Makefile::

    make harvest
    make harvest-demo
"""

import argparse
import asyncio
import faulthandler
import logging
import signal
import sys
import time

# Debug dump: write to a log file so dashboard refresh doesn't clobber output.
# Falls back gracefully if the path isn't writable (e.g. read-only filesystem).
_DEBUG_LOG = None
for _path in ("/work/harvest_debug.log", "/tmp/harvest_debug.log"):
    try:
        _DEBUG_LOG = open(_path, "a", buffering=1)
        break
    except OSError:
        continue

if _DEBUG_LOG is not None:
    faulthandler.enable(file=_DEBUG_LOG)
    try:
        faulthandler.register(signal.SIGUSR1, file=_DEBUG_LOG, all_threads=True)
    except (AttributeError, ValueError):
        pass

from .harvesters import raw_store
from .harvesters.config import UUSTAFF_URL, setup_logging
from .harvesters.sink import HarvestSink
from .harvesters.progress import PipelineProgress

log = logging.getLogger("harvest")


async def run_pipeline(demo: bool = False):
    """Run all harvesters in parallel; bronze capture happens inside the fetchers."""
    started = time.monotonic()

    if not raw_store.enabled():
        log.error("BRONZE_DIR is not set — the raw store is the harvest's only "
                  "output, refusing to run without it. Set BRONZE_DIR (see "
                  "docs/harvest-pipeline.md).")
        sys.exit(2)

    progress = PipelineProgress()
    sink = HarvestSink()

    _install_hard_sigint()

    from .harvesters.rsd import harvest_rsd
    from .harvesters.yoda import harvest_yoda
    from .harvesters.openalex import harvest_openalex
    from .harvesters.pure import harvest_pure
    from .harvesters.uustaff import harvest_uustaff

    rsd_progress = progress.register("RSD")
    yoda_progress = progress.register("Yoda")

    harvester_tasks = [
        harvest_rsd(sink, rsd_progress),
        harvest_yoda(sink, yoda_progress),
    ]
    source_names = ["RSD", "Yoda"]

    if not demo:
        pure_progress = progress.register("Pure")
        openalex_progress = progress.register("OpenAlex")
        harvester_tasks.extend([
            harvest_pure(sink, pure_progress),
            harvest_openalex(sink, openalex_progress),
        ])
        source_names.extend(["Pure", "OpenAlex"])
        # UU staff pages: skips cleanly if UUSTAFF_URL is empty (other tenants
        # may not have a staff pages site), so it's safe to always register.
        if UUSTAFF_URL:
            uustaff_progress = progress.register("UUstaff")
            harvester_tasks.append(harvest_uustaff(sink, uustaff_progress))
            source_names.append("UUstaff")

    stop_progress = asyncio.Event()

    progress.print_status()
    progress.install_log_handler()
    progress.suppress_stdout()

    async def _progress_loop():
        while not stop_progress.is_set():
            progress.print_status()
            await asyncio.sleep(0.5)

    progress_task = asyncio.create_task(_progress_loop())

    mode = "demo (RSD + Yoda)" if demo else "full (all sources)"
    log.info("Starting %s harvest", mode)

    results = await asyncio.gather(*harvester_tasks, return_exceptions=True)
    for name, result in zip(source_names, results):
        if isinstance(result, Exception):
            log.exception("Harvester %s raised an exception", name, exc_info=result)

    await sink.close()

    stop_progress.set()
    await progress_task
    progress.print_final()

    try:
        log.info("Bronze store after harvest: %s", raw_store.stats())
    except Exception:
        log.debug("raw_store.stats() unavailable", exc_info=True)

    elapsed = time.monotonic() - started
    log.info("Harvest complete in %dm%ds — next: rebuild silver "
             "(python -m app.scripts.silver.run_all) and import the staging graph.",
             int(elapsed // 60), int(elapsed % 60))


def _install_excepthook():
    def hook(exc_type, exc, tb):
        log.error("UNCAUGHT %s: %s", exc_type.__name__, exc, exc_info=(exc_type, exc, tb))
    sys.excepthook = hook
    def thread_hook(args):
        log.error("UNCAUGHT in thread %s", args.thread.name,
                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    import threading
    threading.excepthook = thread_hook


def _install_hard_sigint():
    """Make Ctrl-C and typing "exit" actually kill this process.

    Fetches run in asyncio.to_thread worker threads, which are non-daemon —
    Python's interpreter shutdown waits for them, so a single KeyboardInterrupt
    during a long network fetch appears to hang. Schedule a hard exit instead;
    a second Ctrl-C exits immediately. A daemon thread on stdin lets "exit",
    "quit" or "q" trigger the same shutdown when run with ``podman exec -it``.
    """
    import os as _os
    import threading

    loop = asyncio.get_running_loop()
    state = {"count": 0}

    def _shutdown():
        state["count"] += 1
        if state["count"] == 1:
            sys.stderr.write(
                "\n[harvest] Shutting down — exiting in 3s. "
                "Press Ctrl-C or type exit again to force-exit now.\n"
            )
            sys.stderr.flush()
            t = threading.Timer(3.0, lambda: _os._exit(130))
            t.daemon = True
            t.start()
        else:
            sys.stderr.write("\n[harvest] Force-exiting now.\n")
            sys.stderr.flush()
            _os._exit(130)

    try:
        loop.add_signal_handler(signal.SIGINT, _shutdown)
        loop.add_signal_handler(signal.SIGTERM, _shutdown)
    except (NotImplementedError, OSError):
        pass  # Windows or not main thread

    def _stdin_watcher():
        try:
            for line in sys.stdin:
                if line.strip().lower() in ("exit", "quit", "q"):
                    _shutdown()
                    break
        except (EOFError, OSError):
            pass  # stdin closed or not readable — no-op

    t = threading.Thread(target=_stdin_watcher, name="exit-watcher", daemon=True)
    t.start()


def main():
    _install_excepthook()
    setup_logging()
    parser = argparse.ArgumentParser(
        description="Harvest all sources into the bronze raw store."
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Demo harvest: RSD + Yoda only.",
    )
    args = parser.parse_args()

    try:
        asyncio.run(run_pipeline(demo=args.demo))
        sys.exit(0)
    except SystemExit as e:
        if e.code not in (0, None):
            log.error("Harvest aborted with sys.exit(%s)", e.code)
        raise
    except KeyboardInterrupt:
        sys.exit(130)
    except BaseException:
        log.exception("Harvest crashed at top level")
        sys.exit(1)


if __name__ == "__main__":
    main()
