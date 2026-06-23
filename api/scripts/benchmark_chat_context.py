# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Benchmark chat model latency at different Ollama context window sizes.

Run on the production A10 host (or any machine with Ollama and the chat model loaded):

    cd api
    AI_SERVICE_URL=http://localhost:11434 python -m scripts.benchmark_chat_context

Use the printed table to pick CHAT_CONTEXT_WINDOW for prod — target under 20s for a
~400-token reply and VRAM headroom for concurrent embed work on CPU.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass

import httpx

# Default context sizes to compare; 8192 is the historical prod value.
DEFAULT_CONTEXT_SIZES = (8192, 16384, 32768)
# Short user message plus a filler block approximating a layman-sized prompt.
FILLER_CHARS = 12_000
NUM_PREDICT = 256


@dataclass(frozen=True)
class BenchmarkRow:
    """One row of benchmark output for a single context size."""

    num_ctx: int
    load_seconds: float | None
    generate_seconds: float
    eval_count: int
    vram_mib: int | None
    error: str | None = None


def _nvidia_vram_mib() -> int | None:
    """Return total used VRAM in MiB when nvidia-smi is available."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        line = proc.stdout.strip().splitlines()[0]
        return int(line.strip())
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _warmup(client: httpx.Client, base_url: str, model: str, num_ctx: int) -> float | None:
    """Send a tiny request so the model loads at the requested context size."""
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with OK."}],
        "stream": False,
        "options": {"num_ctx": num_ctx, "num_predict": 8},
    }
    started = time.perf_counter()
    try:
        resp = client.post(f"{base_url}/api/chat", json=payload, timeout=600.0)
        resp.raise_for_status()
    except httpx.HTTPError:
        return None
    return time.perf_counter() - started


def _benchmark_once(
    client: httpx.Client,
    *,
    base_url: str,
    model: str,
    num_ctx: int,
) -> BenchmarkRow:
    """Measure one non-streaming chat call at ``num_ctx``."""
    filler = "Publication evidence line.\n" * (FILLER_CHARS // 24)
    user_prompt = (
        "Summarise the research themes implied by the following notes in two short paragraphs.\n\n"
        f"{filler}"
    )
    load_seconds = _warmup(client, base_url, model, num_ctx)
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": user_prompt}],
        "stream": False,
        "options": {"num_ctx": num_ctx, "num_predict": NUM_PREDICT},
    }
    started = time.perf_counter()
    try:
        resp = client.post(f"{base_url}/api/chat", json=payload, timeout=600.0)
        resp.raise_for_status()
        body = resp.json()
        generate_seconds = time.perf_counter() - started
        eval_count = int(body.get("eval_count") or 0)
        return BenchmarkRow(
            num_ctx=num_ctx,
            load_seconds=load_seconds,
            generate_seconds=generate_seconds,
            eval_count=eval_count,
            vram_mib=_nvidia_vram_mib(),
        )
    except httpx.HTTPError as exc:
        return BenchmarkRow(
            num_ctx=num_ctx,
            load_seconds=load_seconds,
            generate_seconds=time.perf_counter() - started,
            eval_count=0,
            vram_mib=_nvidia_vram_mib(),
            error=str(exc),
        )


def _print_table(rows: list[BenchmarkRow]) -> None:
    """Print a human-readable summary table."""
    print()
    print(f"{'num_ctx':>8}  {'load_s':>8}  {'gen_s':>8}  {'tok/s':>8}  {'vram_MiB':>9}  status")
    print("-" * 60)
    for row in rows:
        if row.error:
            status = f"ERROR: {row.error[:40]}"
            tok_s = "—"
        else:
            status = "ok"
            tok_s = f"{row.eval_count / row.generate_seconds:.1f}" if row.generate_seconds > 0 else "—"
        load = f"{row.load_seconds:.2f}" if row.load_seconds is not None else "—"
        vram = str(row.vram_mib) if row.vram_mib is not None else "—"
        print(
            f"{row.num_ctx:>8}  {load:>8}  {row.generate_seconds:>8.2f}  {tok_s:>8}  {vram:>9}  {status}"
        )
    print()


def main(argv: list[str] | None = None) -> int:
    """Run benchmarks and print JSON + table to stdout."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default=os.environ.get("AI_SERVICE_URL", "http://localhost:11434"),
        help="Ollama base URL (default: AI_SERVICE_URL or http://localhost:11434)",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("CHAT_MODEL", "command-r:7b"),
        help="Chat model tag (default: CHAT_MODEL or command-r:7b)",
    )
    parser.add_argument(
        "--context-sizes",
        default=",".join(str(n) for n in DEFAULT_CONTEXT_SIZES),
        help="Comma-separated num_ctx values to benchmark",
    )
    args = parser.parse_args(argv)
    sizes = [int(part.strip()) for part in args.context_sizes.split(",") if part.strip()]
    rows: list[BenchmarkRow] = []
    with httpx.Client() as client:
        for num_ctx in sizes:
            print(f"Benchmarking num_ctx={num_ctx} …", file=sys.stderr, flush=True)
            rows.append(
                _benchmark_once(client, base_url=args.url.rstrip("/"), model=args.model, num_ctx=num_ctx)
            )
    _print_table(rows)
    print(json.dumps([row.__dict__ for row in rows], indent=2))
    failed = sum(1 for row in rows if row.error)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
