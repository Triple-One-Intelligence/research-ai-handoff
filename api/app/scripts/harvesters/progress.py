# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""
Live progress dashboard for the harvest pipeline.

The dashboard is always rendered at the bottom of the terminal.
Log messages print above it without disruption.
Third-party stdout noise is suppressed during harvest.

# Drop-in replacement for the existing print() / print_progress() helpers,
# adding a fixed-position fancy dashboard with per-source bars, ETAs,
# rates measured from first-activity (not pipeline start), an embedding
# section, in-flight HTTP request counts, and a log handler that prints
# above the dashboard so logs and progress co-exist cleanly.
"""

import io
import logging
import re
import shutil
import sys
import threading
import time

log = logging.getLogger("harvest.progress")

_ANSI_RE = re.compile(r"\033\[[0-9;?]*[A-Za-z]")


def _term_width(default: int = 100) -> int:
    try:
        return shutil.get_terminal_size((default, 24)).columns
    except Exception:
        return default


def _truncate_visible(s: str, width: int) -> str:
    """Truncate a string to `width` visible columns, ignoring ANSI escapes, so
    a colored line never wraps onto a second physical row (which would corrupt
    the cursor-up redraw math). Resets color at the end if truncated."""
    if width <= 0:
        return s
    visible = 0
    out = []
    i = 0
    truncated = False
    while i < len(s):
        m = _ANSI_RE.match(s, i)
        if m:
            out.append(m.group())
            i = m.end()
            continue
        if visible >= width:
            truncated = True
            break
        out.append(s[i])
        visible += 1
        i += 1
    res = "".join(out)
    if truncated:
        res += _RST
    return res

# ── Characters ───────────────────────────────────────────────────────────
_FILL = "\u2588"
_EMPTY = "\u2591"
_BAR_W = 22

# ── ANSI ─────────────────────────────────────────────────────────────────
_RST = "\033[0m"
_B = "\033[1m"
_DIM = "\033[2m"
_RED = "\033[31m"
_GRN = "\033[32m"
_YEL = "\033[33m"
_CYA = "\033[36m"
_MAG = "\033[35m"
_UP = "\033[{}A"      # move cursor up N lines
_ERASE = "\033[J"     # erase from cursor to end of screen
_HIDE = "\033[?25l"   # hide cursor
_SHOW = "\033[?25h"   # show cursor
_SAVE = "\033[s"      # save cursor position
_RESTORE = "\033[u"   # restore cursor position

_PHASE_ICON = {
    "waiting": f"{_DIM}\u23f3{_RST}",       # hourglass
    "skipped": f"{_DIM}\u23ed{_RST}",       # skip
    "done": f"{_GRN}\u2714{_RST}",          # checkmark
    "done (empty)": f"{_GRN}\u2714{_RST}",
    "error": f"{_RED}\u2718{_RST}",          # cross
}


def _bar(cur: int, total: int) -> str:
    if total <= 0:
        pct_s = " ??%"
        filled = 0
    else:
        pct = min(cur / total, 1.0)
        pct_s = f"{pct:4.0%}"
        filled = int(_BAR_W * pct)
    return f"{_FILL * filled}{_EMPTY * (_BAR_W - filled)} {pct_s}"


def _rate_s(count: int, elapsed: float) -> str:
    if elapsed < 1 or count == 0:
        return ""
    r = count / elapsed
    if r >= 100:
        return f"{r:.0f}/s"
    if r >= 1:
        return f"{r:.1f}/s"
    r *= 60
    return f"{r:.0f}/m" if r >= 1 else ""


def _eta_s(done: int, total: int, elapsed: float) -> str:
    if done <= 0 or total <= 0 or elapsed < 2:
        return ""
    remaining = (total - done) * (elapsed / done)
    return _elapsed(remaining)


def _elapsed(secs: float) -> str:
    s = int(secs)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h{m:02d}m"
    if m:
        return f"{m}m{s:02d}s"
    return f"{s}s"


# ── Source progress ──────────────────────────────────────────────────────

class SourceProgress:
    __slots__ = ("name", "phase", "fetched", "total", "inserted", "errors",
                 "inflight", "started_at", "first_fetch_at", "first_insert_at",
                 "finished_at", "_lock")

    _TERMINAL = ("done", "done (empty)", "skipped", "error")

    def __init__(self, name: str):
        self.name = name
        self.phase = "waiting"
        self.fetched = 0
        self.total = 0
        self.inserted = 0
        self.errors = 0
        # Currently in-flight requests (HTTP calls outstanding). Lets the
        # dashboard show that the source is actively waiting on the network
        # vs idle/stuck. Increment before each request, decrement after.
        self.inflight = 0
        self.started_at = time.monotonic()
        # Set on the FIRST add_fetched / add_inserted call. Used to compute
        # rates from the moment work actually began, not from harvest start —
        # otherwise an early-waiting source has its rate dragged down by the
        # idle period before its turn came.
        self.first_fetch_at: float | None = None
        self.first_insert_at: float | None = None
        self.finished_at: float | None = None
        self._lock = threading.Lock()

    def set_phase(self, phase: str):
        with self._lock:
            self.phase = phase
            if phase in self._TERMINAL and self.finished_at is None:
                self.finished_at = time.monotonic()

    def add_fetched(self, n: int = 1):
        with self._lock:
            if self.first_fetch_at is None and n > 0:
                self.first_fetch_at = time.monotonic()
            self.fetched += n

    def set_total(self, n: int):
        with self._lock:
            self.total = n

    def add_total(self, n: int):
        with self._lock:
            self.total += n

    def add_inserted(self, n: int = 1):
        with self._lock:
            if self.first_insert_at is None and n > 0:
                self.first_insert_at = time.monotonic()
            self.inserted += n

    def add_error(self, n: int = 1):
        with self._lock:
            self.errors += n

    def inc_inflight(self, n: int = 1):
        with self._lock:
            self.inflight += n

    def dec_inflight(self, n: int = 1):
        with self._lock:
            self.inflight = max(0, self.inflight - n)

    def elapsed(self) -> float:
        end = self.finished_at if self.finished_at is not None else time.monotonic()
        return end - self.started_at

    def _rate_elapsed(self, first_at: float | None) -> float:
        """Seconds between first activity and now (or finish)."""
        if first_at is None:
            return 0.0
        end = self.finished_at if self.finished_at is not None else time.monotonic()
        return max(0.0, end - first_at)

    def render_line(self) -> str:
        """Single-line compact render for the dashboard."""
        with self._lock:
            phase = self.phase
            fetched = self.fetched
            total = self.total
            inserted = self.inserted
            errors = self.errors
            inflight = self.inflight
            fetch_el = self._rate_elapsed(self.first_fetch_at)
            insert_el = self._rate_elapsed(self.first_insert_at)

        icon = _PHASE_ICON.get(phase, f"{_CYA}\u25b6{_RST}")
        err = f" {_RED}{errors}err{_RST}" if errors else ""
        nm = f"{_B}{self.name:10s}{_RST}"

        # Sources without fetch/insert counters (e.g. the post-processing
        # pseudo-source) get a single-line render that just shows the phase.
        if fetched == 0 and inserted == 0 and total == 0:
            if phase in ("done", "done (empty)"):
                return f"  {icon} {nm} {_GRN}done{_RST}{err}"
            if phase == "error":
                return f"  {icon} {nm} {_RED}failed{_RST}{err}"
            if phase == "waiting":
                return f"  {icon} {nm} {_DIM}waiting{_RST}"
            return f"  {icon} {nm} {_CYA}{phase}{_RST}"

        # Terminal states — never show a rate, just final counts.
        if phase in ("skipped",):
            return f"  {icon} {nm} {_DIM}skipped{_RST}"
        if phase in ("done", "done (empty)"):
            return (f"  {icon} {nm} {_GRN}{fetched:,} fetched  "
                    f"{inserted:,} inserted{_RST}{err}")
        if phase == "error":
            return f"  {icon} {nm} {_RED}failed{_RST}{err}"

        # Active states — rates use time-since-first-activity, not harvest start.
        fetch_total = total if total > 0 else fetched
        fb = _bar(fetched, fetch_total) if fetch_total > 0 else f"{_DIM}...{_RST}"
        fr = _rate_s(fetched, fetch_el)
        frs = f" {_DIM}{fr}{_RST}" if fr else ""

        ins_total = fetched if fetched > 0 else total
        ib = _bar(inserted, ins_total) if ins_total > 0 else f"{_DIM}...{_RST}"
        ir = _rate_s(inserted, insert_el)
        irs = f" {_DIM}{ir}{_RST}" if ir else ""

        # ETA based on the slower of fetch or insert (also uses first-activity time).
        eta = ""
        if total > 0 and fetched > 0:
            eta = _eta_s(fetched, total, fetch_el)
        elif fetched > 0 and inserted > 0:
            eta = _eta_s(inserted, fetched, insert_el)
        eta_s = f"  {_DIM}ETA {eta}{_RST}" if eta else ""

        phase_s = f"{_CYA}{phase}{_RST}"
        # Show in-flight HTTP requests so the user can tell when a source
        # is actively waiting on the network vs idle/stuck.
        infl_s = f" {_DIM}({inflight} req in-flight){_RST}" if inflight else ""

        return (f"  {icon} {nm} {phase_s}{infl_s}{eta_s}{err}\n"
                f"       fetch  {_CYA}{fb}{_RST} {fetched:>7,}{frs}\n"
                f"       insert {_GRN}{ib}{_RST} {inserted:>7,}{irs}")


# ── Embedding progress ───────────────────────────────────────────────────

class EmbeddingProgress:
    def __init__(self):
        self.total_queued = 0
        self.embedded = 0
        self.errors = 0
        self.started_at = time.monotonic()
        # Set when the first embedding is actually completed (not when the
        # embedder starts) so the rate measures real throughput.
        self.first_embed_at: float | None = None
        self.finished_at: float | None = None
        self._lock = threading.Lock()

    def add_queued(self, n: int = 1):
        with self._lock:
            self.total_queued += n

    def update(self, embedded: int, errors: int):
        with self._lock:
            if self.first_embed_at is None and embedded > 0:
                self.first_embed_at = time.monotonic()
            self.embedded = embedded
            self.errors = errors
            # Auto-finalize once everything queued has been processed
            # (or errored out). Freezes the rate at "done" time.
            if (self.total_queued > 0
                    and self.embedded + self.errors >= self.total_queued
                    and self.finished_at is None):
                self.finished_at = time.monotonic()

    def render_line(self) -> str:
        with self._lock:
            q = self.total_queued
            e = self.embedded
            er = self.errors
            first = self.first_embed_at
            fin = self.finished_at
        nm = f"{_B}{'Embedding':10s}{_RST}"
        if q == 0 and e == 0:
            return f"  {_DIM}\u23f3{_RST} {nm} {_DIM}waiting for abstracts...{_RST}"

        # Done — show static line, no rate.
        if fin is not None:
            err = f" {_RED}{er}err{_RST}" if er else ""
            return (f"  {_GRN}\u2714{_RST} {nm} {_GRN}{e:,}/{q:,} embedded{_RST}{err}")

        # Active — rate uses time since first embedding actually finished.
        if first is None:
            el = 0.0
        else:
            el = time.monotonic() - first

        bar = _bar(e, q)
        r = _rate_s(e, el)
        rs = f" {_DIM}{r}{_RST}" if r else ""
        eta = _eta_s(e, q, el)
        etas = f"  {_DIM}ETA {eta}{_RST}" if eta else ""
        err = f" {_RED}{er}err{_RST}" if er else ""
        return f"  {_MAG}\u2726{_RST} {nm} {_MAG}{bar}{_RST} {e:>7,}/{q:,}{rs}{etas}{err}"


# ── Dashboard log handler ────────────────────────────────────────────────

class _DashboardLogHandler(logging.Handler):
    """Prints log records ABOVE the dashboard without disruption.

    Works by: saving cursor, moving above dashboard, printing, restoring.
    Only emits records at or above the configured level.
    """

    def __init__(self, dashboard: "PipelineProgress", stream=None):
        super().__init__()
        self._dashboard = dashboard
        self._stream = stream or sys.stderr

    def emit(self, record):
        try:
            d = self._dashboard

            # Warnings/errors are captured as dashboard debug values (a counter +
            # last message) shown on the dashboard's debug line.
            if record.levelno >= logging.WARNING:
                d.note_issue(record.getMessage())

            # Non-TTY (pipe / cron / podman exec without -t): cursor tricks
            # don't work — just print the line; _redraw_plain handles status.
            if not d._is_tty():
                self._stream.write(self.format(record) + "\n")
                self._stream.flush()
                return

            # On a TTY the 0.5s redraw loop is the SOLE terminal writer. Log
            # lines are NOT written here (except in verbose/DEBUG) — that's what
            # guarantees the dashboard can't be duplicated by a log line landing
            # mid-redraw. Progress is visible via the bars + phase; warnings and
            # errors via the debug line. Set LOG_LEVEL=DEBUG to stream every line.
            if not d._verbose:
                return

            msg = self.format(record)
            with d._render_lock:
                if d._num_lines > 0:
                    self._stream.write(f"\r{_UP.format(d._num_lines)}{_ERASE}")
                self._stream.write(msg + "\n")
                self._stream.flush()
                d._redraw()
        except Exception:
            self.handleError(record)


# ── Pipeline dashboard ───────────────────────────────────────────────────

class PipelineProgress:
    """Aggregates all sources and renders a fixed-position dashboard."""

    def __init__(self):
        self.sources: dict[str, SourceProgress] = {}
        self.embedding = EmbeddingProgress()
        self.started_at = time.monotonic()
        self._lock = threading.Lock()
        # Serializes ALL terminal output (redraws + log lines) so a log emit
        # from a worker thread can't interleave with a redraw from the progress
        # loop — that interleaving was what stacked duplicate dashboards.
        self._render_lock = threading.RLock()
        self._num_lines = 0
        self._stdout_suppressor = None
        # Errors are surfaced as dashboard debug values rather than thrashing
        # the screen. Full per-line logging above the dashboard only happens in
        # verbose (DEBUG) mode.
        from .config import LOG_LEVEL
        self._verbose = str(LOG_LEVEL).upper() == "DEBUG"
        self._log_issues = 0
        self._last_issue = ""

    def register(self, name: str) -> SourceProgress:
        sp = SourceProgress(name)
        with self._lock:
            self.sources[name] = sp
        return sp

    def install_log_handler(self):
        """Install a log handler that prints above the dashboard.

        Call this AFTER the dashboard has been printed at least once.
        Replaces the default stderr handler on the harvest logger.
        """
        harvest_logger = logging.getLogger("harvest")

        # Remove existing stderr handlers
        for h in harvest_logger.handlers[:]:
            if isinstance(h, logging.StreamHandler) and not isinstance(h, _DashboardLogHandler):
                harvest_logger.removeHandler(h)

        handler = _DashboardLogHandler(self)
        handler.setFormatter(logging.Formatter(
            f"{_DIM}%(asctime)s{_RST} %(message)s",
            datefmt="%H:%M:%S",
        ))
        from .config import LOG_LEVEL
        handler.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))
        harvest_logger.addHandler(handler)

    def suppress_stdout(self):
        """Redirect stdout to /dev/null to suppress third-party print() noise."""
        self._stdout_suppressor = sys.stdout
        sys.stdout = io.StringIO()

    def restore_stdout(self):
        if self._stdout_suppressor:
            sys.stdout = self._stdout_suppressor
            self._stdout_suppressor = None

    def elapsed(self) -> str:
        return _elapsed(time.monotonic() - self.started_at)

    def total_inserted(self) -> int:
        with self._lock:
            return sum(s.inserted for s in self.sources.values())

    def total_fetched(self) -> int:
        with self._lock:
            return sum(s.fetched for s in self.sources.values())

    def total_errors(self) -> int:
        with self._lock:
            return sum(s.errors for s in self.sources.values())

    @staticmethod
    def _is_tty() -> bool:
        """Cursor-up tricks only work on a real terminal. Without a TTY
        (cron, CI, piped output, podman exec without -t) we fall back to
        a plain line-based renderer that emits one summary line per tick
        instead of trying to overwrite the screen."""
        try:
            return sys.stderr.isatty()
        except Exception:
            return False

    def note_issue(self, msg: str):
        """Record a warning/error as a dashboard debug value (count + last
        message) instead of printing it over the dashboard."""
        with self._lock:
            self._log_issues += 1
            # Keep the first line only, trimmed, so it can't wrap the dashboard.
            self._last_issue = (msg or "").splitlines()[0][:80] if msg else ""

    def print_status(self):
        """Render dashboard at the bottom of the terminal."""
        with self._render_lock:
            if self._is_tty() and self._num_lines > 0:
                # \r first to guarantee column 0 before moving up, so the
                # erase-to-end-of-screen clears the whole previous frame.
                sys.stderr.write(f"\r{_UP.format(self._num_lines)}{_ERASE}")
            self._redraw()

    def _redraw(self):
        """Build and write dashboard lines."""
        if not self._is_tty():
            self._redraw_plain()
            return

        with self._render_lock:
            lines = []
            el = self.elapsed()
            tf = self.total_fetched()
            ti = self.total_inserted()
            te = self.total_errors()

            # Header
            err = f"  {_RED}{te} errors{_RST}" if te else ""
            lines.append(
                f"{_B}Harvest Pipeline{_RST}  {_DIM}[{el}]{_RST}  "
                f"fetched {_CYA}{tf:,}{_RST}  "
                f"inserted {_GRN}{ti:,}{_RST}"
                f"{err}"
            )
            lines.append(f"{_DIM}{'─' * 62}{_RST}")

            # Sources
            with self._lock:
                for sp in self.sources.values():
                    lines.append(sp.render_line())

            # Embedding
            lines.append(f"{_DIM}{'─' * 62}{_RST}")
            lines.append(self.embedding.render_line())

            # Debug line: aggregated warnings/errors (only when present). Keeps
            # error info visible without letting each one disrupt the dashboard.
            with self._lock:
                issues, last = self._log_issues, self._last_issue
            if issues:
                hint = "" if self._verbose else f" {_DIM}(LOG_LEVEL=DEBUG for detail){_RST}"
                tail = f" — {last}" if last else ""
                lines.append(f"{_YEL}⚠ {issues} warning(s)/error(s){_RST}{tail}{hint}")
            lines.append(f"{_DIM}{'─' * 62}{_RST}")

            # Truncate every line to width-1 so nothing wraps onto a second
            # physical row — a wrapped line (or a line filling the last column,
            # which auto-wraps on most terminals) throws off the cursor-up math
            # and is what makes the dashboard duplicate itself.
            width = max(_term_width() - 1, 20)
            lines = [_truncate_visible(ln, width) for ln in lines]

            output = "\n".join(lines) + "\n"
            self._num_lines = output.count("\n")
            sys.stderr.write(output)
            sys.stderr.flush()

    def _redraw_plain(self):
        """One-line-per-tick renderer for non-TTY environments. No ANSI,
        no cursor games — just a periodic compact status. Throttled to
        roughly once every few seconds so logs don't drown."""
        now = time.monotonic()
        last = getattr(self, "_last_plain_at", 0.0)
        if now - last < 5.0:
            return
        self._last_plain_at = now

        with self._lock:
            sources_summary = " | ".join(
                f"{sp.name}={sp.phase}({sp.fetched}f/{sp.inserted}i)"
                for sp in self.sources.values()
            )
        emb = self.embedding
        with emb._lock:
            emb_part = f"emb={emb.embedded}/{emb.total_queued}"
        line = (
            f"[{self.elapsed()}] fetched={self.total_fetched():,} "
            f"inserted={self.total_inserted():,}  {sources_summary}  {emb_part}\n"
        )
        sys.stderr.write(line)
        sys.stderr.flush()

    def print_final(self):
        """Replace dashboard with a final summary."""
        self.restore_stdout()

        # Clear dashboard (only on TTY — no point in writing cursor escapes
        # to a pipe/log file)
        with self._render_lock:
            if self._is_tty() and self._num_lines > 0:
                sys.stderr.write(f"{_UP.format(self._num_lines)}{_ERASE}")
                sys.stderr.flush()
            self._num_lines = 0

        # Restore normal logging
        harvest_logger = logging.getLogger("harvest")
        for h in harvest_logger.handlers[:]:
            if isinstance(h, _DashboardLogHandler):
                harvest_logger.removeHandler(h)
        # Re-add a normal handler
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)-7s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        ))
        harvest_logger.addHandler(handler)

        el = self.elapsed()
        tf = self.total_fetched()
        ti = self.total_inserted()
        te = self.total_errors()

        log.info("")
        log.info("%s=== Harvest Complete ===%s  %s", _B, _RST, el)
        log.info("")
        for name, sp in self.sources.items():
            status = sp.phase
            r = _rate_s(sp.inserted, sp.elapsed())
            rs = f" @ {r}" if r else ""
            err = f" ({sp.errors} errors)" if sp.errors else ""
            log.info("  %-10s  %6s fetched  %6s inserted  %s%s%s",
                     name, f"{sp.fetched:,}", f"{sp.inserted:,}", status, rs, err)

        emb = self.embedding
        if emb.total_queued > 0 or emb.embedded > 0:
            log.info("")
            log.info("  Embedding   %d/%d completed (%d errors)",
                     emb.embedded, emb.total_queued, emb.errors)
        log.info("")
        log.info("  TOTAL       %s fetched  %s inserted%s",
                 f"{tf:,}", f"{ti:,}",
                 f"  {_RED}{te} errors{_RST}" if te else "")
        log.info("")
