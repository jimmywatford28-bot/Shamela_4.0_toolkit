#!/usr/bin/env python3
"""Move chosen books from another new (v4) Shamela library into this one.  (4.11+)

    transfer.py scan --from B --app-home A --importer TOOLS [--limit N]
    transfer.py run  --from B --app-home A --importer TOOLS --ids 1,2,3 [...]

A book in the new Shamela is three things, and this copies all three:

    database/master.db                 the catalogue row (title, author, category, date)
    database/book/NNN/<id>.db          the structure file (pages, the title tree)
    database/store/                    the text, as Lucene documents (book, page, title, s_book)

So it is not a file copy: the book is exported out of B's index via a persistent read-only
`ShamelaFastIndex export-daemon` JVM, merged with B's structure DB (if present, so part,
printed page numbers, and title hierarchy survive), written into A under a FREE id
(900001+ band), added to A's index via persistent multi-threaded `ShamelaFastIndex daemon`,
and committed cleanly to A's `master.db` via a single WAL `FastCatalogueWriter`.

Nothing is written to B, and B does not even have to be closed: it is only read (A must be
closed, because A's index is written).
"""

import argparse
from collections import deque
import difflib
import json
import os
import re
import shutil
import signal
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time

TRANSFER_STATE_NAME = "transfer-state.json"

_I32_BE = struct.Struct(">i")
_I64_BE = struct.Struct(">q")


# ---------------------------------------------------------------------------
# the importer's helpers — the same chain `merge` / `oldimport` use
# ---------------------------------------------------------------------------


def _ensure_importer_path(folder=None):
    for cand in (folder, os.path.dirname(os.path.abspath(__file__))):
        if cand:
            ap = os.path.abspath(os.path.expanduser(cand))
            if os.path.isdir(ap) and ap not in sys.path:
                sys.path.insert(0, ap)


def load_importer(folder):
    folder = os.path.abspath(os.path.expanduser(folder or ""))
    script = os.path.join(folder, "bok2shamela.py")
    if not os.path.isfile(script):
        raise RuntimeError(f"bok2shamela.py was not found in {folder} — the tool folder that "
                           "holds ShamelaIndex.class is what --importer wants")
    _ensure_importer_path(folder)
    real_stdout, sys.stdout = sys.stdout, sys.stderr          # keep the json channel clean
    try:
        import bok2shamela                                        # noqa: PLC0415
    finally:
        sys.stdout = real_stdout
    need = ("app_paths", "find_lucene", "java_tool", "export_book", "free_book_id",
            "write_structure", "pick_author", "resolve_category", "index_book_meta",
            "insert_catalogue")
    missing = [name for name in need if not hasattr(bok2shamela, name)]
    if missing:
        raise RuntimeError("this bok2shamela.py is too old for the transfer: it has no "
                           + ", ".join(missing) + " — use the latest tools folder")
    return bok2shamela


def _load_fast_modules(folder=None):
    _ensure_importer_path(folder)
    import fast_dup                                             # noqa: PLC0415
    import fastimport                                           # noqa: PLC0415
    return fast_dup, fastimport


# ---------------------------------------------------------------------------
# reading a v4 library
# ---------------------------------------------------------------------------

DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u06D6-\u06ED\u0640]")


def fold(text):
    """Comparable form of a title or a name: no diacritics, no hamza variants."""
    s = (text or "")
    s = DIACRITICS.sub("", s)
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ٱ", "ا"), ("ى", "ي"),
                 ("ة", "ه"), ("ؤ", "و"), ("ئ", "ي")):
        s = s.replace(a, b)
    s = re.sub(r"[^\w\s\u0600-\u06FF]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


PRINTING_STOP = {
    "دار", "مؤسسه", "مكتبه", "شركه", "الطبعه", "طبعه", "نسخه", "الاولي", "الاولى",
    "الثانيه", "الثالثه", "الرابعه", "الخامسه", "الاخيره", "عدد", "الاجزاء", "جزء",
    "الكتاب", "المؤلف", "المحقق", "الناشر", "تحقيق", "تعليق", "شرح", "ومعه", "مع",
    "عن", "مصوره", "ترقيم", "وهو", "ضمن", "ط", "ت", "ن", "ص", "د", "ا",
}


def printing_of(title):
    """«صحيح البخاري - ط السلطانية» -> {السلطانيه}; the bare title -> {}."""
    parts = re.split(r"\s+-\s+", title or "")
    if len(parts) < 2:
        return set()
    out = set()
    for word in fold(" ".join(parts[1:])).split():
        if len(word) >= 3 and word not in PRINTING_STOP and not word.isdigit():
            out.add(word)
    return out


def _opt_int(val, default=0):
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _opt_int_none(val):
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def library_catalogue(home):
    """Every catalogue row and ordered categories of a v4 library, with text availability."""
    home = os.path.abspath(os.path.expanduser(home))
    master = os.path.join(home, "database", "master.db")
    if not os.path.isfile(master):
        raise RuntimeError(f"no database/master.db inside {home} — that is not a Shamela "
                           "library folder")
    book_dir = os.path.join(home, "database", "book")
    on_disk = set()
    if os.path.isdir(book_dir):
        try:
            for folder in os.scandir(book_dir):
                if not folder.is_dir():
                    continue
                for entry in os.scandir(folder.path):
                    if entry.name.endswith(".db") and entry.name[:-3].isdigit():
                        on_disk.add(int(entry.name[:-3]))
        except OSError:
            pass
    db = sqlite3.connect(f"file:{master}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        cats = {}
        cat_orders = {}
        cat_rows = []
        for idx, r in enumerate(db.execute(
                "SELECT category_id, category_name, category_order FROM category")):
            cid = _opt_int(r["category_id"], 0)
            cname = r["category_name"] or ""
            ord_raw = _opt_int_none(r["category_order"])
            order_val = ord_raw if ord_raw is not None else (100000 + idx)
            cats[cid] = cname
            cat_orders[cid] = order_val
            cat_rows.append({"old_id": cid, "name": cname, "order": order_val, "_seq": idx})
        cat_rows.sort(key=lambda c: (c["order"], c["_seq"], c["old_id"]))
        cat_order = [{"old_id": c["old_id"], "name": c["name"], "order": c["order"]}
                     for c in cat_rows]

        rows = []
        for r in db.execute("""
            SELECT b.book_id, b.book_name, b.book_category, b.book_date,
                   b.hidden, b.major_ondisk, b.printed,
                   COALESCE(a.author_name, '') AS aname,
                   COALESCE(a.death_number, 99999) AS adeath,
                   COALESCE(a.death_text, '') AS adeath_text
              FROM book b
              LEFT JOIN author a ON a.author_id = b.main_author
        """):
            bid = int(r["book_id"])
            cid = _opt_int(r["book_category"], 0)
            rows.append({
                "id": bid,
                "name": r["book_name"] or "",
                "author": r["aname"] or "",
                "author_death": _opt_int(r["adeath"], 99999),
                "author_death_text": r["adeath_text"] or "",
                "cat": cid,
                "cat_name": cats.get(cid) or "",
                "cat_order": cat_orders.get(cid, 999999),
                "date": _opt_int_none(r["book_date"]),
                "hidden": _opt_int(r["hidden"], 0),
                "printed": _opt_int(r["printed"], 1),
                "text": (bid in on_disk) or _opt_int(r["major_ondisk"], 0) > 0,
            })
    finally:
        db.close()
    return master, rows, cat_order


def library_books(home):
    """Backward-compatible wrapper returning (master, rows)."""
    master, rows, _cat_order = library_catalogue(home)
    return master, rows


def find_existing(reference, title, author, printing, threshold=0.9):
    """Same work as the importer's find_existing_books, on a v4 library."""
    key = fold(title)
    if not key:
        return []
    akey = fold(author)
    out = []
    for row in reference:
        theirs = fold(row["name"])
        if not theirs:
            continue
        compatible = (not akey or not row["author"] or fold(row["author"]) == akey
                      or akey in fold(row["author"]) or fold(row["author"]) in akey)
        same_work = False
        if theirs == key:
            same_work = True
        else:
            short, long_ = (key, theirs) if len(key) <= len(theirs) else (theirs, key)
            ratio = None
            if (abs(len(theirs) - len(key)) <= max(8, len(key) // 3)
                    and (key[:2] == theirs[:2] or key[-2:] == theirs[-2:])):
                ratio = difflib.SequenceMatcher(None, key, theirs).ratio()
            if ratio is not None and ratio >= threshold:
                same_work = True
            elif long_.startswith(short) and (len(long_) == len(short)
                                              or long_[len(short)] == " "):
                same_work = len(short) >= 8 and compatible
            elif len(short) >= 15 and compatible and (
                    long_.find(short) >= 0
                    and (long_.find(short) == 0 or long_[long_.find(short) - 1] == " ")
                    and (long_.find(short) + len(short) == len(long_)
                         or long_[long_.find(short) + len(short)] == " ")):
                same_work = True
        if not same_work or (theirs == key and not compatible):
            continue
        lib_printing = printing_of(row["name"])
        same_edition = True
        if printing and lib_printing:
            same_edition = bool(printing & lib_printing)
        out.append({"id": row["id"], "name": row["name"], "author": row["author"],
                    "text": row["text"], "same_edition": same_edition,
                    "printing": " ".join(sorted(lib_printing))[:80]})
    out.sort(key=lambda m: (not m["same_edition"], not m["text"], m["id"]))
    return out


# ---------------------------------------------------------------------------
# scoped live state — transfer-state.json (parity with old-import-state.json)
# ---------------------------------------------------------------------------


def _state_norm_path(path):
    if not path:
        return ""
    try:
        return os.path.normcase(os.path.abspath(os.path.expanduser(str(path))))
    except Exception:
        return str(path)


def _state_context_key(app_home=None, src=None):
    return f"{_state_norm_path(app_home)}||{_state_norm_path(src)}"


def _state_entry_app_id(info):
    if not isinstance(info, dict):
        return None
    val = info.get("app_id")
    if val is None:
        val = info.get("new_id")
    if val is None:
        val = info.get("id")
    return _opt_int_none(val)


def _state_read_master_books(master_path):
    if not master_path or not os.path.isfile(master_path):
        return None
    try:
        if os.path.getsize(master_path) == 0:
            return None
    except OSError:
        return None
    db = None
    try:
        db = sqlite3.connect(master_path, timeout=15)
        has_book = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='book'"
        ).fetchone()
        if not has_book:
            return None
        return {
            int(bid): (bname or "", _opt_int(maj, 0))
            for bid, bname, maj in db.execute(
                "SELECT book_id, book_name, major_ondisk FROM book"
            )
        }
    except Exception:
        return None
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass


def _state_title_compatible(rec_name, lib_name):
    rn = fold(rec_name)
    ln = fold(lib_name)
    if not rn or not ln:
        return True
    if rn == ln or rn in ln or ln in rn:
        return True
    return difflib.SequenceMatcher(None, rn, ln).ratio() >= 0.55


def _state_entry_matches_scope(info, state_src="", state_home="", src=None, app_home=None):
    if not isinstance(info, dict):
        return False
    want_src = _state_norm_path(src)
    want_home = _state_norm_path(app_home)
    if want_src:
        esrc = _state_norm_path(info.get("src") or info.get("from") or state_src)
        if esrc and esrc != want_src:
            return False
    if want_home:
        ehome = _state_norm_path(info.get("app_home") or state_home)
        if ehome and ehome != want_home:
            return False
    return True


def transfer_state_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), TRANSFER_STATE_NAME)


def transfer_state_load():
    try:
        with open(transfer_state_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {"books": {}, "failed": {}, "skipped": {}}
        data.setdefault("books", {})
        data.setdefault("failed", {})
        data.setdefault("skipped", {})
        return data
    except Exception:
        return {"books": {}, "failed": {}, "skipped": {}}


def transfer_state_save(state):
    path = transfer_state_path()
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def transfer_state_load_for(app_home=None, src=None):
    """Load state scoped to (app_home, src), preserving multi-library contexts cleanly."""
    raw = transfer_state_load()
    contexts = raw.get("contexts")
    if not isinstance(contexts, dict):
        contexts = {}
    state_src = raw.get("src") or raw.get("from") or ""
    state_home = raw.get("app_home") or ""
    key = _state_context_key(app_home, src) if (app_home and src) else ""

    books = {}
    failed = {}
    skipped = {}
    if key and isinstance(contexts.get(key), dict):
        ctx = contexts[key]
        if isinstance(ctx.get("books"), dict):
            books.update(ctx["books"])
        if isinstance(ctx.get("failed"), dict):
            failed.update(ctx["failed"])
        if isinstance(ctx.get("skipped"), dict):
            skipped.update(ctx["skipped"])

    top_same = True
    if src and state_src and _state_norm_path(state_src) != _state_norm_path(src):
        top_same = False
    if app_home and state_home and _state_norm_path(state_home) != _state_norm_path(app_home):
        top_same = False
    for bkey, info in (raw.get("books") or {}).items():
        if _state_entry_matches_scope(info, state_src, state_home, src=src, app_home=app_home):
            if bkey not in books:
                books[bkey] = info
    if top_same:
        for bkey, err in (raw.get("failed") or {}).items():
            failed.setdefault(bkey, err)
        for bkey, sk in (raw.get("skipped") or {}).items():
            skipped.setdefault(bkey, sk)

    out = dict(raw)
    out["books"] = books
    out["failed"] = failed
    out["skipped"] = skipped
    out["contexts"] = dict(contexts)
    if state_src and state_home and key:
        prev_key = _state_context_key(state_home, state_src)
        if prev_key != key and prev_key not in out["contexts"]:
            out["contexts"][prev_key] = {
                "books": dict(raw.get("books") or {}),
                "failed": dict(raw.get("failed") or {}),
                "skipped": dict(raw.get("skipped") or {}),
                "src": state_src,
                "app_home": state_home,
            }
    elif state_src and not state_home and key and _state_norm_path(state_src) != _state_norm_path(src):
        prev_key = _state_context_key(app_home, state_src)
        if prev_key != key and prev_key not in out["contexts"]:
            out["contexts"][prev_key] = {
                "books": dict(raw.get("books") or {}),
                "failed": dict(raw.get("failed") or {}),
                "skipped": dict(raw.get("skipped") or {}),
                "src": state_src,
                "app_home": app_home or "",
            }
    if src:
        out["src"] = src
    if app_home:
        out["app_home"] = app_home
    return out


def transfer_state_save_for(state, app_home=None, src=None):
    data = dict(state)
    if src:
        data["src"] = src
    if app_home:
        data["app_home"] = app_home
    if app_home and src:
        contexts = dict(data.get("contexts") or {})
        key = _state_context_key(app_home, src)
        contexts[key] = {
            "books": dict(data.get("books") or {}),
            "failed": dict(data.get("failed") or {}),
            "skipped": dict(data.get("skipped") or {}),
            "src": src,
            "app_home": app_home,
        }
        data["contexts"] = contexts
    transfer_state_save(data)


def transfer_state_filter_live(books, master_path, app_home=None, src=None, text_ids=None):
    """Filter state['books'] to entries whose transferred book still exists in master.db."""
    master_books = _state_read_master_books(master_path)
    live = {}
    stale = []
    for bkey, info in (books or {}).items():
        if not _state_entry_matches_scope(info, src=src, app_home=app_home):
            stale.append(bkey)
            continue
        rec_id = _state_entry_app_id(info)
        if master_books is not None:
            if rec_id is None or rec_id not in master_books:
                stale.append(bkey)
                continue
            lib_name = master_books[rec_id][0]
            if not _state_title_compatible(info.get("name"), lib_name):
                stale.append(bkey)
                continue
        if text_ids is not None:
            if rec_id is None or rec_id not in text_ids:
                stale.append(bkey)
                continue
        live[bkey] = info
    return live, stale


def transfer_state_prune_app_ids(app_ids, app_home=None):
    """Remove state entries matching `app_ids` (or all for `app_home` if `app_ids is None`)."""
    path = transfer_state_path()
    if not os.path.isfile(path):
        return 0
    state = transfer_state_load()
    want_home = _state_norm_path(app_home)
    state_home = _state_norm_path(state.get("app_home"))
    target_ids = None if app_ids is None else {_opt_int_none(x) for x in app_ids} - {None}
    if target_ids is not None and not target_ids:
        return 0

    removed = 0

    def _prune_map(bmap, ctx_home=""):
        nonlocal removed
        if not isinstance(bmap, dict):
            return
        for k in list(bmap):
            info = bmap.get(k)
            if not isinstance(info, dict):
                continue
            ehome = _state_norm_path(info.get("app_home") or ctx_home)
            if want_home and ehome and ehome != want_home:
                continue
            if target_ids is None:
                if not want_home or ehome == want_home or not ehome:
                    bmap.pop(k, None)
                    removed += 1
            else:
                rid = _state_entry_app_id(info)
                if rid in target_ids:
                    bmap.pop(k, None)
                    removed += 1

    _prune_map(state.get("books"), state_home)
    if target_ids is None and (not want_home or not state_home or state_home == want_home):
        if state.get("failed"):
            state["failed"] = {}
        if state.get("skipped"):
            state["skipped"] = {}
    contexts = state.get("contexts")
    if isinstance(contexts, dict):
        for ctx_key, ctx in contexts.items():
            if not isinstance(ctx, dict):
                continue
            chome = _state_norm_path(ctx.get("app_home") or (ctx_key.split("||", 1)[0] if "||" in ctx_key else ""))
            if want_home and chome and chome != want_home:
                continue
            _prune_map(ctx.get("books"), chome)
            if target_ids is None:
                ctx["failed"] = {}
                ctx["skipped"] = {}
    if removed or target_ids is None:
        transfer_state_save(state)
    return removed


def transfer_state_reconcile_with_master(master_path, app_home=None):
    """Prune any transfer-state entries whose app_id is absent or mismatched in master.db."""
    path = transfer_state_path()
    if not os.path.isfile(path):
        return 0
    master_books = _state_read_master_books(master_path)
    if master_books is None:
        return 0
    state = transfer_state_load()
    want_home = _state_norm_path(app_home)
    state_home = _state_norm_path(state.get("app_home"))
    removed = 0

    def _clean_map(bmap, ctx_home=""):
        nonlocal removed
        if not isinstance(bmap, dict):
            return
        for k in list(bmap):
            info = bmap.get(k)
            if not isinstance(info, dict):
                bmap.pop(k, None)
                removed += 1
                continue
            ehome = _state_norm_path(info.get("app_home") or ctx_home)
            if want_home and ehome and ehome != want_home:
                continue
            rid = _state_entry_app_id(info)
            if rid is None or rid not in master_books or not _state_title_compatible(
                    info.get("name"), master_books[rid][0]):
                bmap.pop(k, None)
                removed += 1

    _clean_map(state.get("books"), state_home)
    contexts = state.get("contexts")
    if isinstance(contexts, dict):
        for ctx_key, ctx in contexts.items():
            if not isinstance(ctx, dict):
                continue
            chome = _state_norm_path(ctx.get("app_home") or (ctx_key.split("||", 1)[0] if "||" in ctx_key else ""))
            if want_home and chome and chome != want_home:
                continue
            _clean_map(ctx.get("books"), chome)
    if removed:
        transfer_state_save(state)
    return removed


# ---------------------------------------------------------------------------
# scan (FastDupIndex + cat_order + transfer-state reconciliation)
# ---------------------------------------------------------------------------


def progress(done, total):
    sys.stderr.write(f"SCAN {done} {total}\n")
    sys.stderr.flush()


def scan(old_home, new_home, limit=0):
    old_home_abs = os.path.abspath(os.path.expanduser(old_home))
    new_home_abs = os.path.abspath(os.path.expanduser(new_home))
    b_master, b_books, b_cat_order = library_catalogue(old_home_abs)
    a_master, a_books, _a_cat_order = library_catalogue(new_home_abs)
    fast_dup, _fastimport = _load_fast_modules()

    text_ids = {b["id"] for b in a_books if b["text"]}
    cache_rows = [
        (b["id"], b["name"], b["author"],
         fast_dup.match_key(b["name"]), fast_dup.match_key(b["author"]))
        for b in a_books
    ]
    dup_idx = fast_dup.FastDupIndex(cache_rows)

    try:
        transfer_state_reconcile_with_master(a_master, app_home=new_home_abs)
    except Exception:
        pass
    state = transfer_state_load_for(new_home_abs, old_home_abs)
    live_books, stale_keys = transfer_state_filter_live(
        state.get("books") or {}, a_master, app_home=new_home_abs, src=old_home_abs,
        text_ids=text_ids,
    )
    if stale_keys:
        state["books"] = live_books
        try:
            transfer_state_save_for(state, new_home_abs, old_home_abs)
        except Exception:
            pass
    failed_map = state.get("failed") if isinstance(state.get("failed"), dict) else {}

    b_sorted = sorted(b_books, key=lambda r: (r["cat_order"], r["cat"], r["id"]))
    books = []
    counts = {
        "from": len(b_sorted),
        "with_text": 0,
        "new": 0,
        "dup_library": 0,
        "dup_edition": 0,
        "dup_state": 0,
        "notext": 0,
        "already_in_a": len(a_books),
        "text_in_a": len(text_ids),
    }
    total = len(b_sorted)
    progress(0, total)
    for index, row in enumerate(b_sorted, 1):
        if index % 250 == 0:
            progress(index, total)
        printing = fast_dup.edition_from_title(row["name"])
        printing_str = " ".join(sorted(printing))[:80]
        base = {
            "id": row["id"],
            "name": row["name"],
            "author": row["author"],
            "cat": row["cat"],
            "cat_name": row["cat_name"],
            "cat_order": row["cat_order"],
            "printing": printing_str,
        }
        if not row["text"]:
            counts["notext"] += 1
            books.append({**base, "text": False, "kind": "notext", "existing": []})
            if limit and len(books) >= limit:
                break
            continue

        counts["with_text"] += 1
        bid_key = str(row["id"])
        already = live_books.get(bid_key)
        if already:
            rec_id = _state_entry_app_id(already)
            counts["dup_state"] += 1
            books.append({
                **base,
                "text": True,
                "kind": "dup_state",
                "notext_row": False,
                "existing": [{
                    "id": rec_id,
                    "name": already.get("name") or "",
                    "author": already.get("author") or "",
                    "text": True,
                    "same_edition": True,
                    "reason": "state",
                }],
            })
            if limit and len(books) >= limit:
                break
            continue

        matches = dup_idx.find(row["name"], row["author"], printing)
        real = [m for m in matches if m["id"] in text_ids]
        bare = [m for m in matches if m["id"] not in text_ids]
        same = [m for m in real if m["same_edition"]]
        other = [m for m in real if not m["same_edition"]]
        if same:
            kind, existing = "dup_library", same[:3]
        elif other:
            kind, existing = "dup_edition", other[:3]
        else:
            kind, existing = "new", bare[:3]
        counts[kind] += 1
        entry = {
            **base,
            "text": True,
            "kind": kind,
            "notext_row": bool(bare) and not real,
            "existing": [{
                "id": m["id"],
                "name": m["name"],
                "author": m["author"],
                "text": m["id"] in text_ids,
                "same_edition": bool(m.get("same_edition")),
                "printing": " ".join(sorted(m.get("edition") or ()))[:80],
            } for m in existing],
        }
        if bid_key in failed_map:
            entry["prev_error"] = str(failed_map[bid_key])
        books.append(entry)
        if limit and len(books) >= limit:
            break
    progress(total, total)

    cat_summary = []
    seen = {}
    for row in books:
        if row["text"] and row["kind"] == "new":
            seen[row["cat_name"] or "—"] = seen.get(row["cat_name"] or "—", 0) + 1
    for name, n in sorted(seen.items(), key=lambda kv: -kv[1])[:12]:
        cat_summary.append({"name": name, "books": n})

    return {
        "ok": True,
        "from": old_home_abs,
        "to": new_home_abs,
        "from_master": b_master,
        "to_master": a_master,
        "counts": counts,
        "cat_order": b_cat_order,
        "categories": cat_summary,
        "books": books,
    }


# ---------------------------------------------------------------------------
# FastExportClient — persistent read-only Lucene export from B's store/
# ---------------------------------------------------------------------------


def _read_exact(stream, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            raise EOFError("unexpected EOF from export-daemon")
        buf.extend(chunk)
    return bytes(buf)


def _read_str(stream):
    length = _I32_BE.unpack(_read_exact(stream, 4))[0]
    if length < 0:
        return None
    if length == 0:
        return ""
    return _read_exact(stream, length).decode("utf-8", "replace")


class FastExportClient:
    """Persistent `ShamelaFastIndex export-daemon` client reading B's Lucene store."""

    def __init__(self, java_exe, tools_dir, jars, store_dir, java_opts="", ram_mb=256):
        classpath = os.pathsep.join([tools_dir] + jars)
        opts = java_opts.split() if isinstance(java_opts, str) and java_opts.strip() else []
        if not any(o.startswith("-Xmx") for o in opts):
            opts.append(f"-Xmx{max(1024, int(ram_mb) * 2)}m")
        if not any(o.startswith("-Dfile.encoding") for o in opts):
            opts.append("-Dfile.encoding=UTF-8")
        if not any(o.startswith("-Dstdout.encoding") for o in opts):
            opts.append("-Dstdout.encoding=UTF-8")
        if not any(o.startswith("-Dstderr.encoding") for o in opts):
            opts.append("-Dstderr.encoding=UTF-8")

        cmd = [java_exe] + opts + [
            "-cp", classpath, "ShamelaFastIndex", "export-daemon", store_dir,
        ]
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        self._closed = False
        try:
            magic = _read_exact(self.proc.stdout, 4)
        except Exception as exc:
            err = ""
            try:
                err = (self.proc.stderr.read() or b"").decode("utf-8", "replace")
            except Exception:
                pass
            self.abort()
            raise RuntimeError(
                f"ShamelaFastIndex export-daemon failed to start ({exc})\n{err[:600]}"
            )
        if magic != b"EXPD":
            self.abort()
            raise RuntimeError(f"unexpected handshake from export-daemon: {magic!r}")

    def export_book(self, book_id):
        if self._closed or self.proc.poll() is not None:
            raise RuntimeError("export-daemon is not running")
        self.proc.stdin.write(f"{int(book_id)}\n".encode("ascii"))
        self.proc.stdin.flush()
        status = _read_exact(self.proc.stdout, 1)[0]
        if status == 0:
            raise EOFError("export-daemon stopped")
        betaka = _read_str(self.proc.stdout) or ""
        hint = _read_str(self.proc.stdout) or ""
        n_pages = _I32_BE.unpack(_read_exact(self.proc.stdout, 4))[0]
        pages = []
        for _ in range(n_pages):
            ord_id = _I32_BE.unpack(_read_exact(self.proc.stdout, 4))[0]
            body = _read_str(self.proc.stdout) or ""
            foot = _read_str(self.proc.stdout) or ""
            comment = _read_str(self.proc.stdout) or ""
            pages.append((ord_id, body, foot, comment))
        n_titles = _I32_BE.unpack(_read_exact(self.proc.stdout, 4))[0]
        titles = []
        for _ in range(n_titles):
            ord_id = _I32_BE.unpack(_read_exact(self.proc.stdout, 4))[0]
            page_ord = _I64_BE.unpack(_read_exact(self.proc.stdout, 8))[0]
            tbody = _read_str(self.proc.stdout) or ""
            titles.append((ord_id, page_ord, tbody))
        return betaka, hint, pages, titles

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            if self.proc.poll() is None:
                self.proc.stdin.write(b"QUIT\n")
                self.proc.stdin.flush()
                self.proc.stdin.close()
                self.proc.wait(timeout=10)
        except Exception:
            self.abort()

    def abort(self):
        self._closed = True
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass
        try:
            if self.proc.poll() is None:
                self.proc.terminate()
                self.proc.wait(timeout=3)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# structure merge + payload builders
# ---------------------------------------------------------------------------


def _read_b_structure(book_dir, book_id):
    """Best-effort read of part/page/number and title parents from B's structure DB."""
    if not book_dir:
        return {}, {}
    db_path = os.path.join(book_dir, f"{int(book_id) % 1000:03d}", f"{int(book_id)}.db")
    if not os.path.isfile(db_path):
        return {}, {}
    page_meta = {}
    title_meta = {}
    con = None
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        for r in con.execute("SELECT id, part, page, number FROM page"):
            page_meta[int(r[0])] = (r[1], r[2], r[3])
        for r in con.execute("SELECT id, page, parent FROM title"):
            title_meta[int(r[0])] = (r[1], r[2])
    except Exception:
        pass
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass
    return page_meta, title_meta


def build_payload(pages, titles, new_id, date):
    """Legacy TSV payload builder kept intact for compatibility."""
    payload = [f"BOOK\t{new_id}\t{date}\t0\t0\t0\t0"]
    structure_pages, structure_titles = [], []
    remap, cursor = {}, 0
    for row in sorted(pages, key=lambda r: _opt_int(r[1])):
        cursor += 1
        remap[_opt_int(row[1])] = cursor
        payload.append(f"PAGE\t{cursor}\t{row[2]}\t{row[3]}\t{row[4]}")
        structure_pages.append({"id": cursor, "part": None, "page": cursor, "hno": cursor})
    new_title_ids, pending, t_cursor = {}, [], 0
    for row in sorted(titles, key=lambda r: (_opt_int(r[2]), _opt_int(r[1]))):
        t_cursor += 1
        new_title_ids[_opt_int(row[1])] = t_cursor
        anchor = remap.get(_opt_int(row[2]), 1)
        pending.append((t_cursor, anchor, row[3], row[4]))
    for tid, anchor, parent, body in pending:
        parent = 0 if parent in ("-", "", None, "0") else new_title_ids.get(
            _opt_int(parent), 0)
        payload.append(f"TITLE\t{tid}\t{anchor}\t{'-' if parent == 0 else parent}\t{body}")
        structure_titles.append({"id": tid, "page": anchor, "sub": parent, "lvl": 1, "tit": ""})
    payload.append("END")
    return "\n".join(payload) + "\n", structure_pages, structure_titles


def _prepare_exported_book(raw_pages, raw_titles, page_meta, title_meta):
    """Renumber exported Lucene pages/titles sequentially and preserve B's structure metadata."""
    packed_pages = []
    structure_pages = []
    remap = {}
    cursor = 0
    for ord_id, body, foot, comment in sorted(raw_pages, key=lambda r: int(r[0])):
        cursor += 1
        remap[int(ord_id)] = cursor
        packed_pages.append((cursor, body or None, foot or None, comment or None))
        meta = page_meta.get(int(ord_id))
        if meta:
            part_v, page_v, num_v = meta
            structure_pages.append({
                "id": cursor,
                "part": part_v,
                "page": page_v if page_v is not None else cursor,
                "hno": num_v if num_v is not None else cursor,
            })
        else:
            structure_pages.append({"id": cursor, "part": None, "page": cursor, "hno": cursor})

    packed_titles = []
    structure_titles = []
    new_title_ids = {}
    pending = []
    t_cursor = 0
    for ord_id, page_ord, tbody in sorted(raw_titles, key=lambda r: (int(r[1]), int(r[0]))):
        t_cursor += 1
        oid = int(ord_id)
        new_title_ids[oid] = t_cursor
        tmeta = title_meta.get(oid)
        old_p = _opt_int_none(tmeta[0]) if tmeta else None
        raw_anchor = int(page_ord) if int(page_ord) > 0 else (old_p or 0)
        anchor = remap.get(raw_anchor, 1)
        old_parent = _opt_int(tmeta[1], 0) if tmeta else 0
        pending.append((t_cursor, anchor, old_parent, tbody or ""))

    for tid, anchor, old_parent, tbody in pending:
        parent = new_title_ids.get(old_parent, 0) if old_parent else 0
        p_str = "-" if not parent else str(parent)
        packed_titles.append((tid, anchor, p_str, tbody))
        structure_titles.append({
            "id": tid, "page": anchor, "sub": parent, "lvl": 1, "tit": tbody,
        })

    return packed_pages, packed_titles, structure_pages, structure_titles


# ---------------------------------------------------------------------------
# run — batched export from B, write into A
# ---------------------------------------------------------------------------


def _prepare_transfer_categories(cat_writer, rows, b_cat_order, override_cat):
    if override_cat or not rows:
        return
    needed = {_opt_int(r.get("cat"), 0) for r in rows}
    needed.discard(0)
    if not needed:
        return
    for crow in (b_cat_order or ()):
        cid = _opt_int(crow.get("old_id"), 0)
        if cid in needed and crow.get("name"):
            cat_writer.resolve_category_name(crow["name"])


def run(B, old_home, new_home, ids, category_name=None, keep_hidden=False,
        start_id=None, dry=False, on_duplicate="import", keep_editions=False,
        force=False, threads=None, ram_mb=256, commit_every=200):
    old_home_abs = os.path.abspath(os.path.expanduser(old_home))
    new_home_abs = os.path.abspath(os.path.expanduser(new_home))
    b_paths = B.app_paths(old_home_abs)
    a_paths = B.app_paths(new_home_abs)
    tools_dir = getattr(B, "helper_dir", lambda _p: os.path.dirname(os.path.abspath(__file__)))(a_paths)
    fast_dup, fastimport = _load_fast_modules(tools_dir)

    fastimport.ensure_fast_index_class(
        tools_dir,
        B.find_java(a_paths["home"]),
        B.app_jars(a_paths["home"]),
    )

    _, b_books, b_cat_order = library_catalogue(old_home_abs)
    by_id = {row["id"]: row for row in b_books}
    todo = [i for i in ids if i in by_id]
    missing = [i for i in ids if i not in by_id]
    for i in missing:
        print(f"    note: {i} is not in the source catalogue — ignored")
    if not todo:
        print("nothing to do")
        print("0 transferred, 0 already in the library (skipped), 0 failed")
        return 1

    a_master, a_books, _ = library_catalogue(new_home_abs)
    text_ids = {b["id"] for b in a_books if b["text"]}

    try:
        transfer_state_reconcile_with_master(a_master, app_home=new_home_abs)
    except Exception:
        pass
    state = transfer_state_load_for(new_home_abs, old_home_abs)
    live_books, stale_keys = transfer_state_filter_live(
        state.get("books") or {}, a_master, app_home=new_home_abs, src=old_home_abs,
        text_ids=text_ids,
    )
    if stale_keys:
        state["books"] = live_books
        if not dry:
            transfer_state_save_for(state, new_home_abs, old_home_abs)
        print(f"note: {len(stale_keys)} deleted/missing book(s) cleared from transfer state")

    done_map = {} if dry else state["books"]
    state.setdefault("skipped", {})

    rows = [by_id[i] for i in todo]
    state_skipped = 0
    if not force:
        filtered = [r for r in rows if str(r["id"]) not in done_map]
        state_skipped = len(rows) - len(filtered)
        rows = filtered
    if not rows:
        print(f"nothing to do — all {state_skipped} selected book(s) are already transferred\n"
              f"state file: {transfer_state_path()}")
        print(f"0 transferred, 0 already in the library (skipped), 0 failed, "
              f"{state_skipped} transferred before (skipped)")
        return 0

    dup_idx = fast_dup.FastDupIndex([
        (b["id"], b["name"], b["author"],
         fast_dup.match_key(b["name"]), fast_dup.match_key(b["author"]))
        for b in a_books if b["id"] in text_ids
    ])

    java_exe = B.find_java(a_paths["home"])
    jars = B.app_jars(a_paths["home"])
    java_opts = os.environ.get("SHAMELA_JAVA_OPTS", "")

    exporter = FastExportClient(
        java_exe, tools_dir, jars, b_paths["store"], java_opts=java_opts, ram_mb=ram_mb
    )
    client = None
    cat_writer = None
    uncommitted_targets = []
    uncommitted_books = {}
    in_flight = {}
    since_commit = 0
    writers_prepared = False
    printed_analyzer = False
    ok = fail = skipped_dup = 0
    started = time.time()
    max_in_flight = max(2, (threads or max(1, min(8, os.cpu_count() or 2))) * 2)

    def _ensure_writers():
        nonlocal client, cat_writer, writers_prepared
        if client is None:
            client = fastimport.FastLuceneClient(
                java_exe, tools_dir, jars, a_paths["store"],
                java_opts=java_opts, threads=threads, ram_mb=ram_mb,
            )
        if not writers_prepared:
            writers_prepared = True
            stamp = a_paths["master"] + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
            shutil.copy2(a_paths["master"], stamp)
            print(f"catalogue: master.db backed up to {os.path.basename(stamp)}", flush=True)
        if cat_writer is None:
            cat_writer = fastimport.FastCatalogueWriter(a_paths["master"], dry=False)
            if start_id and start_id > cat_writer._next_book_id:
                cat_writer._next_book_id = int(start_id)
            _prepare_transfer_categories(cat_writer, rows, b_cat_order, category_name)

    def _drain_one():
        nonlocal ok, since_commit, printed_analyzer
        bid_done, _np, _nt = client.wait_one()
        item = in_flight.pop(bid_done)
        (n_i, bid_i, new_id_i, title_i, npages_i, ntitles_i,
         aid_i, cat_i, cname_i, aname_i) = item
        if client.analyzer_note and not printed_analyzer:
            printed_analyzer = True
            print(f"  analyzer -> {client.analyzer_note}", flush=True)
        print(f"[{n_i}/{len(rows)}] book {bid_i} -> {new_id_i}  {title_i}")
        print(f"    {npages_i} pages, {ntitles_i} titles, author «{aname_i}» ({aid_i}), "
              f"category «{cname_i}» ({cat_i})", flush=True)
        bkey = str(bid_i)
        if bkey not in uncommitted_books:
            uncommitted_books[bkey] = state["books"].get(bkey)
        state["books"][bkey] = {
            "app_id": new_id_i,
            "name": title_i,
            "author": aname_i,
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "src": old_home_abs,
            "app_home": new_home_abs,
        }
        state["failed"].pop(bkey, None)
        state["skipped"].pop(bkey, None)
        state["src"] = old_home_abs
        state["app_home"] = new_home_abs
        ok += 1
        since_commit += 1

    def _drain_all():
        while in_flight:
            _drain_one()

    def _checkpoint():
        nonlocal since_commit
        _drain_all()
        if client is not None:
            client.commit()
        if cat_writer is not None:
            cat_writer.commit()
        uncommitted_targets.clear()
        uncommitted_books.clear()
        transfer_state_save_for(state, new_home_abs, old_home_abs)
        since_commit = 0

    try:
        for n, row in enumerate(rows, 1):
            bid = row["id"]
            title = row["name"] or f"book {bid}"
            bkey = str(bid)

            try:
                betaka, hint, raw_pages, raw_titles = exporter.export_book(bid)
            except Exception as exc:
                print(f"[{n}/{len(rows)}] book {bid}: FAILED — {exc}  — {title}", flush=True)
                state["failed"][bkey] = str(exc)
                fail += 1
                continue

            if not raw_pages:
                print(f"[{n}/{len(rows)}] book {bid}: SKIPPED — its text is not in the "
                      f"source index", flush=True)
                state["failed"][bkey] = "its text is not in the source index"
                fail += 1
                continue

            if on_duplicate != "import":
                printing = fast_dup.edition_from_title(title)
                matches = dup_idx.find(title, row["author"], printing)
                same = [m for m in matches if m["same_edition"]]
                other = [m for m in matches if not m["same_edition"]]
                if same:
                    hit = same[0]
                    print(f"[{n}/{len(rows)}] book {bid}: SKIPPED — already in the library "
                          f"as #{hit['id']} «{hit['name']}»", flush=True)
                    state["skipped"][bkey] = {
                        "reason": "same edition",
                        "existing_id": hit["id"],
                        "existing_name": hit["name"],
                    }
                    skipped_dup += 1
                    continue
                if other and not keep_editions:
                    print(f"[{n}/{len(rows)}] book {bid}: SKIPPED — the library has other "
                          f"editions of this work (#{other[0]['id']} «{other[0]['name']}»)",
                          flush=True)
                    state["skipped"][bkey] = {
                        "reason": "other edition",
                        "existing_id": other[0]["id"],
                        "existing_name": other[0]["name"],
                    }
                    skipped_dup += 1
                    continue

            page_meta, title_meta = _read_b_structure(b_paths["book_dir"], bid)
            packed_pages, packed_titles, structure_pages, structure_titles = \
                _prepare_exported_book(raw_pages, raw_titles, page_meta, title_meta)
            date = row["date"] if row["date"] is not None else 99999

            if dry:
                fake_id = (start_id + n - 1) if start_id else (900000 + n)
                print(f"[{n}/{len(rows)}] book {bid} -> {fake_id}  {title}")
                print(f"    [dry] {len(packed_pages)} pages, {len(packed_titles)} titles, "
                      f"author «{row['author']}», category «{row['cat_name']}»", flush=True)
                ok += 1
                continue

            _ensure_writers()
            new_id = cat_writer.next_book_id()
            author_id = cat_writer.pick_author(
                row["author"], row.get("author_death", 99999),
                death_text=row.get("author_death_text") or str(row.get("author_death", 99999)),
            )
            if category_name:
                category = cat_writer.resolve_category_name(category_name)
            else:
                category = cat_writer.resolve_category_name(row["cat_name"] or "عام")

            carrier = type("Carrier", (), {
                "path": None, "book_id": bid, "name": title, "author": row["author"],
                "death": date, "betaka": betaka, "pages": structure_pages,
                "titles": structure_titles, "main": {"HigriD": date},
            })()

            target_path = None
            sent_to_index = False
            try:
                target_path = fastimport.fast_write_structure(
                    a_paths["book_dir"], carrier, new_id
                )
                uncommitted_targets.append(target_path)
                payload = fastimport.pack_exported_book(
                    new_id, date, author_id, 0, 0, 0, False,
                    title, row["author"] or "مؤلف مجهول",
                    betaka, hint, packed_pages, packed_titles,
                )
                client.send_book(payload)
                sent_to_index = True
                hidden_flag = 1 if (keep_hidden and row.get("hidden")) else 0
                cat_writer.insert_book(
                    new_id, title, category, date, author_id,
                    hidden=hidden_flag, printed=row.get("printed", 1),
                )
            except BaseException as exc:
                if target_path and os.path.exists(target_path):
                    try:
                        os.unlink(target_path)
                    except OSError:
                        pass
                if isinstance(exc, Exception):
                    if sent_to_index:
                        try:
                            _drain_all()
                            client.delete_book(new_id)
                        except Exception:
                            pass
                    print(f"[{n}/{len(rows)}] book {bid} -> {new_id}  {title}")
                    print(f"    FAILED — {exc}", flush=True)
                    state["failed"][bkey] = str(exc)
                    fail += 1
                    continue
                raise

            in_flight[new_id] = (
                n, bid, new_id, title, len(packed_pages), len(packed_titles),
                author_id, category, row["cat_name"] or "", row["author"] or "",
            )
            if len(in_flight) >= max_in_flight:
                _drain_one()
                if commit_every and since_commit >= commit_every:
                    _checkpoint()

        if not dry:
            _drain_all()
            if client is not None:
                client.close()
            if cat_writer is not None:
                cat_writer.close(commit=True)
            uncommitted_targets.clear()
            uncommitted_books.clear()
            transfer_state_save_for(state, new_home_abs, old_home_abs)
    except BaseException:
        if cat_writer is not None:
            cat_writer.close(commit=False)
        if client is not None:
            client.abort()
        for tpath in uncommitted_targets:
            try:
                if tpath and os.path.exists(tpath):
                    os.unlink(tpath)
            except OSError:
                pass
        for bkey, prev in uncommitted_books.items():
            if prev is None:
                state["books"].pop(bkey, None)
            else:
                state["books"][bkey] = prev
        if not dry:
            try:
                transfer_state_save_for(state, new_home_abs, old_home_abs)
            except Exception:
                pass
        raise
    finally:
        exporter.close()

    spent = time.time() - started
    print(f"{ok} transferred, {skipped_dup} already in the library (skipped), "
          f"{fail} failed, {state_skipped} transferred before (skipped)  "
          f"({spent / 60:.1f} min)")
    return 0 if not fail else 2


def main(argv=None):
    def _on_term(_signum, _frame):
        raise KeyboardInterrupt("cancelled (SIGTERM)")
    sig = getattr(signal, "SIGTERM", None)
    if sig is not None:
        try:
            signal.signal(sig, _on_term)
        except Exception:                                         # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description="move books between two new Shamela libraries")
    ap.add_argument("cmd", choices=("scan", "run"))
    ap.add_argument("--from", dest="src", required=True, help="the library to take books FROM")
    ap.add_argument("--app-home", required=True, help="the library to put books INTO")
    ap.add_argument("--importer", required=True, help="folder holding bok2shamela.py")
    ap.add_argument("--ids", default="", help="run: the source book ids, 1,5,100-120")
    ap.add_argument("--category", default=None, help="run: put them all in this category (id or name)")
    ap.add_argument("--start-id", type=int, default=None, help="run: first id to try")
    ap.add_argument("--keep-hidden", action="store_true", help="run: keep the source hidden flag")
    ap.add_argument("--on-duplicate", choices=("skip", "import"), default="import",
                    help="run: what to do when the same edition is already in the target")
    ap.add_argument("--keep-editions", action="store_true",
                    help="run: import even if the target has another edition of the same work")
    ap.add_argument("--force", action="store_true",
                    help="run: transfer even if recorded in transfer-state.json")
    ap.add_argument("--threads", type=int, default=None, help="run: Lucene indexer threads")
    ap.add_argument("--ram-mb", type=int, default=256, help="run: Lucene RAM buffer MB")
    ap.add_argument("--commit-every", type=int, default=200,
                    help="run: commit Lucene/SQLite checkpoint every N books")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    try:
        B = load_importer(args.importer)
        if args.cmd == "scan":
            result = scan(args.src, args.app_home, args.limit)
            sys.stdout.write(json.dumps(result, ensure_ascii=False, default=str))
            sys.stdout.flush()
            return 0
        ids = B.parse_id_list(args.ids) if args.ids else []
        if not ids:
            return fail_json("no book is ticked — nothing to transfer")
        return run(
            B, args.src, args.app_home, ids,
            category_name=args.category,
            keep_hidden=args.keep_hidden,
            start_id=args.start_id,
            dry=args.dry_run,
            on_duplicate=args.on_duplicate,
            keep_editions=args.keep_editions,
            force=args.force,
            threads=args.threads,
            ram_mb=args.ram_mb,
            commit_every=args.commit_every,
        )
    except Exception as exc:                                      # noqa: BLE001
        return fail_json(str(exc))


def fail_json(message):
    sys.stdout.write(json.dumps({"ok": False, "error": message}, ensure_ascii=False))
    sys.stdout.flush()
    return 1


if __name__ == "__main__":
    sys.exit(main())
