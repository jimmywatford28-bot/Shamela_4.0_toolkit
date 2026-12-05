#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shamela editor — a small local app for editing the catalogue of the new
Shamela (the one whose home folder holds database/master.db).

It edits, in the live database, exactly the rows the program itself reads:

    category(category_id, category_name, category_order)
    book(book_id, book_name, book_category, main_author, authors, book_date, hidden, ...)
    author(author_id, author_name, death_number, death_text, alpha)
    author_book(author_id, book_id)   coauthor_book(author_id, book_id)

Nothing is written in place without a full copy of master.db being taken first
(database/backups/), so every change can be undone from the browser.

Run it with:      python3 tools/shamela_editor.py --app-home /path/with/database
It then serves the interface on http://127.0.0.1:8765 (Arabic/English).

V1.0 — environment: Python 3.8+, no third-party package.
"""

import argparse
import base64
import glob
import traceback
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import hashlib
import tempfile
import threading
import time
import urllib.parse
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import textimport
except Exception as _textimport_error:            # noqa: BLE001
    textimport = None
    _TEXTIMPORT_WHY = str(_textimport_error)
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

VERSION = "4.11.17"
EDITOR_STATE = "shamela-editor.json"
MIME = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
        ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json; charset=utf-8"}

ROOT = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.join(os.path.dirname(ROOT), "ui")
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".shamela-editor.json")
DEFAULT_LOG = os.path.join(os.path.dirname(ROOT), "editor.log")
LOG_PATH = os.environ.get("SHAMELA_EDITOR_LOG") or DEFAULT_LOG
VERBOSE = os.environ.get("SHAMELA_EDITOR_VERBOSE") == "1"
_error_seq = [0]


def log(level, message):
    """Everything worth knowing goes to editor.log and, for errors, to the terminal."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {level:<5} {message}"
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass
    if level in ("ERROR", "WARN") or VERBOSE:
        print(line, file=sys.stderr, flush=True)


def next_error_id():
    _error_seq[0] += 1
    return f"E-{time.strftime('%m%d-%H%M%S')}-{_error_seq[0]}"


# ---------------------------------------------------------------------------
# importing an old Shamela library: one job at a time, in the background
#
# `bok2shamela.py oldimport` takes a long time (it reads every old book out of Access and
# writes it into the new index), so it cannot run inside a request. The editor starts it in
# a thread, reads its stdout line by line, and the screen polls; the progress bars are the
# importer's own [n/N] lines, not an estimate made up here.
# ---------------------------------------------------------------------------

OLD_JOBS = {}
OLD_JOB_LOCK = threading.Lock()
OLD_JOB_KEEP = 4
_job_seq = 0


def _next_job_id(prefix):
    global _job_seq
    with OLD_JOB_LOCK:
        _job_seq += 1
        return f"{prefix}-{int(time.time() * 1000)}-{_job_seq}"


def report_path(home, kind="import"):
    """<app-home>/logs/<kind>-YYYY-MM-DD-HHMM.log — one file per run, never overwritten."""
    folder = os.path.join(home or "", "logs")
    stamp = time.strftime("%Y-%m-%d-%H%M")
    name = f"{kind}-{stamp}.log"
    path = os.path.join(folder, name)
    bump = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{kind}-{stamp}-{bump}.log")
        bump += 1
    return path


def failed_report_path(log_path):
    if not log_path:
        return None
    stem, _ext = os.path.splitext(log_path)
    return stem + "-failed.txt"


def _old_job_public(job):
    with OLD_JOB_LOCK:
        snap = {key: job.get(key) for key in
                ("id", "kind", "running", "finished", "cancelled", "error", "total", "done",
                 "written", "skipped", "failed", "current", "started", "ended",
                 "result", "cached_at", "report_path", "failed_report_path")}
        snap["lines"] = list(job.get("lines") or [])
        return snap


def _old_job_update(job, **changes):
    with OLD_JOB_LOCK:
        job.update(changes)


def _old_job_line(job, line):
    with OLD_JOB_LOCK:
        lines = job.setdefault("lines", [])
        lines.append(line)
        if len(lines) > 400:
            del lines[:-400]


def _popen_group_kwargs():
    """Put background worker subtrees in their own process group so cancelling kills
    both the Python driver AND any child JVM (`ShamelaFastIndex` / `ShamelaIndex`)."""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)}
    return {"start_new_session": True}


def _kill_process_tree(proc, grace=1.8):
    """Graceful terminate first (so SQLite WAL & temp state roll back), then reap the
    entire process tree if the worker or any child JVM stays alive or keeps pipes open."""
    if proc is None:
        return
    pid = getattr(proc, "pid", None)
    if os.name == "nt":
        try:
            if proc.poll() is None:
                ctrl_break = getattr(signal, "CTRL_BREAK_EVENT", None)
                if ctrl_break is not None and pid:
                    try:
                        os.kill(pid, ctrl_break)
                    except OSError:
                        proc.terminate()
                else:
                    proc.terminate()
        except Exception:                                         # noqa: BLE001
            pass

        def _reap_nt():
            deadline = time.time() + grace
            while time.time() < deadline:
                if proc.poll() is not None:
                    break
                time.sleep(0.1)
            if pid:
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(pid)],
                        capture_output=True, timeout=10,
                    )
                except Exception:                                 # noqa: BLE001
                    pass
            try:
                if proc.poll() is None:
                    proc.kill()
            except Exception:                                     # noqa: BLE001
                pass
            for stream in (getattr(proc, "stdout", None), getattr(proc, "stderr", None)):
                if stream:
                    try:
                        stream.close()
                    except Exception:                             # noqa: BLE001
                        pass

        threading.Thread(target=_reap_nt, daemon=True).start()
        return

    pgid = None
    try:
        if pid:
            pgid = os.getpgid(pid)
    except OSError:
        pgid = pid
    own_pgrp = os.getpgrp()
    try:
        if proc.poll() is None:
            proc.terminate()
    except Exception:                                             # noqa: BLE001
        pass

    def _reap_posix():
        deadline = time.time() + grace
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            time.sleep(0.1)
        if pgid and pgid > 0 and pgid != own_pgrp:
            try:
                os.killpg(pgid, signal.SIGTERM)
            except OSError:
                pass
            time.sleep(0.35)
            try:
                os.killpg(pgid, signal.SIGKILL)
            except OSError:
                pass
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:                                         # noqa: BLE001
            pass
        for stream in (getattr(proc, "stdout", None), getattr(proc, "stderr", None)):
            if stream:
                try:
                    stream.close()
                except Exception:                                 # noqa: BLE001
                    pass

    threading.Thread(target=_reap_posix, daemon=True).start()


OLD_LINE = re.compile(r"^\[(\d+)/(\d+)\]\s+(?:bkid|book)?\s*(\d+)\s*(.*)$")
# "3 transferred, 1 already in the library (skipped), 0 failed, 2 transferred before (skipped)"
TRANSFER_SUMMARY = re.compile(
    r"^(\d+)\s+transferred,\s+(\d+)\s+already in the library"
    r"(?:\s*\(skipped\))?,\s+(\d+)\s+failed"
    r"(?:,\s*(\d+)\s+transferred before\s*\(skipped\))?",
    re.I,
)
# legacy: "3 transferred, 0 failed"
TRANSFER_SUMMARY_LEGACY = re.compile(r"^(\d+)\s+transferred,\s+(\d+)\s+failed", re.I)
# "12 imported, 3 already in the library (skipped), 1 failed[, 4 imported before (skipped)]"
OLD_SUMMARY = re.compile(r"^(\d+)\s+imported,\s+(\d+)\s+already in the library"
                         r"(?:\s*\(skipped\))?,\s+(\d+)\s+failed"
                         r"(?:,\s*(\d+)\s+imported before\s*\(skipped\))?", re.I)
OLD_NOTHING_TODO = re.compile(r"^nothing to do\b.*?(\d+)\s+selected book", re.I)


def _old_job_parse(job, line):
    """Read one line of the importer's output into the job's counters."""
    s = line.strip()
    hit = OLD_LINE.match(s)
    if hit:
        done, total, bkid, rest = (int(hit.group(1)), int(hit.group(2)),
                                   int(hit.group(3)), hit.group(4).strip())
        body = rest.lstrip(": ").strip()
        low_body = body.lower()
        with OLD_JOB_LOCK:
            changes = {"done": done, "total": max(total, done)}
            if rest.startswith("->"):
                # "[n/N] bkid 12 -> 900045  العنوان" — the new id is not the title
                inner = rest[2:].strip()
                new_id, _, title = inner.partition("  ")
                changes["written"] = job.get("written", 0) + 1
                changes["current"] = title.strip() or inner
                if new_id.strip().isdigit():
                    changes["last_id"] = int(new_id)
                job["_last_book_line"] = s
                job["_last_bkid"] = bkid
            elif low_body.startswith("skipped"):
                is_dup = (low_body.startswith("skipped — already in the library")
                          or low_body.startswith("skipped — the library has other edition")
                          or low_body.startswith("skipped — other edition")
                          or "already in the library" in low_body[:64])
                changes["current"] = f"bkid {bkid} — {body}"
                if is_dup:
                    changes["skipped"] = job.get("skipped", 0) + 1
                    job.setdefault("skip_lines", []).append(s)
                else:
                    changes["failed"] = job.get("failed", 0) + 1
                    job.setdefault("fail_lines", []).append(s)
                    job.setdefault("fail_ids", []).append(bkid)
                job["_last_book_line"] = None
                job["_last_bkid"] = None
            elif low_body.startswith("failed"):
                changes["failed"] = job.get("failed", 0) + 1
                changes["current"] = f"bkid {bkid} — {body}"
                job.setdefault("fail_lines", []).append(s)
                job.setdefault("fail_ids", []).append(bkid)
                job["_last_book_line"] = None
                job["_last_bkid"] = None
            else:
                changes["current"] = rest or f"bkid {bkid}"
            job.update(changes)
        return
    if s.startswith("FAILED"):
        with OLD_JOB_LOCK:                    # 4.11.12: kept past the 400-line screen buffer
            prev = job.get("_last_book_line")
            entry = f"{prev} | {s}" if prev else s
            job.setdefault("fail_lines", []).append(entry)
            if job.get("_last_bkid") is not None:
                job.setdefault("fail_ids", []).append(job["_last_bkid"])
            job["_last_book_line"] = None
            job["_last_bkid"] = None
            job["failed"] = job.get("failed", 0) + 1
        return
    tail = OLD_SUMMARY.match(s)
    if tail:
        lib_skip = int(tail.group(2))
        state_skip = int(tail.group(4) or 0)
        _old_job_update(job, written=int(tail.group(1)),
                        skipped=lib_skip + state_skip,
                        state_skipped=state_skip,
                        failed=int(tail.group(3)))
        return
    nothing = OLD_NOTHING_TODO.match(s)
    if nothing:
        n_sel = int(nothing.group(1))
        with OLD_JOB_LOCK:
            total_now = max(int(job.get("total") or 0), n_sel)
            job["total"] = total_now
            job["done"] = total_now
            job["state_skipped"] = n_sel
            job["skipped"] = max(int(job.get("skipped") or 0), n_sel)
            job["current"] = s
        return
    moved = TRANSFER_SUMMARY.match(s)
    if moved:
        lib_skip = int(moved.group(2))
        state_skip = int(moved.group(4) or 0)
        _old_job_update(job, written=int(moved.group(1)),
                        skipped=lib_skip + state_skip,
                        state_skipped=state_skip,
                        failed=int(moved.group(3)))
        return
    moved_legacy = TRANSFER_SUMMARY_LEGACY.match(s)
    if moved_legacy:
        _old_job_update(job, written=int(moved_legacy.group(1)),
                        failed=int(moved_legacy.group(2)))


def _report_open(job, title, args=()):
    """4.11.12: every import writes its own file, so «2 failed» can be reviewed afterwards.

    The screen keeps the last 400 lines and forgets them when it is reloaded; this file keeps
    every line the importer printed, plus a closing summary that names what failed.
    """
    path = job.get("report_path")
    if not path:
        return None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fh = open(path, "w", encoding="utf-8")
    except OSError as exc:                                        # noqa: BLE001
        log("WARN", f"the import report could not be created: {exc}")
        return None
    fh.write(f"# {title}\n")
    fh.write(f"# started {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    if args:
        fh.write("# command: " + " ".join(str(a) for a in args) + "\n")
    fh.write("# " + "-" * 70 + "\n")
    fh.flush()
    return fh


def _write_failed_txt(job, failed, fail_ids):
    rpath = job.get("report_path")
    if not rpath:
        return None
    if not failed and not job.get("failed") and not job.get("error"):
        return None
    fpath = failed_report_path(rpath)
    try:
        os.makedirs(os.path.dirname(fpath), exist_ok=True)
        with open(fpath, "w", encoding="utf-8") as ftxt:
            ftxt.write(f"# failed books from {os.path.basename(rpath)}\n")
            ftxt.write(f"# finished {time.strftime('%Y-%m-%d %H:%M:%S')}  |  "
                       f"imported {job.get('written', 0)}  "
                       f"skipped {job.get('skipped', 0)}  "
                       f"failed {job.get('failed', 0)}\n")
            if job.get("error"):
                ftxt.write(f"# stopped with: {job['error']}\n")
            if fail_ids:
                ftxt.write(f"# failed bkids ({len(fail_ids)}): "
                           + ",".join(str(x) for x in fail_ids) + "\n")
            ftxt.write("\n")
            for line in failed:
                ftxt.write(line.strip() + "\n")
        return fpath
    except OSError as exc:                                        # noqa: BLE001
        log("WARN", f"the failed-books txt could not be created: {exc}")
        return None


def _report_close(job, fh, extra=()):
    failed = list(job.get("fail_lines") or [])
    skipped = list(job.get("skip_lines") or [])
    fail_ids = list(dict.fromkeys(job.get("fail_ids") or []))
    if not failed:
        for ln in job.get("lines") or []:
            s = ln.strip()
            if s.upper().startswith("FAILED"):
                failed.append(s)
            else:
                m = OLD_LINE.match(s)
                if m:
                    b = m.group(4).strip().lstrip(": ").strip().lower()
                    if (b.startswith("failed")
                            or (b.startswith("skipped")
                                and not b.startswith("skipped — already in the library")
                                and not b.startswith("skipped — the library has other edition")
                                and not b.startswith("skipped — other edition"))):
                        failed.append(s)
                        if int(m.group(3)) not in fail_ids:
                            fail_ids.append(int(m.group(3)))
    fpath = _write_failed_txt(job, failed, fail_ids)
    if fpath:
        job["failed_report_path"] = fpath
    if not fh:
        return fpath
    try:
        fh.write("\n# " + "-" * 70 + "\n")
        fh.write(f"# finished {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        fh.write(f"# imported {job.get('written', 0)}   "
                 f"skipped {job.get('skipped', 0)}   failed {job.get('failed', 0)}\n")
        if fpath:
            fh.write(f"# failed books txt: {os.path.basename(fpath)}\n")
        if job.get("error"):
            fh.write(f"# stopped with: {job['error']}\n")
        for line in extra:
            fh.write(f"# {line}\n")
        if failed:
            fh.write("\n# what failed (every line the importer printed about it):\n")
            for line in failed:
                fh.write("#   " + line.strip() + "\n")
        if skipped:
            fh.write("\n# what was already in the library:\n")
            for line in skipped[:400]:
                fh.write("#   " + line.strip() + "\n")
        fh.close()
    except Exception:                                             # noqa: BLE001
        pass
    return fpath


def _old_job_run(job, args):
    # The importer's output is a pipe here, not a terminal, so python would buffer it and the
    # progress bar would sit at zero until the very end. Unbuffered, [n/N] arrives per book.
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONUNBUFFERED="1")
    java = job.get("java")
    if java:
        env.setdefault("SHAMELA_JAVA", java)
    if args and os.path.basename(args[0]).lower().startswith("python") and "-u" not in args[1:2]:
        args = [args[0], "-u"] + args[1:]
    report = _report_open(job, job.get("report_title") or "import", args)
    with OLD_JOB_LOCK:
        already_cancelled = bool(job.get("cancelled"))
    if already_cancelled:
        fpath = _report_close(job, report, ["cancelled by the user before start"])
        _old_job_update(job, running=False, finished=True, ended=time.time(),
                        exit_code=None, error=None, failed_report_path=fpath)
        return
    try:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace",
                                bufsize=1, env=env, **_popen_group_kwargs())
    except Exception as exc:                                       # noqa: BLE001
        _old_job_update(job, running=False, finished=True, ended=time.time(),
                        error=f"the importer could not be started: {exc}")
        _report_close(job, report, [f"the importer could not be started: {exc}"])
        log("ERROR", f"old import: could not start {args[0]}: {exc}")
        return
    with OLD_JOB_LOCK:
        job["proc"] = proc
        job["pid"] = proc.pid
        cancel_now = bool(job.get("cancelled"))
    if cancel_now:
        _kill_process_tree(proc)
    try:
        for raw in proc.stdout:
            line = raw.rstrip("\n")
            if line.strip():
                _old_job_line(job, line)
                _old_job_parse(job, line)
                if report:
                    try:
                        report.write(line + "\n")
                    except (OSError, ValueError):
                        report = None
            if job.get("cancelled") and proc.poll() is not None:
                break
        code = proc.wait()
    except Exception as exc:                                       # noqa: BLE001
        if job.get("cancelled"):
            code = proc.poll()
            _old_job_update(job, exit_code=code, error=None, current="")
            fpath = _report_close(job, report, ["cancelled by the user"])
            _old_job_update(job, running=False, finished=True, ended=time.time(),
                            failed_report_path=fpath)
            return
        _kill_process_tree(proc, grace=0.2)
        _old_job_update(job, error=f"the import stopped: {exc}")
        fpath = _report_close(job, report, [f"the import stopped: {exc}"])
        _old_job_update(job, running=False, finished=True, ended=time.time(),
                        failed_report_path=fpath)
        log("ERROR", f"old import crashed: {exc}\n" + traceback.format_exc())
        return
    cancelled = bool(job.get("cancelled"))
    error = None
    if code != 0 and not cancelled:
        error = (f"the importer stopped with exit code {code} — the last lines of its output "
                 f"are on the screen; editor.log has the rest")
        log("ERROR", f"old import exited {code}")
    editor = job.get("_editor")
    if editor is not None:
        editor._text_cache = None
    _old_job_update(job, exit_code=code, current="" if cancelled else (job.get("current") or ""),
                    error=error)
    fpath = _report_close(
        job, report,
        (["cancelled by the user"] if cancelled else []) + [f"exit code {code}"]
        + ([error] if error else []),
    )
    _old_job_update(job, running=False, finished=True, ended=time.time(),
                    failed_report_path=fpath)
    if job.get("report_path"):
        log("INFO", f"the import report is in {job['report_path']}"
                    + (f" (failed list in {fpath})" if fpath else ""))


def start_old_scan(args, temp_path=None, kind="scan"):
    """Read the old catalogue in the background: on a real library this compares every old
    title with every book you own, which is minutes of work, so it cannot sit in a request."""
    job_id = _next_job_id("scan")
    job = {"id": job_id, "kind": kind, "running": True, "finished": False,
           "cancelled": False, "error": None, "total": 0, "done": 0, "written": 0,
           "skipped": 0, "failed": 0, "current": "", "started": time.time(), "ended": None,
           "lines": [], "result": None, "proc": None, "temp_path": temp_path}
    with OLD_JOB_LOCK:
        OLD_JOBS[job_id] = job
        stale = sorted(OLD_JOBS)[:-OLD_JOB_KEEP]
        for old in stale:
            if not OLD_JOBS[old].get("running"):
                OLD_JOBS.pop(old, None)
    log("INFO", f"old scan {job_id}: {' '.join(args)}")
    threading.Thread(target=_old_scan_run, args=(job, args), daemon=True).start()
    return _old_job_public(job)


def _old_scan_run(job, args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONUNBUFFERED="1")
    if args and os.path.basename(args[0]).lower().startswith("python") and "-u" not in args[1:2]:
        args = [args[0], "-u"] + args[1:]
    temp_path = job.get("temp_path")
    try:
        with OLD_JOB_LOCK:
            already_cancelled = bool(job.get("cancelled"))
        if already_cancelled:
            _old_job_update(job, running=False, finished=True, ended=time.time(),
                            exit_code=None, error=None)
            return
        try:
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=env, **_popen_group_kwargs())
        except Exception as exc:                                   # noqa: BLE001
            _old_job_update(job, running=False, finished=True, ended=time.time(),
                            error=f"the scan could not be started: {exc}")
            return
        with OLD_JOB_LOCK:
            job["proc"] = proc
            job["pid"] = proc.pid
            cancel_now = bool(job.get("cancelled"))
        if cancel_now:
            _kill_process_tree(proc)
        chunks = []
        try:
            for raw in proc.stdout:
                line = raw.rstrip("\n")
                if line.startswith("SCAN "):
                    parts = line.split()
                    if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
                        _old_job_update(job, done=int(parts[1]),
                                        total=max(int(parts[2]), int(parts[1])))
                    continue
                chunks.append(line)
                if job.get("cancelled") and proc.poll() is not None:
                    break
            code = proc.wait()
        except Exception as exc:                                   # noqa: BLE001
            if job.get("cancelled"):
                _old_job_update(job, running=False, finished=True, ended=time.time(),
                                exit_code=proc.poll(), error=None)
                return
            _kill_process_tree(proc, grace=0.2)
            _old_job_update(job, running=False, finished=True, ended=time.time(),
                            error=f"the scan stopped: {exc}")
            return
        if job.get("cancelled"):
            _old_job_update(job, running=False, finished=True, ended=time.time(),
                            exit_code=code, error=None, current="")
            return
        text = "\n".join(chunks).strip()
        data = {}
        if "{" in text:
            try:
                data = json.loads(text[text.index("{"):])
            except ValueError:
                data = {}
        if data.get("ok"):
            _old_job_update(job, running=False, finished=True, ended=time.time(),
                            exit_code=code, result=data, done=job.get("total") or job.get("done"))
            hook = job.get("cache_put")
            if hook:                                 # 4.11.11: keep the answer for next time
                try:
                    job["cached_at"] = hook(data)
                except Exception as exc:                          # noqa: BLE001
                    log("WARN", f"the scan answer was not kept: {exc}")
        else:
            detail = (data.get("error") or text or "no answer from tools/olddb.py").strip()
            tail = [ln for ln in (text or "").splitlines() if ln.strip()][-14:]
            trace_file = None
            if (text or "").strip():
                try:
                    trace_file = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                              "..", "old-scan-traceback.txt")
                    trace_file = os.path.abspath(trace_file)
                    with open(trace_file, "w", encoding="utf-8") as fh:
                        fh.write(text)
                except OSError:
                    trace_file = None
            _old_job_update(job, running=False, finished=True, ended=time.time(), exit_code=code,
                            error=("the old catalogue could not be read: " + detail[:600]),
                            traceback=tail, traceback_file=trace_file)
            log("ERROR", f"old scan failed: {detail[:900]}")
            for line in tail:
                log("ERROR", "  " + line[:200])
            if trace_file:
                log("ERROR", f"the full output of the scan is in {trace_file}")
    finally:
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass


def start_old_import(args, home=None, expected=0, kind="import", title=None, editor=None):
    job_id = _next_job_id(kind)
    job = {"id": job_id, "kind": kind, "running": True, "finished": False,
           "cancelled": False, "error": None, "result": None,
           "total": int(expected or 0), "done": 0, "written": 0, "skipped": 0, "failed": 0,
           "current": "", "started": time.time(), "ended": None, "lines": [],
           "java": None, "proc": None, "pid": None, "_editor": editor,
           # 4.11.12: the written report of this run, so «2 failed» can be read later
           "report_path": report_path(home, kind) if home else None,
           "failed_report_path": None,
           "report_title": title or ("import from the old Shamela library"
                                     if kind == "import" else kind)}
    try:
        probe = Editor.__new__(Editor)
        probe.home = home
        job["java"] = probe.java()
    except Exception:                                              # noqa: BLE001
        job["java"] = None
    with OLD_JOB_LOCK:
        OLD_JOBS[job_id] = job
        stale = sorted(OLD_JOBS)[:-OLD_JOB_KEEP]
        for old in stale:
            if not OLD_JOBS[old].get("running"):
                OLD_JOBS.pop(old, None)
    log("INFO", f"old import {job_id}: {' '.join(args)}")
    threading.Thread(target=_old_job_run, args=(job, args), daemon=True).start()
    return _old_job_public(job)


def old_job(job_id):
    with OLD_JOB_LOCK:
        job = OLD_JOBS.get(job_id)
    if not job:
        return {"ok": False, "error": "that import is no longer on screen — start it again"}
    snapshot = _old_job_public(job)
    snapshot["ok"] = True
    return snapshot


def cancel_old_job(job_id):
    with OLD_JOB_LOCK:
        job = OLD_JOBS.get(job_id)
        if not job:
            return {"ok": False, "error": "that import is no longer on screen"}
        running = bool(job.get("running"))
        proc = job.get("proc")
        cancel_event = job.get("cancel_event")
        if running:
            job["cancelled"] = True
            if not job.get("current"):
                job["current"] = "stopping…"
    if running:
        if cancel_event is not None:
            try:
                cancel_event.set()
            except Exception:                                     # noqa: BLE001
                pass
        if proc is not None:
            _kill_process_tree(proc)
        log("WARN", f"old import {job_id}: cancelled by the user")
    return {"ok": True, "cancelled": True}


def tail_log(path=None, lines=40, only_errors=False):
    path = path or LOG_PATH
    if not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            rows = fh.read().splitlines()
    except OSError:
        return []
    if only_errors:
        rows = [r for r in rows if " ERROR " in r or " WARN " in r or "Traceback" in r
                or r.startswith("  File ") or r.strip().startswith(("Error:", "ValueError",
                                                                    "RuntimeError:", "sqlite3."))]
    return rows[-lines:]


# --------------------------------------------------------------------------- #
#  small helpers
# --------------------------------------------------------------------------- #
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
UNKNOWN_DEATH = 99999


AR_ORDER = "اأإآبپتثجحخدذرزژسشصضطظعغفقكلمنهويىءئؤة"


def _loose_author_key(name):
    """Sort key for author names: the Arabic alphabet, «ال» ignored, hamza forms unified.

    The app orders its author browser by `alpha`, and the authors that came with the library
    are ordered by name — so a repaired author has to land where a reader would look for it,
    not at the end of the list.
    """
    import unicodedata

    text = unicodedata.normalize("NFKC", str(name or "")).strip()
    text = "".join(ch for ch in text
                   if not unicodedata.combining(ch) and ch not in "\u0640\u200f\u200e")
    if text.startswith("ال") and len(text) > 2:
        text = text[2:]
    weight = {ch: index for index, ch in enumerate(AR_ORDER)}
    return tuple(weight.get(ch, 100 + ord(ch) % 100) for ch in text)


def normalize_digits(text):
    return str(text).translate(ARABIC_DIGITS)


def _loose_name(name):
    """Compare names ignoring spaces, alef/hamza shapes and ta-marbuta - catches duplicates."""
    text = re.sub(r"\s+", "", str(name or ""))
    text = re.sub(r"[أإآٱ]", "ا", text).replace("ى", "ي").replace("ة", "ه").replace("ـ", "")
    return text


def similar_authors(db, name, exclude=None, limit=5):
    """Authors that probably are the same person as `name` — offered before a duplicate is made."""
    key = _loose_name(name)
    if not key:
        return []
    out = []
    for row in db.execute("SELECT author_id, author_name, death_number, death_text FROM author"):
        if exclude and row["author_id"] == exclude:
            continue
        candidate = _loose_name(row["author_name"])
        if not candidate:
            continue
        if candidate == key or (len(key) >= 4 and (key in candidate or candidate in key)):
            out.append({"author_id": row["author_id"], "author_name": row["author_name"],
                        "death_label": death_label(row["death_number"], row["death_text"]),
                        "exact": candidate == key})
    out.sort(key=lambda a: (not a["exact"], a["author_name"]))
    return out[:limit]


def parse_death(value):
    """The Shamela keeps two things about a death: a *number* (sorting) and a *text*
    (what the reader sees).  The text is free: "272", "بعد 272", "نحو 543", "ق 4",
    "2011 م", "15 ق م", "معاصر".  Return (death_number, death_text) for whatever the user typed.

        1 443 / ١٤٤٣      -> (1443, "1443")
        بعد 272           -> (272,  "بعد 272")
        نحو 543           -> (543,  "نحو 543")
        ق 4               -> (350,  "ق 4")        (4th century = 350 hijri, as the library does)
        2011 م            -> (1432, "2011 م")     (Gregorian -> approximate hijri)
        540 م             -> (-85,  "540 م")      (pre-Hijri Gregorian -> negative hijri)
        15 ق م            -> (-657, "15 ق م")     (BC -> negative hijri)
        معاصر             -> (99999, "معاصر")     (contemporary / unknown)
        ""                -> (99999, None)        (cleared)
    """
    if value is None:
        return None, None
    text = str(value).strip()
    if not text:
        return UNKNOWN_DEATH, None
    digits = normalize_digits(text)
    if digits.replace("-", "").isdigit() and len(digits.lstrip("-")) <= 5:
        return int(digits), digits
    bc = re.search(r"(\d{1,4})\s*(?:ق\.?\s*م|قبل\s+الميلاد)", digits)
    if bc:
        year = int(bc.group(1))
        return -round((year + 622) * 33 / 32), text
    century = re.fullmatch(r"(?:ق|قرن)\.?\s*(\d{1,2})(?:\s*(?:هـ|ه))?", digits)
    if century:
        return int(century.group(1)) * 100 - 50, text
    gregorian = re.search(r"(\d{1,4})\s*(?:م|ميلادي)", digits) \
        or re.search(r"(?:م|ميلادي)\s*(\d{1,4})", digits)
    if gregorian:
        year = int(gregorian.group(1))
        return round((year - 622) * 33 / 32), text
    number = re.search(r"-?\d{1,5}", digits)
    if number:
        return int(number.group(0)), text
    return UNKNOWN_DEATH, text


def death_label(number, text):
    """How the editor shows a death: the text the reader sees, plus the sorting number."""
    if text:
        return str(text)
    if number in (None, "", UNKNOWN_DEATH):
        return "معاصر/غير معروف"
    return str(number)


def now_stamp():
    return time.strftime("%Y%m%d-%H%M%S")


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def autodetect_candidates():
    """Places that may hold database/master.db — used for the connect screen."""
    seen, out = set(), []

    def add(path):
        if not path:
            return
        path = os.path.abspath(os.path.expanduser(path))
        if path in seen:
            return
        seen.add(path)
        if os.path.isfile(os.path.join(path, "database", "master.db")):
            out.append(path)

    here = os.getcwd()
    while True:                                     # upwards from the cwd
        add(here)
        parent = os.path.dirname(here)
        if parent == here:
            break
        here = parent
    for base in ("~", "~/Documents", "~/Downloads", "~/Desktop", "~/shamela",
                 "~/Documents/shamela", "/opt", "/usr/local/share"):
        base = os.path.expanduser(base)
        add(base)
        try:
            for name in sorted(os.listdir(base))[:200]:
                full = os.path.join(base, name)
                if os.path.isdir(full):
                    add(full)
                    try:                            # one level deeper (shamela/app)
                        for sub in sorted(os.listdir(full))[:60]:
                            add(os.path.join(full, sub))
                    except OSError:
                        pass
        except OSError:
            pass
    return out


# --------------------------------------------------------------------------- #
#  the editor
# --------------------------------------------------------------------------- #
class Editor:
    def __init__(self, app_home=None, tools_dir=None, backups=True):
        self.home = None
        self.master = None
        self.tools = tools_dir if tools_dir and os.path.isdir(tools_dir) else None
        self.use_backups = backups
        self.refresh_index = True
        self._text_cache = None          # (when, ids, source) for "which books have text"
        if app_home:
            self.connect(app_home)

    # ---------------- connection ------------------------------------------ #
    def connect(self, app_home):
        home = os.path.abspath(os.path.expanduser(app_home))
        master = os.path.join(home, "database", "master.db")
        if not os.path.isfile(master):
            raise ValueError(f"{master} not found — this is not a Shamela home folder")
        self.home = home
        self.master = master
        self.db_dir = os.path.join(home, "database")
        self.book_dir = os.path.join(self.db_dir, "book")
        self.store_dir = os.path.join(self.db_dir, "store")
        self.backup_dir = os.path.join(self.db_dir, "backups")
        self.state_path = os.path.join(self.db_dir, EDITOR_STATE)
        os.makedirs(self.backup_dir, exist_ok=True)
        self.state = load_json(self.state_path, {})
        self.state.setdefault("settings", {"lang": "ar", "backup_keep": 25, "auto_index": True})
        self.state.setdefault("orders", {})
        if not self.tools:
            self.tools = self.find_tools()
        # remember for next start
        try:
            cfg = load_json(CONFIG_PATH, {})
            cfg["app_home"] = home
            save_json(CONFIG_PATH, cfg)
        except Exception:
            pass
        # one copy at the start when there is none yet, so the state *before*
        # the first change is always there to go back to
        if self.use_backups and not self.backups():
            try:
                self.backup("session-start")
            except Exception:                                   # noqa: BLE001
                pass
        return home

    TOOLS_NEED = ("ShamelaIndex.class", "lucene-core-10.4.0.jar")

    def tools_candidates(self):
        """Where the importer's tools folder may be. 4.9.1: it used to look in six fixed
        places and give up, so on Windows — where people unzip the importer into Downloads
        and the library lives in C:\\shamela — it was almost never found. --diagnose now
        prints this list when nothing matches."""
        bases = [ROOT, os.path.dirname(ROOT), os.getcwd()]
        user = os.path.expanduser("~")
        if self.home:
            bases += [self.home, os.path.dirname(os.path.abspath(self.home))]
        for sub in ("", "Downloads", "Desktop", "Documents", "shamela", "Downloads/shamela"):
            bases.append(os.path.join(user, sub) if sub else user)
        cands = [os.environ.get("SHAMELA_TOOLS")]
        for base in bases:
            if not base:
                continue
            base = os.path.abspath(base)
            cands.append(os.path.join(base, "tools"))
            for pattern in ("shamela*/tools", "*shamela*/tools", "shamela*/*/tools"):
                try:
                    cands.extend(sorted(glob.glob(os.path.join(base, pattern)), reverse=True))
                except OSError:
                    pass
            cands.append(os.path.join(base, "shamela-v1", "tools"))
        seen, keep = set(), []
        for cand in cands:
            if not cand:
                continue
            path = os.path.abspath(os.path.expanduser(cand))
            if path not in seen:
                seen.add(path)
                keep.append(path)
        return keep

    SKIP_DIRS = {"appdata", "application data", "node_modules", ".git", "windows",
                 "program files", "program files (x86)", "programdata", "$recycle.bin",
                 ".venv", "venv", "__pycache__", "site-packages"}

    def _deep_tools_find(self, limit=6000, depth=3):
        """Last resort before giving up: a few folders deep under the places people
        unpack things. 4.9.1 — a Windows user had the importer in
        Downloads/shamela-v2.9.6/tools under a folder the cheap search never tried."""
        roots = []
        user = os.path.expanduser("~")
        if self.home:
            roots += [self.home, os.path.dirname(os.path.abspath(self.home))]
        roots += [os.path.join(user, "Downloads"), os.path.join(user, "Desktop"),
                  os.path.join(user, "Documents"), user, os.getcwd()]
        seen = 0
        for root in roots:
            root = os.path.abspath(root)
            if not os.path.isdir(root):
                continue
            base = root.rstrip(os.sep).count(os.sep)
            for dirpath, dirnames, filenames in os.walk(root):
                seen += 1
                if seen > limit:
                    return None
                if dirpath.rstrip(os.sep).count(os.sep) - base >= depth:
                    dirnames[:] = []
                dirnames[:] = [d for d in dirnames if d.lower() not in self.SKIP_DIRS]
                filenames_lower = {f.lower() for f in filenames}
                if "shamelaindex.class" in filenames_lower and \
                        any(f.endswith(".jar") for f in filenames_lower):
                    return dirpath
        return None

    def find_tools(self):
        """Locate the V1 tools folder (ShamelaIndex.class + the Lucene jars)."""
        for cand in self.tools_candidates():
            if all(os.path.isfile(os.path.join(cand, f)) for f in self.TOOLS_NEED):
                return cand
        deep = self._deep_tools_find()
        if deep and all(os.path.isfile(os.path.join(deep, f)) for f in self.TOOLS_NEED):
            return deep
        return None

    @property
    def connected(self):
        return bool(self.master and os.path.isfile(self.master))

    # ---------------- database plumbing ----------------------------------- #
    def conn(self, write=False, timeout=10):
        db = sqlite3.connect(self.master, timeout=timeout, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.text_factory = str
        if write:
            try:
                db.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                db.close()
                raise RuntimeError("the database is locked — close Shamela and try again "
                                   f"({exc})")
        return db

    def locked(self):
        """True when another program (Shamela) keeps the database busy."""
        try:
            db = sqlite3.connect(self.master, timeout=1, isolation_level=None)
            try:
                db.execute("BEGIN IMMEDIATE")
                db.execute("ROLLBACK")
                return False
            finally:
                db.close()
        except sqlite3.OperationalError:
            return True

    def backup(self, reason="edit"):
        if not self.use_backups:
            return None
        # the folder can be gone (fresh library, or the user deleted it) — the
        # whole edit must not fail because of that, and if it cannot be made we
        # say so in words instead of letting sqlite say "unable to open database"
        try:
            os.makedirs(self.backup_dir, exist_ok=True)
        except OSError as exc:
            raise RuntimeError(
                f"the backups folder cannot be created: {self.backup_dir} ({exc}). "
                "Make that folder writable, or start with --no-backup")
        stem = f"master-{now_stamp()}-{re.sub(r'[^a-z0-9]+', '-', reason.lower())[:24]}"
        name, counter = stem + ".db", 1
        while os.path.exists(os.path.join(self.backup_dir, name)):
            counter += 1
            name = f"{stem}-{counter}.db"
        target = os.path.join(self.backup_dir, name)
        src = sqlite3.connect(self.master)
        try:
            dst = sqlite3.connect(target)
        except sqlite3.OperationalError as exc:
            src.close()
            raise RuntimeError(
                f"no backup could be written to {target} ({exc}); nothing was changed. "
                "Free some space or fix the permissions of database/backups, "
                "or start with --no-backup")
        with dst:
            src.backup(dst)                      # consistent copy, also while open
        dst.close()
        src.close()
        self.state["last_backup"] = name
        self.state["last_backup_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        save_json(self.state_path, self.state)
        self.prune_backups()
        return name

    def prune_backups(self):
        keep = int(self.state["settings"].get("backup_keep", 25))
        files = sorted((f for f in os.listdir(self.backup_dir) if f.endswith(".db")),
                       key=lambda f: os.path.getmtime(os.path.join(self.backup_dir, f)))
        for old in files[:-keep] if keep > 0 else []:
            try:
                os.remove(os.path.join(self.backup_dir, old))
            except OSError:
                pass

    def backups(self):
        out = []
        if not os.path.isdir(self.backup_dir):
            return out
        for name in sorted(os.listdir(self.backup_dir), reverse=True):
            if not name.endswith(".db"):
                continue
            full = os.path.join(self.backup_dir, name)
            st = os.stat(full)
            out.append({"name": name, "size": st.st_size,
                        "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime))})
        return out

    def structure_path(self, book_id):
        return os.path.join(self.book_dir, str(book_id % 1000).zfill(3), f"{book_id}.db")

    def text_ids(self, fresh=False):
        """Which catalogue rows really have text in the library.

        A book is "in the database" when its structure file
        `database/book/NNN/<book_id>.db` exists — that is the file the app opens to
        show the pages. The walk is cached for 30 s because the book list asks again
        on every filter change and on every page of the list.
        Falls back to the catalogue's own `major_ondisk` flag when the folder is not
        there, and says so in `source`, so the interface can be honest about it.
        """
        now = time.time()
        if not fresh and self._text_cache and (now - self._text_cache[0]) < 30:
            return self._text_cache[1], self._text_cache[2]
        ids, source = set(), "structure"
        try:
            if os.path.isdir(self.book_dir):
                for folder in os.scandir(self.book_dir):
                    if not folder.is_dir():
                        continue
                    for f in os.scandir(folder.path):
                        if f.name.endswith(".db") and f.name[:-3].isdigit():
                            ids.add(int(f.name[:-3]))
            else:
                source = "flag"
        except OSError:
            ids, source = set(), "flag"
        if source == "flag":
            db = self.conn()
            try:
                ids = {r[0] for r in db.execute(
                    "SELECT book_id FROM book WHERE major_ondisk>0")}
            except sqlite3.Error:
                ids = set()
            finally:
                db.close()
        self._text_cache = (now, ids, source)
        return ids, source

    @staticmethod
    def _text_in_sql(ids):
        """(sql, params) that select the given ids inside SQLite; json_each when the
        SQLite in use has JSON1, a literal list when it does not."""
        payload = json.dumps(sorted(ids))
        return "SELECT value FROM json_each(?)", [payload]

    # ---------------- info ------------------------------------------------- #
    def info(self):
        db = self.conn()
        try:
            counts = {
                "books": db.execute("SELECT COUNT(*) FROM book").fetchone()[0],
                "categories": db.execute("SELECT COUNT(*) FROM category").fetchone()[0],
                "authors": db.execute("SELECT COUNT(*) FROM author").fetchone()[0],
            }
            hidden = db.execute("SELECT COUNT(*) FROM book WHERE hidden<>0").fetchone()[0]
            ids, source = self.text_ids()
            if ids:
                sub, params = self._text_in_sql(ids)
                have = db.execute(f"SELECT COUNT(*) FROM book WHERE book_id IN ({sub})",
                                  params).fetchone()[0]
            else:
                have = 0
        finally:
            db.close()
        return {
            "version": VERSION,
            "connected": True,
            "app_home": self.home,
            "master": self.master,
            "counts": counts,
            "text": {"in": have, "out": counts["books"] - have, "source": source},
            "hidden": hidden,
            "locked": self.locked(),
            "tools": self.tools,
            "java": self.java(),
            "java_major": self.java_major(),
            "index_available": bool(self.tools and (self.java_major() or 0) >= 21),
            "auto_index": bool(self.state["settings"].get("auto_index", True)),
            "backups_enabled": self.use_backups,
            "last_backup": self.state.get("last_backup"),
            "last_backup_at": self.state.get("last_backup_at"),
            "settings": self.state["settings"],
            "forced_categories": len(self.state["orders"]),
        }

    def java_version_of(self, java):
        """The major version of one java binary, or None when it cannot run.

        4.9.2: cached, because --diagnose and every index call ask more than once, and
        because a java that does not run at all (macOS keeps a dead /usr/bin/java stub
        until a JDK is installed) must not be mistaken for "no java"."""
        cache = getattr(self, "_java_versions", None)
        if cache is None:
            cache = self._java_versions = {}
        if java in cache:
            return cache[java]
        major = None
        if java:
            try:
                res = subprocess.run([java, "-version"], capture_output=True, text=True,
                                     encoding="utf-8", errors="replace", timeout=30)
                text = (res.stderr or "") + (res.stdout or "")
                if res.returncode == 0:
                    found = re.search(r'version "(\d+)(?:\.(\d+))?', text)
                    if found:
                        major = int(found.group(1))
                        if major == 1 and found.group(2):
                            major = int(found.group(2))
            except Exception:                                       # noqa: BLE001
                major = None
        cache[java] = major
        return major

    def java_major(self):
        return self.java_version_of(self.java())

    @staticmethod
    def _java_name():
        """4.9.1: on Windows the binary is java.exe, so every joined path below used to
        miss (os.path.isfile("...\\bin\\java") is always False there) and the editor
        reported "java was not found" on a machine where java 21 was installed."""
        return "java.exe" if os.name == "nt" else "java"

    @staticmethod
    def _newest_first(names):
        """jdk-21.0.1 before jdk-17.0.2 before jdk-8 (plain sorting puts jdk-8 first)."""
        def key(name):
            hit = re.search(r"(\d+)", name)
            return -int(hit.group(1)) if hit else 0
        return sorted(names, key=key)

    def java_candidates(self):
        """Every place a java 21 can plausibly be, best first. Printed by --diagnose."""
        exe = self._java_name()
        cands = [os.environ.get("SHAMELA_JAVA")]
        if os.environ.get("JAVA_HOME"):
            cands.append(os.path.join(os.environ["JAVA_HOME"], "bin", exe))
        if self.home:
            cands.append(os.path.join(self.home, "jre", "bin", exe))
            cands.append(os.path.join(self.home, "java", "bin", exe))
        if sys.platform == "darwin":
            # 4.9.2: macOS. /usr/libexec/java_home is the system's own answer (it knows
            # about every JDK in /Library/Java/JavaVirtualMachines); Homebrew and the
            # plain install folders are tried after it.
            for ver in ("25", "24", "23", "22", "21"):
                try:
                    res = subprocess.run(["/usr/libexec/java_home", "-v", ver],
                                         capture_output=True, text=True, timeout=15,
                                         encoding="utf-8", errors="replace")
                except Exception:                                   # noqa: BLE001
                    break
                home = (res.stdout or "").strip()
                if res.returncode == 0 and home:
                    cands.append(os.path.join(home, "bin", exe))
            for brew in ("/opt/homebrew/opt", "/usr/local/opt"):
                for formula in ("openjdk", "openjdk@21", "openjdk@22", "openjdk@23",
                                "openjdk@24", "openjdk@25"):
                    cands.append(os.path.join(brew, formula, "bin", exe))
            try:
                cands.extend(sorted(glob.glob(
                    "/Library/Java/JavaVirtualMachines/*/Contents/Home/bin/" + exe),
                    reverse=True))
            except OSError:
                pass
        elif os.name != "nt":
            # 4.9.2: linux keeps its JDKs in /usr/lib/jvm — take the newest that exists
            try:
                cands.extend(sorted(glob.glob("/usr/lib/jvm/*/bin/" + exe), reverse=True))
            except OSError:
                pass
        if os.name == "nt":
            # 4.9.1: the Windows installers that people actually use
            for var, subs in (("ProgramFiles", ("Java", "Eclipse Adoptium", "Microsoft",
                                                "Zulu", "Amazon Corretto", "BellSoft",
                                                "Semeru")),
                              ("ProgramFiles(x86)", ("Java",)),
                              ("LOCALAPPDATA", (r"Programs\Eclipse Adoptium",
                                                r"Programs\Microsoft",
                                                r"Programs\Zulu"))):
                base = os.environ.get(var)
                if not base:
                    continue
                for sub in subs:
                    root = os.path.join(base, *sub.split("\\"))
                    if not os.path.isdir(root):
                        continue
                    try:
                        entries = self._newest_first(os.listdir(root))
                    except OSError:
                        continue
                    for entry in entries:
                        cands.append(os.path.join(root, entry, "bin", exe))
            if os.environ.get("ProgramFiles"):
                cands.append(os.path.join(os.environ["ProgramFiles"], "Common Files",
                                          "Oracle", "Java", "javapath", exe))
        cands.append(shutil.which("java"))
        seen, keep = set(), []
        for cand in cands:
            if cand and cand not in seen:
                seen.add(cand)
                keep.append(cand)
        return keep

    def _java_usable(self, path):
        return bool(path) and os.path.isfile(path) and \
            (os.name == "nt" or os.access(path, os.X_OK))

    def java(self):
        """4.9.2: the first java that RUNS and is 21+, not merely the first java file.

        Before this, a java 11 early on PATH (or macOS's dead /usr/bin/java stub) was
        returned as "the java", and the editor then said the index tool needs 21 while a
        perfectly good JDK 21 sat two lines further down the list. An explicit
        SHAMELA_JAVA still wins, even when it is too old — that is a choice, not a guess.
        """
        if getattr(self, "_java_chosen", False):
            return self._java_pick
        cands = [c for c in self.java_candidates() if self._java_usable(c)]
        pick = None
        explicit = os.environ.get("SHAMELA_JAVA")
        if explicit and self._java_usable(explicit):
            pick = explicit
        else:
            for cand in cands:
                major = self.java_version_of(cand)
                if major and major >= 21:
                    pick = cand
                    break
            if pick is None and cands:
                pick = cands[0]                     # report the best we have, honestly
        self._java_chosen = True
        self._java_pick = pick
        return pick

    # ---------------- categories ------------------------------------------- #
    def categories(self, query=None):
        """The categories, with the number of books each one holds.

        4.11.14: the book-list filter «في المكتبة فقط / غير الموجودة فقط» is applied to these
        counters as well, and the answer says which filter was used. Before that, choosing
        «في المكتبة فقط» narrowed the books column while the category column kept counting
        every row of the catalogue — so a category that has no text at all still showed
        «37» and, when opened, an empty list. The two columns now always answer about the
        same set of books.
        """
        query = query or {}
        text_filter = str(query.get("text") or "all")
        if text_filter not in ("in", "out"):
            text_filter = "all"
        clause, params, text_source = "", [], "structure"
        if text_filter != "all":
            ids, text_source = self.text_ids()
            if text_source == "structure":           # the folder was walked: exact ids
                sub, params = self._text_in_sql(ids)
                clause = (" AND b.book_id IN (" if text_filter == "in"
                          else " AND b.book_id NOT IN (") + sub + ")"
            else:                                    # no folder to walk: the catalogue flag
                clause = (" AND b.major_ondisk>0" if text_filter == "in"
                          else " AND (b.major_ondisk IS NULL OR b.major_ondisk<=0)")
        db = self.conn()
        try:
            rows = db.execute(f"""
                SELECT c.category_id, c.category_name, c.category_order,
                       (SELECT COUNT(*) FROM book b WHERE b.book_category=c.category_id) AS all_books,
                       (SELECT COUNT(*) FROM book b
                         WHERE b.book_category=c.category_id{clause}) AS books,
                       (SELECT COUNT(*) FROM book b
                         WHERE b.book_category=c.category_id AND b.hidden<>0{clause}) AS hidden_books
                  FROM category c
                 ORDER BY c.category_order, c.category_name""", params + params).fetchall()
            used = {r["category_id"] for r in rows}
            orphans = db.execute("SELECT COUNT(*) FROM book b WHERE b.book_category NOT IN "
                                 "(SELECT category_id FROM category)" + clause,
                                 params).fetchone()[0]
        finally:
            db.close()
        out = [dict(r) for r in rows]
        for item in out:
            item["forced_order"] = str(item["category_id"]) in self.state["orders"]
        return {"categories": out, "orphan_books": orphans, "missing": sorted(used),
                "text_filter": text_filter, "text_source": text_source,
                "total": sum(int(item["books"] or 0) for item in out),
                "empty": [item["category_id"] for item in out if not item["books"]]}

    def category_save(self, payload):
        action = payload.get("action", "create")
        db = self.conn(write=True)
        try:
            changed = []
            if action == "create":
                name = (payload.get("name") or "").strip()
                if not name:
                    raise ValueError("a category needs a name")
                if db.execute("SELECT 1 FROM category WHERE category_name=?", (name,)).fetchone():
                    raise ValueError(f"a category called “{name}” already exists")
                new_id = (db.execute("SELECT MAX(category_id) FROM category").fetchone()[0] or 0) + 1
                order = (db.execute("SELECT MAX(CAST(category_order AS INTEGER)) FROM category")
                         .fetchone()[0] or 0) + 1
                if payload.get("order") is not None:
                    order = int(payload["order"])
                db.execute("INSERT INTO category (category_id, category_name, category_order) "
                           "VALUES (?,?,?)", (new_id, name, order))
                changed = [new_id]
                result = {"id": new_id, "name": name, "order": order}
            elif action == "rename":
                cid, name = int(payload["id"]), (payload.get("name") or "").strip()
                if not name:
                    raise ValueError("a category needs a name")
                clash = db.execute("SELECT category_id FROM category WHERE category_name=? "
                                   "AND category_id<>?", (name, cid)).fetchone()
                if clash:
                    raise ValueError(f"another category ({clash[0]}) already has that name")
                db.execute("UPDATE category SET category_name=? WHERE category_id=?", (name, cid))
                changed = [cid]
                result = {"id": cid, "name": name}
            elif action == "delete":
                cid = int(payload["id"])
                books = db.execute("SELECT COUNT(*) FROM book WHERE book_category=?",
                                   (cid,)).fetchone()[0]
                move_to = payload.get("move_to")
                if books and move_to is None:
                    raise ValueError(f"the category still holds {books} book(s) — "
                                     "move them first or choose a category to move them to")
                if books:
                    move_to = int(move_to)
                    if move_to == cid:
                        raise ValueError("cannot move books to the category being deleted")
                    if not db.execute("SELECT 1 FROM category WHERE category_id=?",
                                      (move_to,)).fetchone():
                        raise ValueError(f"target category {move_to} does not exist")
                    db.execute("UPDATE book SET book_category=? WHERE book_category=?",
                               (move_to, cid))
                    changed = [r[0] for r in db.execute(
                        "SELECT book_id FROM book WHERE book_category=?", (move_to,))]
                db.execute("DELETE FROM category WHERE category_id=?", (cid,))
                self.state["orders"].pop(str(cid), None)
                save_json(self.state_path, self.state)
                changed = changed or [cid]
                result = {"deleted": cid, "moved": books}
            elif action == "merge":
                src, dst = int(payload["from"]), int(payload["into"])
                if src == dst:
                    raise ValueError("cannot merge a category into itself")
                ids = [r[0] for r in db.execute("SELECT book_id FROM book WHERE book_category=?",
                                                (src,))]
                db.execute("UPDATE book SET book_category=? WHERE book_category=?", (dst, src))
                db.execute("DELETE FROM category WHERE category_id=?", (src,))
                self.state["orders"].pop(str(src), None)
                save_json(self.state_path, self.state)
                changed = ids or [src]
                result = {"from": src, "into": dst, "books": len(ids)}
            elif action == "order":
                # 4.11.12: the screen sends one row per line of the list, and the list starts
                # with «كل الكتب» whose id is the word "all". That row used to arrive as null
                # (Number('all') is NaN) and int(None) killed the request. Ignore anything
                # that is not a real category id instead of failing the whole save.
                ids, skipped = [], []
                for raw in payload.get("order") or []:
                    text = "" if raw is None else str(raw).strip()
                    if text in ("", "all", "*", "None", "null"):
                        skipped.append(raw)
                        continue
                    try:
                        cid = int(float(text))
                    except (TypeError, ValueError):
                        skipped.append(raw)
                        continue
                    if cid not in ids:
                        ids.append(cid)
                if not ids:
                    raise ValueError("the order came through empty — the list did not load, "
                                     "so there is nothing to save")
                existing = {row[0] for row in db.execute("SELECT category_id FROM category")}
                ids = [cid for cid in ids if cid in existing]
                for pos, cid in enumerate(ids, 1):
                    db.execute("UPDATE category SET category_order=? WHERE category_id=?",
                               (pos, cid))
                changed = ids
                result = {"order": ids, "skipped": len(skipped)}
            else:
                raise ValueError(f"unknown action {action}")
            db.execute("COMMIT")
        except Exception:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            db.close()
        return result, changed

    # ---------------- books ------------------------------------------------ #
    def _books_filter_sql(self, query):
        where, args = [], []
        cat = query.get("cat")
        if cat not in (None, "", "all", "-1"):
            if str(cat) == "none":
                where.append("b.book_category NOT IN (SELECT category_id FROM category)")
            elif str(cat).startswith("nolink"):
                pass
            else:
                where.append("b.book_category=?")
                args.append(int(cat))
        if query.get("author"):
            aid = int(query["author"])
            where.append(
                "(b.main_author=? "
                "OR EXISTS (SELECT 1 FROM author_book ab WHERE ab.author_id=? AND ab.book_id=b.book_id) "
                "OR (',' || REPLACE(REPLACE(COALESCE(b.authors,''), ' ', ''), '،', ',') || ',' LIKE ?))"
            )
            args.extend([aid, aid, f"%,{aid},%"])
        if query.get("q"):
            q = f"%{query['q'].strip()}%"
            where.append("(b.book_name LIKE ? OR a.author_name LIKE ? OR CAST(b.book_id AS TEXT) LIKE ?)")
            args.extend([q, q, q])
        if query.get("hidden") == "only":
            where.append("b.hidden<>0")
        elif query.get("hidden") != "all":
            where.append("(b.hidden=0 OR b.hidden IS NULL)")
        if query.get("missing_author") == "1":
            where.append("a.author_id IS NULL")
        text_ids, text_source = self.text_ids()
        text_filter = str(query.get("text") or "all")
        if text_filter not in ("in", "out"):
            text_filter = "all"
        if text_filter != "all" and text_source == "structure":
            sub, params = self._text_in_sql(text_ids)
            where.append(("b.book_id IN (" if text_filter == "in" else "b.book_id NOT IN (")
                         + sub + ")")
            args.extend(params)
        elif text_filter != "all":                 # no folder to walk: use the flag
            where.append("b.major_ondisk>0" if text_filter == "in" else
                         "(b.major_ondisk IS NULL OR b.major_ondisk<=0)")
        sql_where = ("WHERE " + " AND ".join(where)) if where else ""
        order = {"name": "b.book_name", "id": "b.book_id", "date": "b.book_date, b.book_id",
                 "author": "a.author_name, b.book_name"}.get(query.get("order"), "b.book_id")
        return sql_where, args, order, text_filter, text_ids, text_source

    def books(self, query):
        sql_where, args, order, text_filter, text_ids, text_source = self._books_filter_sql(query)
        limit = max(1, min(int(query.get("limit") or 200), 5000))
        offset = max(0, int(query.get("offset") or 0))
        db = self.conn()
        try:
            total = db.execute(f"""SELECT COUNT(*) FROM book b
                                     LEFT JOIN author a ON a.author_id=b.main_author
                                     LEFT JOIN category c ON c.category_id=b.book_category
                                    {sql_where}""", args).fetchone()[0]
            rows = db.execute(f"""SELECT b.book_id, b.book_name, b.book_category,
                                         c.category_name, b.main_author, a.author_name,
                                         a.death_text, b.book_date, b.hidden, b.printed,
                                         b.authors, b.major_ondisk
                                    FROM book b
                                    LEFT JOIN author a ON a.author_id=b.main_author
                                    LEFT JOIN category c ON c.category_id=b.book_category
                                    {sql_where}
                                ORDER BY {order}
                                   LIMIT ? OFFSET ?""", args + [limit, offset]).fetchall()
        finally:
            db.close()
        out = []
        for r in rows:
            row = dict(r)
            row["has_text"] = (row["book_id"] in text_ids) if text_source == "structure" \
                else bool(row.get("major_ondisk") or 0)
            out.append(row)
        return {"total": total, "limit": limit, "offset": offset, "text": text_filter,
                "text_source": text_source, "books": out}

    def book_ids(self, query):
        """Return every book_id matching the current book-pane filter (no page limit)."""
        sql_where, args, order, text_filter, _, _ = self._books_filter_sql(query)
        db = self.conn()
        try:
            ids = [int(r[0]) for r in db.execute(
                f"""SELECT b.book_id FROM book b
                      LEFT JOIN author a ON a.author_id=b.main_author
                      LEFT JOIN category c ON c.category_id=b.book_category
                      {sql_where}
                  ORDER BY {order}""", args).fetchall()]
        finally:
            db.close()
        return {"total": len(ids), "ids": ids, "text": text_filter}

    def book(self, book_id):
        db = self.conn()
        try:
            row = db.execute("""SELECT b.*, c.category_name, a.author_name, a.death_text,
                                       a.death_number
                                  FROM book b
                                  LEFT JOIN category c ON c.category_id=b.book_category
                                  LEFT JOIN author a ON a.author_id=b.main_author
                                 WHERE b.book_id=?""", (book_id,)).fetchone()
            if not row:
                raise ValueError(f"book {book_id} is not in master.db")
            data = dict(row)
            co = db.execute("""SELECT author_id FROM coauthor_book WHERE book_id=?""",
                            (book_id,)).fetchall()
            data["coauthors"] = [r[0] for r in co]
            data["author_ids"] = [int(x) for x in str(data.get("authors") or "").replace(
                "،", ",").split(",") if x.strip().isdigit()]
            cats = [dict(r) for r in db.execute(
                "SELECT category_id, category_name FROM category ORDER BY category_order")]
        finally:
            db.close()
        data["categories"] = cats
        struct = self.structure_path(book_id)
        data["structure_file"] = struct
        data["structure_exists"] = os.path.isfile(struct)
        data["pages"] = data["titles"] = None
        if data["structure_exists"]:
            try:
                s = sqlite3.connect(f"file:{struct}?mode=ro", uri=True)
                data["pages"] = s.execute("SELECT COUNT(*) FROM page").fetchone()[0]
                data["titles"] = s.execute("SELECT COUNT(*) FROM title").fetchone()[0]
                s.close()
            except Exception as exc:
                data["structure_error"] = str(exc)
        data["true_date"] = None
        try:
            meta = json.loads(data.get("meta_data") or "{}")
            stamp = str(meta.get("date") or "")
            if len(stamp) >= 4 and stamp.isdigit():
                data["true_date"] = int(stamp[-4:])
        except Exception:
            pass
        data["betaka_available"] = self.index_ready()
        data["betaka"] = self.betaka_read(book_id) if data["betaka_available"] else None
        return data

    # ---------------- authors ---------------------------------------------- #
    def authors(self, query):
        where, args = [], []
        if query.get("q"):
            raw_q = query["q"].strip()
            q = f"%{raw_q}%"
            where.append("(a.author_name LIKE ? OR CAST(a.author_id AS TEXT)=?)")
            args.extend([q, raw_q])
        if query.get("empty") == "1":
            where.append(
                "NOT EXISTS (SELECT 1 FROM author_book ab JOIN book b ON b.book_id=ab.book_id "
                "WHERE ab.author_id=a.author_id) "
                "AND NOT EXISTS (SELECT 1 FROM book b WHERE b.main_author=a.author_id)"
            )
        sql_where = ("WHERE " + " AND ".join(where)) if where else ""
        # order=books is for pickers; order=death matches Shamela's chronological author sort
        # (unknown/contemporary authors >= 99999 or NULL come at the end).
        sort_key = (query.get("order") or "alpha").strip().lower()
        if sort_key == "death":
            order = (
                "ORDER BY CASE WHEN a.death_number IS NULL OR a.death_number >= 99999 "
                "THEN 1 ELSE 0 END, a.death_number, a.author_name, a.author_id"
            )
        elif sort_key == "books":
            order = "ORDER BY books DESC, a.author_name, a.author_id"
        elif sort_key == "id":
            order = "ORDER BY a.author_id"
        else:
            sort_key = "alpha"
            order = "ORDER BY a.author_name, a.author_id"
        limit = min(int(query.get("limit") or 200), 20000)
        offset = int(query.get("offset") or 0)
        db = self.conn()
        try:
            total = db.execute(f"SELECT COUNT(*) FROM author a {sql_where}", args).fetchone()[0]
            rows = db.execute(f"""
                WITH links AS (
                    SELECT main_author AS aid, book_id FROM book WHERE main_author IS NOT NULL
                    UNION
                    SELECT ab.author_id AS aid, ab.book_id FROM author_book ab
                    JOIN book b ON b.book_id = ab.book_id
                ),
                cnt AS (
                    SELECT aid, COUNT(*) AS books FROM links GROUP BY aid
                )
                SELECT a.author_id, a.author_name, a.death_number,
                       a.death_text, a.alpha, COALESCE(cnt.books, 0) AS books
                  FROM author a
                  LEFT JOIN cnt ON cnt.aid = a.author_id
                  {sql_where}
                 {order} LIMIT ? OFFSET ?""",
                              args + [limit, offset]).fetchall()
        finally:
            db.close()
        out = []
        for r in rows:
            item = dict(r)
            item["death_label"] = death_label(item.get("death_number"), item.get("death_text"))
            out.append(item)
        return {"total": total, "authors": out, "limit": limit, "offset": offset, "order": sort_key}

    def author_detail(self, author_id):
        aid = int(author_id)
        text_ids, text_source = self.text_ids()
        db = self.conn()
        try:
            arow = db.execute(
                "SELECT author_id, author_name, death_number, death_text, alpha "
                "FROM author WHERE author_id=?", (aid,)
            ).fetchone()
            if not arow:
                raise ValueError(f"author {aid} does not exist")
            rows = db.execute(f"""
                SELECT b.book_id, b.book_name, b.book_category, c.category_name,
                       b.main_author, ma.author_name AS main_author_name,
                       b.authors, b.book_date, b.hidden, b.printed, b.major_ondisk
                  FROM book b
                  LEFT JOIN category c ON c.category_id = b.book_category
                  LEFT JOIN author ma ON ma.author_id = b.main_author
                 WHERE b.main_author = ?
                    OR EXISTS (SELECT 1 FROM author_book ab
                                WHERE ab.author_id = ? AND ab.book_id = b.book_id)
                    OR (',' || REPLACE(REPLACE(COALESCE(b.authors,''), ' ', ''), '،', ',') || ',' LIKE ?)
                 ORDER BY CASE WHEN b.book_date IS NULL OR b.book_date >= 99999 THEN 1 ELSE 0 END,
                          b.book_date, b.book_name, b.book_id
            """, (aid, aid, f"%,{aid},%")).fetchall()
        finally:
            db.close()
        books = []
        for r in rows:
            item = dict(r)
            item["has_text"] = (item["book_id"] in text_ids) if text_source == "structure" \
                else bool(item.get("major_ondisk") or 0)
            item["is_coauthor"] = (item.get("main_author") != aid)
            books.append(item)
        author = dict(arow)
        author["death_label"] = death_label(author.get("death_number"), author.get("death_text"))
        author["books"] = len(books)
        return {
            "author": author,
            "books": books,
            "total": len(books),
            "text_source": text_source,
            "card_available": bool(self.index_ready() and os.path.isdir(self.author_index_dir())),
        }

    def author_card_read(self, author_id):
        """Read the author's card/biography from database/store/author (field body_store)."""
        aid = int(author_id)
        folder = self.author_index_dir()
        if not self.index_ready():
            return {"available": False, "exists": False, "card": "", "header": "", "bio": "",
                    "reason": "java_missing"}
        if not os.path.isdir(folder):
            return {"available": False, "exists": False, "card": "", "header": "", "bio": "",
                    "reason": "index_missing"}
        try:
            res = self.java_run("getb64", folder, str(aid), "body_store")
        except Exception as exc:                                  # noqa: BLE001
            return {"available": False, "exists": False, "card": "", "header": "", "bio": "",
                    "reason": str(exc)}
        out = (res.stdout or "").strip()
        if res.returncode != 0:
            return {"available": False, "exists": False, "card": "", "header": "", "bio": "",
                    "reason": self.java_noise((res.stderr or "") + "\n" + out)[:250] or "read_failed"}
        if out in ("", "MISSING"):
            return {"available": True, "exists": False, "card": "", "header": "", "bio": ""}
        card = ""
        for line in out.splitlines():
            if line.startswith("body_store="):
                b64 = line.split("=", 1)[1].strip()
                if b64 and b64 != "-":
                    try:
                        card = base64.b64decode(b64.encode("ascii")).decode("utf-8", errors="replace")
                    except Exception:
                        card = ""
                break
        if "\r\r" in card:
            header, bio = card.split("\r\r", 1)
        elif "\n\n" in card:
            header, bio = card.split("\n\n", 1)
        else:
            header, bio = card, ""
        bio_clean = bio.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        return {"available": True, "exists": bool(card), "card": card,
                "header": header, "bio": bio_clean}

    def author_card_save(self, payload):
        """Write/update an author's biography in database/store/author via AuthorDoc."""
        aid = int(payload["id"])
        folder = self.author_index_dir()
        if not os.path.isdir(folder):
            raise RuntimeError("database/store/author does not exist — open Shamela once first")
        if not self.index_ready():
            raise RuntimeError("Java 21 and the tools folder are required to edit author cards")
        if self.locked():
            raise RuntimeError("the database is locked — close Shamela before saving")
        db = self.conn()
        try:
            row = db.execute(
                "SELECT author_id, author_name, death_number, death_text FROM author WHERE author_id=?",
                (aid,)
            ).fetchone()
            if not row:
                raise ValueError(f"author {aid} does not exist")
        finally:
            db.close()
        existing = self.author_card_read(aid)
        death_num = self._death_number(
            row["death_number"] if row["death_number"] is not None else row["death_text"]
        )
        default_card = self.author_cards([(aid, row["author_name"], death_num)])[0]
        header = (existing.get("header") or "").strip() if existing.get("exists") else ""
        if not header or payload.get("rebuild_header"):
            header = default_card["card"]
        bio_text = str(payload.get("bio") or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        full_card = header + ("\r\r" + bio_text.replace("\n", "\r") if bio_text else "")
        cache = os.path.join(self.home, "cache")
        os.makedirs(cache, exist_ok=True)
        if self.use_backups:
            try:
                stamp = time.strftime("%Y-%m-%d-%H%M")
                target = os.path.join(cache, f"author-index-{stamp}")
                shutil.copytree(folder, target)
                keep_backups = int(self.state["settings"].get("backup_keep", 15))
                for old in sorted(glob.glob(os.path.join(cache, "author-index-*")))[:-keep_backups]:
                    shutil.rmtree(old, ignore_errors=True)
            except Exception as exc:                              # noqa: BLE001
                log("WARN", f"author index backup failed: {exc}")
        tsv = os.path.join(cache, f"author-card-{aid}.tsv")
        with open(tsv, "w", encoding="utf-8") as fh:
            b64 = base64.b64encode(full_card.encode("utf-8")).decode("ascii")
            fh.write(f"{aid}\t{b64}\t{aid}\t{default_card['death']}\n")
        try:
            res = self._author_index_call("add", tsv)
        finally:
            try:
                os.remove(tsv)
            except OSError:
                pass
        out = (res.stdout or "") + (res.stderr or "")
        if res.returncode != 0 or "LockObtainFailedException" in out or "Lock held by another" in out:
            if "LockObtainFailedException" in out or "Lock held by another" in out:
                raise RuntimeError("Shamela is open and holds store/author locked — close it first")
            raise RuntimeError(self.java_noise(out)[-400:] or "AuthorDoc failed to save the card")
        return {"id": aid, "written": True, "header": header, "bio": bio_text, "card": full_card}

    @staticmethod
    def _parse_author_ids_text(raw):
        parts = [p.strip() for p in str(raw or "").replace("،", ",").split(",")]
        out = []
        for p in parts:
            if p.isdigit():
                val = int(p)
                if val not in out:
                    out.append(val)
        return out

    def _has_table(self, db, name):
        return bool(db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone())

    def author_move_books(self, payload):
        """Reassign one or multiple books from one author to another (or a new author)."""
        raw_ids = payload.get("book_ids")
        if raw_ids is None:
            raw_ids = payload.get("ids")
        book_ids = []
        for x in raw_ids or []:
            try:
                bid = int(x)
                if bid not in book_ids:
                    book_ids.append(bid)
            except (TypeError, ValueError):
                pass
        if not book_ids:
            raise ValueError("no book selected")
        if len(book_ids) > 5000:
            raise ValueError("too many books in one go (limit 5000)")
        from_aid = payload.get("from_author_id")
        from_aid = int(from_aid) if from_aid not in (None, "") else None
        replace_all = bool(payload.get("replace_all"))

        db = self.conn(write=True)
        try:
            existed_before = True
            to_aid = payload.get("to_author_id")
            if payload.get("new_author_name"):
                name = str(payload["new_author_name"]).strip()
                if not name:
                    raise ValueError("an author needs a name")
                death_number, death_text = parse_death(
                    payload.get("new_author_death") or payload.get("new_author_death_text")
                )
                if death_number is None:
                    death_number = UNKNOWN_DEATH
                found = db.execute(
                    "SELECT author_id FROM author WHERE author_name=? COLLATE NOCASE", (name,)
                ).fetchone()
                existed_before = found is not None
                if found:
                    to_aid = found[0]
                else:
                    to_aid = (db.execute("SELECT MAX(author_id) FROM author").fetchone()[0] or 0) + 1
                    db.execute(
                        "INSERT INTO author (author_id, author_name, death_number, death_text, alpha) "
                        "VALUES (?,?,?,?,NULL)",
                        (to_aid, name, death_number, death_text),
                    )
            if to_aid in (None, ""):
                raise ValueError("choose a target author or enter a new author name")
            to_aid = int(to_aid)
            target = db.execute(
                "SELECT author_id, author_name, death_number, death_text FROM author WHERE author_id=?",
                (to_aid,),
            ).fetchone()
            if not target:
                raise ValueError(f"target author {to_aid} does not exist")
            if from_aid is not None and from_aid == to_aid:
                raise ValueError("the target author is the same as the current author")

            marks = ",".join("?" * len(book_ids))
            rows = db.execute(
                f"SELECT book_id, main_author, authors FROM book WHERE book_id IN ({marks})",
                book_ids,
            ).fetchall()
            if not rows:
                raise ValueError("none of the selected books exist in this library")

            has_coauthor = self._has_table(db, "coauthor_book")
            moved = []
            for row in rows:
                bid = row["book_id"]
                cur_main = row["main_author"]
                if replace_all or from_aid is None:
                    new_main = to_aid
                    new_ids = [to_aid]
                    db.execute(
                        "UPDATE book SET main_author=?, authors=? WHERE book_id=?",
                        (new_main, str(to_aid), bid),
                    )
                    db.execute("DELETE FROM author_book WHERE book_id=?", (bid,))
                    db.execute(
                        "INSERT OR IGNORE INTO author_book (author_id, book_id) VALUES (?,?)",
                        (to_aid, bid),
                    )
                    if has_coauthor:
                        db.execute("DELETE FROM coauthor_book WHERE book_id=?", (bid,))
                else:
                    linked = [
                        r[0] for r in db.execute(
                            "SELECT author_id FROM author_book WHERE book_id=?", (bid,)
                        ).fetchall()
                    ]
                    parsed = self._parse_author_ids_text(row["authors"])
                    combined = []
                    for candidate in ([cur_main] if cur_main is not None else []) + parsed + linked:
                        if candidate is not None and candidate not in combined:
                            combined.append(int(candidate))
                    new_main = to_aid if (cur_main == from_aid or cur_main is None) else int(cur_main)
                    new_ids = []
                    replaced = False
                    for aid in combined:
                        val = to_aid if aid == from_aid else aid
                        if aid == from_aid:
                            replaced = True
                        if val not in new_ids:
                            new_ids.append(val)
                    if not replaced and to_aid not in new_ids:
                        new_ids.append(to_aid)
                    if new_main not in new_ids:
                        new_ids.insert(0, new_main)
                    else:
                        new_ids = [new_main] + [x for x in new_ids if x != new_main]
                    db.execute(
                        "UPDATE book SET main_author=?, authors=? WHERE book_id=?",
                        (new_main, ",".join(str(x) for x in new_ids), bid),
                    )
                    db.execute(
                        "DELETE FROM author_book WHERE book_id=? AND author_id=?",
                        (bid, from_aid),
                    )
                    for aid in new_ids:
                        db.execute(
                            "INSERT OR IGNORE INTO author_book (author_id, book_id) VALUES (?,?)",
                            (aid, bid),
                        )
                    if has_coauthor:
                        was_co = db.execute(
                            "SELECT 1 FROM coauthor_book WHERE author_id=? AND book_id=?",
                            (from_aid, bid),
                        ).fetchone()
                        if was_co:
                            db.execute(
                                "DELETE FROM coauthor_book WHERE author_id=? AND book_id=?",
                                (from_aid, bid),
                            )
                            if to_aid != new_main:
                                db.execute(
                                    "INSERT OR IGNORE INTO coauthor_book (author_id, book_id) VALUES (?,?)",
                                    (to_aid, bid),
                                )
                moved.append(bid)

            created = bool(payload.get("new_author_name")) and not existed_before
            similar = similar_authors(db, target["author_name"], exclude=to_aid) if created else []
            db.execute("COMMIT")
        except Exception:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            db.close()

        return {
            "moved": len(moved),
            "book_ids": moved,
            "from_id": from_aid,
            "to_id": to_aid,
            "to_name": target["author_name"],
            "death_label": death_label(target["death_number"], target["death_text"]),
            "created": created,
            "similar": similar,
        }, moved

    def author_save(self, payload):
        action = payload.get("action", "update")
        db = self.conn(write=True)
        try:
            if action == "update":
                aid = int(payload["id"])
                row = db.execute("SELECT * FROM author WHERE author_id=?", (aid,)).fetchone()
                if not row:
                    raise ValueError(f"author {aid} does not exist")
                name = (payload.get("name") or row["author_name"] or "").strip()
                death_number, death_text = row["death_number"], row["death_text"]
                if "death" in payload or "death_text" in payload:
                    raw = payload["death"] if "death" in payload else payload.get("death_text")
                    death_number, death_text = parse_death(raw)
                    if payload.get("death_number") not in (None, ""):
                        death_number = int(payload["death_number"])
                        if not death_text:
                            death_text = str(death_number)
                db.execute("UPDATE author SET author_name=?, death_number=?, death_text=? "
                           "WHERE author_id=?", (name, death_number, death_text, aid))
                changed = [aid]
                result = {"id": aid, "name": name, "death": death_number, "death_text": death_text,
                          "death_label": death_label(death_number, death_text)}
                # ensure book.authors includes aid while preserving any co-authors
                fixed = 0
                for b in db.execute("SELECT book_id, authors FROM book WHERE main_author=?", (aid,)):
                    ids_now = self._parse_author_ids_text(b["authors"])
                    if not ids_now:
                        db.execute("UPDATE book SET authors=? WHERE book_id=?", (str(aid), b["book_id"]))
                    elif aid not in ids_now:
                        db.execute("UPDATE book SET authors=? WHERE book_id=?",
                                   (",".join(str(x) for x in ([aid] + ids_now)), b["book_id"]))
                    fixed += 1
                result["books_relabelled"] = fixed
            elif action == "create":
                name = (payload.get("name") or "").strip()
                if not name:
                    raise ValueError("an author needs a name")
                death_number, death_text = parse_death(payload.get("death"))
                if death_number is None:
                    death_number, death_text = UNKNOWN_DEATH, str(payload.get("death") or "").strip() or None
                new_id = (db.execute("SELECT MAX(author_id) FROM author").fetchone()[0] or 0) + 1
                db.execute("INSERT INTO author (author_id, author_name, death_number, death_text, alpha) "
                           "VALUES (?,?,?,?,NULL)",
                           (new_id, name, death_number, death_text))
                changed = [new_id]
                result = {"id": new_id, "name": name, "death": death_number,
                          "death_text": death_text,
                          "death_label": death_label(death_number, death_text),
                          "similar": similar_authors(db, name, exclude=new_id)}
            elif action == "merge":
                src, dst = int(payload["from"]), int(payload["into"])
                if src == dst:
                    raise ValueError("cannot merge an author into himself")
                if not db.execute("SELECT 1 FROM author WHERE author_id=?", (dst,)).fetchone():
                    raise ValueError(f"author {dst} does not exist")
                ids = [r[0] for r in db.execute(
                    "SELECT book_id FROM book WHERE main_author=?", (src,))]
                db.execute("UPDATE book SET main_author=? WHERE main_author=?", (dst, src))
                # links: replace the old author with the new one across both link tables
                for table in ("author_book", "coauthor_book"):
                    if not self._has_table(db, table):
                        continue
                    for row in db.execute(f"SELECT book_id FROM {table} WHERE author_id=?",
                                          (src,)).fetchall():
                        if row[0] not in ids:
                            ids.append(row[0])
                        db.execute(f"INSERT OR IGNORE INTO {table} (author_id, book_id) VALUES (?,?)",
                                   (dst, row[0]))
                        db.execute(f"DELETE FROM {table} WHERE author_id=? AND book_id=?",
                                   (src, row[0]))
                # update book.authors for both main_author and co-author books without substring false positives
                for row in db.execute(
                    "SELECT book_id, authors FROM book "
                    "WHERE main_author=? "
                    "   OR (',' || REPLACE(REPLACE(COALESCE(authors,''), ' ', ''), '،', ',') || ',' LIKE ?)",
                    (dst, f"%,{src},%"),
                ).fetchall():
                    parts = [p.strip() for p in str(row[1] or "").replace("،", ",").split(",")]
                    parts = [p for p in parts if p]
                    new_parts = [str(dst) if p == str(src) else p for p in parts]
                    if str(dst) not in new_parts:
                        new_parts.insert(0, str(dst))
                    seen = []
                    for part in new_parts:
                        if part not in seen:
                            seen.append(part)
                    db.execute("UPDATE book SET authors=? WHERE book_id=?",
                               (",".join(seen), row[0]))
                db.execute("DELETE FROM author_book WHERE author_id=?", (src,))
                if self._has_table(db, "coauthor_book"):
                    db.execute("DELETE FROM coauthor_book WHERE author_id=?", (src,))
                db.execute("DELETE FROM author WHERE author_id=?", (src,))
                changed = ids
                result = {"from": src, "into": dst, "books": len(ids)}
            elif action == "delete":
                aid = int(payload["id"])
                used = db.execute("SELECT COUNT(*) FROM book WHERE main_author=?", (aid,)).fetchone()[0]
                linked = db.execute("SELECT COUNT(*) FROM author_book WHERE author_id=?",
                                    (aid,)).fetchone()[0]
                if used or linked:
                    raise ValueError(f"author {aid} is still used by {used or linked} book(s) — "
                                     "merge or reassign them first")
                db.execute("DELETE FROM author WHERE author_id=?", (aid,))
                changed = [aid]
                result = {"deleted": aid}
            else:
                raise ValueError(f"unknown action {action}")
            db.execute("COMMIT")
        except Exception:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            db.close()
        return result, changed

    # ---------------- single book edit ------------------------------------- #
    def book_save(self, payload):
        book_id = int(payload["id"])
        db = self.conn(write=True)
        try:
            row = db.execute("SELECT * FROM book WHERE book_id=?", (book_id,)).fetchone()
            if not row:
                raise ValueError(f"book {book_id} is not in master.db")
            fields, args, touched = [], [], set()

            def put(column, value):
                fields.append(f"{column}=?")
                args.append(value)
                touched.add(column)

            if "name" in payload:
                name = (payload["name"] or "").strip()
                if not name:
                    raise ValueError("a book needs a name")
                put("book_name", name)
            if "category" in payload and payload["category"] not in (None, ""):
                put("book_category", int(payload["category"]))
            if "date" in payload:
                value = payload["date"]
                put("book_date", int(value) if value not in (None, "") else None)
            if "hidden" in payload:
                put("hidden", 1 if payload["hidden"] else 0)
            if "printed" in payload:
                put("printed", int(payload["printed"]) if payload["printed"] not in (None, "") else None)
            if "meta_data" in payload:
                meta = payload["meta_data"]
                if isinstance(meta, dict):
                    meta = json.dumps(meta, ensure_ascii=False)
                put("meta_data", meta or None)
            if "author_id" in payload and payload["author_id"] not in (None, ""):
                aid = int(payload["author_id"])
                if not db.execute("SELECT 1 FROM author WHERE author_id=?", (aid,)).fetchone():
                    raise ValueError(f"author {aid} does not exist")
                put("main_author", aid)
                extra = payload.get("coauthors")
                ids = [aid] + [int(x) for x in (extra or []) if int(x) != aid]
                put("authors", ",".join(str(x) for x in ids))
                touched.add("author_link")
            if payload.get("new_category_name"):
                name = str(payload["new_category_name"]).strip()
                found = db.execute("SELECT category_id FROM category WHERE category_name=?",
                                   (name,)).fetchone()
                if found:
                    cid = found[0]
                else:
                    cid = (db.execute("SELECT MAX(category_id) FROM category").fetchone()[0] or 0) + 1
                    order = (db.execute("SELECT MAX(CAST(category_order AS INTEGER)) FROM category")
                             .fetchone()[0] or 0) + 1
                    db.execute("INSERT INTO category (category_id, category_name, category_order) "
                               "VALUES (?,?,?)", (cid, name, order))
                put("book_category", cid)

            if fields:
                db.execute(f"UPDATE book SET {', '.join(fields)} WHERE book_id=?",
                           args + [book_id])
            if "author_link" in touched:
                db.execute("DELETE FROM author_book WHERE book_id=?", (book_id,))
                authors_now = db.execute("SELECT authors FROM book WHERE book_id=?",
                                         (book_id,)).fetchone()[0]
                for aid in str(authors_now or "").split(","):
                    if aid.strip().isdigit():
                        db.execute("INSERT OR IGNORE INTO author_book (author_id, book_id) VALUES (?,?)",
                                   (int(aid), book_id))
            db.execute("COMMIT")
        except Exception:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            db.close()
        return {"id": book_id, "changed_fields": sorted(touched)}, [book_id]

    # ---------------- bulk operations -------------------------------------- #
    def bulk(self, payload):
        ids = list(dict.fromkeys(int(x) for x in payload.get("ids") or []))
        op = payload.get("op")
        if not ids:
            raise ValueError("no book selected")
        chunks = [ids[i:i + 500] for i in range(0, len(ids), 500)]
        db = self.conn(write=True)
        try:
            changed = ids[:]
            present = []
            for ch in chunks:
                marks = ",".join("?" * len(ch))
                present.extend(r[0] for r in db.execute(
                    f"SELECT book_id FROM book WHERE book_id IN ({marks})", ch))
            if not present:
                raise ValueError("none of the selected books exist in this library — "
                                 "reload the list and try again")
            if op == "move":
                cid = payload.get("category")
                if payload.get("new_category_name"):
                    name = str(payload["new_category_name"]).strip()
                    found = db.execute("SELECT category_id FROM category WHERE category_name=?",
                                       (name,)).fetchone()
                    if found:
                        cid = found[0]
                    else:
                        cid = (db.execute("SELECT MAX(category_id) FROM category").fetchone()[0] or 0) + 1
                        order = (db.execute("SELECT MAX(CAST(category_order AS INTEGER)) FROM category")
                                 .fetchone()[0] or 0) + 1
                        db.execute("INSERT INTO category (category_id, category_name, category_order) "
                                   "VALUES (?,?,?)", (cid, name, order))
                for ch in chunks:
                    marks = ",".join("?" * len(ch))
                    db.execute(f"UPDATE book SET book_category=? WHERE book_id IN ({marks})",
                               [int(cid)] + ch)
                result = {"moved": len(present), "category": int(cid)}
            elif op == "author":
                existed_before = True
                aid = payload.get("author_id")
                if payload.get("new_author_name"):
                    name = str(payload["new_author_name"]).strip()
                    death_number, death_text = parse_death(payload.get("new_author_death")
                                                          or payload.get("new_author_death_text"))
                    if death_number is None:
                        death_number = UNKNOWN_DEATH
                    found = db.execute("SELECT author_id FROM author WHERE author_name=? "
                                       "COLLATE NOCASE", (name,)).fetchone()
                    existed_before = found is not None
                    if found:
                        aid = found[0]
                    else:
                        aid = (db.execute("SELECT MAX(author_id) FROM author").fetchone()[0] or 0) + 1
                        db.execute("INSERT INTO author (author_id, author_name, death_number, "
                                   "death_text, alpha) VALUES (?,?,?,?,NULL)",
                                   (aid, name, death_number, death_text))
                aid = int(aid)
                created = bool(payload.get("new_author_name")) and not existed_before
                death_applied = None
                if payload.get("new_author_death") not in (None, "") or \
                        payload.get("new_author_death_text") not in (None, ""):
                    raw = payload.get("new_author_death_text")
                    if raw in (None, ""):
                        raw = payload.get("new_author_death")
                    number, text = parse_death(raw)
                    db.execute("UPDATE author SET death_number=?, death_text=? WHERE author_id=?",
                               (number, text, aid))
                    death_applied = {"number": number, "text": text,
                                     "label": death_label(number, text)}
                for ch in chunks:
                    marks = ",".join("?" * len(ch))
                    db.execute(f"UPDATE book SET main_author=?, authors=? WHERE book_id IN ({marks})",
                               [aid, str(aid)] + ch)
                    db.execute(f"DELETE FROM author_book WHERE book_id IN ({marks})", ch)
                for book_id in ids:
                    db.execute("INSERT OR IGNORE INTO author_book (author_id, book_id) VALUES (?,?)",
                               (aid, book_id))
                author = db.execute("SELECT author_id, author_name, death_number, death_text "
                                    "FROM author WHERE author_id=?", (aid,)).fetchone()
                result = {"authors": aid, "books": len(present), "created": created,
                          "author_name": author["author_name"] if author else None,
                          "death_label": death_label(author["death_number"], author["death_text"])
                          if author else None,
                          "death_applied": death_applied,
                          "similar": similar_authors(db, author["author_name"], exclude=aid)
                          if created and author else []}
            elif op == "rename":
                mode = payload.get("mode", "suffix")
                prefix = payload.get("prefix") or ""
                suffix = payload.get("suffix") or ""
                find = payload.get("find") or ""
                repl = payload.get("replace") or ""
                rows = []
                for ch in chunks:
                    marks = ",".join("?" * len(ch))
                    rows.extend(db.execute(
                        f"SELECT book_id, book_name FROM book WHERE book_id IN ({marks})", ch).fetchall())
                seen_names = {}
                for row in rows:
                    name = row["book_name"] or ""
                    if mode == "replace" and find:
                        name = name.replace(find, repl)
                    name = (prefix + name + suffix) if mode in ("prefix", "suffix", "both") else name
                    if name != row["book_name"]:
                        seen_names[row["book_id"]] = name
                        db.execute("UPDATE book SET book_name=? WHERE book_id=?",
                                   (name, row["book_id"]))
                result = {"renamed": len(seen_names)}
                changed = list(seen_names) or []
            elif op == "date":
                value = payload.get("date")
                val = int(value) if value not in (None, "") else None
                for ch in chunks:
                    marks = ",".join("?" * len(ch))
                    db.execute(f"UPDATE book SET book_date=? WHERE book_id IN ({marks})",
                               [val] + ch)
                result = {"date": value, "books": len(ids)}
            elif op == "hide":
                value = 1 if payload.get("hidden", True) else 0
                for ch in chunks:
                    marks = ",".join("?" * len(ch))
                    db.execute(f"UPDATE book SET hidden=? WHERE book_id IN ({marks})", [value] + ch)
                result = {"hidden": value, "books": len(ids)}
            elif op == "printed":
                value = payload.get("printed")
                val = int(value) if value not in (None, "") else None
                for ch in chunks:
                    marks = ",".join("?" * len(ch))
                    db.execute(f"UPDATE book SET printed=? WHERE book_id IN ({marks})",
                               [val] + ch)
                result = {"printed": value, "books": len(ids)}
            elif op == "append_order":
                cat = int(payload["category"])
                top = db.execute("SELECT MAX(book_date) FROM book WHERE book_category=?",
                                 (cat,)).fetchone()[0] or 0
                for offset, book_id in enumerate(ids, 1):
                    db.execute("UPDATE book SET book_date=? WHERE book_id=?", (top + offset, book_id))
                result = {"appended": len(ids), "from": top + 1}
            else:
                raise ValueError(f"unknown operation {op}")
            db.execute("COMMIT")
        except Exception:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            db.close()
        return result, changed

    def delete_books(self, ids):
        """Removing a book needs the V1 tool (rows + structure file + index docs)."""
        script = os.path.join(self.tools or "", "bok2shamela.py")
        if not (self.tools and os.path.isfile(script)):
            raise RuntimeError("bok2shamela.py was not found next to ShamelaIndex.class — "
                               "removing a book from the library needs it")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        java = self.java()
        if java and not env.get("SHAMELA_JAVA"):
            env["SHAMELA_JAVA"] = java
        if self.tools and not env.get("SHAMELA_TOOLS"):
            env["SHAMELA_TOOLS"] = self.tools
        results = []
        for book_id in ids:
            res = subprocess.run([sys.executable, script, "remove", "--app-home", self.home,
                                  "--id", str(book_id)], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", env=env)
            results.append({"id": book_id, "ok": res.returncode == 0,
                            "out": ((res.stdout or "") + (res.stderr or "")).strip()[-300:]})
        removed_ids = [r["id"] for r in results if r["ok"]]
        removed = len(removed_ids)
        if removed:
            self._text_cache = None
            self._old_state_prune(removed_ids)
            self._transfer_state_prune(removed_ids)
        elif results:
            first_err = next((r["out"] for r in results if not r["ok"] and r["out"]), "")
            raise RuntimeError("could not remove book(s)" + (f": {first_err}" if first_err else ""))
        return {"removed": removed, "results": results}

    # ---------------- importing text documents (4.6) ------------------------- #
    IMPORT_TMP = os.path.join(tempfile.gettempdir(), "shamela-editor-import")

    def import_ready(self):
        """Reading the documents needs nothing but the converter module; only writing
        a book needs java + the tool folder (see import_can_write)."""
        if textimport is None:
            raise RuntimeError("tools/textimport.py was not found next to the editor — "
                               "unpack the whole zip, not just the program file")
        return True

    def import_can_write(self):
        self.import_ready()
        if not self.merge_ready():
            missing = self.index_missing()
            raise RuntimeError(
                "a book is written into the search index, so importing needs java 21 and the "
                "importer's tool folder. Still missing: " + "; ".join(missing))
        return True

    # ---------------- the old Shamela library (4.10) -------------------------- #
    #
    # The old catalogue is an Access database, so the scan runs in the python that can read
    # Access via `fastjet` or `access_parser` (tools/olddb.py, which imports the importer's own
    # OldLibrary and find_existing_books, so the preview is not a second opinion — it is the
    # same code).
    # The import itself is `bok2shamela.py oldimport` in a background thread, one book at a
    # time as far as the progress bar is concerned: the importer prints [n/N] for every book
    # and the job reads those lines as they arrive.

    def olddb_python(self):
        """The interpreter that can read an Access catalogue: the .bok one, or nothing."""
        return self.bok_python()

    def olddb_ready(self):
        """Reasons the old-library screen cannot work yet, in the user's words."""
        problems = []
        if textimport is None:
            problems.append("tools/textimport.py is missing next to the editor")
        try:
            self.import_bok_ready()            # needs bok2shamela.py + fastjet/access_parser
        except RuntimeError as exc:
            problems.append(str(exc))
        helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "olddb.py")
        if not os.path.isfile(helper):
            problems.append("tools/olddb.py is missing — unpack the archive again")
        return problems

    def olddb_scan_args(self, path, importer=None, limit=0):
        """The command that reads the old catalogue, checked before anything is started."""
        path = (path or "").strip().strip('"').strip("'")
        if not path:
            raise ValueError("give the folder of the old Shamela — the one holding "
                             "Books/ and Files/main.mdb")
        path = os.path.expanduser(path)
        if not os.path.exists(path):
            raise ValueError(f"{path} does not exist on this machine")
        problems = self.olddb_ready()
        if problems:
            raise RuntimeError("the old library cannot be read yet: " + "; ".join(problems))
        helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "olddb.py")
        tools_dir = importer or self.tools
        cmd = [self.olddb_python(), "-u", helper, "scan", "--old", path,
               "--importer", tools_dir, "--debug"]
        if self.home:
            cmd += ["--app-home", self.home]
            # 4.10.1: hand the scan the books that are really in the library (their
            # structure file exists), so a mere catalogue row is not mistaken for a book
            # you own. Written to a temp file: an id list can be many thousands long.
            try:
                ids, source = self.text_ids()
                # the union with the catalogue flag: a book is «not really here» only when
                # both the structure files and major_ondisk agree it has no text
                try:
                    db = self.conn()
                    flagged = {r[0] for r in db.execute(
                        "SELECT book_id FROM book WHERE major_ondisk>0")}
                    db.close()
                except Exception:                                 # noqa: BLE001
                    flagged = set()
                if flagged - ids:
                    ids = set(ids) | flagged
                    source = "both"
                elif not ids:
                    ids, source = flagged, "flag"
                rows = sorted(ids)
                handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                                     encoding="utf-8")
                with handle as fh:
                    json.dump({"source": source, "ids": rows}, fh)
                self._text_ids_file = handle.name
                cmd += ["--text-ids", handle.name]
            except Exception as exc:                              # noqa: BLE001
                log("WARN", f"the old-library scan starts without the text list: {exc}")
        if limit:
            cmd += ["--limit", str(int(limit))]
        return cmd

    # ---- 4.11.11: the scan answer is kept, so the same library is not read twice ----
    # He selects the same old library again and again; the scan compares every old title with
    # every book he owns and reads 13 GB of volume headers. The answer is written to
    # <app-home>/cache/old-scan-*.json together with a fingerprint of the library as it was.
    # Selecting that library again is instant; «إعادة الفحص» reads it again on purpose.

    def old_root(self, path):
        """The old installation folder, found the way tools/olddb.py finds it."""
        path = os.path.abspath(os.path.expanduser((path or "").strip().strip('"')))
        for candidate in (path, os.path.dirname(path), os.path.dirname(os.path.dirname(path))):
            if not candidate:
                continue
            books = candidate if os.path.basename(candidate).lower() == "books" \
                else os.path.join(candidate, "Books")
            if os.path.isdir(books):
                return candidate
        return path

    def _stat_pair(self, path):
        try:
            info = os.stat(path)
            return [info.st_size, int(info.st_mtime)]
        except OSError:
            return None

    def old_scan_signature(self, path):
        """What the scan answered depends on — and nothing more, so it is cheap to compute."""
        root = self.old_root(path)
        # v4: includes old-import-state.json fingerprint alongside master.db so deletes/imports
        # invalidate cached scans immediately.
        signature = {"v": 4, "root": root}
        signature["main"] = self._stat_pair(os.path.join(root, "Files", "main.mdb"))
        signature["special"] = self._stat_pair(os.path.join(root, "Files", "special.mdb"))
        signature["catalogue_data"] = self._stat_pair(
            os.path.join(root, "بيانات الكتب في هذا الإصدار"))
        files = folders = total = newest = 0
        for base, subdirs, names in os.walk(os.path.join(root, "Books")):
            folders += len(subdirs)
            for name in names:
                if not name.lower().endswith((".mdb", ".accdb")):
                    continue
                try:
                    total += os.path.getsize(os.path.join(base, name))
                    files += 1
                except OSError:
                    pass
        signature["books"] = [files, total, folders]
        home = getattr(self, "home", None)
        signature["master"] = self._stat_pair(
            os.path.join(home, "database", "master.db")) if home else None
        mod = self._old_state_module()
        state_file = mod.old_state_path() if mod and hasattr(mod, "old_state_path") else None
        signature["state"] = self._stat_pair(state_file) if state_file else None
        return signature

    def _old_state_module(self):
        """Return bok2shamela module (loaded on demand) or None when unavailable."""
        cached = sys.modules.get("bok2shamela")
        if cached is not None:
            return cached
        script = None
        try:
            script = self.importer_path()
        except Exception:                                         # noqa: BLE001
            script = None
        if not script:
            cand = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bok2shamela.py")
            if os.path.isfile(cand):
                script = cand
        if not script or not os.path.isfile(script):
            return None
        tools_dir = os.path.dirname(os.path.abspath(script))
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        try:
            import importlib
            return importlib.import_module("bok2shamela")
        except Exception:                                         # noqa: BLE001
            return None

    def _old_state_prune(self, app_ids=None):
        """Remove deleted/nuked Shamela book ids from tools/old-import-state.json."""
        mod = self._old_state_module()
        if mod is None or not hasattr(mod, "old_state_prune_app_ids"):
            return 0
        try:
            return mod.old_state_prune_app_ids(app_ids, app_home=getattr(self, "home", None))
        except Exception:                                         # noqa: BLE001
            return 0

    def _old_state_reconcile(self):
        """Prune old-import-state.json entries whose app_id is missing/mismatched in master.db."""
        mod = self._old_state_module()
        master = getattr(self, "master", None)
        if mod is None or not master or not hasattr(mod, "old_state_reconcile_with_master"):
            return 0
        try:
            return mod.old_state_reconcile_with_master(master, app_home=getattr(self, "home", None))
        except Exception:                                         # noqa: BLE001
            return 0

    def old_reconcile(self, data, check_all=False):
        """Reconcile a scan/profile result dict with current master.db and old-import-state.json."""
        if not isinstance(data, dict) or not isinstance(data.get("books"), list):
            return data
        master = getattr(self, "master", None)
        if not getattr(self, "connected", False) or not master or not os.path.isfile(master):
            return data
        mod = self._old_state_module()
        if mod is None or not hasattr(mod, "_state_read_master_books"):
            return data
        try:
            mod.old_state_reconcile_with_master(master, app_home=self.home)
        except Exception:                                         # noqa: BLE001
            pass
        master_books = mod._state_read_master_books(master)
        if master_books is None:
            return data
        root = data.get("root") or ""
        try:
            state = mod.old_state_load_for(self.home, root)
            live_books, _stale = mod.old_state_filter_live(
                state.get("books") or {}, master, app_home=self.home, root=root
            )
            failed_map = state.get("failed") if isinstance(state.get("failed"), dict) else {}
        except Exception:                                         # noqa: BLE001
            live_books, failed_map = {}, {}

        dup_idx_holder = [False, None]

        def _get_dup_idx():
            if not dup_idx_holder[0]:
                dup_idx_holder[0] = True
                if master_books:
                    try:
                        import fast_dup
                        cache = mod.load_catalogue_names(master)
                        dup_idx_holder[1] = fast_dup.FastDupIndex(cache)
                    except Exception:                             # noqa: BLE001
                        dup_idx_holder[1] = None
            return dup_idx_holder[1]

        old_counts = dict(data.get("counts") or {})
        counts = {
            "catalogue": old_counts.get("catalogue", len(data["books"])),
            "present": 0,
            "new": 0,
            "dup_library": 0,
            "dup_edition": 0,
            "dup_state": 0,
            "notext": 0,
            "missing": 0,
            "orphans": old_counts.get("orphans", 0),
            "skipped_rows": old_counts.get("skipped_rows", 0),
        }
        new_books = []
        for raw_b in data["books"]:
            b = dict(raw_b)
            if not b.get("present"):
                b["kind"] = "missing"
                counts["missing"] += 1
                new_books.append(b)
                continue
            counts["present"] += 1
            bkid_key = str(b.get("bkid"))
            already = live_books.get(bkid_key)
            if already:
                rec_id = mod._state_entry_app_id(already)
                b["kind"] = "dup_state"
                b["existing"] = [{
                    "id": rec_id,
                    "name": already.get("name") or "",
                    "author": already.get("author") or "",
                    "same_edition": True,
                    "reason": "state",
                    "has_text": True,
                }]
                b["notext"] = False
            else:
                prev_existing = [
                    e for e in (b.get("existing") or [])
                    if e.get("reason") != "state" and mod._opt_int(e.get("id")) in master_books
                ]
                if prev_existing:
                    if b.get("notext") or all(e.get("has_text") is False for e in prev_existing):
                        b["kind"] = "new"
                        b["notext"] = True
                    else:
                        same = [e for e in prev_existing if e.get("same_edition")]
                        b["kind"] = "dup_library" if same else "dup_edition"
                        b["notext"] = False
                    b["existing"] = prev_existing
                elif b.get("kind") != "new" or check_all:
                    matches = []
                    didx = _get_dup_idx()
                    if didx is not None:
                        printing = {p for p in str(b.get("printing") or "").split() if p}
                        try:
                            matches = didx.find(b.get("name") or "", b.get("author") or "", printing)
                        except Exception:                         # noqa: BLE001
                            matches = []
                    if matches:
                        same = [m for m in matches if m.get("same_edition")]
                        other = [m for m in matches if not m.get("same_edition")]
                        chosen = same[:3] if same else other[:3]
                        b["kind"] = "dup_library" if same else "dup_edition"
                        b["existing"] = [{
                            "id": m.get("id"),
                            "name": m.get("name") or "",
                            "author": m.get("author") or "",
                            "same_edition": bool(m.get("same_edition")),
                            "has_text": True,
                        } for m in chosen]
                    else:
                        b["kind"] = "new"
                        b["existing"] = []
                    b["notext"] = False

            if b["kind"] != "dup_state" and bkid_key in failed_map:
                b["prev_error"] = str(failed_map[bkid_key])
            else:
                b.pop("prev_error", None)

            kind_key = b["kind"] if b["kind"] in counts else "new"
            counts[kind_key] += 1
            if b.get("notext") and b["kind"] == "new":
                counts["notext"] += 1
            new_books.append(b)

        out = dict(data)
        out["books"] = new_books
        out["counts"] = counts
        return out

    @staticmethod
    def _old_source_sig(sig):
        if not isinstance(sig, dict):
            return None
        return {k: sig.get(k) for k in ("v", "root", "main", "special", "catalogue_data", "books")}

    def old_scan_cache_file(self, root):
        home = getattr(self, "home", None)
        folder = os.path.join(home, "cache") if home else tempfile.gettempdir()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            folder = tempfile.gettempdir()
        key = hashlib.sha1(root.encode("utf-8", "replace")).hexdigest()[:12]
        return os.path.join(folder, f"old-scan-{key}.json")

    def old_scan_cache_get(self, path):
        """(result, when) from the saved index, or (None, None) when source files changed."""
        signature = self.old_scan_signature(path)
        cache_file = self.old_scan_cache_file(signature["root"])
        try:
            with open(cache_file, encoding="utf-8") as fh:
                saved = json.load(fh)
        except Exception:                                         # noqa: BLE001
            return None, None
        if not isinstance(saved, dict):
            return None, None
        saved_sig = saved.get("signature")
        result = saved.get("result")
        if not isinstance(result, dict) or not result.get("ok"):
            return None, None
        if saved_sig == signature:
            return result, saved.get("at")
        if self._old_source_sig(saved_sig) != self._old_source_sig(signature):
            return None, None
        master_changed = (isinstance(saved_sig, dict)
                          and saved_sig.get("master") != signature.get("master"))
        reconciled = self.old_reconcile(result, check_all=master_changed)
        when = self.old_scan_cache_put(signature, reconciled) or saved.get("at")
        return reconciled, when

    def old_scan_cache_put(self, signature, result):
        if not isinstance(result, dict) or not result.get("ok"):
            return None
        when = time.strftime("%Y-%m-%d %H:%M")
        try:
            cache_file = self.old_scan_cache_file(signature["root"])
            keep = {"signature": signature, "at": when, "result": result}
            tmp = cache_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(keep, fh, ensure_ascii=False)
            os.replace(tmp, cache_file)
            log("INFO", f"old scan cached: {cache_file}")
            return when
        except Exception as exc:                                  # noqa: BLE001
            log("WARN", f"the scan answer could not be kept: {exc}")
            return None

    def olddb_scan_start(self, payload):
        """Start the scan in the background — a full old library is minutes of work."""
        self._text_ids_file = None
        path = payload.get("path")
        limit = int(payload.get("limit") or 0)
        cmd = self.olddb_scan_args(path, limit=limit)
        # the answer is kept for next time (not for a --limit run: that is a different answer)
        signature = None if limit else self.old_scan_signature(path)
        job = start_old_scan(cmd, self._text_ids_file)
        if signature is not None:
            job_id = job.get("id")
            with OLD_JOB_LOCK:
                live = OLD_JOBS.get(job_id)
                if live is not None:
                    live["cache_put"] = lambda data, sig=signature: self.old_scan_cache_put(
                        sig, data)
        return job

    def olddb_scan(self, path, importer=None, limit=0):
        """Read the old library here and now and say what importing it would do."""
        cmd = self.olddb_scan_args(path, importer, limit)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
                   PYTHONUNBUFFERED="1")
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=1800,
                                 encoding="utf-8", errors="replace", env=env)
        except subprocess.TimeoutExpired:
            raise RuntimeError("the scan took longer than 30 minutes — is this really the old "
                               "Shamela folder, and is it on a slow drive?")
        raw = (res.stdout or "").strip()
        try:
            data = json.loads(raw[raw.index("{"):]) if "{" in raw else {}
        except ValueError:
            data = {}
        if not data:
            detail = ((res.stderr or "") + " " + (res.stdout or "")).strip().replace("\n", " ")
            raise RuntimeError("the old catalogue could not be read: "
                               + (detail[:400] or "no answer from tools/olddb.py"))
        if not data.get("ok"):
            raise RuntimeError(data.get("error") or "the old catalogue could not be read")
        data["python"] = self.olddb_python()
        return data

    def olddb_command(self, payload):
        """The exact `bok2shamela.py oldimport` arguments for what the user ticked."""
        old = (payload.get("path") or "").strip().strip('"').strip("'")
        if not old:
            raise ValueError("give the folder of the old Shamela")
        ids = [int(x) for x in (payload.get("ids") or []) if str(x).strip().lstrip("-").isdigit()]
        if not ids:
            raise ValueError("no book is ticked — nothing to import")
        script = self.importer_path()
        if not script:
            raise RuntimeError("bok2shamela.py was not found — point --tools at the "
                               "importer's tools folder (shamela-v2.9.6/tools)")
        # 4.11.2: go through tools/import_boot.py, which applies the Access-reader repair
        # (the same one the scan uses) and then runs the importer with these arguments
        # unchanged. Without it the import dies on the same catalogue table the scan does.
        boot = os.path.join(os.path.dirname(os.path.abspath(__file__)), "import_boot.py")
        tools_dir = os.path.dirname(os.path.abspath(script))
        # 4.11.12: without an interpreter that can read Access there is no command to build;
        # saying so is better than a None at the head of the argument list
        python = self.olddb_python()
        if not python:
            home = getattr(self, "home", None) or "<app-home>"
            raise RuntimeError(
                "no python here can open the old Access catalogue (neither fastjet nor "
                "access_parser can be imported). Ensure tools/fastjet.py is present, or "
                f"install access_parser:  python3 -m venv \"{home}/.venv\" && "
                f"\"{home}/.venv/bin/pip\" install access_parser  — then start the editor with "
                "run.sh / run.bat, or set SHAMELA_PYTHON. "
                "«./run.sh --diagnose» lists what was tried.")
        args = [python, "-u", boot, tools_dir, "oldimport",
                "--old", os.path.expanduser(old),
                "--app-home", self.home, "--bkid", ",".join(str(i) for i in ids)]
        # a book that is only a catalogue row has to be forced in as well — the importer
        # decides by name alone, so nothing else would bring its text over. Similarly, if the
        # user explicitly selected dup_state books (force_state), pass --on-duplicate import as
        # well as --force so master.db's own title check does not skip them a second time.
        if payload.get("force_duplicates") or payload.get("import_notext") or payload.get("force_state"):
            args += ["--on-duplicate", "import"]
        if payload.get("keep_editions"):
            args += ["--keep-editions"]
        if payload.get("force_state"):
            args += ["--force"]
        if payload.get("include_orphans"):
            args += ["--include-orphans"]
        if payload.get("no_new_categories"):
            args += ["--no-new-categories"]
        if payload.get("category"):
            args += ["--category", str(int(payload["category"]))]
        return args

    def olddb_start(self, payload):
        """Run the import in the background; the screen polls olddb_job() for progress."""
        missing = self.index_missing()
        if missing:
            raise RuntimeError("importing writes into the search index, so it needs java 21 and "
                               "the tool folder. Still missing: " + "; ".join(missing))
        args = self.olddb_command(payload)
        title = ("import from the old Shamela library — "
                 + (payload.get("path") or "").strip()) if payload.get("path") else None
        return start_old_import(args, self.home, int(payload.get("expected") or 0),
                                title=title, editor=self)

    def olddb_job(self, job_id):
        return old_job(job_id)

    def olddb_cancel(self, job_id):
        return cancel_old_job(job_id)

    # ---- 4.11.12: named profiles of a scanned library (his #5) ----------------- #
    # A scan of a full old library takes minutes because it compares every old title with every
    # book he owns. The answer is already kept per folder; a profile gives that answer a NAME,
    # so «the 2019 library» can be loaded from the list instead of being scanned again, and so
    # several libraries can be kept side by side.

    def profiles_dir(self):
        folder = os.path.join(self.home or tempfile.gettempdir(), "cache", "profiles")
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            folder = tempfile.gettempdir()
        return folder

    def profile_file(self, name):
        clean = re.sub(r"[^\w\u0600-\u06FF .\-]", "_", (name or "").strip())[:60].strip()
        if not clean:
            raise ValueError("اكتب اسمًا للملف — بلا اسم لا يمكن حفظه")
        return os.path.join(self.profiles_dir(), clean + ".json")

    def profiles(self):
        out = []
        folder = self.profiles_dir()
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            names = []
        for item in names:
            if not item.endswith(".json"):
                continue
            full = os.path.join(folder, item)
            try:
                with open(full, encoding="utf-8") as fh:
                    saved = json.load(fh)
            except Exception:                                     # noqa: BLE001
                continue
            result = saved.get("result") or {}
            out.append({"name": item[:-5], "path": saved.get("path") or result.get("root") or "",
                        "at": saved.get("at"), "books": len(result.get("books") or []),
                        "counts": result.get("counts") or {},
                        "size": os.path.getsize(full)})
        return {"dir": folder, "profiles": out}

    def profile_save(self, name, path, result):
        if not isinstance(result, dict) or not result.get("ok"):
            raise ValueError("لا فهرس لتحفظه — افحص المكتبة أولًا")
        target = self.profile_file(name)
        when = time.strftime("%Y-%m-%d %H:%M")
        keep = {"name": os.path.basename(target)[:-5], "path": path,
                "at": when, "saved": time.time(),
                "signature": self.old_scan_signature(path), "result": result}
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(keep, fh, ensure_ascii=False)
        os.replace(tmp, target)
        log("INFO", f"scan profile saved: {target}")
        return {"name": keep["name"], "at": when, "file": target}

    def profile_load(self, name):
        source = self.profile_file(name)
        if not os.path.isfile(source):
            raise ValueError(f"لا ملف بهذا الاسم: {name}")
        with open(source, encoding="utf-8") as fh:
            saved = json.load(fh)
        result = saved.get("result") or {}
        if not result.get("ok"):
            raise ValueError("الملف لا يحمل فهرسًا صالحًا")
        stale = []
        path = saved.get("path") or result.get("root") or ""
        cur_sig = None
        try:
            cur_sig = self.old_scan_signature(path)
            if self._old_source_sig(cur_sig) != self._old_source_sig(saved.get("signature")):
                stale = ["changed"]
        except Exception:                                         # noqa: BLE001
            stale = []
        loaded = dict(result)
        loaded = self.old_reconcile(loaded, check_all=True)
        # the answer is also written to the per-folder cache: selecting that folder afterwards
        # is instant and needs no profile at all
        try:
            if not stale and cur_sig:
                self.old_scan_cache_put(cur_sig, loaded)
        except Exception:                                         # noqa: BLE001
            pass
        loaded["profile"] = saved.get("name") or name
        loaded["profile_at"] = saved.get("at")
        loaded["cached"] = True
        loaded["stale"] = bool(stale)
        return {"ok": True, "result": loaded, "path": path, "at": saved.get("at")}

    def profile_delete(self, name):
        target = self.profile_file(name)
        if not os.path.isfile(target):
            raise ValueError(f"لا ملف بهذا الاسم: {name}")
        os.remove(target)
        log("INFO", f"scan profile deleted: {target}")
        return {"deleted": os.path.basename(target)[:-5]}

    # ---- 4.11.12: the reports of past runs (his #3) ---------------------------- #

    def reports(self):
        folder = os.path.join(self.home or "", "logs")
        out = []
        try:
            names = sorted(os.listdir(folder), reverse=True)
        except OSError:
            names = []
        for item in names:
            if not item.endswith(".log"):
                continue
            full = os.path.join(folder, item)
            try:
                st = os.stat(full)
            except OSError:
                continue
            out.append({"name": item, "size": st.st_size,
                        "time": time.strftime("%Y-%m-%d %H:%M:%S",
                                              time.localtime(st.st_mtime))})
        return {"dir": folder, "reports": out[:60]}

    def report_text(self, name):
        name = os.path.basename((name or "").strip().replace("\\", "/"))
        if not name.endswith((".log", "-failed.txt")):
            raise ValueError("ليس ملف تقرير")
        full = os.path.join(self.home or "", "logs", name)
        if not os.path.isfile(full):
            raise ValueError(f"لا تقرير بهذا الاسم: {name}")
        with open(full, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        if len(text) > 400000:
            text = text[:200000] + "\n…\n" + text[-150000:]
        return {"name": name, "path": full, "text": text}

    # ---- 4.11.12: «امسح المكتبة» — a library of his own, from zero (his #4) ---- #

    def library_nuke(self, confirm="", keep_category="", rebuild_index=True):
        """Delete every book, author and category — with a backup first, and a report after.

        He wants a personal library that does not inherit the categories of the library it was
        built from. This does that in one step: rows, structure files, search documents. The
        backup is written first, so the old library can be brought back from «النسخ».
        """
        word = (confirm or "").strip()
        if word not in ("حذف", "امسح", "delete", "DELETE", "Delete", "نعم"):
            raise ValueError("للتأكيد اكتب كلمة «حذف» في الخانة — لم يُحذف شيء")
        if not self.connected:
            raise RuntimeError("no library is connected")
        # A catalogue backup is mandatory for this destructive operation, even when
        # the editor was launched with --no-backup. Never imply it backs up page files.
        if not self.use_backups:
            raise RuntimeError("Wipe refused: backups are disabled. Restart without --no-backup.")
        backup = self.backup("before-nuke")
        if not backup:
            raise RuntimeError("Wipe refused: catalogue backup was not created.")
        db = self.conn()
        counts_before = {}
        try:
            for table, key in (("book", "book_id"), ("author", "author_id"),
                               ("category", "category_id"), ("author_book", "book_id"),
                               ("coauthor_book", "book_id")):
                try:
                    counts_before[table] = db.execute(
                        f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                except sqlite3.Error:
                    counts_before[table] = None
            db.execute("BEGIN")
            present = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ("coauthor_book", "author_book", "book", "author", "category"):
                if table in present:
                    db.execute(f"DELETE FROM {table}")
            fresh = None
            if (keep_category or "").strip():
                fresh = 1
                db.execute("INSERT INTO category (category_id, category_name, category_order) "
                           "VALUES (?,?,?)", (fresh, keep_category.strip(), 1))
            db.execute("COMMIT")
            try:
                db.execute("VACUUM")
            except sqlite3.Error:
                pass
        except Exception:
            try:
                db.execute("ROLLBACK")
            except Exception:                                     # noqa: BLE001
                pass
            raise
        finally:
            db.close()
        # the pages themselves
        removed_files = freed = 0
        warnings = []
        for target, is_dir in ((self.book_dir, True), (os.path.join(self.store_dir, "page"), True),
                               (os.path.join(self.store_dir, "title"), True),
                               (os.path.join(self.store_dir, "book"), True),
                               (os.path.join(self.store_dir, "s_book"), True)):
            if not target:
                continue
            if not os.path.exists(target):
                continue
            if is_dir:
                for base, _dirs, names in os.walk(target):
                    for name in names:
                        try:
                            freed += os.path.getsize(os.path.join(base, name))
                            removed_files += 1
                        except OSError:
                            pass
                try:
                    shutil.rmtree(target)
                except OSError as exc:
                    warnings.append(f"{target}: could not remove all files: {exc}")
                    log("WARN", f"nuke: {warnings[-1]}")
                try:
                    os.makedirs(target, exist_ok=True)     # Lucene wants the folder to exist
                except OSError as exc:
                    warnings.append(f"{target}: could not recreate folder: {exc}")
        self.state["orders"] = {}
        save_json(self.state_path, self.state)
        self._text_cache = None
        self._old_state_prune(None)
        self._transfer_state_prune(None)
        when = time.strftime("%Y-%m-%d %H:%M:%S")
        report = report_path(self.home, "nuke")
        try:
            os.makedirs(os.path.dirname(report), exist_ok=True)
            with open(report, "w", encoding="utf-8") as fh:
                fh.write("# library wiped\n")
                fh.write(f"# {when}\n")
                for table, count in counts_before.items():
                    fh.write(f"# {table}: {count} row(s) deleted\n")
                fh.write(f"# structure/index files deleted: {removed_files} "
                         f"({freed // (1024 * 1024)} MB)\n")
                if fresh:
                    fh.write(f"# one empty category was created: {keep_category.strip()}\n")
                if backup:
                    fh.write(f"# backup before the wipe: {backup}\n")
                for warning in warnings:
                    fh.write(f"# WARNING: {warning}\n")
        except OSError:
            report = None
        log("INFO", f"library wiped: {counts_before}, {removed_files} files")
        return {"when": when, "deleted": counts_before, "files": removed_files,
                "freed_mb": round(freed / (1024.0 * 1024.0), 1), "backup": backup,
                "report": report, "category": fresh, "warnings": warnings}

    # ---- 4.11.12: authors that the app's author browser cannot see (his #1) ---- #
    # bok2shamela writes a new author with `alpha` NULL (pick_author). The editor's own
    # author list reads the table, so the name appears there at once; the Shamela app sorts
    # and pages its author browser by `alpha`, so a NULL row can fall out of the list. This
    # fills those rows in the order the authors already have, and says what it did.

    def authors_repair(self, dry=False, mode="neighbor"):
        """Give the authors the importer added the ordering number the app sorts them by.

        `alpha` is an integer position in the author list: in a real library it climbs with the
        name (س ≈ 358, ق ≈ 744, ي ≈ 1067), and the library's most famous authors share the
        first number. The importer writes a NEW author with `alpha` NULL (bok2shamela's
        `pick_author`), and a row without a position cannot be placed in that list — which is
        what he sees: the name is in the editor's author list but not in the app's.

        mode="neighbor" (default) each NULL author takes the number of the author just before
                        it in the alphabet, so it is listed next to its neighbours and not one
                        existing number is touched
        mode="alpha"    renumber every author 1..N in name order (clean, but it also reshuffles
                        the «famous first» group the library came with)
        mode="append"   only the NULL rows, numbered after the highest number in the library
        """
        if not self.connected:
            raise RuntimeError("no library is connected")
        mode = (mode or "neighbor").lower()
        db = self.conn()
        try:
            rows = db.execute("SELECT author_id, author_name, alpha FROM author").fetchall()
            missing = [(a, n) for a, n, alpha in rows if alpha is None or alpha == ""]
            numbers = [alpha for _a, _n, alpha in rows
                       if isinstance(alpha, int) or (isinstance(alpha, str) and alpha.isdigit())]
            numbers = [int(x) for x in numbers]
            top = max(numbers or [0])
            linked = set()
            try:
                linked = {r[0] for r in db.execute("SELECT author_id FROM author_book")}
            except sqlite3.Error:
                pass
            orphans = [a for a, _n in missing if a not in linked]
            plan = []
            if mode == "append":
                plan = [{"author_id": a, "name": n, "alpha": top + i}
                        for i, (a, n) in enumerate(sorted(missing), 1)]
            elif mode == "alpha":
                ordered = sorted(rows, key=lambda row: (_loose_author_key(row[1]), row[0]))
                for position, (author_id, name, alpha) in enumerate(ordered, 1):
                    if alpha != position:
                        plan.append({"author_id": author_id, "name": name, "alpha": position})
            else:
                # the neighbours: every author that already has a number, in name order, is the
                # ladder; a NULL author is given the number of the ladder step below it
                ladder = sorted(((alpha, _loose_author_key(n), a) for a, n, alpha in rows
                                 if alpha not in (None, "")), key=lambda item: item[1])
                for author_id, name in sorted(missing, key=lambda item: _loose_author_key(item[1])):
                    key = _loose_author_key(name)
                    below = None
                    for alpha, step_key, _aid in ladder:
                        if step_key <= key:
                            below = alpha
                        else:
                            break
                    plan.append({"author_id": author_id, "name": name,
                                 "alpha": below if below is not None else top + 1})
            if not dry and plan:
                db.execute("BEGIN")
                for item in plan:
                    db.execute("UPDATE author SET alpha=? WHERE author_id=?",
                               (item["alpha"], item["author_id"]))
                db.execute("COMMIT")
            if not dry:
                self.state["authors_repair_at"] = time.strftime("%Y-%m-%d %H:%M")
                self.state["authors_repair_mode"] = mode
                save_json(self.state_path, self.state)
            report = {"dry": bool(dry), "mode": mode, "total": len(plan),
                      "missing": len(missing), "top_alpha": top, "no_link": len(orphans),
                      "authors": len(rows), "sample": plan[:20],
                      "orphans_no_link": orphans[:50]}
            if not dry and plan:
                # 4.11.13: the number only puts the author in the app's sorted list; the app
                # also needs its CARD, and that lives in the Lucene index, not in the table.
                # Best effort on purpose: if the Shamela is open the index is locked and the
                # repair still stands — the UI shows the index result separately.
                try:
                    report["index"] = self.authors_index_sync()
                except Exception as exc:                          # noqa: BLE001
                    report["index"] = {"ok": False, "reason": "exception",
                                       "detail": f"{type(exc).__name__}: {exc}"}
            return report
        finally:
            db.close()

    # ------------------- moving books from another library (4.11) -------------- #
    #
    # B -> A: the source library is only read (its catalogue with sqlite, its index with the
    # java tool), the books are written into A by tools/transfer.py, which reuses the
    # importer's own write chain so a transferred book is indistinguishable from an installed
    # one. No access_parser needed: nothing here is an Access database.

    def _transfer_module(self):
        """Return transfer module (loaded on demand) or None when unavailable."""
        cached = sys.modules.get("transfer")
        if cached is not None:
            return cached
        helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "transfer.py")
        if not os.path.isfile(helper):
            return None
        tools_dir = os.path.dirname(os.path.abspath(helper))
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        try:
            import importlib
            return importlib.import_module("transfer")
        except Exception:                                         # noqa: BLE001
            return None

    def _transfer_state_prune(self, app_ids=None):
        """Remove deleted/nuked Shamela book ids from tools/transfer-state.json."""
        mod = self._transfer_module()
        if mod is None or not hasattr(mod, "transfer_state_prune_app_ids"):
            return 0
        try:
            return mod.transfer_state_prune_app_ids(app_ids, app_home=getattr(self, "home", None))
        except Exception:                                         # noqa: BLE001
            return 0

    def _transfer_state_reconcile(self):
        """Prune transfer-state.json entries whose app_id is missing/mismatched in master.db."""
        mod = self._transfer_module()
        master = getattr(self, "master", None)
        if mod is None or not master or not hasattr(mod, "transfer_state_reconcile_with_master"):
            return 0
        try:
            return mod.transfer_state_reconcile_with_master(
                master, app_home=getattr(self, "home", None)
            )
        except Exception:                                         # noqa: BLE001
            return 0

    def transfer_scan_signature(self, src):
        """Fingerprint of source v4 library + target master.db + transfer-state.json."""
        src_abs = os.path.abspath(os.path.expanduser((src or "").strip().strip('"').strip("'")))
        sig = {"v": 2, "src": src_abs}
        sig["from_master"] = self._stat_pair(os.path.join(src_abs, "database", "master.db"))
        files = folders = total = 0
        bdir = os.path.join(src_abs, "database", "book")
        if os.path.isdir(bdir):
            try:
                for sub in os.scandir(bdir):
                    if not sub.is_dir():
                        continue
                    folders += 1
                    for entry in os.scandir(sub.path):
                        if entry.name.endswith(".db"):
                            try:
                                total += entry.stat().st_size
                                files += 1
                            except OSError:
                                pass
            except OSError:
                pass
        sig["from_books"] = [files, total, folders]
        home = getattr(self, "home", None)
        sig["to_master"] = self._stat_pair(
            os.path.join(home, "database", "master.db")) if home else None
        mod = self._transfer_module()
        state_file = mod.transfer_state_path() if mod and hasattr(mod, "transfer_state_path") else None
        sig["state"] = self._stat_pair(state_file) if state_file else None
        return sig

    @staticmethod
    def _transfer_source_sig(sig):
        if not isinstance(sig, dict):
            return None
        return {k: sig.get(k) for k in ("v", "src", "from_master", "from_books")}

    def transfer_scan_cache_file(self, src):
        home = getattr(self, "home", None)
        folder = os.path.join(home, "cache") if home else tempfile.gettempdir()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            folder = tempfile.gettempdir()
        key = hashlib.sha1(src.encode("utf-8", "replace")).hexdigest()[:12]
        return os.path.join(folder, f"transfer-scan-{key}.json")

    def transfer_scan_cache_get(self, src):
        """(result, when) from the saved v4 transfer scan, or (None, None) when source changed."""
        if not (src or "").strip():
            return None, None
        sig = self.transfer_scan_signature(src)
        cache_file = self.transfer_scan_cache_file(sig["src"])
        try:
            with open(cache_file, encoding="utf-8") as fh:
                saved = json.load(fh)
        except Exception:                                         # noqa: BLE001
            return None, None
        if not isinstance(saved, dict):
            return None, None
        saved_sig = saved.get("signature")
        result = saved.get("result")
        if not isinstance(result, dict) or not result.get("ok"):
            return None, None
        if saved_sig == sig:
            return result, saved.get("at")
        if self._transfer_source_sig(saved_sig) != self._transfer_source_sig(sig):
            return None, None
        master_changed = (isinstance(saved_sig, dict)
                          and saved_sig.get("to_master") != sig.get("to_master"))
        reconciled = self.transfer_reconcile(result, check_all=master_changed)
        when = self.transfer_scan_cache_put(sig, reconciled) or saved.get("at")
        return reconciled, when

    def transfer_scan_cache_put(self, signature, result):
        if not isinstance(result, dict) or not result.get("ok"):
            return None
        when = time.strftime("%Y-%m-%d %H:%M")
        try:
            cache_file = self.transfer_scan_cache_file(signature["src"])
            keep = {"signature": signature, "at": when, "result": result}
            tmp = cache_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(keep, fh, ensure_ascii=False)
            os.replace(tmp, cache_file)
            log("INFO", f"transfer scan cached: {cache_file}")
            return when
        except Exception as exc:                                  # noqa: BLE001
            log("WARN", f"the transfer scan cache could not be kept: {exc}")
            return None

    def transfer_reconcile(self, data, check_all=False):
        """Reconcile a v4 transfer scan/profile dict with current master.db and transfer-state.json."""
        if not isinstance(data, dict) or not isinstance(data.get("books"), list):
            return data
        master = getattr(self, "master", None)
        if not getattr(self, "connected", False) or not master or not os.path.isfile(master):
            return data
        tr_mod = self._transfer_module()
        bok_mod = self._old_state_module()
        if tr_mod is None or not hasattr(tr_mod, "_state_read_master_books"):
            return data
        try:
            tr_mod.transfer_state_reconcile_with_master(master, app_home=self.home)
        except Exception:                                         # noqa: BLE001
            pass
        master_books = tr_mod._state_read_master_books(master)
        if master_books is None:
            return data
        try:
            ids_disk, _src_kind = self.text_ids()
        except Exception:                                         # noqa: BLE001
            ids_disk = set()
        text_ids = set(ids_disk) | {
            bid for bid, (_nm, maj) in master_books.items() if maj > 0
        }
        src = data.get("from") or ""
        try:
            state = tr_mod.transfer_state_load_for(self.home, src)
            live_books, _stale = tr_mod.transfer_state_filter_live(
                state.get("books") or {}, master, app_home=self.home, src=src,
                text_ids=text_ids,
            )
            failed_map = state.get("failed") if isinstance(state.get("failed"), dict) else {}
        except Exception:                                         # noqa: BLE001
            live_books, failed_map = {}, {}

        dup_idx_holder = [False, None]

        def _get_dup_idx():
            if not dup_idx_holder[0]:
                dup_idx_holder[0] = True
                try:
                    import fast_dup
                    if bok_mod is not None and hasattr(bok_mod, "load_catalogue_names"):
                        cache = bok_mod.load_catalogue_names(master)
                    else:
                        db = sqlite3.connect(master)
                        cache = []
                        for bid, bname, aname in db.execute(
                            "SELECT b.book_id, b.book_name, COALESCE(a.author_name,'') "
                            "FROM book b LEFT JOIN author a ON a.author_id=b.main_author"
                        ):
                            bn = bname or ""
                            an = aname or ""
                            cache.append((int(bid), bn, an,
                                          fast_dup.match_key(bn), fast_dup.match_key(an)))
                        db.close()
                    dup_idx_holder[1] = fast_dup.FastDupIndex(cache)
                except Exception:                                 # noqa: BLE001
                    dup_idx_holder[1] = None
            return dup_idx_holder[1]

        counts = {
            "from": len(data["books"]),
            "with_text": 0,
            "new": 0,
            "dup_library": 0,
            "dup_edition": 0,
            "dup_state": 0,
            "notext": 0,
            "already_in_a": len(master_books),
            "text_in_a": len(text_ids),
        }
        new_books = []
        for raw_b in data["books"]:
            b = dict(raw_b)
            if not b.get("text"):
                b["kind"] = "notext"
                b["existing"] = []
                counts["notext"] += 1
                new_books.append(b)
                continue
            counts["with_text"] += 1
            bid_key = str(b.get("id"))
            already = live_books.get(bid_key)
            if already:
                rec_id = tr_mod._state_entry_app_id(already)
                b["kind"] = "dup_state"
                b["notext_row"] = False
                b["existing"] = [{
                    "id": rec_id,
                    "name": already.get("name") or "",
                    "author": already.get("author") or "",
                    "text": True,
                    "same_edition": True,
                    "reason": "state",
                }]
            else:
                prev_existing = []
                for e in (b.get("existing") or []):
                    if e.get("reason") == "state":
                        continue
                    eid = tr_mod._opt_int_none(e.get("id"))
                    if eid in master_books:
                        ecopy = dict(e)
                        ecopy["text"] = eid in text_ids
                        prev_existing.append(ecopy)
                if prev_existing and (not check_all or any(e.get("text") for e in prev_existing)):
                    real = [e for e in prev_existing if e.get("text")]
                    bare = [e for e in prev_existing if not e.get("text")]
                    if real:
                        same = [e for e in real if e.get("same_edition")]
                        b["kind"] = "dup_library" if same else "dup_edition"
                        b["notext_row"] = False
                        b["existing"] = (same or real)[:3]
                    else:
                        b["kind"] = "new"
                        b["notext_row"] = bool(bare)
                        b["existing"] = bare[:3]
                elif b.get("kind") != "new" or check_all:
                    matches = []
                    didx = _get_dup_idx()
                    if didx is not None:
                        printing = {p for p in str(b.get("printing") or "").split() if p}
                        try:
                            matches = didx.find(b.get("name") or "", b.get("author") or "", printing)
                        except Exception:                         # noqa: BLE001
                            matches = []
                    real = [m for m in matches if m.get("id") in text_ids]
                    bare = [m for m in matches if m.get("id") not in text_ids]
                    same = [m for m in real if m.get("same_edition")]
                    other = [m for m in real if not m.get("same_edition")]
                    if same:
                        b["kind"] = "dup_library"
                        b["notext_row"] = False
                        chosen = same[:3]
                    elif other:
                        b["kind"] = "dup_edition"
                        b["notext_row"] = False
                        chosen = other[:3]
                    else:
                        b["kind"] = "new"
                        b["notext_row"] = bool(bare)
                        chosen = bare[:3]
                    b["existing"] = [{
                        "id": m.get("id"),
                        "name": m.get("name") or "",
                        "author": m.get("author") or "",
                        "text": m.get("id") in text_ids,
                        "same_edition": bool(m.get("same_edition")),
                        "printing": " ".join(sorted(m.get("edition") or ()))[:80],
                    } for m in chosen]

            if b["kind"] != "dup_state" and bid_key in failed_map:
                b["prev_error"] = str(failed_map[bid_key])
            else:
                b.pop("prev_error", None)

            kk = b["kind"] if b["kind"] in counts else "new"
            counts[kk] += 1
            new_books.append(b)

        out = dict(data)
        out["books"] = new_books
        out["counts"] = counts
        return out

    def tr_profiles_dir(self):
        folder = os.path.join(self.home or tempfile.gettempdir(), "cache", "tr-profiles")
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            folder = tempfile.gettempdir()
        return folder

    def tr_profile_file(self, name):
        clean = re.sub(r"[^\w\u0600-\u06FF .\-]", "_", (name or "").strip())[:60].strip()
        if not clean:
            raise ValueError("اكتب اسمًا للملف — بلا اسم لا يمكن حفظه")
        return os.path.join(self.tr_profiles_dir(), clean + ".json")

    def tr_profiles(self):
        out = []
        folder = self.tr_profiles_dir()
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            names = []
        for item in names:
            if not item.endswith(".json"):
                continue
            full = os.path.join(folder, item)
            try:
                with open(full, encoding="utf-8") as fh:
                    saved = json.load(fh)
            except Exception:                                     # noqa: BLE001
                continue
            result = saved.get("result") or {}
            out.append({"name": item[:-5], "path": saved.get("path") or result.get("from") or "",
                        "at": saved.get("at"), "books": len(result.get("books") or []),
                        "counts": result.get("counts") or {},
                        "size": os.path.getsize(full)})
        return {"dir": folder, "profiles": out}

    def tr_profile_save(self, name, src, result):
        if not isinstance(result, dict) or not result.get("ok"):
            raise ValueError("لا فهرس لتحفظه — افحص المكتبة أولًا")
        target = self.tr_profile_file(name)
        when = time.strftime("%Y-%m-%d %H:%M")
        keep = {"name": os.path.basename(target)[:-5], "path": src,
                "at": when, "saved": time.time(),
                "signature": self.transfer_scan_signature(src), "result": result}
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(keep, fh, ensure_ascii=False)
        os.replace(tmp, target)
        log("INFO", f"transfer scan profile saved: {target}")
        return {"name": keep["name"], "at": when, "file": target}

    def tr_profile_load(self, name):
        source = self.tr_profile_file(name)
        if not os.path.isfile(source):
            raise ValueError(f"لا ملف بهذا الاسم: {name}")
        with open(source, encoding="utf-8") as fh:
            saved = json.load(fh)
        result = saved.get("result") or {}
        if not result.get("ok"):
            raise ValueError("الملف لا يحمل فهرسًا صالحًا")
        stale = []
        src = saved.get("path") or result.get("from") or ""
        cur_sig = None
        try:
            cur_sig = self.transfer_scan_signature(src)
            if self._transfer_source_sig(cur_sig) != self._transfer_source_sig(saved.get("signature")):
                stale = ["changed"]
        except Exception:                                         # noqa: BLE001
            stale = []
        loaded = dict(result)
        loaded = self.transfer_reconcile(loaded, check_all=True)
        try:
            if not stale and cur_sig:
                self.transfer_scan_cache_put(cur_sig, loaded)
        except Exception:                                         # noqa: BLE001
            pass
        loaded["profile"] = saved.get("name") or name
        loaded["profile_at"] = saved.get("at")
        loaded["cached"] = True
        loaded["stale"] = bool(stale)
        return {"ok": True, "result": loaded, "path": src, "at": saved.get("at")}

    def tr_profile_delete(self, name):
        target = self.tr_profile_file(name)
        if not os.path.isfile(target):
            raise ValueError(f"لا ملف بهذا الاسم: {name}")
        os.remove(target)
        log("INFO", f"transfer scan profile deleted: {target}")
        return {"deleted": os.path.basename(target)[:-5]}

    def transfer_ready(self):
        problems = []
        helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "transfer.py")
        if not os.path.isfile(helper):
            problems.append("tools/transfer.py is missing — unpack the archive again")
        if not self.importer_path():
            problems.append("bok2shamela.py was not found in the tool folder (--tools)")
        missing = self.index_missing()
        if missing:
            problems.append("writing into this library needs java 21 and the tool folder: "
                            + "; ".join(missing))
        return problems

    def transfer_args(self, payload, mode):
        helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "transfer.py")
        src = (payload.get("from") or "").strip().strip('"').strip("'")
        if not src:
            raise ValueError("give the folder of the other Shamela library — the one holding "
                             "database/master.db")
        src = os.path.abspath(os.path.expanduser(src))
        if not os.path.isfile(os.path.join(src, "database", "master.db")):
            raise ValueError(f"{src} has no database/master.db — that is not a Shamela "
                             "library folder")
        if self.home and os.path.normcase(os.path.abspath(self.home)) == os.path.normcase(src):
            raise ValueError("the source and this library are the same folder")
        if not self.home:
            raise ValueError("this editor was started without a library (--app-home)")
        args = [sys.executable, "-u", helper, mode, "--from", src,
                "--app-home", self.home, "--importer", self.tools]
        if mode == "run":
            ids = [int(x) for x in (payload.get("ids") or [])
                   if str(x).strip().lstrip("-").isdigit()]
            if not ids:
                raise ValueError("no book is ticked — nothing to transfer")
            args += ["--ids", ",".join(str(i) for i in ids)]
            if payload.get("force_duplicates") or payload.get("force_state") or payload.get("import_notext"):
                args += ["--on-duplicate", "import"]
            else:
                args += ["--on-duplicate", "skip"]
            if payload.get("keep_editions"):
                args += ["--keep-editions"]
            if payload.get("force_state"):
                args += ["--force"]
            if payload.get("category"):
                args += ["--category", str(payload["category"])]
            if payload.get("keep_hidden"):
                args += ["--keep-hidden"]
        if payload.get("limit"):
            args += ["--limit", str(int(payload["limit"]))]
        return args

    def transfer_scan_start(self, payload):
        problems = self.transfer_ready()
        if problems:
            raise RuntimeError("the transfer screen cannot run yet: " + "; ".join(problems))
        limit = int(payload.get("limit") or 0)
        cmd = self.transfer_args(payload, "scan")
        signature = None if limit else self.transfer_scan_signature(payload.get("from"))
        job = start_old_scan(cmd, kind="transferscan")
        if signature is not None:
            job_id = job.get("id")
            with OLD_JOB_LOCK:
                live = OLD_JOBS.get(job_id)
                if live is not None:
                    live["cache_put"] = lambda data, sig=signature: self.transfer_scan_cache_put(
                        sig, data)
        return job

    def transfer_run_start(self, payload):
        problems = self.transfer_ready()
        if problems:
            raise RuntimeError("the transfer screen cannot run yet: " + "; ".join(problems))
        args = self.transfer_args(payload, "run")
        expected = len(payload.get("ids") or [])
        return start_old_import(args, self.home, expected, kind="transfer", editor=self)

    def transfer_cancel(self, job_id):
        return cancel_old_job(job_id)

    def _import_folder(self, fresh=False):
        folder = self.IMPORT_TMP
        if fresh and os.path.isdir(folder):
            shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder, exist_ok=True)
        return folder

    def import_receive(self, name, data_b64):
        """Keep a file the browser sent us, and say where it landed."""
        self.import_ready()
        safe = re.sub(r"[^\w\u0600-\u06FF. ()()\[\]-]+", "_",
                      os.path.basename(str(name or "file")))
        safe = safe.strip(". ") or "file"
        folder = self._import_folder()
        stem, ext = os.path.splitext(safe)
        target = os.path.join(folder, safe)
        counter = 1
        while os.path.exists(target):
            target = os.path.join(folder, f"{stem}-{counter}{ext}")
            counter += 1
        try:
            raw = base64.b64decode(data_b64, validate=False)
        except Exception as exc:                                  # noqa: BLE001
            raise ValueError("the file arrived damaged: " + str(exc))
        with open(target, "wb") as fh:
            fh.write(raw)
        return {"path": target, "name": os.path.basename(target), "size": len(raw),
                "kind": textimport.kind_of(target), "archive": textimport.is_archive(target)}

    def import_scan(self, paths):
        """Files and folders on this machine -> what can be imported, and what cannot
        (with a reason) — a scan never hides a file it decided to leave alone."""
        self.import_ready()
        found, skipped = textimport.scan([p for p in (paths or []) if p])
        out = []
        for path in found:
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            out.append({"path": path, "name": os.path.basename(path), "size": size,
                        "kind": textimport.kind_of(path),
                        "archive": textimport.is_archive(path),
                        "bok": textimport.is_bok(path)})
        shown = skipped[:200]
        return {"files": out, "count": len(out), "skipped": shown,
                "skipped_count": len(skipped), "skipped_more": len(skipped) - len(shown)}

    # ---- .bok files: the importer opens them, the editor only drives it ---------- #
    def importer_path(self):
        candidate = os.path.join(self.tools or "", "bok2shamela.py")
        return candidate if self.tools and os.path.isfile(candidate) else None

    def bok_pythons(self):
        """Every interpreter worth trying for a .bok, most explicit first.

        4.8: the wheel access_parser has to be inside the python that opens the file — and
        that is not necessarily the python running the editor. The venv most people keep
        sits beside database/ (the app home), so it is looked for there as well.
        """
        names = ("bin/python", "Scripts/python.exe")
        out = []
        env = os.environ.get("SHAMELA_PYTHON")
        if env:
            out.append(env)
        for home in (self.home, os.path.dirname(ROOT)):
            for name in names:
                if home:
                    out.append(os.path.join(home, ".venv", name))
        out.append(sys.executable)
        seen, uniq = set(), []
        for cand in out:
            if cand and cand not in seen:
                seen.add(cand)
                uniq.append(cand)
        return uniq

    def _bok_probe_code(self, extra=""):
        dirs = []
        for d in (getattr(self, "tools", None), os.path.dirname(os.path.abspath(__file__))):
            if d and d not in dirs:
                dirs.append(d)
        return (
            "import sys\n"
            f"for d in {dirs!r}:\n"
            "    if d not in sys.path:\n"
            "        sys.path.insert(0, d)\n"
            "try:\n"
            "    import fastjet\n"
            "except Exception:\n"
            "    import access_parser\n"
            + (extra or "")
        )

    def bok_python(self):
        """The first interpreter that can import fastjet or access_parser (cached)."""
        if getattr(self, "_bok_py", False):
            return self._bok_py
        probe_code = self._bok_probe_code()
        for cand in self.bok_pythons():
            if not os.path.isfile(cand):
                continue
            try:
                res = subprocess.run([cand, "-c", probe_code],
                                     capture_output=True, text=True, timeout=120,
                                     encoding="utf-8", errors="replace")
            except Exception:                                           # noqa: BLE001
                continue
            if res.returncode == 0:
                self._bok_py = cand
                return cand
        self._bok_py = None
        return None

    def import_bok_ready(self):
        """A .bok is an Access database: the importer reads it via fastjet or access_parser."""
        script = self.importer_path()
        if not script:
            raise RuntimeError("a .bok file is read by bok2shamela.py, which was not found "
                               "next to ShamelaIndex.class — point --tools at the importer's "
                               "tools folder (shamela-v2.9.6/tools)")
        if not self.bok_python():
            home = self.home or "<app-home>"
            raise RuntimeError(
                "a .bok file needs fastjet.py or access_parser and no python here can import "
                f"either. Ensure tools/fastjet.py is present or install access_parser:  "
                f"python3 -m venv {home}/.venv && {home}/.venv/bin/pip install access_parser  — "
                "then start the editor with run.sh / run.bat, or point SHAMELA_PYTHON at it. "
                "Text files are not affected.")
        return script

    @staticmethod
    def _job_cancelled(job):
        if job is None:
            return False
        ev = job.get("cancel_event")
        return bool(job.get("cancelled") or (ev is not None and ev.is_set()))

    def _run_proc(self, cmd, env=None, job=None):
        if job is None:
            return subprocess.run(cmd, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", env=env)
        if self._job_cancelled(job):
            raise RuntimeError("cancelled by the user")
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
            env=env, **_popen_group_kwargs(),
        )
        with OLD_JOB_LOCK:
            job["proc"] = proc
            job["pid"] = proc.pid
            cancel_now = bool(job.get("cancelled")
                              or (job.get("cancel_event") and job["cancel_event"].is_set()))
        if cancel_now:
            _kill_process_tree(proc)
        try:
            out, err = proc.communicate()
            return subprocess.CompletedProcess(cmd, proc.returncode, out, err)
        finally:
            with OLD_JOB_LOCK:
                if job.get("proc") is proc:
                    job["proc"] = None
                    job["pid"] = None

    def _import_bok_call(self, *args, job=None):
        """4.9.1: UTF-8 both ways. On Windows the default code page is cp1252, so the
        importer's Arabic book titles arrived as mojibake or killed the decode outright,
        and the screen said "the importer failed" for a file that was perfectly fine.
        SHAMELA_JAVA is handed over as well, so the importer does not have to find the
        same java a second time."""
        script = self.import_bok_ready()
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        java = self.java()
        if java and not env.get("SHAMELA_JAVA"):
            env["SHAMELA_JAVA"] = java
        if self.tools and not env.get("SHAMELA_TOOLS"):
            env["SHAMELA_TOOLS"] = self.tools
        return self._run_proc([self.bok_python(), script] + list(args), env=env, job=job)

    def _import_bok_list(self, path):
        res = self._import_bok_call("list", path)
        text = (res.stdout or "") + (res.stderr or "")
        if res.returncode != 0:
            raise RuntimeError((text.strip().splitlines() or ["the importer failed"])[-1][:300])
        books, current = [], None
        for line in (res.stdout or "").splitlines():
            hit = re.match(r"^\s*BkId\s+(\d+):\s*(.+)$", line)
            if hit:
                current = {"bk_id": int(hit.group(1)), "name": hit.group(2).strip(),
                           "pages": 0, "titles": 0}
                books.append(current)
                continue
            hit = re.match(r"^\s*pages\s*:\s*(\d+)\s+titles:\s*(\d+)", line)
            if hit and current:
                current["pages"] = int(hit.group(1))
                current["titles"] = int(hit.group(2))
        return books

    def _import_bok_install(self, path, payload, job=None):
        """Hand one .bok to the importer; report every book it wrote and every one it
        refused (a duplicate is refused on purpose, not by accident)."""
        args = ["install", path, "--app-home", self.home]
        if (payload.get("author_name") or "").strip():
            args += ["--author", payload["author_name"].strip()]
        category = payload.get("category")
        if category not in (None, "", 0):
            args += ["--category", str(int(category))]
        raw_date = str(payload.get("date") or "").strip()
        if raw_date.isdigit():
            args += ["--date", raw_date]
        if payload.get("allow_duplicate"):
            args += ["--allow-duplicate", "--keep-editions"]
        res = self._import_bok_call(*args, job=job)
        text = ((res.stdout or "") + (res.stderr or "")).strip()
        made, refused = [], []
        for line in text.splitlines():
            hit = re.match(r"^\[(.+?)\]\s+BkId\s+(\d+)\s+->\s+app book_id\s+(\d+)", line)
            if hit:
                made.append({"name": hit.group(1).strip(), "id": int(hit.group(3)),
                             "source_bk_id": int(hit.group(2))})
                continue
            if line.strip().startswith("SKIPPED"):
                refused.append(line.strip())
        if self._job_cancelled(job):
            return made, refused, text
        if res.returncode != 0 and not made:
            last = (text.splitlines() or ["the importer failed"])[-1]
            raise RuntimeError(last[:300])
        return made, refused, text

    def _import_expand(self, specs, cleanup_dirs=None):
        """Specs from the browser -> concrete documents, with .zip unpacked."""
        out = []
        for spec in specs or []:
            path = str(spec.get("path") or "")
            label = spec.get("name") or os.path.basename(path)
            if not path or not os.path.isfile(path):
                out.append({"path": path, "name": label, "error": "the file is gone"})
                continue
            if textimport.is_archive(path):
                folder = tempfile.mkdtemp(dir=self._import_folder(), prefix="zip-")
                if cleanup_dirs is not None:
                    cleanup_dirs.append(folder)
                try:
                    with zipfile.ZipFile(path) as zf:
                        for member in zf.namelist():
                            if member.endswith("/") or member.startswith("__MACOSX"):
                                continue
                            name = os.path.basename(member)
                            if not name or name.startswith(".") or name in (".", ".."):
                                continue
                            if not textimport.supported(name) or textimport.is_archive(name):
                                continue
                            target = os.path.join(folder, re.sub(r"[\\/]+", "_", member))
                            os.makedirs(os.path.dirname(target) or folder, exist_ok=True)
                            with zf.open(member) as src, open(target, "wb") as dst:
                                shutil.copyfileobj(src, dst)
                            out.append({"path": target, "name": name,
                                        "inside": os.path.basename(path)})
                except zipfile.BadZipFile:
                    out.append({"path": path, "name": label,
                                "error": "this .zip cannot be opened (damaged?)"})
            else:
                out.append({"path": path, "name": label})
        return out

    @staticmethod
    def _import_options(payload):
        options = {
            "page_chars": max(400, min(int(payload.get("page_chars") or 1800), 20000)),
            "title_mode": (payload.get("title_mode") or "auto"),
            "title_max": max(20, min(int(payload.get("title_max") or 70), 200)),
            "page_marker": (payload.get("page_marker") or "").strip() or None,
        }
        if options["title_mode"] not in ("auto", "styles", "none"):
            options["title_mode"] = "auto"
        return options

    @staticmethod
    def _import_split(specs):
        """The list from the browser, minus the .bok files: those go to the importer."""
        specs = list(specs or [])
        boks = [s for s in specs if textimport.is_bok(str(s.get("path") or ""))]
        texts = [s for s in specs if s not in boks]
        return texts, boks

    def _book_counts(self, book_id):
        path = self.structure_path(book_id)
        if not os.path.isfile(path):
            return 0, 0
        db = sqlite3.connect(path)
        try:
            pages = db.execute("SELECT COUNT(*) FROM page").fetchone()[0]
            titles = db.execute("SELECT COUNT(*) FROM title").fetchone()[0]
        finally:
            db.close()
        return pages, titles

    def import_inspect(self, specs, payload):
        """Read-only: what would come out of these documents."""
        self.import_ready()
        options = self._import_options(payload)
        files, errors = [], []
        total_pages = total_titles = 0
        specs, bok_specs = self._import_split(specs)
        zip_dirs = []
        try:
            for item in self._import_expand(specs, cleanup_dirs=zip_dirs):
                if item.get("error"):
                    errors.append({"name": item["name"], "error": item["error"]})
                    continue
                try:
                    blocks, info = textimport.read_blocks(item["path"])
                    summary = textimport.describe(blocks, options)
                except Exception as exc:                              # noqa: BLE001
                    errors.append({"name": item["name"], "error": str(exc)})
                    continue
                files.append({"path": item["path"], "name": item["name"],
                              "inside": item.get("inside"),
                              "kind": info.get("kind"), "encoding": info.get("encoding"),
                              "pages": summary["pages"], "titles": summary["titles"],
                              "chars": summary["chars"],
                              "titles_sample": summary["titles_sample"],
                              "first_lines": summary["first_lines"],
                              "suggest_name": (summary["titles_sample"][0] if summary["titles_sample"]
                                               else os.path.splitext(item["name"])[0])})
                total_pages += summary["pages"]
                total_titles += summary["titles"]
        finally:
            for folder in zip_dirs:
                shutil.rmtree(folder, ignore_errors=True)
        for spec in bok_specs:                       # .bok: ask the importer, read-only
            path = os.path.abspath(os.path.expanduser(str(spec.get("path") or "")))
            label = spec.get("name") or os.path.basename(path)
            if not os.path.isfile(path):
                errors.append({"name": label, "error": "the file is gone"})
                continue
            try:
                inside = self._import_bok_list(path)
            except Exception as exc:                              # noqa: BLE001
                errors.append({"name": label, "error": str(exc)})
                continue
            pages = sum(b["pages"] for b in inside)
            titles = sum(b["titles"] for b in inside)
            files.append({"path": path, "name": label, "inside": None, "kind": "bok",
                          "encoding": None, "pages": pages, "titles": titles, "chars": 0,
                          "books": inside,
                          "titles_sample": [b["name"] for b in inside[:8]],
                          "first_lines": [f"{len(inside)} book(s) inside the file"],
                          "suggest_name": (inside[0]["name"] if len(inside) == 1
                                           else os.path.splitext(label)[0])})
            total_pages += pages
            total_titles += titles
        return {"files": files, "errors": errors, "pages": total_pages,
                "titles": total_titles, "chars": sum(f["chars"] for f in files),
                "next_id": self.merge_id_free()}

    def _import_assemble(self, parts, wrap):
        """[(name, pages, titles)] -> payload lines, structure rows, counters."""
        b64 = lambda v: base64.b64encode((v or "").encode("utf-8")).decode("ascii")
        lines, struct_pages, struct_titles = [], [], []
        page_cursor = title_cursor = 0
        for name, pages, titles in parts:
            offset = page_cursor
            heading_id = None
            if wrap:
                title_cursor += 1
                heading_id = title_cursor
                anchor = offset + 1
                lines.append(f"TITLE\t{heading_id}\t{anchor}\t-\t{b64(name)}")
                struct_titles.append({"id": heading_id, "page": anchor, "parent": 0})
            parents = textimport.parent_map(titles)
            idmap = {}
            for index in range(1, len(titles) + 1):
                title_cursor += 1
                idmap[index] = title_cursor
            for index, title in enumerate(titles, 1):
                parent = parents[index - 1]
                parent_id = idmap.get(parent, 0) if parent else (heading_id or 0)
                anchor = offset + max(1, min(int(title.get("page") or 1), max(1, len(pages))))
                lines.append(f"TITLE\t{idmap[index]}\t{anchor}\t"
                             f"{'-' if parent_id == 0 else parent_id}\t{b64(title['text'])}")
                struct_titles.append({"id": idmap[index], "page": anchor,
                                      "parent": parent_id or 0})
            for page in pages:
                page_cursor += 1
                lines.append(f"PAGE\t{page_cursor}\t{b64(page)}\t\t")
                struct_pages.append({"id": page_cursor, "part": None,
                                     "page": page_cursor, "number": page_cursor})
        return lines, struct_pages, struct_titles, page_cursor, title_cursor

    def _import_write_book(self, name, parts, wrap, payload, options, job=None):
        """One book on disk + in the index + in the catalogue."""
        if self._job_cancelled(job):
            raise RuntimeError("cancelled by the user")
        lines, struct_pages, struct_titles, pages_count, titles_count = \
            self._import_assemble(parts, wrap)
        if not pages_count:
            raise ValueError(f"«{name}» produced no pages")
        raw_date = str(payload.get("date") or "").strip()
        try:
            date = int(raw_date) if raw_date else 99999
        except ValueError:
            date = 99999
        try:
            category = int(payload.get("category") or 39)
        except (TypeError, ValueError):
            category = 39
        new_id = self.merge_id_free()
        struct_path = self.structure_path(new_id)
        self._merge_write_structure(new_id, struct_pages, struct_titles)
        indexed = False
        try:
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "text-import.tsv")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(f"BOOK\t{new_id}\t{date}\t0\t0\t0\t0\n")
                    fh.write("\n".join(lines) + "\n")
                    fh.write("END\n")
                res = self.java_run("add", self.store_dir, src, job=job)
                if self._job_cancelled(job):
                    raise RuntimeError("cancelled by the user")
                if res.returncode != 0:
                    message = ((res.stderr or "") + (res.stdout or "")).strip()
                    if "lock" in message.lower():
                        raise RuntimeError("the search index is locked — quit Shamela completely "
                                           "and try the import again")
                    raise RuntimeError("writing the search documents failed: " + message[:300])
                indexed = True
            if self._job_cancelled(job):
                raise RuntimeError("cancelled by the user")
            author_id = payload.get("author_id")
            author_id = int(author_id) if author_id not in (None, "", 0) else None
            if author_id is None:
                author_id = self._merge_author((payload.get("author_name") or "").strip(), date)
            betaka = (payload.get("betaka") or "").strip()
            self._merge_catalogue(new_id, name, category, date, author_id, betaka)
        except BaseException:
            try:
                if os.path.exists(struct_path):
                    os.unlink(struct_path)
            except OSError:
                pass
            if indexed:
                try:
                    self.java_run("delete", self.store_dir, str(new_id))
                except Exception:                                  # noqa: BLE001
                    pass
            raise
        try:
            self.write_bookdoc(new_id, betaka)
        except Exception as exc:                                  # noqa: BLE001
            log("WARN", f"text import: the book card document failed for {new_id}: {exc}")
        self._text_cache = None
        return {"id": new_id, "name": name, "pages": pages_count, "titles": titles_count,
                "author_id": author_id, "category": category, "date": date}

    def import_run(self, specs, payload, job=None):
        """Import text documents as books.  One book per file, or one book for all."""
        self.import_can_write()
        options = self._import_options(payload)
        one_book = bool(payload.get("one_book"))
        smallest_first = bool(payload.get("smallest_first"))
        specs, bok_specs = self._import_split(specs)
        prepared, errors = [], []
        zip_dirs = []
        try:
            for item in self._import_expand(specs, cleanup_dirs=zip_dirs):
                if self._job_cancelled(job):
                    break
                if item.get("error"):
                    errors.append({"name": item["name"], "error": item["error"]})
                    continue
                try:
                    blocks, info = textimport.read_blocks(item["path"])
                    pages, titles = textimport.build_book(
                        blocks, page_chars=options["page_chars"],
                        title_mode=options["title_mode"], title_max=options["title_max"],
                        page_marker=options["page_marker"])
                    if not pages:
                        raise ValueError("no text came through")
                except Exception as exc:                          # noqa: BLE001
                    errors.append({"name": item["name"], "error": str(exc)})
                    continue
                label = (payload.get("name") or "").strip() if len(prepared) == 0 and \
                    len(specs) == 1 else ""
                title = label or (titles[0]["text"] if titles else "") or \
                    os.path.splitext(item["name"])[0]
                prepared.append({"name": title, "file": item["name"], "pages": pages,
                                 "titles": titles, "chars": sum(len(p) for p in pages),
                                 "kind": info.get("kind"), "path": item["path"]})
            if smallest_first:
                prepared.sort(key=lambda p: p["chars"])
            total_units = len(bok_specs) + (1 if (one_book and prepared) else len(prepared))
            if job is not None:
                _old_job_update(job, total=max(total_units, 1))
            if not prepared and not bok_specs:
                return {"books": [], "errors": errors, "pages": 0, "titles": 0,
                        "cancelled": self._job_cancelled(job)}
            made = []
            done_units = 0
            for spec in bok_specs:                       # one .bok may hold several books
                if self._job_cancelled(job):
                    break
                path = os.path.abspath(os.path.expanduser(str(spec.get("path") or "")))
                label = spec.get("name") or os.path.basename(path)
                if job is not None:
                    _old_job_update(job, current=label)
                    _old_job_line(job, f"[{done_units + 1}/{max(total_units, 1)}] {label}")
                if not os.path.isfile(path):
                    errors.append({"name": label, "error": "the file is gone"})
                    done_units += 1
                    if job is not None:
                        _old_job_update(job, done=done_units, failed=len(errors))
                    continue
                try:
                    written, refused, log_tail = self._import_bok_install(path, payload, job=job)
                except Exception as exc:                          # noqa: BLE001
                    if self._job_cancelled(job):
                        break
                    errors.append({"name": label, "error": str(exc)})
                    done_units += 1
                    if job is not None:
                        _old_job_update(job, done=done_units, failed=len(errors))
                    continue
                for entry in written:
                    pages, titles = self._book_counts(entry["id"])
                    made.append({"id": entry["id"], "name": entry["name"], "pages": pages,
                                 "titles": titles, "author_id": None, "category": None,
                                 "date": None, "from_bok": label})
                for line in refused:
                    errors.append({"name": label, "error": line})
                if not written and not refused and not self._job_cancelled(job):
                    errors.append({"name": label,
                                   "error": "the importer wrote nothing — " + log_tail[-200:]})
                done_units += 1
                if job is not None:
                    _old_job_update(job, done=done_units, written=len(made), failed=len(errors))
            if not self._job_cancelled(job) and one_book and prepared:
                book_name = ((payload.get("name") or "").strip()
                             or os.path.splitext(prepared[0]["file"])[0])
                if job is not None:
                    _old_job_update(job, current=book_name)
                    _old_job_line(job, f"[{done_units + 1}/{max(total_units, 1)}] {book_name}")
                parts = []
                for p in prepared:
                    titles = p["titles"]
                    if titles and titles[0]["text"].strip() == p["name"].strip() and \
                            int(titles[0].get("page") or 1) <= 1 and \
                            titles[0]["level"] == min(t["level"] for t in titles):
                        titles = titles[1:]
                    parts.append((p["name"], p["pages"], titles))
                made.append(self._import_write_book(book_name, parts, True, payload, options,
                                                    job=job))
                done_units += 1
                if job is not None:
                    _old_job_update(job, done=done_units, written=len(made), failed=len(errors))
            elif not self._job_cancelled(job):
                for part in prepared:
                    if self._job_cancelled(job):
                        break
                    if job is not None:
                        _old_job_update(job, current=part["name"])
                        _old_job_line(job, f"[{done_units + 1}/{max(total_units, 1)}] {part['name']}")
                    try:
                        made.append(self._import_write_book(
                            part["name"], [(part["name"], part["pages"], part["titles"])],
                            False, payload, options, job=job))
                    except Exception as exc:                      # noqa: BLE001
                        if self._job_cancelled(job):
                            break
                        errors.append({"name": part["file"], "error": str(exc)})
                    done_units += 1
                    if job is not None:
                        _old_job_update(job, done=done_units, written=len(made), failed=len(errors))
            if made:
                self._text_cache = None
            log("INFO", f"text import: {len(made)} book(s) from {len(prepared)} document(s) "
                        f"and {len(bok_specs)} .bok file(s), "
                        f"{sum(m['pages'] for m in made)} pages"
                        + (" (cancelled)" if self._job_cancelled(job) else ""))
            return {"books": made, "errors": errors,
                    "pages": sum(m["pages"] for m in made),
                    "titles": sum(m["titles"] for m in made),
                    "one_book": one_book,
                    "cancelled": self._job_cancelled(job)}
        finally:
            for folder in zip_dirs:
                shutil.rmtree(folder, ignore_errors=True)

    def import_start(self, specs, payload):
        """Start text / .bok import in the background so progress & cancel work."""
        if not specs:
            raise ValueError("no file to import")
        self.import_can_write()
        job_id = _next_job_id("textimport")
        cancel_event = threading.Event()
        job = {"id": job_id, "kind": "textimport", "running": True, "finished": False,
               "cancelled": False, "error": None, "result": None,
               "total": len(specs), "done": 0, "written": 0, "skipped": 0, "failed": 0,
               "current": "", "started": time.time(), "ended": None, "lines": [],
               "proc": None, "pid": None, "cancel_event": cancel_event,
               "_editor": self}
        with OLD_JOB_LOCK:
            OLD_JOBS[job_id] = job
            stale = sorted(OLD_JOBS)[:-OLD_JOB_KEEP]
            for old in stale:
                if not OLD_JOBS[old].get("running"):
                    OLD_JOBS.pop(old, None)

        def _worker():
            try:
                res = self.import_run(specs, payload, job=job)
                _old_job_update(job, running=False, finished=True, ended=time.time(),
                                result=res, error=None, current="")
            except Exception as exc:                              # noqa: BLE001
                cancelled = self._job_cancelled(job)
                _old_job_update(job, running=False, finished=True, ended=time.time(),
                                error=None if cancelled else str(exc), current="")
                if not cancelled:
                    log("ERROR", f"text import job {job_id} failed: {exc}")

        threading.Thread(target=_worker, daemon=True).start()
        return _old_job_public(job)

    def import_cancel(self, job_id):
        return cancel_old_job(job_id)

    # ---------------- merging several books into one (4.5) ------------------ #
    MERGE_MIN_ID = 900001

    def merge_ready(self):
        """A merge reads text out of the search index and writes it back, so it needs
        java 21 + the tool folder — exactly what the book card needs."""
        return bool(self.index_ready() and os.path.isdir(os.path.join(self.store_dir, "page")))

    def index_missing(self):
        """4.9.1: say WHICH piece is missing instead of the old catch-all sentence.

        The old message named java and the tool folder even when the real fault was an
        older java, a tools folder somewhere else, or a library with no store/page —
        and it never said where it had looked."""
        missing = []
        java = self.java()
        if not java:
            missing.append("java 21 was not found (install it, or set SHAMELA_JAVA to "
                           "java.exe / java)")
        else:
            major = self.java_major()
            if major is None:
                hint = ("on macOS /usr/bin/java is a stub until a JDK is installed — "
                        "install Temurin 21 (brew install --cask temurin@21) and check "
                        "with /usr/libexec/java_home -V"
                        if sys.platform == "darwin" else
                        "that file cannot run — point SHAMELA_JAVA at a real java 21")
                missing.append(f"the java at {java} does not run ({hint})")
            elif (major or 0) < 21:
                missing.append(f"the java that was found is java {major} at {java} — "
                               "the index tool needs java 21 or newer")
        if not self.tools:
            tried = self.tools_candidates()[:6]
            missing.append("the tool folder (ShamelaIndex.class + the Lucene jars) was not "
                           "found — it is inside the importer's zip, e.g. "
                           "shamela-v2.9.6/tools; pass --tools \"C:\\path\\to\\"
                           "shamela-v2.9.6\\tools\" or set SHAMELA_TOOLS"
                           + (f" (looked in: {', '.join(tried)} …)" if tried else ""))
        store = getattr(self, "store_dir", None) or \
            os.path.join(self.home or "", "database", "store")
        page = os.path.join(store, "page")
        if not os.path.isdir(page):
            missing.append(f"this library has no {page} folder — open the Shamela once so it "
                           "builds the index, or point --app-home at the folder holding "
                           "database\\master.db")
        return missing

    def merge_id_free(self):
        db = self.conn()
        try:
            top = db.execute("SELECT MAX(book_id) FROM book WHERE book_id >= ?",
                             (self.MERGE_MIN_ID,)).fetchone()[0]
        finally:
            db.close()
        candidate = max((top or 0) + 1, self.MERGE_MIN_ID)
        while os.path.isfile(self.structure_path(candidate)):
            candidate += 1
        return candidate

    def _merge_export(self, book_id, workdir):
        """Read one book back out of the index — the same lines `ShamelaIndex add` reads,
        text still base64, so nothing is decoded, rewrapped or resegmented."""
        out = os.path.join(workdir, f"export-{book_id}.bok")
        res = self.java_run("export", self.store_dir, str(book_id), out)
        if res.returncode != 0 or not os.path.isfile(out):
            message = ((res.stderr or "") + (res.stdout or "")).strip()
            if "lock" in message.lower():
                raise RuntimeError("the search index is locked — quit Shamela completely "
                                   "and start the merge again")
            raise RuntimeError(f"book {book_id} could not be read out of the index — "
                               + (message[:300] or "no answer from the index tool"))
        pages, titles = [], []
        with open(out, encoding="utf-8") as fh:
            for line in fh:
                row = line.rstrip("\n").split("\t")
                if not row:
                    continue
                if row[0] == "PAGE" and len(row) >= 5:
                    pages.append(row)
                elif row[0] == "TITLE" and len(row) >= 5:
                    titles.append(row)
        return pages, titles

    def _merge_rows(self, ids):
        marks = ",".join("?" * len(ids))
        db = self.conn()
        try:
            rows = {r["book_id"]: dict(r) for r in db.execute(
                "SELECT b.book_id, b.book_name, b.book_category, b.book_date, b.main_author,"
                "       a.author_name FROM book b"
                "  LEFT JOIN author a ON a.author_id=b.main_author"
                f" WHERE b.book_id IN ({marks})", ids)}
        finally:
            db.close()
        missing = [i for i in ids if i not in rows]
        if missing:
            raise ValueError("not in this library: " + ", ".join(str(i) for i in missing))
        return rows

    def merge_preview(self, ids):
        """Read-only: how big the merged book would be, and the values to prefill."""
        ids = [int(x) for x in ids]
        if len(ids) < 2:
            raise ValueError("choose at least two books (Ctrl+click or tick the boxes)")
        if not self.merge_ready():
            raise RuntimeError("a merged book is read from and written to the search index, so "
                               "merging needs java 21 and the tool folder. Still missing: "
                               + "; ".join(self.index_missing()))
        rows = self._merge_rows(ids)
        books, total_pages, total_titles = [], 0, 0
        with tempfile.TemporaryDirectory() as tmp:
            for book_id in ids:
                pages, titles = self._merge_export(book_id, tmp)
                books.append({"id": book_id, "name": rows[book_id]["book_name"],
                              "pages": len(pages), "titles": len(titles),
                              "author_id": rows[book_id]["main_author"],
                              "author_name": rows[book_id]["author_name"],
                              "category": rows[book_id]["book_category"],
                              "date": rows[book_id]["book_date"]})
                total_pages += len(pages)
                total_titles += len(titles)
        first = rows[ids[0]]
        return {"books": books, "pages": total_pages,
                "titles": total_titles + len(books), "headings": len(books),
                "empty": [b["id"] for b in books if b["pages"] == 0],
                "suggest_name": f"{first['book_name'] or ''} (مجموع {len(ids)} كتب)".strip(),
                "author_id": first["main_author"], "author_name": first["author_name"],
                "category": first["book_category"], "date": first["book_date"],
                "new_id": self.merge_id_free()}

    def _merge_author(self, name, death):
        name = (name or "").strip() or "مؤلف مجهول"
        db = self.conn(write=True)
        try:
            row = db.execute("SELECT author_id FROM author WHERE author_name=?", (name,)).fetchone()
            if row:
                db.execute("COMMIT")
                return row[0]
            new_id = (db.execute("SELECT MAX(author_id) FROM author").fetchone()[0] or 0) + 1
            db.execute("INSERT INTO author (author_id, author_name, death_number, death_text, alpha)"
                       " VALUES (?,?,?,?,NULL)", (new_id, name, death, str(death)))
            db.execute("COMMIT")
            return new_id
        finally:
            db.close()

    def _merge_write_structure(self, new_id, pages, titles):
        target = self.structure_path(new_id)
        folder = os.path.dirname(target)
        os.makedirs(folder, exist_ok=True)
        if os.path.exists(target):
            os.unlink(target)
        db = sqlite3.connect(target)
        try:
            cur = db.cursor()
            cur.execute("CREATE TABLE page (id INTEGER PRIMARY KEY, part TEXT, page INTEGER, "
                        "number INTEGER, services TEXT)")
            cur.execute("CREATE INDEX part on page (part)")
            cur.execute("CREATE INDEX page_id on page (page)")
            cur.execute("CREATE INDEX number on page (number)")
            cur.execute("CREATE TABLE title (id INTEGER PRIMARY KEY, page INTEGER, parent INTEGER)")
            cur.execute("CREATE INDEX parent on title (parent)")
            cur.execute("CREATE INDEX correspond on title (page)")
            for row in pages:
                cur.execute("INSERT OR REPLACE INTO page (id, part, page, number, services) "
                            "VALUES (?,?,?,?,NULL)",
                            (row["id"], row["part"], row["page"], row["number"]))
            for row in titles:
                cur.execute("INSERT OR REPLACE INTO title (id, page, parent) VALUES (?,?,?)",
                            (row["id"], row["page"], row["parent"]))
            db.commit()
        finally:
            db.close()
        return target

    def _merge_catalogue(self, new_id, name, category, date, author_id, betaka):
        db = self.conn(write=True)
        try:
            db.execute("""INSERT INTO book
                (book_id, book_name, book_category, book_type, book_date, authors, main_author,
                 printed, group_id, hidden, major_online, minor_online, major_ondisk, minor_ondisk,
                 pdf_links, pdf_ondisk, pdf_online, cover_ondisk, cover_online, meta_data,
                 parent, alpha, group_order, book_up)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (new_id, name, category, 1, date, str(author_id), author_id,
                        1, None, 0,
                        1, 0,          # online = ondisk -> "already downloaded", never re-fetched
                        1, 0,
                        None, 0, None, None, None,
                        json.dumps({"date": time.strftime("%d%m%Y")}, ensure_ascii=False),
                        None, None, None, None))
            db.execute("INSERT OR IGNORE INTO author_book (author_id, book_id) VALUES (?,?)",
                       (author_id, new_id))
            db.execute("COMMIT")
        finally:
            db.close()

    def _merge_remove_book(self, book_id):
        """Catalogue row, structure file and index documents of one book."""
        db = self.conn(write=True)
        try:
            db.execute("DELETE FROM book WHERE book_id=?", (book_id,))
            db.execute("DELETE FROM author_book WHERE book_id=?", (book_id,))
            if self._has_table(db, "coauthor_book"):
                db.execute("DELETE FROM coauthor_book WHERE book_id=?", (book_id,))
            db.execute("COMMIT")
        finally:
            db.close()
        path = self.structure_path(book_id)
        if os.path.exists(path):
            os.unlink(path)
        try:
            self.java_run("delete", self.store_dir, str(book_id))
        except RuntimeError:
            pass
        self._old_state_prune([book_id])
        self._transfer_state_prune([book_id])
        return True

    def merge_books(self, payload):
        """Several books become one book; every source becomes a heading (عنوان).

        The merged book is an ordinary library book — the card gives it its final
        name, author, category and date, exactly like any other book.
        """
        ids, seen = [], set()
        for value in payload.get("ids") or []:
            book_id = int(value)
            if book_id not in seen:
                seen.add(book_id)
                ids.append(book_id)
        if len(ids) < 2:
            raise ValueError("choose at least two books to merge")
        if not self.merge_ready():
            raise RuntimeError("a merged book is read from and written to the search index, so "
                               "merging needs java 21 and the tool folder. Still missing: "
                               + "; ".join(self.index_missing()))
        sources = payload.get("sources") or "keep"
        if sources not in ("keep", "hide", "delete"):
            raise ValueError("unknown choice for the source books")
        rows = self._merge_rows(ids)
        first = rows[ids[0]]

        name = (payload.get("name") or "").strip() or \
               f"{first['book_name'] or ''} (مجموع {len(ids)} كتب)".strip()
        category = int(payload.get("category") or first["book_category"] or 39)
        raw_date = str(payload.get("date") if payload.get("date") is not None else "").strip()
        date = int(raw_date) if raw_date else (first["book_date"] or 99999)
        parts_flag = bool(payload.get("parts"))
        prefix = payload.get("heading_prefix") or ""
        new_id = int(payload.get("id") or 0) or self.merge_id_free()
        if os.path.isfile(self.structure_path(new_id)):
            raise ValueError(f"book {new_id} already has a structure file — use another id")

        b64 = lambda v: base64.b64encode((v or "").encode("utf-8")).decode("ascii")
        author_id = payload.get("author_id")
        author_id = int(author_id) if author_id not in (None, "", 0) else None
        author_name = (payload.get("author_name") or first["author_name"] or "").strip()

        with tempfile.TemporaryDirectory() as tmp:
            # read every source first: a book with no text must never leave half a merge
            parts, skipped = [], []
            for book_id in ids:
                pages, titles = self._merge_export(book_id, tmp)
                if not pages:
                    skipped.append({"id": book_id, "name": rows[book_id]["book_name"]})
                    log("WARN", f"merge: book {book_id} has no text in the index — skipped")
                    continue
                parts.append((book_id, pages, titles))
            if not parts:
                raise ValueError("none of these books has text in the index — nothing to merge")

            lines, structure_pages, structure_titles = [], [], []
            page_cursor = title_cursor = 0
            for index, (book_id, pages, titles) in enumerate(parts, 1):
                heading_text = prefix + (rows[book_id]["book_name"] or str(book_id))
                title_cursor += 1
                heading_id = title_cursor
                first_page = page_cursor + 1
                lines.append(f"TITLE\t{heading_id}\t{first_page}\t-\t{b64(heading_text)}")
                structure_titles.append({"id": heading_id, "page": first_page, "parent": 0})
                remap = {}
                for row in sorted(pages, key=lambda r: int(r[1])):
                    page_cursor += 1
                    remap[int(row[1])] = page_cursor
                    lines.append(f"PAGE\t{page_cursor}\t{row[2]}\t{row[3]}\t{row[4]}")
                    structure_pages.append({"id": page_cursor,
                                            "part": str(index) if parts_flag else None,
                                            "page": page_cursor, "number": page_cursor})
                new_title_ids, pending = {}, []
                for row in sorted(titles, key=lambda r: (int(r[2]), int(r[1]))):
                    title_cursor += 1
                    new_title_ids[int(row[1])] = title_cursor
                    pending.append((title_cursor, remap.get(int(row[2]), first_page),
                                    row[3], row[4]))
                for tid, page_anchor, parent, body in pending:
                    if parent in ("-", "", None, "0"):
                        parent = heading_id
                    else:
                        parent = new_title_ids.get(int(parent), heading_id)
                    lines.append(f"TITLE\t{tid}\t{page_anchor}\t{parent}\t{body}")
                    structure_titles.append({"id": tid, "page": page_anchor, "parent": parent})

            betaka = (payload.get("betaka") or "").strip() or \
                     ("دُمج من: " + " · ".join(rows[b[0]]["book_name"] or str(b[0]) for b in parts))

            self._merge_write_structure(new_id, structure_pages, structure_titles)
            payload_path = os.path.join(tmp, "merge.tsv")
            with open(payload_path, "w", encoding="utf-8") as fh:
                fh.write(f"BOOK\t{new_id}\t{date}\t0\t0\t0\t0\n")
                fh.write("\n".join(lines) + "\n")
                fh.write("END\n")
            res = self.java_run("add", self.store_dir, payload_path)
            if res.returncode != 0:
                message = ((res.stderr or "") + (res.stdout or "")).strip()
                try:
                    os.unlink(self.structure_path(new_id))
                except OSError:
                    pass
                if "lock" in message.lower():
                    raise RuntimeError("the search index is locked — quit Shamela completely "
                                       "and start the merge again")
                raise RuntimeError("writing the search documents failed: " + message[:300])

            if author_id is None:
                author_id = self._merge_author(author_name, date)
            self._merge_catalogue(new_id, name, category, date, author_id, betaka)
            try:
                self.write_bookdoc(new_id, betaka)
            except Exception as exc:                             # noqa: BLE001
                log("WARN", f"merge: the book card document failed for {new_id}: {exc}")

            written_pages, written_titles = self._merge_export(new_id, tmp)

        hidden, deleted = 0, []
        if sources == "hide":
            db = self.conn(write=True)
            try:
                for book_id in ids:
                    db.execute("UPDATE book SET hidden=1 WHERE book_id=?", (book_id,))
                    hidden += 1
                db.execute("COMMIT")
            finally:
                db.close()
        elif sources == "delete":
            for book_id in ids:
                self._merge_remove_book(book_id)
                deleted.append(book_id)

        log("INFO", f"merge: books {ids} -> {new_id} ({page_cursor} pages, {title_cursor} titles, "
                    f"sources {sources})")
        self._text_cache = None
        return {"id": new_id, "name": name, "pages": page_cursor, "titles": title_cursor,
                "parts": len(parts), "skipped": skipped,
                "author_id": author_id, "author_name": author_name,
                "category": category, "date": date,
                "checked": len(written_pages) == page_cursor,
                "written_pages": len(written_pages), "written_titles": len(written_titles),
                "sources": sources, "hidden": hidden, "deleted": deleted}

    # ---------------- ordering --------------------------------------------- #
    APP_ORDER = (" ORDER BY b.book_date, a.alpha, b.alpha, b.book_id")

    def order_state(self, category_id):
        cat = int(category_id)
        db = self.conn()
        try:
            rows = db.execute("""SELECT b.book_id, b.book_name, b.book_date, b.hidden,
                                        a.author_name, a.death_text
                                   FROM book b
                                   LEFT JOIN author a ON a.author_id=b.main_author
                                  WHERE b.book_category=?""" + self.APP_ORDER, (cat,)).fetchall()
            # the program joins the author table, so books without an author row never show up
            orphans = db.execute("""SELECT COUNT(*) FROM book b
                                      LEFT JOIN author a ON a.author_id=b.main_author
                                     WHERE b.book_category=? AND a.author_id IS NULL""",
                                 (cat,)).fetchone()[0]
        finally:
            db.close()
        forced = self.state["orders"].get(str(cat))
        return {"category": cat, "app_order": [dict(r) for r in rows],
                "orphans": orphans, "forced": forced}

    def order_apply(self, payload):
        cat = int(payload["category"])
        ids = [int(x) for x in payload["ids"]]
        dry = bool(payload.get("dry"))
        db = self.conn(write=dry is False)
        try:
            present = [r[0] for r in db.execute("SELECT book_id FROM book WHERE book_category=?",
                                                (cat,))]
            missing = [b for b in present if b not in ids]
            if missing:
                raise ValueError(f"{len(missing)} book(s) of this category are not in the list — "
                                 "reload the order page so every book is included")
            unknown = [b for b in ids if b not in present]
            if unknown:
                raise ValueError(f"{len(unknown)} book(s) belong to another category — reload first")
            current = {r[0]: r[1] for r in db.execute(
                "SELECT book_id, book_date FROM book WHERE book_category=?", (cat,))}
            entry = self.state["orders"].setdefault(str(cat), {"saved": {}, "seq": []})
            preview = []
            for pos, book_id in enumerate(ids, 1):
                if str(book_id) not in entry["saved"]:
                    entry["saved"][str(book_id)] = current.get(book_id)
                preview.append({"book_id": book_id, "date": pos})
                if not dry:
                    db.execute("UPDATE book SET book_date=? WHERE book_id=?", (pos, book_id))
            entry["seq"] = ids
            entry["applied_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            if not dry:
                db.execute("COMMIT")
                save_json(self.state_path, self.state)
        except Exception:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            db.close()
        return {"category": cat, "dry": dry, "rows": preview, "books": len(ids)}, ids

    def order_restore(self, payload):
        cat = str(int(payload["category"]))
        entry = self.state["orders"].get(cat)
        if not entry:
            raise ValueError("this category has no forced order to undo")
        db = self.conn(write=True)
        try:
            restored = 0
            for book_id, date in entry.get("saved", {}).items():
                db.execute("UPDATE book SET book_date=? WHERE book_id=?", (date, int(book_id)))
                restored += 1
            db.execute("COMMIT")
        except Exception:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            db.close()
        self.state["orders"].pop(cat, None)
        save_json(self.state_path, self.state)
        return {"category": int(cat), "restored": restored}, [int(cat)]

    # ---------------- integrity -------------------------------------------- #
    def integrity(self):
        db = self.conn()
        try:
            checks = []
            rows = db.execute("""SELECT b.book_id, b.book_name, b.main_author FROM book b
                                  LEFT JOIN author a ON a.author_id=b.main_author
                                 WHERE a.author_id IS NULL LIMIT 100""").fetchall()
            checks.append({"key": "no_author", "count": db.execute(
                """SELECT COUNT(*) FROM book b LEFT JOIN author a ON a.author_id=b.main_author
                    WHERE a.author_id IS NULL""").fetchone()[0], "items": [dict(r) for r in rows],
                "severity": "error"})
            rows = db.execute("""SELECT b.book_id, b.book_name, b.book_category FROM book b
                                  LEFT JOIN category c ON c.category_id=b.book_category
                                 WHERE c.category_id IS NULL LIMIT 100""").fetchall()
            checks.append({"key": "no_category", "count": len(rows), "items": [dict(r) for r in rows],
                           "severity": "error"})
            empty = db.execute("""SELECT c.category_id, c.category_name FROM category c
                                   WHERE NOT EXISTS (SELECT 1 FROM book b
                                                      WHERE b.book_category=c.category_id)""").fetchall()
            checks.append({"key": "empty_category", "count": len(empty),
                           "items": [dict(r) for r in empty], "severity": "info"})
            missing_files = 0
            sample = []
            for row in db.execute("SELECT book_id, book_name FROM book").fetchall():
                if not os.path.isfile(self.structure_path(row["book_id"])):
                    missing_files += 1
                    if len(sample) < 100:
                        sample.append({"book_id": row["book_id"], "book_name": row["book_name"]})
            checks.append({"key": "no_file", "count": missing_files, "items": sample,
                           "severity": "error"})
            unused = db.execute("""SELECT COUNT(*) FROM author a
                                    WHERE NOT EXISTS (SELECT 1 FROM book b
                                                       WHERE b.main_author=a.author_id)
                                      AND NOT EXISTS (SELECT 1 FROM author_book ab
                                                       WHERE ab.author_id=a.author_id)""").fetchone()[0]
            checks.append({"key": "unused_author", "count": unused, "items": [],
                           "severity": "info"})
            dups = db.execute("""SELECT book_name, main_author, COUNT(*) AS n,
                                        GROUP_CONCAT(book_id) AS ids
                                   FROM book GROUP BY book_name, main_author
                                  HAVING n > 1 ORDER BY n DESC LIMIT 100""").fetchall()
            checks.append({"key": "duplicates", "count": db.execute(
                """SELECT COUNT(*) FROM (SELECT book_name, main_author FROM book
                                          GROUP BY book_name, main_author HAVING COUNT(*)>1)"""
            ).fetchone()[0], "items": [dict(r) for r in dups], "severity": "warning"})
        finally:
            db.close()
        return {"checks": checks, "forced": self.state["orders"]}

    # ---------------- search index + book card ------------------------------ #
    def index_ready(self):
        """Lucene 10.4 needs Java 21+, so an older java counts as 'not available'."""
        return bool(self.tools and (self.java_major() or 0) >= 21)

    def java_classpath(self):
        if not self.tools:
            return None
        jars = [os.path.join(self.tools, f) for f in sorted(os.listdir(self.tools))
                if f.endswith(".jar")]
        return os.pathsep.join([self.tools] + jars)

    @staticmethod
    def java_noise(text):
        """4.9: the JVM's own chatter — "Picked up JAVA_TOOL_OPTIONS: …" and "WARNING: A
        restricted method in java.lang.foreign.Linker has been called" — used to be pasted
        straight into the merge dialog and into error toasts, where it buried the real
        message and made the dialog look broken."""
        keep = []
        for line in (text or "").splitlines():
            bare = line.strip()
            if not bare:
                continue
            if bare.startswith(("Picked up ", "NOTE: Picked up ", "WARNING:", "WARNING ",
                                "OpenJDK 64-Bit Server VM warning")):
                continue
            keep.append(line.rstrip())
        return "\n".join(keep)

    def _java_cmd(self, extra, main="ShamelaIndex"):
        return [self.java(), "-XX:+IgnoreUnrecognizedVMOptions",
                "--enable-native-access=ALL-UNNAMED",
                "-XX:-UsePerfData",
                "-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8",
                "-cp", self.java_classpath(), main] + list(extra)

    def java_run(self, *args, **kwargs):
        """4.2: `java` here was a bare name — every index call raised NameError, so the
        book card's betaka failed to read and every post-edit index refresh did nothing."""
        if not self.index_ready():
            raise RuntimeError("the search index is not ready — the tools folder and "
                               "the search index cannot be touched")
        java = self.java()
        if not java:
            raise RuntimeError("java 21 was not found — set SHAMELA_JAVA or install a JDK 21")
        main = kwargs.get("main") or "ShamelaIndex"
        job = kwargs.get("job")
        res = self._run_proc(self._java_cmd(args, main), env=dict(os.environ), job=job)
        res.stderr = self.java_noise(res.stderr)
        res.stdout = self.java_noise(res.stdout)
        return res

    def betaka_read(self, book_id):
        """The book card text lives in the search index (field body_store)."""
        if not self.index_ready():
            return None
        try:
            res = self.java_run("get", os.path.join(self.store_dir, "book"),
                                str(book_id), "body_store")
        except RuntimeError:
            return None
        out = (res.stdout or "").strip()
        if res.returncode != 0 or out in ("", "MISSING"):
            return ""
        if out.startswith("body_store="):
            value = out.split("=", 1)[1]
            return "" if value == "<null>" else value
        return ""

    def write_bookdoc(self, book_id, betaka):
        """(Re)write the `book` and `s_book` documents of one book."""
        db = self.conn()
        try:
            row = db.execute("""SELECT b.book_name, b.book_date, b.main_author, a.author_name
                                  FROM book b LEFT JOIN author a ON a.author_id=b.main_author
                                 WHERE b.book_id=?""", (book_id,)).fetchone()
        finally:
            db.close()
        if not row:
            raise ValueError(f"book {book_id} is not in master.db")
        b64 = lambda v: base64.b64encode((v or "").encode("utf-8")).decode("ascii")
        meta = [("id", str(book_id)),
                ("date", str(row["book_date"] if row["book_date"] else 99999)),
                ("author", str(row["main_author"] or 0)),
                ("name", row["book_name"] or ""),
                ("author_names", row["author_name"] or ""),
                ("bibliography", betaka or "")]
        tsv = os.path.join(self.db_dir, f"editor-bookmeta-{book_id}.tsv")
        with open(tsv, "w", encoding="utf-8") as fh:
            for key, value in meta:
                fh.write(f"{key}\t{b64(value)}\n")
        try:
            return self.java_run("bookdoc", self.store_dir, tsv)
        finally:
            try:
                os.remove(tsv)
            except OSError:
                pass

    def betaka_save(self, book_id, text):
        res = self.write_bookdoc(int(book_id), text)
        if res.returncode != 0:
            raise RuntimeError("the index tool refused: " + (res.stderr or "").strip()[:300])
        return {"id": int(book_id), "written": True}

    def index_refresh(self, ids):
        """Rewrite the search documents of the given books; every failure is logged."""
        started = time.time()
        if not self.tools:
            log("WARN", "index refresh skipped: the tool folder was not found")
            return {"ok": False, "reason": "tools_missing", "done": 0,
                    "detail": "the folder with ShamelaIndex.class and the Lucene jars was "
                              "not found — start with --tools /path/to/shamela-v1/tools"}
        if not (self.java_major() or 0) >= 21:
            log("WARN", f"index refresh skipped: java is {self.java_major()!r}, Lucene 10 needs 21+")
            return {"ok": False, "reason": "java_too_old_or_missing", "done": 0,
                    "detail": f"java {self.java_major() or 'not found'} cannot run Lucene 10.4 — "
                              "install JDK 21 and/or set SHAMELA_JAVA"}
        store_book = os.path.join(self.store_dir, "book")
        if not os.path.isdir(store_book):
            log("WARN", f"index refresh skipped: {store_book} does not exist")
            return {"ok": False, "reason": "store_missing", "done": 0,
                    "detail": f"{store_book} is missing — the editor will not create a new "
                              "empty index over your library; open the Shamela once so it "
                              "rebuilds it, then refresh again"}
        done, failed = 0, []
        for book_id in ids:
            try:
                betaka = self.betaka_read(book_id) or ""
                res = self.write_bookdoc(book_id, betaka)
            except Exception as exc:                     # noqa: BLE001
                message = f"{type(exc).__name__}: {exc}"
                log("WARN", f"index refresh failed for book {book_id}: {message}")
                failed.append({"id": book_id, "error": message[:400]})
                continue
            if res.returncode == 0:
                done += 1
            else:
                message = ((res.stderr or "") + (res.stdout or "")).strip()[:400]
                log("WARN", f"index refresh failed for book {book_id}: {message}")
                failed.append({"id": book_id, "error": message})
        took = time.time() - started
        log("INFO", f"index refresh: {done}/{len(ids)} book(s) rewritten in {took:.1f}s"
                    + (f", {len(failed)} failed" if failed else ""))
        return {"ok": not failed, "done": done, "failed": failed, "seconds": round(took, 1),
                "detail": "" if not failed else failed[0]["error"]}

    # ---- 4.11.13: the app's author browser is an INDEX, not the table -------- #
    # He imported books, a new author appeared in the editor and never in the Shamela's author
    # browser. The browser is fed by <app home>/database/store/author (3 190 documents in his
    # library, one card per author); bok2shamela.py writes the `author` row and never this
    # index. tools/AuthorDoc (added in this release) writes the same kind of document, and
    # nothing else: it appends, it never deletes.

    def author_index_dir(self):
        store = getattr(self, "store_dir", None) or \
            os.path.join(self.home or "", "database", "store")
        return os.path.join(store, "author")

    def author_cards(self, rows):
        """The card text the app puts in `body_store`, in its own shape and digits.

        الواحدي (٠٠٠ - ٤٦٨ هـ) ( ٠٠٠ - ١٠٧٦ م)   ← no birth date known
        ابن حَزْم (٣٨٤ - ٤٥٦ هـ = ٩٩٤ - ١٠٦٤ م)  ← both known
        The Hijri→Gregorian step is the app's own approximation: G = H + 622 − H/33.
        """
        arabic = "٠١٢٣٤٥٦٧٨٩"

        def digits(value):
            return "".join(arabic[int(ch)] for ch in str(int(value)))

        out = []
        for author_id, name, death in rows:
            name = (name or "").strip() or "مؤلف مجهول"
            try:
                death = int(death or 0)
            except (TypeError, ValueError):
                death = 0
            # 99999 is the importer's "date unknown" sentinel — printing it as a year would
            # put a nonsense date on the author's card, so an unknown death is simply no date
            if death < 0 or death > 1500:
                death = 0
            if death > 0:
                gregorian = death + 622 - death // 33
                card = (f"{name} (٠٠٠ - {digits(death)} هـ) "
                        f"( ٠٠٠ - {digits(gregorian)} م)")
            else:
                card = name
            out.append({"author_id": int(author_id), "name": name, "death": death,
                        "card": card})
        return out

    def _author_index_call(self, mode, path):
        """Run tools/AuthorDoc, which lives in THIS package's tools folder, not the importer's.

        Its classpath is therefore the editor's own tools folder first, then the importer's
        (ShamelaIndex.class + the Lucene and AlKhalil jars), so the documents are analysed
        exactly as the app analyses them.
        """
        if not self.index_ready():
            raise RuntimeError("java 21 and the tool folder are needed to write the app's "
                               "author index")
        here = os.path.dirname(os.path.abspath(__file__))
        classpath = os.pathsep.join([here] + [self.java_classpath()])
        cmd = [self.java(), "-XX:+IgnoreUnrecognizedVMOptions",
               "--enable-native-access=ALL-UNNAMED", "-XX:-UsePerfData",
               "-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8",
               "-cp", classpath, "AuthorDoc", mode, self.author_index_dir(), path]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", env=dict(os.environ))
        res.stderr = self.java_noise(res.stderr)
        res.stdout = self.java_noise(res.stdout)
        return res

    def authors_index_sync(self, dry=False, keep_backups=3):
        """Add the authors master.db has and the app's author index does not."""
        if not self.connected:
            raise RuntimeError("no library is connected")
        folder = self.author_index_dir()
        if not os.path.isdir(folder):
            return {"ok": False, "reason": "no_author_index", "added": 0, "missing": 0,
                    "detail": f"{folder} is missing — open the Shamela once so it builds its "
                              "indexes, then run this again. Nothing was written."}
        if not self.index_ready():
            return {"ok": False, "reason": "java", "added": 0, "missing": 0,
                    "detail": "this needs java 21 and the tool folder (ShamelaIndex.class, "
                              "AuthorDoc.class and the Lucene jars) — run --diagnose to see "
                              "what is missing. Nothing was written."}
        cache = os.path.join(self.home, "cache")
        os.makedirs(cache, exist_ok=True)
        db = self.conn()
        try:
            rows = db.execute("SELECT author_id, author_name, death_number, death_text "
                              "FROM author ORDER BY author_id").fetchall()
        finally:
            db.close()
        if not rows:
            return {"ok": True, "reason": "empty", "added": 0, "missing": 0,
                    "detail": "the author table is empty"}
        ids_file = os.path.join(cache, "author-ids.txt")
        with open(ids_file, "w", encoding="utf-8") as fh:
            fh.write("\n".join(str(int(r[0])) for r in rows) + "\n")
        try:
            res = self._author_index_call("missing", ids_file)
        except Exception as exc:                                  # noqa: BLE001
            return {"ok": False, "reason": "java_failed", "added": 0, "missing": 0,
                    "detail": f"{type(exc).__name__}: {exc}"}
        docs, missing_ids = self._parse_index_report(res.stdout)
        text = (res.stdout or "") + (res.stderr or "")
        if res.returncode != 0 and not (res.stdout or "").strip().startswith("DOCS"):
            return {"ok": False, "reason": "index_locked", "added": 0,
                    "missing": len(missing_ids), "detail": self.java_noise(text)[:600]
                    or "the author index could not be read — is the Shamela open?"}
        by_id = {int(r[0]): (r[1], r[2] if r[2] is not None else r[3]) for r in rows}
        wanted = [i for i in missing_ids if i in by_id]
        cards = self.author_cards([(i, by_id[i][0], self._death_number(by_id[i][1]))
                                   for i in wanted])
        result = {"ok": True, "docs": docs, "authors": len(rows), "missing": len(wanted),
                  "added": 0, "index": folder, "dry": bool(dry),
                  "sample": [{"author_id": c["author_id"], "card": c["card"]}
                             for c in cards[:10]]}
        if dry or not wanted:
            result["detail"] = ("nothing to add — every author of the database is already in "
                                "the app's index" if not wanted else
                                f"{len(wanted)} author(s) would be added")
            return result
        # a copy first: this folder is the app's own data and the only undo that exists
        if self.use_backups:
            try:
                stamp = time.strftime("%Y-%m-%d-%H%M")
                target = os.path.join(cache, f"author-index-{stamp}")
                shutil.copytree(folder, target)
                result["backup"] = target
                old = sorted(glob.glob(os.path.join(cache, "author-index-*")))[:-keep_backups]
                for path in old:
                    shutil.rmtree(path, ignore_errors=True)
            except Exception as exc:                              # noqa: BLE001
                log("WARN", f"the author index could not be copied: {exc}")
        payload = os.path.join(cache, "author-payload.tsv")
        with open(payload, "w", encoding="utf-8") as fh:
            for card in cards:
                b64 = base64.b64encode(card["card"].encode("utf-8")).decode("ascii")
                fh.write(f"{card['author_id']}\t{b64}\t{card['author_id']}\t"
                         f"{card['death']}\n")
        try:
            added = self._author_index_call("add", payload)
        except Exception as exc:                                  # noqa: BLE001
            result.update(ok=False, reason="add_failed", detail=f"{type(exc).__name__}: {exc}")
            return result
        out = (added.stdout or "") + (added.stderr or "")
        for line in out.splitlines():
            if line.startswith("ADDED "):
                parts = line.split()
                if len(parts) > 1 and parts[1].isdigit():
                    result["added"] = int(parts[1])
        result["ok"] = result["added"] > 0 or not wanted
        if not result["ok"]:
            # three failures people actually hit, each with its own sentence instead of a
            # java stack trace: the app is open (the index is locked), the class is missing,
            # or something else — and for "something else" the trace is kept, shortened.
            if "LockObtainFailedException" in out or "Lock held by another" in out:
                result["reason"] = "index_locked"
                result["detail"] = ("the app is open and holds the author index locked — close "
                                    "the Shamela completely, then run this again. Nothing was "
                                    "written.")
            elif "Could not find or load main class AuthorDoc" in out:
                result["reason"] = "tools"
                result["detail"] = ("tools/AuthorDoc.class is missing from the editor's tools "
                                    "folder — unpack the whole zip again (do not copy single "
                                    "files).")
            else:
                result["reason"] = "add_failed"
                result["detail"] = self.java_noise(out)[-600:]
        # read it back: the whole point is that the author IS in the index afterwards
        try:
            after = self._author_index_call("missing", ids_file)
            docs_after, still_missing = self._parse_index_report(after.stdout)
            result["docs_after"] = docs_after
            result["missing_after"] = len([i for i in still_missing if i in by_id])
        except Exception:                                         # noqa: BLE001
            pass
        log("INFO", f"author index: {result.get('added')} added, "
                    f"{result.get('missing_after', '?')} still missing of {len(rows)} authors")
        return result

    def sbook_sync(self, ids=None, dry=False, keep_backups=3):
        """Fast-rebuild database/store/s_book with whole-word + app-analyzer forms.

        Fixes Shamela's book-picker search (`اختيار كتاب`) when typing words
        containing `ة`, `أ`, `إ`, `آ`, `ى`, `ؤ`, `ئ` without a trailing space.
        """
        if not self.connected:
            raise RuntimeError("no library is connected")
        folder = os.path.join(self.store_dir, "s_book")
        if not os.path.isdir(folder):
            return {"ok": False, "reason": "no_sbook_index", "updated": 0,
                    "detail": f"{folder} is missing — open Shamela once so it builds its "
                              "indexes, then run this again. Nothing was written."}
        if not self.index_ready():
            return {"ok": False, "reason": "java", "updated": 0,
                    "detail": "this needs java 21 and the tool folder (ShamelaFastIndex.class "
                              "and the Lucene jars) — run --diagnose to see what is missing."}
        fast_cls = os.path.join(self.tools or "", "ShamelaFastIndex.class")
        if not os.path.isfile(fast_cls):
            return {"ok": False, "reason": "tools", "updated": 0,
                    "detail": "ShamelaFastIndex.class was not found in the tools folder."}

        text_ids, text_source = self.text_ids()
        db = self.conn()
        try:
            authors = dict(db.execute("SELECT author_id, author_name FROM author").fetchall())
            ab = {}
            for aid, bid in db.execute("SELECT author_id, book_id FROM author_book").fetchall():
                ab.setdefault(int(bid), []).append(int(aid))
            if ids is not None:
                id_list = list(dict.fromkeys(int(x) for x in ids))
                rows = []
                for i in range(0, len(id_list), 500):
                    ch = id_list[i:i + 500]
                    marks = ",".join("?" * len(ch))
                    rows.extend(db.execute(
                        f"SELECT book_id, book_name, main_author, authors, major_ondisk "
                        f"FROM book WHERE book_id IN ({marks})", ch).fetchall())
            else:
                rows = db.execute(
                    "SELECT book_id, book_name, main_author, authors, major_ondisk "
                    "FROM book ORDER BY book_id"
                ).fetchall()
        finally:
            db.close()

        cache = os.path.join(self.home, "cache")
        os.makedirs(cache, exist_ok=True)
        b64 = lambda s: base64.b64encode((s or "").encode("utf-8")).decode("ascii")
        tsv = os.path.join(cache, f"sbook-sync-{os.getpid()}.tsv")
        ondisk_count = 0
        with open(tsv, "w", encoding="utf-8") as fh:
            for r in rows:
                bid = int(r["book_id"])
                aids = []
                if r["main_author"]:
                    aids.append(int(r["main_author"]))
                for tok in str(r["authors"] or "").replace("،", ",").split(","):
                    tok = tok.strip()
                    if tok.isdigit() and int(tok) not in aids:
                        aids.append(int(tok))
                for aid in ab.get(bid, []):
                    if aid not in aids:
                        aids.append(aid)
                anames = " ".join(authors.get(a, "") for a in aids if authors.get(a))
                is_on = (ids is not None) or (
                    (bid in text_ids) if text_source == "structure" else bool(r["major_ondisk"] or 0)
                )
                if is_on:
                    ondisk_count += 1
                fh.write(f"{bid}\t{b64(r['book_name'] or '')}\t{b64(anames)}\t{'1' if is_on else '0'}\n")

        result = {"ok": True, "books": len(rows), "ondisk": ondisk_count,
                  "updated": 0, "index": folder, "dry": bool(dry)}
        if dry:
            try:
                os.remove(tsv)
            except OSError:
                pass
            result["detail"] = f"{ondisk_count} on-disk book(s) (plus any existing entries) would be updated"
            return result

        if self.use_backups and ids is None:
            try:
                stamp = time.strftime("%Y-%m-%d-%H%M")
                target = os.path.join(cache, f"sbook-index-{stamp}")
                shutil.copytree(folder, target)
                result["backup"] = target
                old = sorted(glob.glob(os.path.join(cache, "sbook-index-*")))[:-keep_backups]
                for path in old:
                    shutil.rmtree(path, ignore_errors=True)
            except Exception as exc:                              # noqa: BLE001
                log("WARN", f"the s_book index could not be copied: {exc}")

        started = time.time()
        try:
            res = self.java_run("sync-sbook", self.store_dir, tsv, main="ShamelaFastIndex")
        finally:
            try:
                os.remove(tsv)
            except OSError:
                pass
        out = (res.stdout or "") + "\n" + (res.stderr or "")
        for line in (res.stdout or "").splitlines():
            if "UPDATED=" in line:
                for tok in line.split():
                    if tok.startswith("DOCS_BEFORE="):
                        result["docs_before"] = int(tok.split("=", 1)[1])
                    elif tok.startswith("UPDATED="):
                        result["updated"] = int(tok.split("=", 1)[1])
                    elif tok.startswith("DOCS_AFTER="):
                        result["docs_after"] = int(tok.split("=", 1)[1])
        result["seconds"] = round(time.time() - started, 2)
        if res.returncode != 0:
            result["ok"] = False
            if "LockObtainFailedException" in out or "Lock held by another" in out:
                result["reason"] = "index_locked"
                result["detail"] = ("the app is open and holds s_book locked — close "
                                    "Shamela completely, then run this again.")
            else:
                result["reason"] = "sync_failed"
                result["detail"] = self.java_noise(out)[-600:]
        else:
            result["detail"] = f"{result['updated']} book(s) updated in {result['seconds']}s"
            log("INFO", f"s_book sync: updated={result['updated']} docs={result.get('docs_after', '?')} "
                        f"in {result['seconds']}s")
        return result

    @staticmethod
    def _parse_index_report(stdout):
        """Read the two lines AuthorDoc prints. Parse stdout ONLY, never stdout+stderr.

        stdout and stderr were glued together once (java's last line has no newline after
        java_noise strips it) and the Lucene warning that starts on stderr landed on the end
        of the MISSING line, so «MISSING 2 3193,3194» was read as «MISSING 2 3193»: one
        author written, one silently left out. Regex, and one stream, or it comes back.
        """
        stdout = stdout or ""
        docs = 0
        match = re.search(r"^DOCS\s+(\d+)", stdout, re.M)
        if match:
            docs = int(match.group(1))
        missing = []
        match = re.search(r"^MISSING\s+(\d+)(?:\s+([\d,]+))?", stdout, re.M)
        if match:
            if match.group(2):
                missing = [int(x) for x in match.group(2).split(",") if x.strip().isdigit()]
        return docs, missing

    @staticmethod
    def _death_number(*candidates):
        for value in candidates:
            if value is None or value == "":
                continue
            try:
                number = parse_death(value)
            except Exception:                                     # noqa: BLE001
                number = None
            if isinstance(number, tuple):      # parse_death() answers (number, label)
                number = number[0]
            if isinstance(number, int) and number > 0:
                return number
            if isinstance(value, int) and value > 0:
                return value
        return 0

    # ---------------- backups ---------------------------------------------- #
    def backup_restore(self, name):
        if (not name or "/" in name or "\\" in name
                or os.path.basename(name) != name or not name.endswith(".db")):
            raise ValueError("bad backup name")
        source = os.path.join(self.backup_dir, name)
        if not os.path.isfile(source):
            raise ValueError(f"backup {name} not found")
        self.backup("before-restore")
        shutil.copy2(source, self.master)
        for suffix in ("-wal", "-shm"):
            side = self.master + suffix
            if os.path.exists(side):
                try:
                    os.unlink(side)
                except OSError:
                    pass
        self._text_cache = None
        self._old_state_reconcile()
        self._transfer_state_reconcile()
        return {"restored": name}


# --------------------------------------------------------------------------- #
#  diagnostics  (--diagnose / --selftest / --fix-dates)
# --------------------------------------------------------------------------- #
EXPECTED_COLUMNS = {
    "category": ["category_id", "category_name", "category_order"],
    "book": ["book_id", "book_name", "book_category", "book_type", "book_date", "authors",
             "main_author", "printed", "hidden", "meta_data", "parent", "alpha",
             "group_order", "book_up"],
    "author": ["author_id", "author_name", "death_number", "death_text", "alpha"],
    "author_book": ["author_id", "book_id"],
}

MONTHS_OK = range(1, 13)


class Report:
    """A tiny pass/warn/fail report — this is what you read in the terminal."""

    def __init__(self):
        self.fails = 0
        self.warns = 0
        self.section_no = 0

    def section(self, title):
        self.section_no += 1
        print(f"\n{self.section_no}) {title}")
        print("-" * (len(title) + 4))

    def ok(self, label, detail=""):
        print(f"  [ ok ] {label}" + (f"  ({detail})" if detail else ""))

    def info(self, label, detail=""):
        print(f"  [info] {label}" + (f"  ({detail})" if detail else ""))

    def warn(self, label, fix=""):
        self.warns += 1
        print(f"  [warn] {label}")
        if fix:
            print(f"         ↳ {fix}")

    def fail(self, label, fix=""):
        self.fails += 1
        print(f"  [FAIL] {label}")
        if fix:
            print(f"         ↳ {fix}")

    def summary(self, log_path):
        print("\n" + "=" * 70)
        if self.fails == 0 and self.warns == 0:
            print("RESULT: everything checks out — nothing for you to fix.")
        elif self.fails == 0:
            print(f"RESULT: no errors, {self.warns} warning(s) — see the ↳ lines.")
        else:
            print(f"RESULT: {self.fails} problem(s) and {self.warns} warning(s).")
            print("Send the whole output of this command when you ask for help; it says")
            print("everything needed to understand what is wrong with the library.")
        print(f"Log file: {log_path}")
        print("=" * 70)


def meta_problem(text):
    """Return (kind, message) when the Shamela would choke on this meta_data."""
    if not text:
        return None
    try:
        meta = json.loads(text)
    except Exception as exc:                                    # noqa: BLE001
        return ("json", f"not valid JSON ({exc})")
    if not isinstance(meta, dict):
        return ("json", "not a JSON object")
    if "date" in meta:
        stamp = str(meta["date"])
        if not (len(stamp) == 8 and stamp.isdigit()):
            return ("date", f'date "{stamp}" is not 8 digits DDMMYYYY')
        day, month = int(stamp[0:2]), int(stamp[2:4])
        if month not in MONTHS_OK:
            return ("date", f'date "{stamp}" has month {month}, the Shamela needs 01..12')
        if not 1 <= day <= 31:
            return ("date", f'date "{stamp}" has day {day}')
    return None


def repair_date(stamp):
    """Turn whatever ended up in meta_data["date"] into a DDMMYYYY the Shamela can render.

    1944-12-31 -> 31121944, 12/31/1944 -> 31121944, 31131443 (month 13) -> 01011443,
    anything hopeless keeps its year and gets 01/01.
    """
    stamp = str(stamp).strip()
    parts = [p for p in re.split(r"\D+", stamp) if p]
    day = month = year = None
    if len(parts) == 3:
        if len(parts[0]) == 4:                                   # YYYY-MM-DD
            year, month, day = parts
        elif len(parts[2]) == 4:                                 # DD-MM-YYYY / MM-DD-YYYY
            first, second, year = parts
            if int(second) <= 12 and int(first) <= 31:
                day, month = first, second
            else:
                day, month = second, first
    digits = "".join(parts)
    if day is None and len(digits) == 8:
        a, b, y = digits[0:2], digits[2:4], digits[4:8]
        if int(b) <= 12 and int(a) <= 31:
            day, month, year = a, b, y
        elif int(a) <= 12 and int(b) <= 31:
            day, month, year = b, a, y
    if day is None:
        m = re.search(r"(\d{4})\D*$", stamp) or re.search(r"\d{4}", stamp)
        year = m.group(0)[-4:] if m else None
        day, month = "01", "01"
    if not year or len(str(year)) != 4:
        return None
    day, month = int(day), int(month)
    if not (1 <= day <= 31 and 1 <= month <= 12):
        day, month = 1, 1
    return f"{day:02d}{month:02d}{year}"


def css_uncoloured_variables(path=None):
    """Colour names the stylesheet uses but never defines.

    A var(--x) with no definition silently falls back to the light colour, which is how
    the merge dialog ended up with near-white text on a white box in the dark theme.
    """
    path = path or os.path.join(UI_DIR, "style.css")
    with open(path, encoding="utf-8") as fh:
        css = re.sub(r"/\*.*?\*/", "", fh.read(), flags=re.S)

    def declared(selector):
        m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css, re.S)
        return set(re.findall(r"(--[a-z0-9-]+)\s*:", m.group(1))) if m else set()

    known = declared(":root") | declared('html[data-theme="dark"]')
    return sorted(set(re.findall(r"var\((--[a-z0-9-]+)", css)) - known)


def run_diagnose(app_home, tools_dir, port, host):
    rep = Report()
    print("shamela editor — diagnosis")
    print(f"version {VERSION} | {time.strftime('%Y-%m-%d %H:%M:%S')}")

    # ---------------------------------------------------------------- editor
    rep.section("the editor itself")
    rep.info("python", f"{sys.version.split()[0]} — {sys.executable}")
    rep.info("sqlite3 library", sqlite3.sqlite_version)
    if sys.version_info < (3, 8):
        rep.fail("python is older than 3.8", "install python3 3.8 or newer")
    else:
        rep.ok("python version is new enough (3.8+)")
    missing = [f for f in ("index.html", "app.js", "style.css")
               if not os.path.isfile(os.path.join(UI_DIR, f))]
    if missing:
        rep.fail(f"interface files missing in {UI_DIR}: {', '.join(missing)}",
                 "unpack the archive again — the ui/ folder must stay next to tools/")
    else:
        rep.ok("interface files present (ui/index.html, app.js, style.css)")
        # 4.9: 4.5–4.8 styled the merge dialog with var(--pane), a name that was never
        # defined, so it fell back to white while the dark theme kept its light text —
        # a dialog you could not read. This check catches that whole class of mistake.
        try:
            unknown = css_uncoloured_variables()
            if unknown:
                rep.fail("the interface uses colours that are never defined: "
                         + ", ".join(unknown),
                         "those fall back to white, so the dark theme shows pale text on a "
                         "pale box — send this line with your report")
            else:
                rep.ok("interface colours are consistent (every colour the stylesheet uses "
                       "is defined in both themes)")
        except Exception as exc:
            rep.warn("the interface stylesheet could not be checked", str(exc)[:160])
    editor_home = os.path.dirname(ROOT)
    probe = os.path.join(editor_home, ".write-test")
    try:
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        rep.ok("editor folder is writable", editor_home)
    except OSError as exc:
        rep.warn(f"editor folder is not writable ({exc}) — the log cannot be written",
                 f"chmod u+w {editor_home}")
    log("INFO", f"diagnose run (version {VERSION})")

    # --------------------------------------------------------------- library
    rep.section("the library folder")
    home = app_home
    if not home:
        cfg = load_json(CONFIG_PATH, {})
        home = cfg.get("app_home")
        if home:
            rep.info("library taken from", f"{CONFIG_PATH} -> {home}")
    if not home:
        found = autodetect_candidates()
        if found:
            rep.warn("no library given and none remembered — found these candidates",
                     "run again with:  ./run.sh --diagnose --app-home " + found[0])
            for cand in found[:5]:
                print(f"         • {cand}")
        else:
            rep.fail("no library found",
                     "run again with:  ./run.sh --diagnose --app-home /the/folder/with/database")
        rep.summary(LOG_PATH)
        return 1
    home = os.path.abspath(os.path.expanduser(home))
    master = os.path.join(home, "database", "master.db")
    db_dir = os.path.join(home, "database")
    rep.info("library", home)
    if not os.path.isdir(db_dir):
        rep.fail(f"no database/ folder inside {home}",
                 "point --app-home at the folder that holds database/master.db")
        rep.summary(LOG_PATH)
        return 1
    if not os.path.isfile(master):
        rep.fail(f"{master} does not exist",
                 "this is not a Shamela library folder — find the one with database/master.db")
        rep.summary(LOG_PATH)
        return 1
    size = os.path.getsize(master)
    rep.ok("master.db found", f"{size / 1048576:.1f} MB")
    with open(master, "rb") as fh:
        head = fh.read(16)
    if head.startswith(b"SQLite format 3"):
        rep.ok("master.db is a real SQLite file")
    else:
        rep.fail("master.db does not look like SQLite — it may be truncated or replaced",
                 "restore a copy from database/backups/ (or from the Shamela's own backup)")
    free = shutil.disk_usage(db_dir).free
    if free < 200 * 1048576:
        rep.warn(f"only {free / 1048576:.0f} MB free on that disk",
                 "free some space — every edit stores a full copy of master.db")
    else:
        rep.ok("disk space for backups", f"{free / 1073741824:.1f} GB free")
    for sub in ("book", "store", "backups"):
        path = os.path.join(db_dir, sub)
        if os.path.isdir(path):
            rep.ok(f"database/{sub}/ present")
        else:
            (rep.warn if sub == "backups" else rep.fail)(
                f"database/{sub}/ is missing",
                "recreate it, or let the editor recreate the backups folder for you")

    # ---------------------------------------------------------------- schema
    rep.section("the catalogue (master.db)")
    try:
        db = sqlite3.connect(master, timeout=5)
        db.row_factory = sqlite3.Row
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    except sqlite3.Error as exc:
        rep.fail(f"cannot open master.db ({exc})", "check the file permissions")
        rep.summary(LOG_PATH)
        return 1
    if integrity == "ok":
        rep.ok("SQLite integrity check passed")
    else:
        rep.fail(f"SQLite integrity check says: {integrity}",
                 "restore the newest good copy from database/backups/")
    journal = db.execute("PRAGMA journal_mode").fetchone()[0]
    rep.info("journal mode", journal)
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table, columns in EXPECTED_COLUMNS.items():
        if table not in tables:
            rep.fail(f"table {table} is missing",
                     "this database is not a Shamela catalogue — check --app-home")
            continue
        have = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        gone = [c for c in columns if c not in have]
        if gone:
            rep.fail(f"table {table} lacks the column(s): {', '.join(gone)}",
                     "the Shamela needs them; restore the database from a backup")
        else:
            count = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            rep.ok(f"table {table} complete", f"{count} rows")
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE category SET category_order = category_order "
                   "WHERE category_id = (SELECT MIN(category_id) FROM category)")
        db.execute("ROLLBACK")
        rep.ok("the editor can write to master.db (write test rolled back)")
    except sqlite3.OperationalError as exc:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        if "locked" in str(exc).lower():
            rep.warn("master.db is locked by another program",
                     "close the Shamela program, then try again")
        else:
            rep.fail(f"writing to master.db failed: {exc}",
                     "check file ownership/permissions (chown/chmod)")

    # ----------------------------------------------------------- data sanity
    rep.section("data sanity — what makes the Shamela throw errors or hide books")
    try:
        rows = db.execute("""SELECT b.book_id, b.book_name FROM book b
                               LEFT JOIN author a ON a.author_id = b.main_author
                              WHERE a.author_id IS NULL LIMIT 20""").fetchall()
        total = db.execute("""SELECT COUNT(*) FROM book b
                               LEFT JOIN author a ON a.author_id = b.main_author
                              WHERE a.author_id IS NULL""").fetchone()[0]
        if total:
            rep.fail(f"{total} book(s) have no author record — they never appear in any list",
                     "Books tab → filter/search them → give them an author. "
                     f"Examples: {', '.join(str(r[0]) for r in rows[:8])}")
        else:
            rep.ok("every book has an author record")
        total = db.execute("""SELECT COUNT(*) FROM book b
                               LEFT JOIN category c ON c.category_id = b.book_category
                              WHERE c.category_id IS NULL""").fetchone()[0]
        if total:
            bad = [r[0] for r in db.execute("""SELECT b.book_id FROM book b
                                                LEFT JOIN category c ON c.category_id=b.book_category
                                               WHERE c.category_id IS NULL LIMIT 8""")]
            rep.fail(f"{total} book(s) sit in a category that does not exist",
                     f"move them to a real category. Examples: {', '.join(map(str, bad))}")
        else:
            rep.ok("every book sits in an existing category")
        total = db.execute("SELECT COUNT(*) FROM book WHERE book_name IS NULL OR TRIM(book_name)=''"
                           ).fetchone()[0]
        if total:
            rep.fail(f"{total} book(s) have an empty name", "give them a title in the Books tab")
        else:
            rep.ok("every book has a title")
        bad_json, bad_date, fixed_ids = [], [], []
        for row in db.execute("SELECT book_id, meta_data FROM book WHERE meta_data IS NOT NULL "
                              "AND meta_data <> ''"):
            problem = meta_problem(row[1])
            if problem:
                (bad_json if problem[0] == "json" else bad_date).append((row[0], problem[1]))
        if bad_json:
            rep.fail(f"{len(bad_json)} book(s) have a broken meta_data — opening them raises an "
                     "error in the Shamela", "fix them in the Books tab (meta_data field): "
                     + "; ".join(f"{i}: {m}" for i, m in bad_json[:3]))
        else:
            rep.ok("every meta_data value is valid JSON")
        if bad_date:
            rep.fail(f"{len(bad_date)} book(s) have a date the Shamela cannot render "
                     "(it must be DDMMYYYY, month 01..12)",
                     "run  ./run.sh --fix-dates  (it repairs them and keeps a backup); "
                     "examples: " + "; ".join(f"{i}: {m}" for i, m in bad_date[:3]))
        else:
            rep.ok("every meta_data date is DDMMYYYY")
        total = db.execute("""SELECT COUNT(*) FROM (SELECT category_name FROM category
                                GROUP BY category_name HAVING COUNT(*) > 1)""").fetchone()[0]
        if total:
            rep.warn(f"{total} category name(s) used more than once",
                     "Categories tab → rename or merge them")
        else:
            rep.ok("category names are unique")
        orders = db.execute("SELECT category_id, category_order FROM category").fetchall()
        odd = [r[0] for r in orders if r[1] in (None, "")]
        dup = len(orders) - len({r[1] for r in orders})
        if odd:
            rep.warn(f"{len(odd)} category row(s) have no category_order",
                     "Categories tab → press “Save order” once to renumber 1,2,3…")
        elif dup:
            rep.warn(f"{dup} category row(s) share a category_order value",
                     "Categories tab → press “Save order” once to renumber 1,2,3…")
        else:
            rep.ok("category order values are clean")
        hidden_bad = db.execute("SELECT COUNT(*) FROM book WHERE hidden NOT IN (0,1) "
                                "AND hidden IS NOT NULL").fetchone()[0]
        if hidden_bad:
            rep.warn(f"{hidden_bad} book(s) have a hidden value other than 0/1",
                     "set them with the Hide/Show buttons")
        else:
            rep.ok("hidden flags are 0/1")
        dates_null = db.execute("SELECT COUNT(*) FROM book WHERE book_date IS NULL").fetchone()[0]
        if dates_null:
            rep.warn(f"{dates_null} book(s) have no publish year",
                     "harmless; they sort first inside their category")
    except sqlite3.Error as exc:
        rep.fail(f"a data check could not run: {exc}", "restore a backup of master.db")

    # ------------------------------------------------------------- book files
    rep.section("book files (what the reader opens)")
    book_dir = os.path.join(db_dir, "book")
    have = 0
    missing_sample = []
    try:
        ids = [r[0] for r in db.execute("SELECT book_id FROM book")]
        for book_id in ids:
            if os.path.isfile(os.path.join(book_dir, str(book_id % 1000).zfill(3),
                                           f"{book_id}.db")):
                have += 1
            elif len(missing_sample) < 8:
                missing_sample.append(book_id)
        if have == len(ids):
            rep.ok("every catalogue row has its structure file", f"{have} books")
        elif have == 0:
            rep.warn("no structure files were found under database/book/",
                     "if your Shamela stores the books somewhere else this is normal — "
                     "otherwise reinstall them with the importer")
        else:
            rep.warn(f"{len(ids) - have} of {len(ids)} books have no structure file",
                     "they are listed but cannot be opened; reinstall them with the importer. "
                     f"Examples: {missing_sample}")
    except sqlite3.Error as exc:
        rep.fail(f"could not check the structure files: {exc}")

    # ------------------------------------------------------------------ index
    rep.section("search index and tools (needed for renaming in search results and the book card)")
    store = os.path.join(db_dir, "store")
    for name in ("book", "s_book"):
        path = os.path.join(store, name)
        if not os.path.isdir(path):
            rep.warn(f"index folder store/{name} is missing",
                     "the Shamela rebuilds it the next time it indexes; or run the importer's doctor")
        else:
            seg = [f for f in os.listdir(path) if f.startswith("segments")]
            if seg:
                rep.ok(f"index store/{name} looks like Lucene", ", ".join(seg))
            else:
                rep.warn(f"index store/{name} has no segments file — the index is empty",
                         "open the Shamela once, or refresh the index from the editor")
    java_editor = Editor.__new__(Editor)            # not connected: only for java probing
    java_editor.home = home
    java = java_editor.java()
    major = java_editor.java_major()
    if not java:
        rep.warn("java was not found — the search index and the book card cannot be refreshed",
                 "install JDK 21 and set SHAMELA_JAVA to the full path of java.exe (Windows) "
                 "or bin/java (linux/macOS)"
                 + ("; on macOS: brew install --cask temurin@21, then /usr/libexec/java_home -V"
                    if sys.platform == "darwin" else ""))
        rep.info(f"looked in {len(java_editor.java_candidates())} place(s)",
                 ", ".join([c for c in java_editor.java_candidates() if c][:8]) + " …")
    elif (major or 0) < 21:
        rep.warn(f"java {major} is too old (Lucene 10.4 needs 21+)",
                 "install JDK 21 and point SHAMELA_JAVA at it, e.g. "
                 "SHAMELA_JAVA=/path/to/jdk-21/bin/java ./run.sh (Windows: "
                 "set SHAMELA_JAVA=C:\\path\\jdk-21\\bin\\java.exe before run.bat)")
    else:
        rep.ok("java 21+ found", java)
    tools = tools_dir or java_editor.find_tools()
    if not tools:
        looked = java_editor.tools_candidates()
        rep.warn("the tool folder (ShamelaIndex.class + Lucene jars) was not found",
                 "pass --tools /path/to/shamela-v2.9.6/tools (Windows: "
                 "run.bat --tools \"C:\\path\\shamela-v2.9.6\\tools\") or set SHAMELA_TOOLS")
        rep.info(f"looked in {len(looked)} place(s)", ", ".join(looked[:8])
                 + (" …" if len(looked) > 8 else ""))
    else:
        need = ["ShamelaIndex.class", "lucene-core-10.4.0.jar"]
        gone = [f for f in need if not os.path.isfile(os.path.join(tools, f))]
        if gone:
            rep.warn(f"tool folder {tools} lacks: {', '.join(gone)}",
                     "point --tools at shamela-v1/tools")
        else:
            rep.ok("tool folder complete", tools)
        importer = os.path.join(tools, "bok2shamela.py")
        if os.path.isfile(importer):
            rep.ok("importer present (needed to remove books)", importer)
            probe = Editor.__new__(Editor)          # not connected: only for the probe
            probe.home = home
            probe.tools = tools
            probe._bok_py = None
            bok_python = probe.bok_python()
            if bok_python:
                rep.ok("importing .bok files is ready (fastjet / access_parser)", bok_python)
            else:
                tried = ", ".join(probe.bok_pythons())
                rep.warn("no python here can import fastjet or access_parser — .bok import is disabled "
                         "(text files and everything else are unaffected)",
                         f"ensure tools/fastjet.py is present, or: python3 -m venv {home}/.venv && "
                         f"{home}/.venv/bin/pip install access_parser. Tried: {tried}")
        else:
            rep.warn("bok2shamela.py not found in the tool folder — removing books is disabled",
                     "point --tools at shamela-v1/tools")
        # the compiled class and the java that must run it
        cls = os.path.join(tools, "ShamelaIndex.class")
        if os.path.isfile(cls) and major:
            with open(cls, "rb") as fh:
                header = fh.read(8)
            class_major = int.from_bytes(header[6:8], "big") if len(header) == 8 else 0
            needs = class_major - 44 if class_major else 0
            if needs and (major or 0) < needs:
                rep.fail(f"ShamelaIndex.class needs java {needs}, but java {major} is first in PATH",
                         "start java 21+: SHAMELA_JAVA=/path/to/jdk-21/bin/java ./run.sh")
            elif needs:
                rep.ok(f"the compiled index tool matches java {major}", f"class version {class_major}")
        # 4.11.13: the author index writer ships inside the editor, and the author browser of
        # the app is unreadable without it — so say plainly whether it is here and whether the
        # library even has that index.
        here_tools = os.path.dirname(os.path.abspath(__file__))
        author_doc = os.path.join(here_tools, "AuthorDoc.class")
        if os.path.isfile(author_doc):
            rep.ok("the author-index writer is here (tools/AuthorDoc.class)",
                   "«أضف المؤلفين إلى فهرس البرنامج» — «القديمة» ← «صيانة ما بعد الاستيراد»")
        else:
            rep.warn("tools/AuthorDoc.class is missing — new authors cannot be added to the "
                     "app's author browser",
                     "unpack the release zip again; copying single files loses the compiled "
                     "class")
        author_store = os.path.join(store, "author")
        if os.path.isdir(author_store):
            files = [f for f in os.listdir(author_store) if not f.startswith("write.lock")]
            # a write.lock FILE is a normal leftover from any earlier writer; it never proves
            # the app is open, so it is a note and not a warning
            rep.ok(f"the app's author index is here ({len(files)} files)", author_store)
        else:
            rep.warn("database/store/author does not exist — the app has not built its author "
                     "index yet",
                     "open the Shamela once, then run the author step again")

        # a real read-only round trip through java + Lucene + the index
        if java and (major or 0) >= 21 and tools:
            store_book = os.path.join(store, "book")
            if not os.path.isdir(store_book):
                rep.warn("cannot test the index reader: store/book does not exist",
                         "open the Shamela once so it builds the index")
            else:
                try:
                    lowest = db.execute("SELECT MIN(book_id) FROM book").fetchone()[0]
                    jars = [os.path.join(tools, f) for f in sorted(os.listdir(tools))
                            if f.endswith(".jar")]
                    cp = os.pathsep.join([tools] + jars)
                    res = subprocess.run([java, "-XX:+IgnoreUnrecognizedVMOptions",
                                          "--enable-native-access=ALL-UNNAMED",
                                          "-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8",
                                          "-cp", cp, "ShamelaIndex", "get",
                                          store_book, str(lowest), "body_store"],
                                         capture_output=True, text=True, timeout=90,
                                         encoding="utf-8", errors="replace",
                                         env=dict(os.environ))
                    out = java_editor.java_noise((res.stdout or "") + (res.stderr or "")).strip()
                    if res.returncode == 0 and out and out != "MISSING":
                        rep.ok("reading the search index works (java + Lucene + your index)",
                               f"book {lowest}: {out[:60]}")
                    elif out == "MISSING":
                        rep.warn(f"the index has no document for book {lowest}",
                                 "the book opens but search will not find it — reinstall it, "
                                 "or refresh the index from the editor")
                    else:
                        rep.fail("java could not read the search index: " + out[:300],
                                 "send this line — it is the reason renaming books reports "
                                 "'index refresh failed'")
                except subprocess.TimeoutExpired:
                    rep.fail("reading the search index timed out after 90s",
                             "the index may be huge or the java process stuck")
                except Exception as exc:                        # noqa: BLE001
                    rep.fail(f"the index reader could not run: {exc}")

    # ------------------------------------------------------- old shamela (4.10)
    rep.section("importing an old Shamela library (the «القديمة» tab)")
    helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "olddb.py")
    if os.path.isfile(helper):
        rep.ok("tools/olddb.py present (reads the old catalogue, writes nothing)")
    else:
        rep.fail("tools/olddb.py is missing from this build",
                 "unpack the archive again — the «القديمة» screen cannot scan without it")
    try:
        probe = Editor.__new__(Editor)
        probe.home = home
        probe.tools = tools_dir or probe.find_tools()
        probe.store_dir = None
        problems = probe.olddb_ready()
        if problems:
            for line in problems:
                rep.warn("the old-library screen cannot run yet", line[:220])
        else:
            rep.ok("the old-library screen is ready",
                   f"{probe.olddb_python()} can open Access catalogues")
        importer = probe.importer_path()
        if importer:
            try:
                with open(importer, encoding="utf-8", errors="replace") as fh:
                    head = fh.read()
                if "oldimport" not in head or "find_existing_books" not in head:
                    rep.warn("that bok2shamela.py is older than 2.6 — it has no oldimport",
                             "the old-library screen needs the importer from shamela-v2.9.6 "
                             "next to ShamelaIndex.class, or update the tool folder")
            except OSError as exc:
                rep.warn("bok2shamela.py could not be read", str(exc)[:160])
    except Exception as exc:                                        # noqa: BLE001
        rep.warn("the old-library checks could not run", str(exc)[:200])

    # ----------------------------------------------------------------- state
    rep.section("editor state, backups and the port")
    state_path = os.path.join(db_dir, EDITOR_STATE)
    if os.path.isfile(state_path):
        state = load_json(state_path, None)
        if state is None:
            rep.fail(f"{state_path} is not valid JSON",
                     "delete it — you only lose the list of forced orders "
                     "(the books keep their written years)")
        else:
            orders = state.get("orders") or {}
            rep.ok("state file readable", f"{len(orders)} forced-order categor(y/ies)")
            for cat, entry in list(orders.items())[:5]:
                saved = entry.get("saved") or {}
                gone = [b for b in saved if not db.execute(
                    "SELECT 1 FROM book WHERE book_id=?", (int(b),)).fetchone()]
                if gone:
                    rep.warn(f"forced order of category {cat} mentions {len(gone)} book(s) "
                             "that no longer exist", "re-apply or restore that category")
    else:
        rep.info("no state file yet (normal before the first forced order)")
    backups_dir = os.path.join(db_dir, "backups")
    if os.path.isdir(backups_dir):
        files = sorted(f for f in os.listdir(backups_dir) if f.endswith(".db"))
        if files:
            newest = max(os.path.getmtime(os.path.join(backups_dir, f)) for f in files)
            rep.ok("backups available", f"{len(files)} copy(ies), newest "
                   + time.strftime("%Y-%m-%d %H:%M", time.localtime(newest)))
        else:
            rep.warn("no backup yet", "the first edit will create one")
    import socket
    probe = socket.socket()
    try:
        probe.bind((host, port))
        rep.ok(f"port {port} is free on {host}")
    except OSError:
        rep.warn(f"port {port} is already in use",
                 "another copy of the editor may be running (that is fine) — or start "
                 f"with --port {port + 1}")
    finally:
        probe.close()
    try:
        db.close()
    except sqlite3.Error:
        pass

    # --------------------------------------------------------------- log tail
    rep.section("the last errors the editor saw (editor.log)")
    errors = tail_log(LOG_PATH, 12, only_errors=True)
    if errors:
        for line in errors:
            print("   " + line)
    else:
        rep.info("no errors logged so far — good")
    rep.summary(LOG_PATH)
    return 1 if rep.fails else 0


def _order_rejected(ed):
    """4.11.12: an order made only of non-categories must be refused, not written as nothing."""
    try:
        ed.category_save({"action": "order", "order": [None, "all", ""]})
    except ValueError:
        return True
    except Exception:                                             # noqa: BLE001
        return False
    return False


def run_selftest(app_home, tools_dir):
    """Try every write the editor can do — on a throw-away copy, never the real file."""
    print("shamela editor — self test")
    print("(a copy of your library is used; your own database is not touched)")
    import tempfile
    home = os.path.abspath(os.path.expanduser(app_home))
    master = os.path.join(home, "database", "master.db")
    if not os.path.isfile(master):
        print(f"[FAIL] {master} not found — pass --app-home /the/folder/with/database")
        return 1
    tmp = tempfile.mkdtemp(prefix="shamela-selftest-")
    failures = []

    def step(label, fn):
        try:
            fn()
            print(f"  [ ok ] {label}")
        except RuntimeError as exc:
            if "skipped" in str(exc):
                print(f"  [skip] {label}: {exc}")
            else:
                failures.append(label)
                print(f"  [FAIL] {label}: {exc}")
        except Exception as exc:                                # noqa: BLE001
            failures.append(label)
            print(f"  [FAIL] {label}: {exc}")

    try:
        for sub in ("book", "store/book", "store/s_book"):
            os.makedirs(os.path.join(tmp, "database", sub), exist_ok=True)
        shutil.copy2(master, os.path.join(tmp, "database", "master.db"))
        ed = Editor(tmp, tools_dir, backups=True)
        db = ed.conn()
        cats = [r[0] for r in db.execute("SELECT category_id FROM category "
                                         "ORDER BY category_order")]
        first_author = db.execute("SELECT MIN(author_id) FROM author").fetchone()[0]
        books = [dict(r) for r in db.execute("SELECT book_id, book_name, book_category, book_date "
                                             "FROM book ORDER BY book_id LIMIT 40")]
        db.close()
        if not cats or not books:
            print("[FAIL] the copy has no categories or no books — nothing to test")
            return 1
        cat = cats[0]
        book_id = books[0]["book_id"]
        in_cat = [b["book_id"] for b in books if b["book_category"] == cat]

        step("read the categories", lambda: ed.categories())
        step("rename a category", lambda: ed.category_save(
            {"action": "rename", "id": cat, "name": "اختبار المحرر"}))
        step("restore the category name", lambda: ed.category_save(
            {"action": "rename", "id": cat,
             "name": next(c["category_name"] for c in
                          [dict(r) for r in ed.conn().execute(
                              "SELECT category_id, category_name FROM category")]
                          if c["category_id"] == cat)}))
        step("save a category order that starts with the «كل الكتب» row (null)", lambda: (
            None if ed.category_save({"action": "order",
                                      "order": [None] + list(cats)})[0]["skipped"] == 1
            else (_ for _ in ()).throw(RuntimeError("the «all» row was not skipped"))))
        step("refuse an order with no real category in it", lambda: (
            (_ for _ in ()).throw(RuntimeError("an empty order was accepted"))
            if not _order_rejected(ed) else None))
        step("save a category order", lambda: ed.category_save(
            {"action": "order", "order": list(reversed(cats))}))
        step("rename a book", lambda: ed.book_save({"id": book_id, "name": "عنوان اختباري"}))
        step("change its publish year", lambda: ed.book_save({"id": book_id, "date": 1440}))
        step("hide and show books", lambda: (
            ed.bulk({"ids": in_cat[:3], "op": "hide", "hidden": True}),
            ed.bulk({"ids": in_cat[:3], "op": "hide", "hidden": False})))
        step("move a book to another category", lambda: ed.bulk(
            {"ids": [book_id], "op": "move", "category": cats[-1]}))
        step("move it back", lambda: ed.bulk(
            {"ids": [book_id], "op": "move", "category": cat}))
        step("give a book a new author", lambda: ed.bulk(
            {"ids": [book_id], "op": "author", "new_author_name": "مؤلف اختباري",
             "new_author_death": 1300}))
        step("merge that author away", lambda: ed.author_save(
            {"action": "merge",
             "from": ed.conn().execute("SELECT MAX(author_id) FROM author").fetchone()[0],
             "into": first_author}))
        def filter_by_text():
            """The new 4.3 filter must split the catalogue in two, exactly."""
            everything = ed.books({"limit": 1})["total"]
            inside = ed.books({"limit": 1, "text": "in"})["total"]
            outside = ed.books({"limit": 1, "text": "out"})["total"]
            if inside + outside != everything:
                raise RuntimeError(f"in {inside} + out {outside} != all {everything}")
            page = ed.books({"limit": 5, "text": "in"})
            if any(not b["has_text"] for b in page["books"]):
                raise RuntimeError("a book marked as present has no text")
            return f"{inside} in · {outside} without text"
        step("filter the book list by text present", filter_by_text)
        def assign_author_by_id():
            """The 4.4 picker sends author_id instead of a typed name."""
            ed.bulk({"ids": [book_id], "op": "author", "author_id": first_author})
            db = ed.conn()
            try:
                got = db.execute("SELECT main_author FROM book WHERE book_id=?",
                                 (book_id,)).fetchone()[0]
            finally:
                db.close()
            if int(got) != int(first_author):
                raise RuntimeError(f"main_author is {got}, expected {first_author}")
            return f"book {book_id} -> author {first_author}"
        step("assign an author chosen from the list", assign_author_by_id)
        def merge_books_into_one():
            """4.5: several books -> one book whose chapters are the books.

            Self-contained: two synthetic books are written into the *copy's* index
            with the same tool the merge uses, merged, read back, and then removed —
            the real library is never touched.
            """
            if not ed.index_ready():
                raise RuntimeError("skipped — java 21 / the tool folder are not available")
            b64 = lambda v: base64.b64encode(v.encode("utf-8")).decode("ascii")
            sources = (995001, 995002)
            payloads = {
                sources[0]: ["باب الدمج", "صفحة أولى من الكتاب الأول", "صفحة ثانية"],
                sources[1]: ["باب العناوين", "صفحة أولى من الكتاب الثاني"],
            }
            db = ed.conn(write=True)
            try:
                for book_id in sources:
                    db.execute("DELETE FROM book WHERE book_id=?", (book_id,))
                    db.execute("""INSERT INTO book (book_id, book_name, book_category,
                                  book_type, book_date, authors, main_author, printed, group_id,
                                  hidden, major_online, minor_online, major_ondisk, minor_ondisk,
                                  pdf_links, pdf_ondisk, pdf_online, cover_ondisk, cover_online,
                                  meta_data, parent, alpha, group_order, book_up)
                                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                               (book_id, f"المصدر {book_id}", cat, 1, 1445, str(first_author),
                                first_author, 1, None, 0, 1, 0, 1, 0, None, 0, None, None,
                                None, None, None, None, None, None))
                db.execute("COMMIT")
            finally:
                db.close()
            os.makedirs(os.path.join(ed.store_dir, "page"), exist_ok=True)
            for book_id, texts in payloads.items():
                lines = [f"BOOK\t{book_id}\t1445\t0\t0\t0\t0",
                         f"TITLE\t1\t1\t-\t{b64(texts[0])}"]
                for offset, body in enumerate(texts[1:], 1):
                    lines.append(f"PAGE\t{offset}\t{b64(body)}\t\t")
                lines.append("END")
                src = os.path.join(tmp, f"selftest-{book_id}.tsv")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(lines) + "\n")
                res = ed.java_run("add", ed.store_dir, src)
                if res.returncode != 0:
                    raise RuntimeError("could not write the test book into the copy's index: "
                                       + ((res.stderr or res.stdout or "").strip()[:200]))
            preview = ed.merge_preview(list(sources))
            if preview["pages"] != 3 or preview["titles"] != 4:
                raise RuntimeError(f"preview said {preview['pages']} pages / "
                                   f"{preview['titles']} titles, expected 3 / 4")
            merged = ed.merge_books({"ids": list(sources), "name": "كتاب مدموج للاختبار",
                                     "category": cat, "date": 1445, "sources": "keep"})
            if merged["pages"] != 3 or not merged["checked"]:
                raise RuntimeError(f"merged book has {merged['written_pages']} pages in the "
                                   f"index, expected 3")
            db = ed.conn()
            try:
                row = db.execute("SELECT book_name, book_category FROM book WHERE book_id=?",
                                 (merged["id"],)).fetchone()
            finally:
                db.close()
            if not row or row["book_name"] != "كتاب مدموج للاختبار":
                raise RuntimeError("the merged book is not in the catalogue")
            path = ed.structure_path(merged["id"])
            if not os.path.isfile(path):
                raise RuntimeError("the merged book has no structure file")
            sdb = sqlite3.connect(path)
            try:
                pages = sdb.execute("SELECT COUNT(*) FROM page").fetchone()[0]
                titles = sdb.execute("SELECT COUNT(*) FROM title").fetchone()[0]
                roots = sdb.execute("SELECT COUNT(*) FROM title WHERE parent=0").fetchone()[0]
                children = sdb.execute("SELECT COUNT(*) FROM title WHERE parent<>0").fetchone()[0]
            finally:
                sdb.close()
            if (pages, titles, roots, children) != (3, 4, 2, 2):
                raise RuntimeError(f"structure is {pages} pages / {titles} titles "
                                   f"({roots} headings, {children} under them), expected 3/4/2/2")
            # sources are untouched with the default choice, then the test books go away
            db = ed.conn()
            try:
                still = db.execute("SELECT COUNT(*) FROM book WHERE book_id IN (?,?)",
                                   sources).fetchone()[0]
            finally:
                db.close()
            if still != 2:
                raise RuntimeError("the source books disappeared although they were to be kept")
            for cleanup in (merged["id"],) + sources:
                ed._merge_remove_book(cleanup)
            return (f"{merged['id']}: 3 pages, 4 titles (2 headings + 2 under them), "
                    f"sources kept")
        step("merge several books into one book (each source a heading)", merge_books_into_one)
        def import_text_as_books():
            ed.import_ready()
            if not ed.merge_ready():
                raise RuntimeError("skipped — java 21 / the tool folder are not available")
            folder = tempfile.mkdtemp(dir=tmp, prefix="imp-")
            one = os.path.join(folder, "one.txt")
            with open(one, "w", encoding="utf-8") as fh:
                fh.write("بابٌ أول\n" + " ".join(["كلمة"] * 40) + "\n")
                fh.write("فصلٌ ثانٍ\n" + " ".join(["جملة"] * 40) + "\n")
            two = os.path.join(folder, "two.txt")
            with open(two, "w", encoding="utf-8") as fh:
                fh.write("مقدمة الكتاب الثاني\n" + " ".join(["نص"] * 30) + "\n")
            bad = os.path.join(folder, "damaged.docx")
            with open(bad, "wb") as fh:
                fh.write(b"not a docx at all")
            specs = [{"path": one, "name": "one.txt"},
                     {"path": two, "name": "two.txt"},
                     {"path": bad, "name": "damaged.docx"}]
            options = {"page_chars": 200, "title_mode": "auto", "title_max": 70,
                       "page_marker": None, "one_book": True, "smallest_first": True,
                       "name": "كتاب مستورد للاختبار", "author_id": first_author,
                       "category": cat, "date": 1445, "betaka": "بطاقة اختبار الاستيراد"}
            seen = ed.import_inspect(specs, options)
            if not seen["files"] or seen["pages"] < 2:
                raise RuntimeError("the inspection did not read the text files")
            if not seen["errors"]:
                raise RuntimeError("the damaged file was not reported as an error")
            made = ed.import_run(specs, options)
            if len(made["books"]) != 1:
                raise RuntimeError("one_book should have produced exactly one book")
            book = made["books"][0]
            if not made["errors"]:
                raise RuntimeError("the damaged file was silently dropped")
            if book["pages"] < 2 or book["titles"] < 2:
                raise RuntimeError(f"the imported book is thin: {book}")
            path = ed.structure_path(book["id"])
            if not os.path.isfile(path):
                raise RuntimeError("the imported book has no structure file")
            sdb = sqlite3.connect(path)
            try:
                pages = sdb.execute("SELECT COUNT(*) FROM page").fetchone()[0]
                roots = sdb.execute("SELECT COUNT(*) FROM title WHERE parent=0").fetchone()[0]
            finally:
                sdb.close()
            if pages != book["pages"] or roots < 2:
                raise RuntimeError(f"structure is {pages} pages / {roots} top titles, "
                                   f"expected {book['pages']} and at least 2")
            db = ed.conn()
            try:
                row = db.execute("SELECT book_name, book_category, main_author FROM book"
                                 " WHERE book_id=?", (book["id"],)).fetchone()
            finally:
                db.close()
            if not row or row["book_name"] != "كتاب مستورد للاختبار" or \
                    row["book_category"] != cat:
                raise RuntimeError("the imported book is not in the catalogue as asked")
            index_pages, _ = ed._merge_export(book["id"], tmp)
            if not index_pages:
                raise RuntimeError("the imported book has no text in the search index")
            ed._merge_remove_book(book["id"])
            return (f"{book['id']}: {book['pages']} pages, {book['titles']} titles "
                    f"({roots} per-file headings), {len(made['errors'])} file reported "
                    f"as unreadable, searchable")
        def import_reporting():
            ed.import_ready()
            folder = tempfile.mkdtemp(dir=tmp, prefix="imp-scan-")
            for name, body in (("ok.txt", "باب أول\nنص تجريبي\n"),
                               ("scan.pdf", "%PDF-1.4"), ("pack.rar", "Rar!")):
                with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
                    fh.write(body)
            res = ed.import_scan([folder])
            names = [f["name"] for f in res["files"]]
            if names != ["ok.txt"]:
                raise RuntimeError(f"the scan offered {names}, expected only ok.txt")
            reasons = {s["name"]: s["reason"] for s in res["skipped"]}
            if set(reasons) != {"scan.pdf", "pack.rar"}:
                raise RuntimeError(f"the scan left {sorted(reasons)} out without saying so")
            if "unrar" not in reasons["pack.rar"]:
                raise RuntimeError("the .rar reason does not say what to do")
            fake = os.path.join(folder, "fake.bok")
            with open(fake, "wb") as fh:
                fh.write(b"this is not an Access database")
            rep = ed.import_inspect([{"path": fake, "name": "fake.bok"}], {})
            if not rep["errors"] or rep["files"]:
                raise RuntimeError("a damaged .bok was accepted instead of reported")
            return (f"1 file in, {len(reasons)} reported out with a reason; "
                    f"a damaged .bok answered: {rep['errors'][0]['error'][:70]}")
        def bok_interpreter():
            ed.import_ready()
            found = ed.bok_python()
            if not found:
                raise RuntimeError("skipped — no python here can import fastjet or access_parser "
                                   "(run --diagnose to see the ones that were tried)")
            res = subprocess.run([found, "-c", ed._bok_probe_code("print(sys.version.split()[0])")],
                                 capture_output=True, text=True, timeout=120,
                                 encoding="utf-8", errors="replace")
            if res.returncode != 0:
                raise RuntimeError(f"{found} claims fastjet/access_parser but cannot import it: "
                                   + ((res.stderr or "").strip()[:120]))
            return f"{found} (python {res.stdout.strip()}) can open .bok files"
        step("find a python that can open .bok files", bok_interpreter)

        step("report what a folder scan leaves out (and a damaged .bok)", import_reporting)

        step("import text documents as a book", import_text_as_books)

        step("read the book window of a book", lambda: ed.book(book_id))
        step("force an order (dry run, writes nothing)", lambda: ed.order_apply(
            {"category": cat, "dry": True,
             "ids": [r[0] for r in ed.conn().execute(
                 "SELECT book_id FROM book WHERE book_category=? ORDER BY book_id", (cat,))]}))
        step("take a backup", lambda: ed.backup("selftest"))
        step("list the backups", lambda: ed.backups())
        step("run the health check", lambda: ed.integrity())

        def write_card():
            if not ed.index_ready():
                raise RuntimeError("skipped — java 21 / tools not available")
            ed.write_bookdoc(book_id, "بطاقة اختبار")
        step("rewrite the book card + index documents", write_card)

        def theme_colours():
            unknown = css_uncoloured_variables(os.path.join(UI_DIR, "style.css"))
            if unknown:
                raise RuntimeError("the interface uses colours that are never defined: "
                                   + ", ".join(unknown))
        def java_runnable():
            """4.9.2: the java the editor picks must be one that runs — macOS keeps a dead
            /usr/bin/java stub, and an old java early on PATH must not mask a working 21."""
            java = ed.java()
            if not java:
                raise RuntimeError("skipped — no java found on this machine")
            if ed.java_version_of(java) is None:
                raise RuntimeError(f"{java} was picked as the java, but it does not run")
        step("the java the editor picks can actually run", java_runnable)

        step("every colour the interface uses is defined in both themes", theme_colours)

        def missing_report():
            """4.9.1: the import refusal must name the piece that is actually missing."""
            probe = Editor.__new__(Editor)
            probe.home = ed.home
            probe.tools = ed.tools          # same machine, same settings as the editor
            probe.store_dir = ed.store_dir
            lines = probe.index_missing()
            if not isinstance(lines, list) or any(not isinstance(x, str) for x in lines):
                raise RuntimeError("index_missing() did not return a list of sentences")
            if ed.merge_ready() and lines:
                raise RuntimeError("everything is present, yet the report lists: "
                                   + "; ".join(lines))
            if not ed.merge_ready() and not lines:
                raise RuntimeError("something is missing, yet the report lists nothing")
        step("name the missing piece when importing cannot write", missing_report)

        def old_library_ready():
            """4.10: the old-library screen must say what it is missing instead of failing
            when the user presses «Scan»."""
            problems = ed.olddb_ready()
            if not isinstance(problems, list) or any(not isinstance(x, str) for x in problems):
                raise RuntimeError("olddb_ready() did not return a list of sentences")
            helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "olddb.py")
            if not os.path.isfile(helper):
                raise RuntimeError("tools/olddb.py is missing from this build")
            compile(open(helper, encoding="utf-8").read(), helper, "exec")
            if ed.bok_python() and problems:
                raise RuntimeError("everything the old library needs is present, yet: "
                                   + "; ".join(problems))
        step("know whether the old Shamela library can be read here", old_library_ready)

        def old_library_arguments():
            """4.10: what is ticked on the screen must become exactly these arguments — the
            duplicates are only really imported if --on-duplicate import goes with them."""
            probe = Editor.__new__(Editor)
            probe.home = ed.home
            probe.tools = ed.tools
            if not probe.olddb_python():
                raise RuntimeError("skipped — no python here can import fastjet or access_parser "
                                   "(run --diagnose to see the ones that were tried)")
            args = probe.olddb_command({"path": "~/old", "ids": [7, 12],
                                        "force_duplicates": True, "keep_editions": True,
                                        "force_state": True, "include_orphans": True})
            joined = " ".join(args)
            for want in ("oldimport", "--bkid 7,12", "--on-duplicate import",
                         "--keep-editions", "--force", "--include-orphans"):
                if want not in joined:
                    raise RuntimeError(f"the command for a forced import lacks {want!r}: {joined}")
            if not any(str(a).endswith("import_boot.py") for a in args):
                raise RuntimeError("the importer is not started through tools/import_boot.py, "
                                   "so the Access repair would not reach it: " + joined)
            if not os.path.isfile(args[args.index([a for a in args
                                                   if str(a).endswith("import_boot.py")][0])]):
                raise RuntimeError("tools/import_boot.py is missing from this archive")
            plain = probe.olddb_command({"path": "~/old", "ids": [7]})
            if "--on-duplicate" in plain or "--force" in plain:
                raise RuntimeError("a plain import is being forced: " + " ".join(plain))
            # a book whose only trace is a catalogue row must be forced in as well
            bare = probe.olddb_command({"path": "~/old", "ids": [7], "import_notext": True})
            if "--on-duplicate import" not in " ".join(bare):
                raise RuntimeError("a «row without text» would be skipped silently: "
                                   + " ".join(bare))
            try:
                probe.olddb_command({"path": "~/old", "ids": []})
            except ValueError:
                pass
            else:
                raise RuntimeError("an empty selection did not stop the import")
            return "ticked books → " + joined.split("oldimport", 1)[1].strip()[:90]
        step("turn the ticked books into an import command", old_library_arguments)

        def old_library_progress():
            """4.10: the bars come from the importer's own lines; read a run of them."""
            job = {"total": 0, "done": 0, "written": 0, "skipped": 0, "failed": 0,
                   "current": "", "lines": []}
            for line in ("[1/4] bkid 4 -> 900001  العوائق",
                         "    12 pages, 3 titles",
                         "[2/4] bkid 5: SKIPPED — already in the library as id 3102",
                         "[3/4] bkid 9: SKIPPED — the library has other editions",
                         "[4/4] bkid 11 -> 900002  النبأ العظيم",
                         "    FAILED — no pages",
                         "2 imported, 2 already in the library (skipped), 1 failed"):
                _old_job_parse(job, line)
            if job["done"] != 4 or job["total"] != 4:
                raise RuntimeError(f"the counter stopped at {job['done']}/{job['total']}")
            if (job["written"], job["skipped"], job["failed"]) != (2, 2, 1):
                raise RuntimeError("the summary line was not believed: "
                                   f"{job['written']} written, {job['skipped']} skipped, "
                                   f"{job['failed']} failed")
            if len(job.get("skip_lines") or []) != 2:
                raise RuntimeError(f"expected 2 skip_lines, got {job.get('skip_lines')}")
            if len(job.get("fail_lines") or []) != 1 or job.get("fail_ids") != [11]:
                raise RuntimeError(f"expected 1 fail_line for bkid 11, got {job.get('fail_lines')}")
            if "العوائق" not in job["current"] and "النبأ" not in job["current"]:
                raise RuntimeError("the screen would show an id instead of a title: "
                                   + job["current"])
            # Also verify SKIPPED — no pages + failed txt creation
            job2 = {"total": 0, "done": 0, "written": 0, "skipped": 0, "failed": 0,
                    "current": "", "lines": [],
                    "report_path": os.path.join(tmp, "logs", "import-test.log")}
            for line in ("[1/2] bkid 40614: SKIPPED — no pages  — Title A",
                         "[2/2] bkid 40630: SKIPPED — read error  — Title B",
                         "0 imported, 0 already in the library (skipped), 2 failed"):
                _old_job_parse(job2, line)
            fpath = _report_close(job2, None)
            if not fpath or not os.path.isfile(fpath):
                raise RuntimeError("failed-books txt was not created next to the log")
            with open(fpath, encoding="utf-8") as fh:
                ftxt = fh.read()
            if "40614,40630" not in ftxt or "bkid 40614: SKIPPED — no pages" not in ftxt:
                raise RuntimeError("failed-books txt missing expected content: " + ftxt[:200])
            return ("6 lines read: 2 added, 2 skipped, 1 failed, "
                    f"last title {job['current'][:24]}")
        step("read the importer's progress lines", old_library_progress)

        def old_library_reference():
            """4.10.1: a book that is only a row in the catalogue is NOT «already yours».

            The scan is run against a stand-in importer (no Access, no java), with two
            books in the new library: id 1 with text, id 2 as a bare catalogue row.
            """
            import importlib.util
            helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "olddb.py")
            spec = importlib.util.spec_from_file_location("olddb_t", helper)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            class FakeOld:
                def __init__(self, root):
                    self.root = root
                    self.books_dir = os.path.join(root, "Books")
                    self.main_path = os.path.join(root, "Files", "main.mdb")
                    self.special_path = None
                def catalogue(self):
                    return [{"bkid": 1, "bk": "كتاب لك نص", "authno": 0, "cat": 1,
                             "auth": "مؤلف", "betaka": ""},
                            {"bkid": 2, "bk": "كتاب لسطر فقط", "authno": 0, "cat": 1,
                             "auth": "مؤلف", "betaka": ""}]
                def categories(self):
                    return {1: {"name": "قسم"}}
                def authors(self):
                    return {}
                def book_files(self):
                    return {1: "x", 2: "y"}

            class FakeB:
                OldLibrary = FakeOld
                @staticmethod
                def find_old_root(path):
                    return path
                @staticmethod
                def decode_bok(value):
                    return value
                @staticmethod
                def edition_from_title(name):
                    return set()
                @staticmethod
                def edition_from_betaka(text):
                    return set()
                @staticmethod
                def load_catalogue_names(master):
                    return [(1, "كتاب لك نص", "مؤلف", "كتاب لك نص", "مؤلف"),
                            (2, "كتاب لسطر فقط", "مؤلف", "كتاب لسطر فقط", "مؤلف")]
                @staticmethod
                def find_existing_books(cache, title, author=None, edition=None, threshold=0.9):
                    return [{"id": bid, "name": name, "author": aname, "edition": set(),
                             "same_edition": True, "exact": True}
                            for bid, name, aname, k, ak in cache if k == title]
                @staticmethod
                def old_state_path():
                    return os.path.join(tmp, "no-state.json")

            old_dir = tempfile.mkdtemp(dir=tmp, prefix="oldlib-")
            os.makedirs(os.path.join(old_dir, "Books"))
            os.makedirs(os.path.join(old_dir, "Files"))
            open(os.path.join(old_dir, "Files", "main.mdb"), "w").close()
            home = tempfile.mkdtemp(dir=tmp, prefix="oldhome-")
            os.makedirs(os.path.join(home, "database"))
            master = os.path.join(home, "database", "master.db")
            open(master, "w").close()
            ids_file = os.path.join(tmp, "text-ids.json")
            with open(ids_file, "w", encoding="utf-8") as fh:
                json.dump({"source": "both", "ids": [1]}, fh)

            data = mod.scan(FakeB, old_dir, home, 0, ids_file)
            kinds = {b["bkid"]: b["kind"] for b in data["books"]}
            flags = {b["bkid"]: b.get("notext") for b in data["books"]}
            if kinds.get(1) != "dup_library":
                raise RuntimeError("the book that really has text was not called a duplicate")
            # 4.10.2: «مكرر» means «in the library». A name that only a catalogue row
            # carries is NOT a duplicate — the book is new and has to be imported.
            if kinds.get(2) != "new":
                raise RuntimeError("a bare catalogue row was counted as a book you own "
                                   f"(it came out as {kinds.get(2)})")
            if not flags.get(2):
                raise RuntimeError("the screen would not be able to explain why the "
                                   "importer has to be told to take that book")
            c = data["counts"]
            if c.get("new") != 1 or c.get("dup_library") != 1 or c.get("notext") != 1:
                raise RuntimeError(f"the counters do not match the lists: {c}")
            if c.get("dup_notext"):
                raise RuntimeError("a catalogue row is still being counted as a duplicate")
            return ("«مكرر» = in the library only; a catalogue row makes the book new, "
                    "and it is flagged so the import is forced")
        step("believe the books, not the catalogue rows", old_library_reference)

        def transfer_arguments():
            """4.11: what the transfer screen sends, and what it refuses."""
            probe = Editor.__new__(Editor)
            probe.home = ed.home
            probe.tools = ed.tools
            probe.store_dir = ed.store_dir
            fake_src = tempfile.mkdtemp(dir=tmp, prefix="args-src-")
            os.makedirs(os.path.join(fake_src, "database"))
            open(os.path.join(fake_src, "database", "master.db"), "w").close()
            args = probe.transfer_args({"from": fake_src, "ids": [4, 9],
                                        "category": 39, "keep_hidden": True}, "run")
            joined = " ".join(args)
            for want in ("transfer.py", "run", "--from", fake_src, "--app-home", ed.home,
                         "--importer", ed.tools, "--ids 4,9", "--category 39",
                         "--keep-hidden"):
                if want not in joined:
                    raise RuntimeError(f"the transfer command lacks {want!r}: {joined}")
            scan_args = probe.transfer_args({"from": fake_src}, "scan")
            if "--ids" in " ".join(scan_args):
                raise RuntimeError("the scan is being given books to move")
            for bad, why in ((None, "no source"),
                             (os.path.join(tmp, "nope"), "no master.db")):
                try:
                    probe.transfer_args({"from": bad, "ids": [1]}, "run")
                except ValueError:
                    pass
                else:
                    raise RuntimeError(f"a source with {why} was accepted")
            try:
                probe.transfer_args({"from": ed.home, "ids": [1]}, "run")
            except ValueError:
                pass
            else:
                raise RuntimeError("the library was accepted as its own source")
            try:
                probe.transfer_args({"from": fake_src, "ids": []}, "run")
            except ValueError:
                pass
            else:
                raise RuntimeError("an empty selection did not stop the transfer")
            return "the command, its options, and its four refusals are right"
        step("turn the ticked books into a transfer command", transfer_arguments)

        def transfer_round_trip():
            """4.11: move one book from the real library into the throw-away copy.

            The source is read-only (this library's own index), the target is the copy the
            test already made — so the whole chain runs for real: export out of the source
            index, structure file, search documents, catalogue row, author and category by
            name. Then the text is read back out of the TARGET index. No second copy of a
            big library is made, which is what keeps --selftest usable on a real one.
            """
            if not ed.index_ready():
                raise RuntimeError("skipped — java 21 / tools not available")
            import importlib.util
            helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "transfer.py")
            spec = importlib.util.spec_from_file_location("transfer_t", helper)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            toolkit = mod.load_importer(ed.tools)      # the importer's own write chain

            for sub in ("store/page", "store/title", "store/book", "store/s_book", "book"):
                os.makedirs(os.path.join(tmp, "database", sub), exist_ok=True)

            src_paths = toolkit.app_paths(home)
            src_tool = toolkit.java_tool(src_paths, toolkit.find_lucene(src_paths["home"]))
            db = sqlite3.connect(os.path.join(home, "database", "master.db"))
            candidates = [r[0] for r in db.execute(
                "SELECT book_id FROM book WHERE major_ondisk>0 ORDER BY book_id DESC LIMIT 60")]
            db.close()
            bid = name = None
            for cand in candidates:
                try:
                    head, pages, titles = toolkit.export_book(src_tool, src_paths, cand, tmp)
                except SystemExit:
                    continue
                if pages:
                    bid = cand
                    break
            if bid is None:
                raise RuntimeError("skipped — no book of this library has its text in the "
                                   "index, so there is nothing to move")
            db = sqlite3.connect(os.path.join(home, "database", "master.db"))
            name = db.execute("SELECT book_name FROM book WHERE book_id=?", (bid,)).fetchone()[0]
            db.close()

            before = sqlite3.connect(os.path.join(tmp, "database", "master.db")).execute(
                "SELECT COALESCE(MAX(book_id),0) FROM book").fetchone()[0]
            try:
                code = mod.run(toolkit, home, tmp, [bid])
                if code != 0:
                    raise RuntimeError("the transfer reported a failure (see the lines above)")

                db = sqlite3.connect(os.path.join(tmp, "database", "master.db"))
                hit = db.execute("SELECT book_id, book_category, main_author FROM book "
                                 "WHERE book_name=? AND book_id>?", (name, before)).fetchone()
                db.close()
                if not hit:
                    raise RuntimeError("the catalogue row of the moved book is not there")
                new_id, cat, author = hit
                structure = os.path.join(tmp, "database", "book",
                                         str(new_id % 1000).zfill(3), f"{new_id}.db")
                if not os.path.isfile(structure):
                    raise RuntimeError("the structure file of the moved book is missing")
                paths = toolkit.app_paths(tmp)
                tool = toolkit.java_tool(paths, toolkit.find_lucene(paths["home"]))
                head, pages, titles = toolkit.export_book(tool, paths, new_id, tmp)
                if not pages:
                    raise RuntimeError("the moved book has no text in the target index")
                return (f"book {bid} -> {new_id}: {len(pages)} pages and {len(titles)} titles out "
                        f"of the copy's own index, category {cat}, author {author}")
            finally:
                try:
                    mod.transfer_state_prune_app_ids(None, app_home=tmp)
                except Exception:
                    pass

        step("move a book between two libraries, then read it back", transfer_round_trip)

        def old_library_ui():
            """4.10: the screen, its labels in both languages, and no undefined colours."""
            html = open(os.path.join(UI_DIR, "index.html"), encoding="utf-8").read()
            js = open(os.path.join(UI_DIR, "app.js"), encoding="utf-8").read()
            for need in ('id="tab-old"', 'id="oldpath"', 'id="oldrunbtn"', 'data-tab="old"'):
                if need not in html:
                    raise RuntimeError(f"the screen is missing {need}")
            for key in ("tab_old", "old_scan", "old_run", "old_done", "old_progress"):
                if f"{key}:" not in js:
                    raise RuntimeError(f"the label {key} was never written")
            ar = js.split("I18N = {", 1)[1].split("en: {", 1)[0]
            en = js.split("en: {", 1)[1]
            missing = [k for k in ("old_pol_force", "old_k_dupe", "old_chip_new")
                       if f"{k}:" not in ar or f"{k}:" not in en]
            if missing:
                raise RuntimeError("labels missing from one language: " + ", ".join(missing))
            if css_uncoloured_variables(os.path.join(UI_DIR, "style.css")):
                raise RuntimeError("the new screen uses a colour that is defined nowhere")
            return "the tab, its labels in Arabic and English, and its colours are all there"
        step("the old-library screen is complete and translated", old_library_ui)

        def authors_screen_and_move():
            """Sort modes (alpha/death/books), author detail+books, exact ID match, move books."""
            # 1) death sorting puts known years ascending and 99999/NULL at the end
            by_death = ed.authors({"order": "death", "limit": 5000})["authors"]
            seen_unknown = False
            prev_dn = None
            for a in by_death:
                dn = a["death_number"]
                unknown = (dn is None or dn >= 99999)
                if unknown:
                    seen_unknown = True
                else:
                    if seen_unknown:
                        raise RuntimeError(f"death order placed {dn} after unknown/99999")
                    if prev_dn is not None and dn < prev_dn:
                        raise RuntimeError(f"death order unsorted: {dn} after {prev_dn}")
                    prev_dn = dn
            # 2) create two authors + a substring-colliding author id if possible, + 2 test books
            a1 = ed.author_save({"action": "create", "name": "مؤلف اختبار أول", "death": "468"})[0]["id"]
            a2 = ed.author_save({"action": "create", "name": "مؤلف اختبار ثان", "death": "505"})[0]["id"]
            db = ed.conn(write=True)
            try:
                max_bid = db.execute("SELECT COALESCE(MAX(book_id), 0) FROM book").fetchone()[0]
                b1, b2, b3 = max_bid + 1, max_bid + 2, max_bid + 3
                a_sub = a1 * 10 + 1
                db.execute(
                    "INSERT INTO author (author_id, author_name, death_number, death_text, alpha) "
                    "VALUES (?,?,?,?,NULL)",
                    (a_sub, "مؤلف رقم متداخل", 600, "600"),
                )
                for bid, bname, main_a, auths in (
                    (b1, "كتاب اختبار نقل ١", a1, str(a1)),
                    (b2, "كتاب اختبار مشترك ٢", a1, f"{a1}, {a2}"),
                    (b3, "كتاب اختبار تداخل ٣", a_sub, str(a_sub)),
                ):
                    db.execute(
                        "INSERT INTO book (book_id, book_name, book_category, main_author, authors, "
                        "book_date, hidden, printed) VALUES (?,?,?,?,?,?,0,1)",
                        (bid, bname, cat, main_a, auths, 1440),
                    )
                for aid_link, bid_link in ((a1, b1), (a1, b2), (a2, b2), (a_sub, b3)):
                    db.execute("INSERT OR IGNORE INTO author_book (author_id, book_id) VALUES (?,?)",
                               (aid_link, bid_link))
                db.execute("COMMIT")
            finally:
                db.close()
            # 3) substring non-collision: filtering by a1 must NOT match b3 belonging to a_sub
            hit_ids = {b["book_id"] for b in ed.books({"author": a1, "limit": 500})["books"]}
            if b3 in hit_ids:
                raise RuntimeError(f"author={a1} matched substring author {a_sub} (book {b3})")
            det = ed.author_detail(a2)
            co_book = [b for b in det["books"] if b["book_id"] == b2]
            if not co_book or not co_book[0]["is_coauthor"]:
                raise RuntimeError("author_detail missed co-authored book or co-author flag")
            # 4) move b1 from a1 -> a2, and verify b1 left a1 and moved to a2
            res, moved = ed.author_move_books({
                "book_ids": [b1], "from_author_id": a1, "to_author_id": a2
            })
            if res["moved"] != 1 or moved != [b1]:
                raise RuntimeError(f"unexpected move result: {res}")
            a1_books = {b["book_id"] for b in ed.author_detail(a1)["books"]}
            a2_books = {b["book_id"] for b in ed.author_detail(a2)["books"]}
            if b1 in a1_books or b1 not in a2_books:
                raise RuntimeError("moved book b1 still under a1 or missing from a2")
            # 5) move b2 from a1 -> new author (preserving co-author a2!)
            res2, _ = ed.author_move_books({
                "book_ids": [b2], "from_author_id": a1,
                "new_author_name": "مؤلف منقول إليه جديد", "new_author_death": "ق 7",
            })
            a3 = res2["to_id"]
            if not res2["created"] or a3 in (a1, a2):
                raise RuntimeError(f"new target author was not created cleanly: {res2}")
            a2_books_after = {b["book_id"] for b in ed.author_detail(a2)["books"]}
            a3_books = {b["book_id"] for b in ed.author_detail(a3)["books"]}
            if b2 not in a2_books_after or b2 not in a3_books:
                raise RuntimeError("co-author link was lost during partial move")
            # 6) moving to the same author must be refused
            try:
                ed.author_move_books({"book_ids": [b1], "from_author_id": a2, "to_author_id": a2})
            except ValueError:
                pass
            else:
                raise RuntimeError("moving a book to the same author was not refused")
            return f"alpha/death/books sorts, exact author match, and book move ({b1}->{a2}, {b2}->{a3}) work"
        step("authors directory, books list, and moving books between authors", authors_screen_and_move)

        def authors_ui_complete():
            """Authors revamp DOM ids, i18n labels in both languages, and theme tokens."""
            html = open(os.path.join(UI_DIR, "index.html"), encoding="utf-8").read()
            js = open(os.path.join(UI_DIR, "app.js"), encoding="utf-8").read()
            for need in ('id="tab-authors"', 'id="authlist"', 'id="authbookstable"', 'id="authmovedlg"'):
                if need not in html:
                    raise RuntimeError(f"the Authors screen is missing {need}")
            ar = js.split("I18N = {", 1)[1].split("en: {", 1)[0]
            en = js.split("en: {", 1)[1]
            missing = [k for k in (
                "auth_sort_alpha", "auth_sort_death", "auth_sort_books",
                "auth_books_title", "auth_move_book", "auth_move_selected",
                "auth_bio_title", "auth_moved_done",
            ) if f"{k}:" not in ar or f"{k}:" not in en]
            if missing:
                raise RuntimeError("Authors UI labels missing from one language: " + ", ".join(missing))
            if css_uncoloured_variables(os.path.join(UI_DIR, "style.css")):
                raise RuntimeError("the Authors screen uses a colour that is defined nowhere")
            return "Authors master-detail DOM, translations, and theme colours are all present"
        step("the Authors screen is complete and translated", authors_ui_complete)

        def cancel_jobs_and_process_tree():
            """Editor.olddb_cancel + process-tree termination kills child JVMs & stops scans cleanly."""
            if not hasattr(ed, "olddb_cancel"):
                raise RuntimeError("Editor.olddb_cancel is missing")
            pid_file = os.path.join(tmp, "grandchild.pid")
            child_script = os.path.join(tmp, "parent_spawner.py")
            with open(child_script, "w", encoding="utf-8") as fh:
                fh.write(
                    "import os, subprocess, sys, time\n"
                    "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                    "with open(sys.argv[1], 'w') as out: out.write(str(p.pid))\n"
                    "print('[1/5] bkid 1 -> 900001  كتاب اختبار', flush=True)\n"
                    "time.sleep(60)\n"
                )
            job = start_old_import([sys.executable, "-u", child_script, pid_file],
                                   ed.home, expected=5, editor=ed)
            deadline = time.time() + 8
            while time.time() < deadline and not os.path.isfile(pid_file):
                time.sleep(0.05)
            if not os.path.isfile(pid_file):
                ed.olddb_cancel(job["id"])
                raise RuntimeError("test worker failed to start child process")
            with open(pid_file, encoding="utf-8") as fh:
                grandchild_pid = int(fh.read().strip())
            res = ed.olddb_cancel(job["id"])
            if not res.get("ok") or not res.get("cancelled"):
                raise RuntimeError(f"olddb_cancel returned unexpected payload: {res}")
            deadline = time.time() + 8
            snap = None
            while time.time() < deadline:
                snap = ed.olddb_job(job["id"])
                if not snap.get("running"):
                    break
                time.sleep(0.1)
            if not snap or snap.get("running"):
                raise RuntimeError("job stayed running after olddb_cancel")
            if not snap.get("cancelled") or snap.get("error"):
                raise RuntimeError(f"bad cancelled state: {snap}")
            if os.name != "nt":
                time.sleep(0.3)
                try:
                    os.kill(grandchild_pid, 0)
                except OSError:
                    pass
                else:
                    try:
                        os.kill(grandchild_pid, signal.SIGKILL)
                    except OSError:
                        pass
                    raise RuntimeError(f"grandchild process {grandchild_pid} survived cancel")
            # scan cancel + pre-spawn cancel race
            scan_job = start_old_scan([sys.executable, "-c",
                                       "import time; print('SCAN 1 10', flush=True); time.sleep(30)"])
            ed.olddb_cancel(scan_job["id"])
            deadline = time.time() + 8
            ssnap = None
            while time.time() < deadline:
                ssnap = ed.olddb_job(scan_job["id"])
                if not ssnap.get("running"):
                    break
                time.sleep(0.1)
            if not ssnap or ssnap.get("running") or not ssnap.get("cancelled") or ssnap.get("error"):
                raise RuntimeError(f"bad scan cancelled state: {ssnap}")
            return "olddb_cancel kills parent+grandchild tree and stops scans without error"
        step("cancelling an import or scan kills the full process tree", cancel_jobs_and_process_tree)

        def backup_restore_and_ui_cancel():
            """WAL-safe backup restore, path-traversal guard, and cancel UI controls."""
            snap = ed.backup("selftest-wal")
            snap_name = os.path.basename(snap)
            for suffix in ("-wal", "-shm"):
                with open(ed.master + suffix, "wb") as fh:
                    fh.write(b"stale")
            try:
                ed.backup_restore(r"..\bad.db")
            except ValueError:
                pass
            else:
                raise RuntimeError("backup_restore accepted backslash path traversal")
            ed.backup_restore(snap_name)
            for suffix in ("-wal", "-shm"):
                if os.path.exists(ed.master + suffix):
                    raise RuntimeError(f"stale {suffix} remained after backup_restore")
            with open(os.path.join(UI_DIR, "index.html"), encoding="utf-8") as fh:
                html = fh.read()
            with open(os.path.join(UI_DIR, "app.js"), encoding="utf-8") as fh:
                js = fh.read()
            for need in ('id="oldstopbtn"', 'id="oldscanstopbtn"', 'id="trstopbtn"',
                         'id="trscanstopbtn"', 'id="impstopbtn"'):
                if need not in html:
                    raise RuntimeError(f"UI is missing cancel control {need}")
            if "function trCatRank(" not in js:
                raise RuntimeError("trCatRank helper missing from ui/app.js")
            ar = js.split("I18N = {", 1)[1].split("en: {", 1)[0]
            en = js.split("en: {", 1)[1]
            for key in ("old_stop", "old_stopping", "old_cancelled", "old_scan_cancelled",
                        "imp_stopping", "imp_cancelled", "imp_progress"):
                if f"{key}:" not in ar or f"{key}:" not in en:
                    raise RuntimeError(f"cancel translation key {key} missing from ar/en")
            return "backup_restore removes stale WAL files and all cancel buttons/i18n are wired"
        step("WAL-safe backup restore and cancel UI controls", backup_restore_and_ui_cancel)

        def audit_http_and_edge_cases():
            """Static traversal block, HTTP /api/import/start+cancel, category move_to, and NULL categories."""
            import http.client
            import importlib.util

            # 1) Invalid move_to in category_save must fail
            try:
                ed.category_save({"action": "delete", "id": cat, "move_to": 999999999})
            except ValueError:
                pass
            else:
                raise RuntimeError("category_save accepted non-existent move_to category")

            # 2) _order_categories tolerates NULL category_name
            ib_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "import_boot.py")
            spec = importlib.util.spec_from_file_location("import_boot_selftest", ib_path)
            ib_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ib_mod)
            fake_old_root = tempfile.mkdtemp(dir=tmp, prefix="oldcats-")
            db_null = ed.conn()
            try:
                max_cid = (db_null.execute("SELECT MAX(category_id) FROM category").fetchone()[0] or 0) + 1
                db_null.execute(
                    "INSERT INTO category(category_id, category_name, category_order) VALUES (?, NULL, 9999)",
                    (max_cid,))
                db_null.commit()
            finally:
                db_null.close()
            import olddb as _real_olddb
            orig_load = _real_olddb.load_importer
            class _FakeOldLib:
                def __init__(self, r): pass
                def categories(self):
                    return {1: {"name": "التفسير", "order": 1},
                            2: {"name": "التصنيف الجديد", "order": 2}}
            class _FakeToolkit:
                @staticmethod
                def find_old_root(p): return p
                OldLibrary = _FakeOldLib
            _real_olddb.load_importer = lambda *_a: _FakeToolkit
            try:
                ib_mod._order_categories(fake_old_root, ed.home, [], ed.tools)
            finally:
                _real_olddb.load_importer = orig_load
                db_null = ed.conn()
                try:
                    db_null.execute("DELETE FROM category WHERE category_id=? OR category_name=?",
                                    (max_cid, "التصنيف الجديد"))
                    db_null.commit()
                finally:
                    db_null.close()

            # 3) Live HTTP checks: static traversal block & /api/import/start -> /api/import/cancel
            class ProbeHandler(Handler):
                editor = ed
            srv = ThreadingHTTPServer(("127.0.0.1", 0), ProbeHandler)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            orig_merge_ready = ed.merge_ready
            orig_java_run = ed.java_run
            try:
                for bad_path in ("/../../etc/passwd", "/ui/../README-FAST-IMPORTER.md", "/%2e%2e/tools/shamela_editor.py"):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", bad_path)
                    resp = conn.getresponse()
                    resp.read()
                    conn.close()
                    if resp.status != 404:
                        raise RuntimeError(f"path traversal {bad_path} returned {resp.status} instead of 404")

                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/ui/app.js")
                resp = conn.getresponse()
                resp.read()
                conn.close()
                if resp.status != 200:
                    raise RuntimeError(f"/ui/app.js returned {resp.status}")

                # Pre-Popen race: cancel_old_job on a job with cancel_event before Popen starts
                ev = threading.Event()
                race_id = _next_job_id("race")
                with OLD_JOB_LOCK:
                    OLD_JOBS[race_id] = {
                        "id": race_id, "kind": "import", "running": True, "finished": False,
                        "cancelled": False, "error": None, "total": 1, "done": 0,
                        "written": 0, "skipped": 0, "failed": 0, "current": "",
                        "started": time.time(), "ended": None, "lines": [],
                        "proc": None, "pid": None, "cancel_event": ev,
                    }
                ed.olddb_cancel(race_id)
                if not ev.is_set():
                    raise RuntimeError("olddb_cancel did not set cancel_event when proc was None")
                with OLD_JOB_LOCK:
                    OLD_JOBS.pop(race_id, None)

                # Create real .txt upload files and start + cancel background text import
                f1 = os.path.join(tmp, "book_one.txt")
                f2 = os.path.join(tmp, "book_two.txt")
                for fp, title in ((f1, "الكتاب الأول"), (f2, "الكتاب الثاني")):
                    with open(fp, "w", encoding="utf-8") as fh:
                        fh.write(f"# {title}\n\n" + ("نص تجريبي للقراءة والاختبار.\n" * 40))

                java_started = threading.Event()
                def _slow_java_run(*_args, job=None, **_kwargs):
                    java_started.set()
                    return _run_proc([sys.executable, "-c", "import time; time.sleep(30)"], job=job)
                ed.merge_ready = lambda: True
                ed.java_run = _slow_java_run

                next_id_before = ed.merge_id_free()
                body = json.dumps({
                    "files": [{"path": f1, "name": "book_one.txt"}, {"path": f2, "name": "book_two.txt"}],
                    "category": cat,
                    "author_id": first_author,
                    "one_book": False,
                    "refresh_index": False,
                })
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                conn.request("POST", "/api/import/start", body=body,
                             headers={"Content-Type": "application/json"})
                start_res = json.loads(conn.getresponse().read().decode("utf-8"))
                conn.close()
                if not start_res.get("ok") or not start_res.get("job"):
                    raise RuntimeError(f"/api/import/start failed: {start_res}")
                imp_id = start_res["job"]["id"]
                java_started.wait(timeout=5)
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("POST", "/api/import/cancel",
                             body=json.dumps({"id": imp_id}),
                             headers={"Content-Type": "application/json"})
                can_res = json.loads(conn.getresponse().read().decode("utf-8"))
                conn.close()
                if not can_res.get("ok") or not can_res.get("cancelled"):
                    raise RuntimeError(f"/api/import/cancel failed: {can_res}")
                deadline = time.time() + 10
                imp_snap = None
                while time.time() < deadline:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", f"/api/olddb/job?id={urllib.parse.quote(imp_id)}")
                    imp_snap = json.loads(conn.getresponse().read().decode("utf-8"))
                    conn.close()
                    if not imp_snap.get("running"):
                        break
                    time.sleep(0.1)
                if not imp_snap or imp_snap.get("running") or not imp_snap.get("cancelled") or imp_snap.get("error"):
                    raise RuntimeError(f"unexpected /api/import/start+cancel final state: {imp_snap}")
                if os.path.exists(ed.structure_path(next_id_before)):
                    raise RuntimeError(f"partial structure file {ed.structure_path(next_id_before)} leaked after cancel")
            finally:
                ed.merge_ready = orig_merge_ready
                ed.java_run = orig_java_run
                srv.shutdown()
                srv.server_close()
            return "HTTP traversal block, /api/import/start+cancel, category move_to, and NULL categories work"
        step("HTTP endpoints, traversal guard, and audit edge cases", audit_http_and_edge_cases)

        def old_state_lifecycle_and_fixes():
            """Log-audit fixes: scoped live state, delete/nuke/restore sync, force+dup, job parser, lazy cat order."""
            mod = ed._old_state_module()
            if mod is None:
                raise RuntimeError("bok2shamela module unavailable")
            state_file = mod.old_state_path()
            had_state = os.path.isfile(state_file)
            orig_state_bytes = open(state_file, "rb").read() if had_state else None
            try:
                # 1) Create a real book row in copied master.db and one stale row not in master.db
                db = ed.conn(write=True)
                try:
                    live_id = 905001
                    dead_id = 905099
                    db.execute(
                        "INSERT OR REPLACE INTO book (book_id, book_name, book_category, main_author, authors, "
                        "book_date, hidden, printed) VALUES (?,?,?,?,?,?,0,1)",
                        (live_id, "كتاب الحالة الحي", cat, first_author, str(first_author), 1440),
                    )
                    db.execute("INSERT OR IGNORE INTO author_book (author_id, book_id) VALUES (?,?)",
                               (first_author, live_id))
                    db.commit()
                finally:
                    db.close()

                lib_a = os.path.join(tmp, "oldlib-a")
                lib_b = os.path.join(tmp, "oldlib-b")
                os.makedirs(lib_a, exist_ok=True)
                os.makedirs(lib_b, exist_ok=True)

                st_a = mod.old_state_load_for(ed.home, lib_a)
                st_a["books"] = {
                    "10": {"app_id": live_id, "name": "كتاب الحالة الحي", "at": "2026-11-21 12:00",
                           "root": lib_a, "app_home": ed.home},
                    "11": {"app_id": dead_id, "name": "كتاب محذوف", "at": "2026-11-21 12:00",
                           "root": lib_a, "app_home": ed.home},
                }
                st_a["failed"] = {"12": "no 'book' table (not an old Shamela book file; tables found: Main)"}
                mod.old_state_save_for(st_a, ed.home, lib_a)

                # Separate library context B preserves library A
                st_b = mod.old_state_load_for(ed.home, lib_b)
                if st_b["books"]:
                    raise RuntimeError("context B leaked entries from context A")
                st_b["books"] = {"10": {"app_id": live_id, "name": "كتاب آخر", "at": "2026-11-21 12:00",
                                        "root": lib_b, "app_home": ed.home}}
                mod.old_state_save_for(st_b, ed.home, lib_b)

                st_a_back = mod.old_state_load_for(ed.home, lib_a)
                live_a, stale_a = mod.old_state_filter_live(
                    st_a_back["books"], ed.master, app_home=ed.home, root=lib_a
                )
                if list(live_a) != ["10"] or stale_a != ["11"]:
                    raise RuntimeError(f"unexpected live/stale filter: live={live_a}, stale={stale_a}")

                # 2) Editor.old_reconcile turns stale dup_state->new, live->dup_state (with real app_id), keeps prev_error
                fake_scan = {
                    "ok": True,
                    "root": lib_a,
                    "counts": {"catalogue": 3, "present": 3, "new": 0, "dup_library": 0,
                               "dup_edition": 0, "dup_state": 2, "notext": 0, "missing": 0,
                               "orphans": 0, "skipped_rows": 0},
                    "books": [
                        {"bkid": 10, "name": "كتاب الحالة الحي", "author": "", "cat": 1, "cat_name": "ق",
                         "present": True, "kind": "new", "existing": []},
                        {"bkid": 11, "name": "كتاب محذوف", "author": "", "cat": 1, "cat_name": "ق",
                         "present": True, "kind": "dup_state",
                         "existing": [{"id": dead_id, "name": "كتاب محذوف", "reason": "state", "has_text": True}]},
                        {"bkid": 12, "name": "كتاب فاشل", "author": "", "cat": 1, "cat_name": "ق",
                         "present": True, "kind": "new", "existing": []},
                    ],
                }
                rec = ed.old_reconcile(fake_scan)
                by_id = {b["bkid"]: b for b in rec["books"]}
                if by_id[10]["kind"] != "dup_state" or by_id[10]["existing"][0]["id"] != live_id:
                    raise RuntimeError(f"old_reconcile missed live dup_state or app_id: {by_id[10]}")
                if by_id[11]["kind"] != "new" or by_id[11]["existing"]:
                    raise RuntimeError(f"old_reconcile kept deleted dup_state: {by_id[11]}")
                if "prev_error" not in by_id[12]:
                    raise RuntimeError("old_reconcile omitted prev_error for previously failed bkid")

                # 3) force_state implies --on-duplicate import
                cmd_fs = ed.olddb_command({"path": lib_a, "ids": [10], "force_state": True})
                joined_fs = " ".join(cmd_fs)
                if "--force" not in joined_fs or "--on-duplicate import" not in joined_fs:
                    raise RuntimeError(f"force_state missed --on-duplicate import: {joined_fs}")

                # 4) prune deleted book_id from state + _old_job_parse on 'nothing to do'
                mod.old_state_prune_app_ids([live_id], app_home=ed.home)
                after_prune = mod.old_state_load_for(ed.home, lib_a)
                if "10" in after_prune["books"]:
                    raise RuntimeError("old_state_prune_app_ids failed to remove pruned app_id")

                n_job = {"total": 0, "done": 0, "written": 0, "skipped": 0, "failed": 0, "current": ""}
                _old_job_parse(n_job, "nothing to do — all 276 selected book(s) are already imported")
                if n_job["skipped"] != 276 or n_job["done"] != 276:
                    raise RuntimeError(f"_old_job_parse missed 'nothing to do': {n_job}")

                # 5) _order_categories(only_cat_ids={2}) only adds cat 2, skipping cat 1
                import importlib.util
                ib_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "import_boot.py")
                spec = importlib.util.spec_from_file_location("import_boot_scope_test", ib_path)
                ib_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(ib_mod)
                import olddb as _real_olddb
                orig_load = _real_olddb.load_importer
                class _ScopedOldLib:
                    def __init__(self, r): pass
                    def categories(self):
                        return {1: {"name": "قسم مهمل غير مختار", "order": 1},
                                2: {"name": "قسم مختار فعليا", "order": 2}}
                class _ScopedToolkit:
                    @staticmethod
                    def find_old_root(p): return p
                    OldLibrary = _ScopedOldLib
                _real_olddb.load_importer = lambda *_a: _ScopedToolkit
                try:
                    made = ib_mod._order_categories(lib_a, ed.home, [], ed.tools, only_cat_ids={2})
                    if made != 1:
                        raise RuntimeError(f"expected 1 scoped category, created {made}")
                    db_chk = ed.conn()
                    try:
                        names = {r[0] for r in db_chk.execute("SELECT category_name FROM category")}
                        if "قسم مهمل غير مختار" in names or "قسم مختار فعليا" not in names:
                            raise RuntimeError(f"scoped _order_categories leaked/missed categories: {names}")
                    finally:
                        db_chk.close()
                finally:
                    _real_olddb.load_importer = orig_load
                    db_clean = ed.conn(write=True)
                    try:
                        db_clean.execute("DELETE FROM category WHERE category_name=?", ("قسم مختار فعليا",))
                        db_clean.execute("DELETE FROM author_book WHERE book_id=?", (live_id,))
                        db_clean.execute("DELETE FROM book WHERE book_id=?", (live_id,))
                        db_clean.commit()
                    finally:
                        db_clean.close()
            finally:
                if had_state:
                    with open(state_file, "wb") as fh:
                        fh.write(orig_state_bytes)
                elif os.path.isfile(state_file):
                    os.unlink(state_file)
            return "scoped live state, old_reconcile, force_state+dup, nothing-to-do parse, and scoped categories work"
        step("old-library state lifecycle, reconcile, and log-audit fixes", old_state_lifecycle_and_fixes)

        def sbook_wordforms_and_bulk_paging():
            """s_book ة/hamza WordForms, /api/books/ids, limit=5000, chunked bulk >1000 IDs, and UI controls."""
            # 1) Create 1,250 test books across a test category to exercise >999 SQLite parameter chunking
            db = ed.conn(write=True)
            test_cat = (db.execute("SELECT MAX(category_id) FROM category").fetchone()[0] or 0) + 1
            test_cat2 = test_cat + 1
            base_bid = 950001
            bulk_ids = list(range(base_bid, base_bid + 1250))
            try:
                db.execute("INSERT INTO category (category_id, category_name, category_order) VALUES (?,?,?)",
                           (test_cat, "قسم الاختبار الجماعي", test_cat))
                db.execute("INSERT INTO category (category_id, category_name, category_order) VALUES (?,?,?)",
                           (test_cat2, "قسم النقل الهدف", test_cat2))
                for idx, bid in enumerate(bulk_ids):
                    bname = "السيرة النبوية لابن هشام" if idx == 0 else f"كتاب اختيار جماعي {idx}"
                    db.execute(
                        "INSERT INTO book (book_id, book_name, book_category, main_author, authors, "
                        "book_date, hidden, printed, major_ondisk) VALUES (?,?,?,?,?,?,0,1,1)",
                        (bid, bname, test_cat, first_author, str(first_author), 1440),
                    )
                db.execute("COMMIT")
            finally:
                db.close()

            try:
                # 2) books() with limit=5000 & book_ids() across all 1,250 matching rows
                page_res = ed.books({"cat": test_cat, "limit": 5000, "offset": 0})
                if page_res["total"] != 1250 or len(page_res["books"]) != 1250:
                    raise RuntimeError(f"books(limit=5000) returned {len(page_res['books'])}/{page_res['total']}")
                ids_res = ed.book_ids({"cat": test_cat})
                if ids_res["total"] != 1250 or ids_res["ids"] != bulk_ids:
                    raise RuntimeError(f"book_ids() returned {ids_res['total']} IDs instead of 1250")

                # 3) Chunked bulk() across 1,250 IDs (exceeds SQLite 999-param limit if unchunked)
                mv_res, _ = ed.bulk({"op": "move", "ids": bulk_ids, "category": test_cat2})
                if mv_res["moved"] != 1250 or mv_res["category"] != test_cat2:
                    raise RuntimeError(f"chunked bulk move failed: {mv_res}")
                ids_after = ed.book_ids({"cat": test_cat2})
                if ids_after["total"] != 1250:
                    raise RuntimeError(f"expected 1250 books in target category, got {ids_after['total']}")

                # 4) Java 21 Lucene s_book sync + verify PrefixQuery on BOTH "السيرة" AND "السيره"
                if ed.index_ready():
                    os.makedirs(os.path.join(ed.store_dir, "s_book"), exist_ok=True)
                    sync_res = ed.sbook_sync(ids=[base_bid])
                    if not sync_res.get("ok") or sync_res.get("updated", 0) < 1:
                        raise RuntimeError(f"sbook_sync failed: {sync_res}")
                    probe_src = os.path.join(tmp, "ProbeSBook.java")
                    with open(probe_src, "w", encoding="utf-8") as fh:
                        fh.write(
                            "import org.apache.lucene.index.*;\n"
                            "import org.apache.lucene.search.*;\n"
                            "import org.apache.lucene.store.*;\n"
                            "import java.nio.file.Paths;\n"
                            "public class ProbeSBook {\n"
                            "  public static void main(String[] a) throws Exception {\n"
                            "    try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(a[0])))) {\n"
                            "      IndexSearcher s = new IndexSearcher(r);\n"
                            "      long h1 = s.search(new PrefixQuery(new Term(\"double\", \"السيرة\")), 5).totalHits.value();\n"
                            "      long h2 = s.search(new PrefixQuery(new Term(\"double\", \"السيره\")), 5).totalHits.value();\n"
                            "      long h3 = s.search(new PrefixQuery(new Term(\"single\", \"السيرة\")), 5).totalHits.value();\n"
                            "      System.out.println(h1 + \",\" + h2 + \",\" + h3);\n"
                            "    }\n"
                            "  }\n"
                            "}\n"
                        )
                    java_exe = ed.java()
                    javac_exe = os.path.join(os.path.dirname(java_exe), "javac.exe" if os.name == "nt" else "javac")
                    if not os.path.isfile(javac_exe):
                        javac_exe = shutil.which("javac")
                    if javac_exe:
                        cp = ed.java_classpath()
                        c_res = subprocess.run([javac_exe, "--release", "21", "-cp", cp, "-d", tmp, probe_src],
                                               capture_output=True, text=True)
                        if c_res.returncode != 0:
                            raise RuntimeError("ProbeSBook javac failed: " + (c_res.stderr or ""))
                        r_res = subprocess.run([java_exe, "-cp", tmp + os.pathsep + cp, "ProbeSBook",
                                                os.path.join(ed.store_dir, "s_book")],
                                               capture_output=True, text=True, encoding="utf-8", errors="replace")
                        if r_res.returncode != 0:
                            raise RuntimeError("ProbeSBook failed: " + (r_res.stderr or ""))
                        counts = [int(x) for x in r_res.stdout.strip().splitlines()[-1].split(",")]
                        if any(c < 1 for c in counts):
                            raise RuntimeError(f"s_book failed ة/ه lookup: hits={counts}")

                # 5) Verify UI elements & i18n keys for selection, page size, catcombo, sbooksync
                html = open(os.path.join(UI_DIR, "index.html"), encoding="utf-8").read()
                js = open(os.path.join(UI_DIR, "app.js"), encoding="utf-8").read()
                for need in ('id="selectallcatbtn"', 'id="bookselbanner"', 'id="fperpage"',
                             'id="bulkselectall"', 'id="bulkcatinput"', 'id="bulkcatmenu"',
                             'id="sbooksync"', 'id="sbooksync2"'):
                    if need not in html:
                        raise RuntimeError(f"UI missing {need}")
                ar = js.split("I18N = {", 1)[1].split("en: {", 1)[0]
                en = js.split("en: {", 1)[1]
                for key in ("per_page", "select_all_matching", "select_all_count",
                            "ph_cat_pick", "fix_sbook", "fix_sbook_done"):
                    if f"{key}:" not in ar or f"{key}:" not in en:
                        raise RuntimeError(f"i18n key {key} missing from ar/en")
            finally:
                db_c = ed.conn(write=True)
                try:
                    for i in range(0, len(bulk_ids), 500):
                        ch = bulk_ids[i:i + 500]
                        marks = ",".join("?" * len(ch))
                        db_c.execute(f"DELETE FROM book WHERE book_id IN ({marks})", ch)
                    db_c.execute("DELETE FROM category WHERE category_id IN (?,?)", (test_cat, test_cat2))
                    db_c.commit()
                finally:
                    db_c.close()
            return "s_book ة/ه WordForms, /api/books/ids, chunked bulk (1250), per-page, and catcombo work"
        step("s_book ة/ه fix, category-wide selection, chunked bulk, and category combobox",
             sbook_wordforms_and_bulk_paging)

        def transfer_fast_cache_profiles_reconcile():
            """FastDupIndex scan, cat_order, state tracking, scan cache, profiles, reconcile, and UI parity."""
            tr_mod = ed._transfer_module()
            if tr_mod is None:
                raise RuntimeError("transfer module could not be loaded")
            state_file = tr_mod.transfer_state_path()
            had_state = os.path.isfile(state_file)
            orig_state = open(state_file, "rb").read() if had_state else None
            src1 = tempfile.mkdtemp(dir=tmp, prefix="tr-src1-")
            src2 = tempfile.mkdtemp(dir=tmp, prefix="tr-src2-")
            created_ids = []
            try:
                def _make_v4_lib(root_dir, cats, books, make_index=False):
                    for sub in ("database/store/page", "database/store/title",
                                "database/store/book", "database/store/s_book",
                                "database/book"):
                        os.makedirs(os.path.join(root_dir, sub), exist_ok=True)
                    mpath = os.path.join(root_dir, "database", "master.db")
                    con = sqlite3.connect(mpath)
                    con.execute("CREATE TABLE category (category_id INTEGER PRIMARY KEY, category_name TEXT, category_order INTEGER)")
                    con.execute("CREATE TABLE author (author_id INTEGER PRIMARY KEY, author_name TEXT, death_number INTEGER, death_text TEXT, alpha INTEGER)")
                    con.execute("""CREATE TABLE book (
                        book_id INTEGER PRIMARY KEY, book_name TEXT, book_category INTEGER,
                        book_type INTEGER, book_date INTEGER, authors TEXT, main_author INTEGER,
                        printed INTEGER, group_id INTEGER, hidden INTEGER,
                        major_online INTEGER, minor_online INTEGER, major_ondisk INTEGER, minor_ondisk INTEGER,
                        pdf_links TEXT, pdf_ondisk INTEGER, pdf_online TEXT, cover_ondisk TEXT, cover_online TEXT,
                        meta_data TEXT, parent INTEGER, alpha INTEGER, group_order INTEGER, book_up INTEGER
                    )""")
                    con.execute("CREATE TABLE author_book (author_id INTEGER, book_id INTEGER, PRIMARY KEY (author_id, book_id))")
                    for cid, cname, cord in cats:
                        con.execute("INSERT INTO category VALUES (?,?,?)", (cid, cname, cord))
                    con.execute("INSERT INTO author VALUES (1, 'المؤلف التجريبي', 310, '310', 1)")
                    for bid, bname, cid, has_text, hidden in books:
                        con.execute(
                            "INSERT INTO book VALUES (?,?,?,1,310,'1',1,1,NULL,?,1,0,?,0,NULL,0,NULL,NULL,NULL,'{\"date\":\"01012026\"}',NULL,NULL,NULL,NULL)",
                            (bid, bname, cid, hidden, 1 if has_text else 0),
                        )
                        con.execute("INSERT INTO author_book VALUES (1,?)", (bid,))
                        if has_text:
                            bdir = os.path.join(root_dir, "database", "book", f"{bid % 1000:03d}")
                            os.makedirs(bdir, exist_ok=True)
                            sdb = sqlite3.connect(os.path.join(bdir, f"{bid}.db"))
                            sdb.execute("CREATE TABLE page (id INTEGER PRIMARY KEY, part TEXT, page INTEGER, number INTEGER)")
                            sdb.execute("CREATE TABLE title (id INTEGER PRIMARY KEY, tit TEXT, page INTEGER, parent INTEGER, lvl INTEGER)")
                            sdb.execute("INSERT INTO page VALUES (10, '1', 5, 1)")
                            sdb.execute("INSERT INTO page VALUES (20, '1', 6, 2)")
                            sdb.execute("INSERT INTO title VALUES (1, 'باب البداية', 10, 0, 1)")
                            sdb.execute("INSERT INTO title VALUES (2, 'فصل فرعي', 20, 1, 2)")
                            sdb.commit()
                            sdb.close()
                    con.commit()
                    con.close()
                    if make_index and ed.index_ready():
                        import bok2shamela
                        import fastimport
                        jars = bok2shamela.app_jars(ed.home)
                        client = fastimport.FastLuceneClient(ed.java(), ed.tools, jars,
                                                             os.path.join(root_dir, "database", "store"))
                        try:
                            for bid, bname, _cid, has_text, _hid in books:
                                if not has_text:
                                    continue
                                payload = fastimport.pack_exported_book(
                                    bid, 310, 1, 0, 0, 0, False, bname, "المؤلف التجريبي",
                                    "بطاقة الكتاب المصدر " + bname, "",
                                    [(10, "نص الصفحة الأولى من " + bname, "حاشية أولى", ""),
                                     (20, "نص الصفحة الثانية", "", "تعليق")],
                                    [(1, 10, "-", "باب البداية"), (2, 20, "1", "فصل فرعي")],
                                )
                                client.send_book(payload)
                                client.wait_one()
                            client.commit()
                        finally:
                            client.close()

                _make_v4_lib(
                    src1,
                    [(20, "الفقه وأصوله", 1), (10, "الحديث الشريف", 2)],
                    [
                        (101, "الرسالة في الأصول - ط الحلبي", 20, True, 1),
                        (102, "صحيح السنن المنقولة", 10, True, 0),
                        (103, "كتاب مفقود النص", 10, False, 0),
                    ],
                    make_index=ed.index_ready(),
                )
                _make_v4_lib(
                    src2,
                    [(10, "التفسير", 1)],
                    [(101, "كتاب من مكتبة ثانية", 10, True, 0)],
                    make_index=False,
                )

                # 1) Scan src1 -> FastDupIndex + cat_order check
                scan1 = tr_mod.scan(src1, ed.home)
                if not scan1.get("ok") or [c["old_id"] for c in scan1.get("cat_order") or []] != [20, 10]:
                    raise RuntimeError(f"unexpected scan cat_order: {scan1.get('cat_order')}")
                kinds1 = {b["id"]: b["kind"] for b in scan1["books"]}
                if kinds1.get(101) != "new" or kinds1.get(103) != "notext":
                    raise RuntimeError(f"unexpected scan kinds: {kinds1}")

                # 2) Scan cache + profiles + reconcile
                sig1 = ed.transfer_scan_signature(src1)
                ed.transfer_scan_cache_put(sig1, scan1)
                got_cache, _at = ed.transfer_scan_cache_get(src1)
                if not got_cache or len(got_cache.get("books") or []) != 3:
                    raise RuntimeError("transfer_scan_cache_get failed on warm cache")
                ed.tr_profile_save("مكتبة_اختبار", src1, scan1)
                profs = ed.tr_profiles()
                if not any(p["name"] == "مكتبة_اختبار" for p in profs.get("profiles") or []):
                    raise RuntimeError(f"tr_profile_save/list missing profile: {profs}")
                loaded_p = ed.tr_profile_load("مكتبة_اختبار")
                if not loaded_p.get("ok") or len((loaded_p.get("result") or {}).get("books") or []) != 3:
                    raise RuntimeError("tr_profile_load failed")
                ed.tr_profile_delete("مكتبة_اختبار")

                # 3) Run FastExportClient + FastLuceneClient + FastCatalogueWriter transfer (when Java ready)
                if ed.index_ready():
                    toolkit = tr_mod.load_importer(ed.tools)
                    target_cat_id = str(cat)  # test numeric category ID passed as string!
                    code = tr_mod.run(
                        toolkit, src1, ed.home, [101, 102],
                        category_name=target_cat_id, keep_hidden=True,
                        on_duplicate="skip",
                    )
                    if code != 0:
                        raise RuntimeError(f"fast transfer.run exited with {code}")
                    db_chk = ed.conn()
                    try:
                        for btitle, exp_hid in (("الرسالة في الأصول - ط الحلبي", 1),
                                                ("صحيح السنن المنقولة", 0)):
                            row = db_chk.execute(
                                "SELECT book_id, book_category, hidden FROM book WHERE book_name=?",
                                (btitle,),
                            ).fetchone()
                            if not row:
                                raise RuntimeError(f"transferred book missing in master.db: {btitle}")
                            created_ids.append(int(row[0]))
                            if int(row[1]) != int(cat):
                                raise RuntimeError(f"numeric --category {cat} created/used wrong cat {row[1]}")
                            if int(row[2]) != exp_hid:
                                raise RuntimeError(f"hidden flag mismatch for {btitle}: got {row[2]}, want {exp_hid}")
                    finally:
                        db_chk.close()
                    # Check structure and betaka survived transfer
                    sdb_new = sqlite3.connect(ed.structure_path(created_ids[0]))
                    try:
                        pg5 = sdb_new.execute("SELECT part, page FROM page WHERE id=1").fetchone()
                        sub_c = sdb_new.execute("SELECT COUNT(*) FROM title WHERE parent<>0").fetchone()[0]
                        if pg5 != ("1", 5) or sub_c != 1:
                            raise RuntimeError(f"structure metadata lost during transfer: pg={pg5}, sub={sub_c}")
                    finally:
                        sdb_new.close()
                    bk_view = ed.book(created_ids[0])
                    if "بطاقة الكتاب المصدر" not in (bk_view.get("betaka") or ""):
                        raise RuntimeError(f"betaka lost during transfer: {bk_view.get('betaka')!r}")
                    # Verify transfer-state isolation across src1 vs src2 and reconcile after delete
                    scan_after = tr_mod.scan(src1, ed.home)
                    if next(b["kind"] for b in scan_after["books"] if b["id"] == 101) != "dup_state":
                        raise RuntimeError("transferred book 101 did not become dup_state in scan")
                    scan_s2 = tr_mod.scan(src2, ed.home)
                    if next(b["kind"] for b in scan_s2["books"] if b["id"] == 101) != "new":
                        raise RuntimeError("transfer-state leaked from src1 into src2")
                    # Reconcile when book deleted -> dup_state clears back to new
                    ed.delete_books(created_ids)
                    created_ids.clear()
                    rec = ed.transfer_reconcile(scan_after, check_all=True)
                    if next(b["kind"] for b in rec["books"] if b["id"] == 101) != "new":
                        raise RuntimeError("transfer_reconcile did not clear dup_state after delete")

                # 4) Verify upgraded UI controls & i18n keys
                html = open(os.path.join(UI_DIR, "index.html"), encoding="utf-8").read()
                js = open(os.path.join(UI_DIR, "app.js"), encoding="utf-8").read()
                for need in ('id="trrescanbtn"', 'id="trcached"', 'id="trprofilelist"',
                             'id="ptrforce"', 'id="ptredit"', 'id="ptrstate"',
                             'id="trcatsort"', 'id="trbar3"', 'id="trreportbtn"', 'id="trreport"'):
                    if need not in html:
                        raise RuntimeError(f"tab-transfer UI missing {need}")
                ar = js.split("I18N = {", 1)[1].split("en: {", 1)[0]
                en = js.split("en: {", 1)[1]
                for key in ("tr_pol_force", "tr_pol_edit", "tr_pol_state",
                            "tr_k_state", "tr_tab_new", "tr_cat_sort_source"):
                    if f"{key}:" not in ar or f"{key}:" not in en:
                        raise RuntimeError(f"i18n key {key} missing from ar/en")
            finally:
                if created_ids:
                    try:
                        ed.delete_books(created_ids)
                    except Exception:
                        pass
                if had_state and orig_state is not None:
                    with open(state_file, "wb") as fh:
                        fh.write(orig_state)
                elif os.path.isfile(state_file):
                    try:
                        os.remove(state_file)
                    except OSError:
                        pass
            return "FastDupIndex scan, export-daemon transfer, cache, profiles, reconcile, and UI parity pass"
        step("fast v4 transfer pipeline, cache, profiles, state reconcile, and UI parity",
             transfer_fast_cache_profiles_reconcile)

        print()
        if failures:
            print(f"RESULT: {len(failures)} step(s) failed: {', '.join(failures)}")
            print("That is a defect in the editor, not in your library. Send this output.")
            print(f"The test copy is kept for inspection: {tmp}")
            return 1
        print("RESULT: every write path works on a copy of your library.")
        print("If the interface still complains, start with ./run.sh --verbose and send editor.log")
        return 0
    finally:
        if not failures:
            shutil.rmtree(tmp, ignore_errors=True)


def run_fix_dates(app_home, dry=False):
    """Repair meta_data dates the Shamela cannot render (DDMMYYYY, month 01..12)."""
    home = os.path.abspath(os.path.expanduser(app_home))
    master = os.path.join(home, "database", "master.db")
    if not os.path.isfile(master):
        print(f"error: {master} not found")
        return 1
    editor = Editor(home, backups=True)
    db = sqlite3.connect(master, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    rows = db.execute("SELECT book_id, book_name, meta_data FROM book "
                      "WHERE meta_data IS NOT NULL AND meta_data <> ''").fetchall()
    fixes, broken = [], []
    for row in rows:
        problem = meta_problem(row["meta_data"])
        if not problem:
            continue
        kind, message = problem
        if kind == "json":
            broken.append((row["book_id"], message))
            continue
        try:
            meta = json.loads(row["meta_data"])
        except Exception:                                       # noqa: BLE001
            broken.append((row["book_id"], "unreadable meta_data"))
            continue
        stamp = str(meta.get("date", ""))
        new = repair_date(stamp)
        if new and new != stamp:
            fixes.append((row["book_id"], row["book_name"], stamp, new))
    if not fixes and not broken:
        print("nothing to repair — every meta_data date is already DDMMYYYY.")
        return 0
    for book_id, name, old, new in fixes:
        print(f"  book {book_id}: date {old} -> {new}   ({name[:50]})")
    for book_id, why in broken:
        print(f"  book {book_id}: cannot be repaired automatically — {why}")
    if dry:
        print(f"\n(dry run) {len(fixes)} date(s) would be repaired, {len(broken)} need you.")
        return 0
    if fixes:
        backup = editor.backup("fix-dates")
        print(f"\nbackup: {backup}")
        db.execute("BEGIN IMMEDIATE")
        for book_id, _name, _old, new in fixes:
            row = db.execute("SELECT meta_data FROM book WHERE book_id=?",
                             (book_id,)).fetchone()
            meta = json.loads(row["meta_data"])
            meta["date"] = new
            db.execute("UPDATE book SET meta_data=? WHERE book_id=?",
                       (json.dumps(meta, ensure_ascii=False), book_id))
        db.execute("COMMIT")
        log("INFO", f"fix-dates: repaired {len(fixes)} meta_data date(s)")
        print(f"{len(fixes)} date(s) repaired — restart the Shamela.")
    if broken:
        print(f"{len(broken)} book(s) still need a manual meta_data fix (Books tab).")
    db.close()
    return 0


# --------------------------------------------------------------------------- #
#  HTTP layer
# --------------------------------------------------------------------------- #
class Handler(SimpleHTTPRequestHandler):
    editor = None
    server_version = "ShamelaEditor/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if VERBOSE:
            log("HTTP", fmt % args)

    # ---------- plumbing ----------
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        raw = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _error(self, code, message, **extra):
        payload = {"ok": False, "error": str(message)}
        payload.update(extra)
        return self._send(code, payload)

    def _fail(self, exc, where):
        """Unexpected failure: give it an id, write the traceback, tell the user the id."""
        error_id = next_error_id()
        log("ERROR", f"{error_id} {where}: {type(exc).__name__}: {exc}")
        log("ERROR", f"{error_id} traceback:\n" + traceback.format_exc())
        return self._error(500, f"{exc}  [error id {error_id} — see editor.log]", error_id=error_id)

    def _json_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            raise ValueError("the request body is not valid JSON")

    def _query(self):
        parsed = urllib.parse.urlparse(self.path)
        return parsed.path, {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}

    # ---------- routes ----------
    def do_GET(self):
        path, query = self._query()
        started = time.time()
        try:
            if path.startswith("/api/"):
                result = self.api_get(path, query)
            else:
                result = self.static(path)
            if VERBOSE:
                log("HTTP", f"GET {path} {self._describe(query)} "
                            f"{time.time() - started:.2f}s")
            return result
        except (BrokenPipeError, ConnectionResetError):
            return None
        except ValueError as exc:
            return self._error(404, exc)
        except Exception as exc:                                # noqa: BLE001
            return self._fail(exc, f"GET {path}")

    def do_POST(self):
        path, query = self._query()
        started = time.time()
        payload = {}
        try:
            if not path.startswith("/api/"):
                return self._error(404, "not found")
            payload = self._json_body()
            result = self.api_post(path, query, payload)
            if VERBOSE:
                log("HTTP", f"POST {path} {self._short(payload)} "
                            f"{time.time() - started:.2f}s")
            return result
        except (BrokenPipeError, ConnectionResetError):
            return None
        except RuntimeError as exc:                      # database locked / java missing
            log("WARN", f"POST {path} refused: {exc} {self._short(payload)}")
            return self._error(409, exc)
        except ValueError as exc:
            log("WARN", f"POST {path} rejected: {exc} {self._short(payload)}")
            return self._error(400, exc)
        except sqlite3.Error as exc:
            error_id = next_error_id()
            log("ERROR", f"{error_id} POST {path} sqlite: {exc} {self._short(payload)}")
            log("ERROR", f"{error_id} traceback:\n" + traceback.format_exc())
            return self._error(500, f"the database refused the change: {exc}  "
                                    f"[error id {error_id} — see editor.log]",
                               error_id=error_id)
        except Exception as exc:                                # noqa: BLE001
            return self._fail(exc, f"POST {path} {self._short(payload)}")

    @staticmethod
    def _short(payload, size=160):
        try:
            text = json.dumps(payload, ensure_ascii=False)
        except Exception:                                       # noqa: BLE001
            text = str(payload)
        return text if len(text) <= size else text[:size] + "…"

    @staticmethod
    def _describe(query):
        return " ".join(f"{k}={v}" for k, v in list(query.items())[:4])

    def static(self, path):
        if path in ("/", "/index.html"):
            target = os.path.join(UI_DIR, "index.html")
        else:
            rel = path.lstrip("/")
            if rel.startswith("ui/"):
                rel = rel[3:]
            target = os.path.join(UI_DIR, os.path.normpath(rel))
        ui_root = os.path.abspath(UI_DIR)
        abs_target = os.path.abspath(target)
        try:
            in_ui = os.path.commonpath([abs_target, ui_root]) == ui_root
        except ValueError:
            in_ui = False
        if not in_ui or not os.path.isfile(abs_target):
            return self._send(404, "not found", "text/plain; charset=utf-8")
        ext = os.path.splitext(abs_target)[1].lower()
        with open(abs_target, "rb") as fh:
            raw = fh.read()
        return self._send(200, raw, MIME.get(ext, "application/octet-stream"))

    def api_get(self, path, query):
        ed = self.editor
        if path == "/api/info":
            if not ed.connected:
                return self._send(200, {"connected": False, "version": VERSION,
                                        "candidates": autodetect_candidates()})
            return self._send(200, ed.info())
        if not ed.connected:                              # everything else needs a library
            return self._send(200, {"connected": False, "version": VERSION,
                                    "candidates": autodetect_candidates()})
        if path == "/api/categories":                    # 4.11.14: ?text=in|out narrows it
            return self._send(200, ed.categories(query))
        if path == "/api/books/ids":
            return self._send(200, ed.book_ids(query))
        if path == "/api/books":
            return self._send(200, ed.books(query))
        if path.startswith("/api/book/"):
            return self._send(200, ed.book(int(path.rsplit("/", 1)[1])))
        if path == "/api/authors":
            return self._send(200, ed.authors(query))
        if path.startswith("/api/author/"):
            parts = [p for p in path[len("/api/author/"):].split("/") if p]
            if len(parts) == 1 and parts[0].isdigit():
                return self._send(200, ed.author_detail(int(parts[0])))
            if len(parts) == 2 and parts[0].isdigit() and parts[1] == "card":
                return self._send(200, ed.author_card_read(int(parts[0])))
            return self._error(404, "unknown endpoint " + path)
        if path == "/api/order":
            return self._send(200, ed.order_state(query.get("cat")))
        if path == "/api/backups":
            return self._send(200, {"backups": ed.backups(), "enabled": ed.use_backups})
        if path == "/api/integrity":
            return self._send(200, ed.integrity())
        if path == "/api/olddb/job":
            return self._send(200, ed.olddb_job(query.get("id") or ""))
        if path == "/api/olddb/profiles":
            return self._send(200, ed.profiles())
        if path == "/api/olddb/profile":
            return self._send(200, ed.profile_load(query.get("name") or ""))
        if path == "/api/olddb/reports":
            return self._send(200, ed.reports())
        if path == "/api/olddb/report":
            return self._send(200, ed.report_text(query.get("name") or ""))
        if path == "/api/transfer/profiles":
            return self._send(200, ed.tr_profiles())
        if path == "/api/transfer/profile":
            return self._send(200, ed.tr_profile_load(query.get("name") or ""))
        if path == "/api/log":
            return self._send(200, {"path": LOG_PATH,
                                    "lines": tail_log(LOG_PATH,
                                                      int(query.get("lines") or 60),
                                                      only_errors=query.get("errors") == "1")})
        return self._error(404, "unknown endpoint " + path)

    def api_post(self, path, query, payload):
        ed = self.editor
        if path == "/api/connect":
            home = ed.connect(payload.get("app_home") or payload.get("path") or "")
            return self._send(200, {"ok": True, "app_home": home, "info": ed.info()})
        if not ed.connected:
            return self._error(400, "no library connected yet — open the connect screen")
        dry = query.get("dry") == "1" or payload.get("dry") is True

        if path in ("/api/category", "/api/categories/save"):
            result, changed = ed.category_save(payload)
            return self._send(200, {"ok": True, "result": result,
                                    "backup": self._maybe_backup(changed, "category")})
        if path == "/api/book":
            result, changed = ed.book_save(payload)
            return self._send(200, {"ok": True, "result": result,
                                    "backup": self._maybe_backup(changed, "book-edit"),
                                    "index": self._maybe_index(changed, payload)})
        if path == "/api/book/betaka":
            if not ed.index_ready():
                return self._error(400, "java 21 or the V1 tools were not found — "
                                        "the book card lives in the search index")
            result = ed.betaka_save(payload.get("id"), payload.get("text") or "")
            return self._send(200, {"ok": True, "result": result,
                                    "backup": self._maybe_backup([], "betaka")})
        if path == "/api/import/scan":
            return self._send(200, {"ok": True, "result": ed.import_scan(payload.get("paths"))})
        if path == "/api/import/upload":
            info = ed.import_receive(payload.get("name"), payload.get("data") or "")
            return self._send(200, {"ok": True, "result": info})
        if path == "/api/import/inspect":
            return self._send(200, {"ok": True,
                                    "result": ed.import_inspect(payload.get("files") or [], payload)})
        if path == "/api/import/run":
            files = payload.get("files") or []
            if not files:
                return self._error(400, "no file to import")
            ed.import_can_write()
            backup = self._maybe_backup([1], "text-import")
            result = ed.import_run(files, payload)
            return self._send(200, {"ok": True, "result": result, "backup": backup})
        if path == "/api/import/start":
            files = payload.get("files") or []
            if not files:
                return self._error(400, "no file to import")
            ed.import_can_write()
            backup = self._maybe_backup([1], "text-import")
            job = ed.import_start(files, payload)
            return self._send(200, {"ok": True, "job": job, "backup": backup})
        if path == "/api/import/cancel":
            return self._send(200, ed.import_cancel(payload.get("id") or ""))
        if path == "/api/transfer/scan":
            force = bool(payload.get("force"))
            cache_only = bool(payload.get("cache_only"))
            limit = int(payload.get("limit") or 0)
            if not force and not limit:
                try:
                    cached, when = ed.transfer_scan_cache_get(payload.get("from"))
                except Exception as exc:                          # noqa: BLE001
                    cached, when = None, None
                    log("WARN", f"the saved transfer scan could not be read: {exc}")
                if cached:
                    cached = dict(cached)
                    cached["cached"] = True
                    cached["cached_at"] = when
                    return self._send(200, {"ok": True, "cached": True, "at": when,
                                            "job": None, "result": cached})
            if cache_only:
                return self._send(200, {"ok": True, "cached": False, "job": None})
            return self._send(200, {"ok": True, "cached": False,
                                    "job": ed.transfer_scan_start(payload)})
        if path == "/api/transfer/reconcile":
            return self._send(200, {"ok": True, "result": ed.transfer_reconcile(
                payload.get("data"), check_all=bool(payload.get("check_all", True)))})
        if path == "/api/transfer/profile":
            action = (payload.get("action") or "save").strip()
            if action == "save":
                return self._send(200, {"ok": True, "result": ed.tr_profile_save(
                    payload.get("name"), payload.get("from") or payload.get("path") or "",
                    payload.get("data"))})
            if action == "delete":
                return self._send(200, {"ok": True, "result": ed.tr_profile_delete(
                    payload.get("name"))})
            if action == "load":
                return self._send(200, ed.tr_profile_load(payload.get("name") or ""))
            return self._error(400, f"unknown transfer profile action {action}")
        if path == "/api/transfer/run":
            problems = ed.transfer_ready()
            if problems:
                raise RuntimeError("the transfer screen cannot run yet: " + "; ".join(problems))
            ed.transfer_args(payload, "run")
            backup = self._maybe_backup([1], "transfer")
            return self._send(200, {"ok": True, "job": ed.transfer_run_start(payload),
                                    "backup": backup})
        if path == "/api/transfer/cancel":
            return self._send(200, ed.transfer_cancel(payload.get("id") or ""))
        if path == "/api/olddb/scan":
            # 4.11.11: the same library is answered from the index kept last time. force=true
            # («إعادة الفحص») reads it again; cache_only=true never reads anything.
            force = bool(payload.get("force"))
            cache_only = bool(payload.get("cache_only"))
            limit = int(payload.get("limit") or 0)
            if not force and not limit:
                try:
                    cached, when = ed.old_scan_cache_get(payload.get("path"))
                except Exception as exc:                          # noqa: BLE001
                    cached, when = None, None
                    log("WARN", f"the saved scan could not be read: {exc}")
                if cached:
                    cached = dict(cached)
                    cached["cached"] = True
                    cached["cached_at"] = when
                    cached["python"] = ed.olddb_python()
                    return self._send(200, {"ok": True, "cached": True, "at": when,
                                            "job": None, "result": cached})
            if cache_only:
                return self._send(200, {"ok": True, "cached": False, "job": None})
            return self._send(200, {"ok": True, "cached": False,
                                    "job": ed.olddb_scan_start(payload)})
        if path == "/api/olddb/run":
            missing = ed.index_missing()
            if missing:
                raise RuntimeError("importing writes into the search index, so it needs java 21 and "
                                   "the tool folder. Still missing: " + "; ".join(missing))
            ed.olddb_command(payload)
            backup = self._maybe_backup([1], "old-library-import")
            job = ed.olddb_start(payload)
            return self._send(200, {"ok": True, "job": job, "backup": backup})
        if path == "/api/olddb/cancel":
            return self._send(200, ed.olddb_cancel(payload.get("id") or ""))
        if path == "/api/olddb/reconcile":
            return self._send(200, {"ok": True, "result": ed.old_reconcile(
                payload.get("data"), check_all=bool(payload.get("check_all", True)))})
        if path == "/api/olddb/profile":                 # 4.11.12: named scan profiles
            action = (payload.get("action") or "save").strip()
            if action == "save":
                return self._send(200, {"ok": True, "result": ed.profile_save(
                    payload.get("name"), payload.get("path") or "", payload.get("data"))})
            if action == "delete":
                return self._send(200, {"ok": True, "result": ed.profile_delete(
                    payload.get("name"))})
            if action == "load":
                return self._send(200, ed.profile_load(payload.get("name") or ""))
            return self._error(400, f"unknown profile action {action}")
        if path == "/api/authors/index-sync":            # 4.11.13: the app's author index
            return self._send(200, {"ok": True, "result": ed.authors_index_sync(
                dry=bool(payload.get("dry")))})
        if path == "/api/authors/repair":                # 4.11.12: authors with alpha NULL
            return self._send(200, {"ok": True, "result": ed.authors_repair(
                dry=bool(payload.get("dry")), mode=payload.get("mode") or "neighbor")})
        if path == "/api/library/nuke":                  # 4.11.12: empty library, from zero
            result = ed.library_nuke(confirm=payload.get("confirm") or "",
                                     keep_category=payload.get("keep_category") or "",
                                     rebuild_index=bool(payload.get("rebuild_index")))
            return self._send(200, {"ok": True, "result": result})
        if path == "/api/books/merge/preview":
            ids = [int(x) for x in payload.get("ids") or []]
            return self._send(200, {"ok": True, "result": ed.merge_preview(ids)})
        if path == "/api/books/merge":
            ids = [int(x) for x in payload.get("ids") or []]
            if len(ids) < 2:
                return self._error(400, "choose at least two books to merge")
            backup = self._maybe_backup(ids, "merge-books")
            result = ed.merge_books(payload)
            return self._send(200, {"ok": True, "result": result, "backup": backup})
        if path == "/api/books/delete":
            ids = [int(x) for x in payload.get("ids") or []]
            if not ids:
                return self._error(400, "no book selected")
            backup = self._maybe_backup(ids, "delete-book")
            result = ed.delete_books(ids)
            return self._send(200, {"ok": True, "result": result, "backup": backup})
        if path == "/api/books/bulk":
            result, changed = ed.bulk(payload)
            op = payload.get("op")
            return self._send(200, {"ok": True, "result": result,
                                    "backup": self._maybe_backup(changed, "bulk-" + str(op)),
                                    "index": self._maybe_index(
                                        changed, payload,
                                        needed=op in ("rename", "author", "date"))})
        if path == "/api/author":
            result, changed = ed.author_save(payload)
            return self._send(200, {"ok": True, "result": result,
                                    "backup": self._maybe_backup(changed, "author"),
                                    "index": self._maybe_index(
                                        changed, payload,
                                        needed=payload.get("action") == "merge" and bool(changed))})
        if path == "/api/author/move-books":
            result, changed = ed.author_move_books(payload)
            return self._send(200, {"ok": True, "result": result,
                                    "backup": self._maybe_backup(changed, "author-move-books"),
                                    "index": self._maybe_index(changed, payload, needed=True)})
        if path == "/api/author/card":
            result = ed.author_card_save(payload)
            return self._send(200, {"ok": True, "result": result})
        if path == "/api/order/apply":
            result, changed = ed.order_apply(payload)
            return self._send(200, {"ok": True, "result": result,
                                    "backup": None if dry else self._maybe_backup(changed, "order")})
        if path == "/api/order/restore":
            result, changed = ed.order_restore(payload)
            return self._send(200, {"ok": True, "result": result,
                                    "backup": self._maybe_backup(changed or [1], "order-restore")})
        if path == "/api/index/refresh":
            ids = [int(x) for x in payload.get("ids") or []]
            return self._send(200, {"ok": True, "index": ed.index_refresh(ids)})
        if path == "/api/books/sbook-sync":
            ids = payload.get("ids")
            if ids is not None:
                ids = [int(x) for x in ids]
            return self._send(200, {"ok": True, "result": ed.sbook_sync(
                ids=ids, dry=bool(payload.get("dry")))})
        if path == "/api/backup":
            action = payload.get("action")
            if action == "restore":
                return self._send(200, {"ok": True, "result": ed.backup_restore(payload.get("name"))})
            return self._send(200, {"ok": True, "backup": ed.backup("manual")})
        if path == "/api/settings":
            settings = ed.state["settings"]
            for key in ("backup_keep", "auto_index"):
                if key in payload:
                    settings[key] = payload[key] if key != "backup_keep" else int(payload[key])
            save_json(ed.state_path, ed.state)
            return self._send(200, {"ok": True, "settings": settings})
        return self._error(404, "unknown endpoint " + path)

    # ---------- helpers ----------
    def _maybe_backup(self, changed, reason):
        if not changed or not self.editor.use_backups:
            return None
        return self.editor.backup(reason)

    def _maybe_index(self, changed, payload, needed=True):
        ed = self.editor
        if not changed or not needed or not ed.state["settings"].get("auto_index", True):
            return None
        if payload.get("refresh_index") is False:
            return None
        if not ed.index_ready():
            return ed.index_refresh([])          # reuses the reported reasons + logging
        if len(changed) > 5 and os.path.isdir(os.path.join(ed.store_dir, "s_book")):
            try:
                ed.sbook_sync(ids=changed)
            except Exception as exc:                              # noqa: BLE001
                log("WARN", f"fast s_book sync skipped: {exc}")
        return ed.index_refresh(changed[:25] if len(changed) > 25 else changed)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Shamela editor — edit categories, books and authors of the new Shamela.")
    parser.add_argument("--app-home", help="the folder that contains database/master.db")
    parser.add_argument("--tools", help="folder with ShamelaIndex.class and the Lucene jars")
    parser.add_argument("--host", default="127.0.0.1",
                        help="interface to listen on (default 127.0.0.1; use 0.0.0.0 to reach "
                             "it from a phone)")
    parser.add_argument("--port", type=int, default=8765, help="port (default 8765)")
    parser.add_argument("--no-backup", action="store_true",
                        help="do not copy master.db before edits")
    parser.add_argument("--no-open", action="store_true", help="do not open the browser")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="write every request to the terminal and to editor.log")
    parser.add_argument("--log", metavar="FILE", help=f"log file (default {DEFAULT_LOG})")
    parser.add_argument("--diagnose", action="store_true",
                        help="check the library, the program and the tools, then exit")
    parser.add_argument("--selftest", action="store_true",
                        help="try every write on a throw-away copy of the library, then exit")
    parser.add_argument("--fix-dates", action="store_true",
                        help="repair meta_data dates the Shamela cannot render (backup first)")
    parser.add_argument("--dry-run", action="store_true", help="with --fix-dates: only report")
    parser.add_argument("--list-errors", action="store_true",
                        help="print the errors recorded in editor.log and exit")
    parser.add_argument("--version", action="version", version="shamela editor " + VERSION)
    args = parser.parse_args(argv)

    global LOG_PATH, VERBOSE
    if args.log:
        LOG_PATH = os.path.abspath(os.path.expanduser(args.log))
    VERBOSE = bool(args.verbose)
    if VERBOSE:
        os.environ["SHAMELA_EDITOR_VERBOSE"] = "1"

    home = args.app_home
    if not home:
        cfg = load_json(CONFIG_PATH, {})
        home = cfg.get("app_home")
    usable = bool(home and os.path.isfile(os.path.join(home, "database", "master.db")))
    if home and not usable:
        print(f"warning: {home} has no database/master.db")
        home = None

    # ---- commands that do not start the interface ----
    if args.list_errors:
        lines = tail_log(LOG_PATH, 200, only_errors=True)
        print(f"log file: {LOG_PATH}")
        print("\n".join(lines) if lines else "no errors recorded — good")
        return 0
    if args.diagnose:
        return run_diagnose(home, args.tools, args.port, args.host)
    if args.selftest:
        if not usable:
            print("error: --selftest needs the library: pass --app-home "
                  "/the/folder/with/database")
            return 1
        return run_selftest(home, args.tools)
    if args.fix_dates:
        if not usable:
            print("error: --fix-dates needs the library: pass --app-home "
                  "/the/folder/with/database")
            return 1
        return run_fix_dates(home, dry=args.dry_run)

    # ---- the interface ----
    editor = Editor(home, args.tools, backups=not args.no_backup)
    Handler.editor = editor

    print(f"shamela editor {VERSION}")
    if editor.connected:
        print(f"  library : {editor.home}")
        print(f"  database: {editor.master}")
        print(f"  tools   : {editor.tools or 'not found (search-index refresh disabled)'}")
        java = editor.java()
        print(f"  java    : {java or 'not found'}"
              + (f" (version {editor.java_major()}" if java else "")
              + ("  — needs 21+ for index refresh)" if java else ""))
        print(f"  backups : {'on' if editor.use_backups else 'OFF'} -> {editor.backup_dir}")
    else:
        print("  no library connected — pick one in the browser")
    print(f"  log file: {LOG_PATH}")

    class Server(ThreadingHTTPServer):
        daemon_threads = True

    # A copy of an OLDER editor may still be running on the port you asked for —
    # that is exactly how someone ends up staring at the previous interface in
    # the browser. Take the next free port instead of failing, and say so.
    httpd, port = None, args.port
    for attempt in range(0, 12):
        try:
            httpd = Server((args.host, port), Handler)
            break
        except OSError as exc:
            log("WARN", f"{args.host}:{port} busy ({exc})")
            if attempt == 11:
                print(f"\nerror: no free port between {args.port} and {args.port + 11}.")
                print("stop the other copy (Ctrl+C in its terminal) or pass --port N yourself.")
                return 1
            port += 1
    if port != args.port:
        print(f"\n  note: port {args.port} is already taken — most likely an older copy of the")
        print(f"  editor still running. THIS window is version {VERSION} and is on port {port}.")
        print("  Close the old terminal when you can, so you always land on the new one.")

    url = f"http://127.0.0.1:{port}/"
    print(f"  interface: {url}   (Ctrl+C to stop)")
    print(f"  this window is version {VERSION} — the browser shows it in the top-left corner")
    print("  problems? stop this and run:  ./run.sh --diagnose")
    log("INFO", f"editor {VERSION} started on {args.host}:{port} library={editor.home}")

    if not args.no_open:
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:                                       # noqa: BLE001
            pass

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        httpd.server_close()
        log("INFO", "editor stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
