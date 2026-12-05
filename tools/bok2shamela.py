#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bok2shamela — bring your own .bok books into the new Shamela desktop app
(shamela.ws / "المكتبة الشاملة" version 4+).

WHY THIS IS NEEDED
------------------
In the old Shamela the .bok file *was* the book: a Microsoft-Access database
holding pages, titles and text, opened directly by the program.  The new
version changed the storage completely:

    <app home>/database/master.db                        book + author catalogue (SQLite)
    <app home>/database/book/<id % 1000>/<id>.db         per-book *structure* only
                                                         (page id / part / page / number,
                                                          title tree) — no text at all
    <app home>/database/store/page                       Lucene 10 index: the page TEXT
    <app home>/database/store/title                      Lucene 10 index: the title TEXT
    <app home>/database/store/book, .../s_book, .../author   Lucene indexes for the
                                                         bibliographic ("book info") search

The text of every book now lives in Apache Lucene indexes, and the program
that imports .bok files was removed, which is why the menu entry is gone.
Nothing stops us from writing those three pieces ourselves — this script does
exactly that, using the app's own field layout (reverse-engineered from
engine.py / dbmanager.py in shamela's PyInstaller bundle).

WHAT THIS SCRIPT DOES, PER BOOK
-------------------------------
 1. reads the Access .bok (tables Main, b<bookId>, t<bookId>)
 2. writes database/book/<id%1000>/<id>.db   (page/title structure)
 3. writes the page and title documents into database/store/page|title
    (via the Java helper ShamelaIndex, using the app's own lucene-core jar)
 4. inserts the book + author rows into database/master.db
 5. keeps a timestamped backup of master.db

REQUIREMENTS
------------
  * python3 with `access_parser`   ->  pip install access_parser
  * Java 21+ (the app ships one at  <app>/app/linux/64/jre/bin/java)
  * lucene-core-10.4.0.jar         (the app ships it at <app>/app/lucene/2/)
  * the app must be CLOSED while you run this

USAGE
-----
  python3 bok2shamela.py list   mybooks.bok
  python3 bok2shamela.py install mybooks.bok --app-home /path/to/shamela
  python3 bok2shamela.py install mybooks.bok --app-home . --category 26 --dry-run
  python3 bok2shamela.py remove  --app-home . --id 900001

WHEN THE APP'S SEARCH DOES NOT FIND AN IMPORTED BOOK  (2.0)
-----------------------------------------------------------
  python3 bok2shamela.py searchcheck --id 900001
  python3 bok2shamela.py searchcheck --limit 20

  The reader first asks master.db which books a search may return (author row,
  major_ondisk > 0, hidden in the show set); a book failing any of those is
  listed, opens, reads — and is never found.  searchcheck prints every gate as
  PASS/FAIL, checks the three index documents, and names any category whose
  book_date values are exactly 1..N (a forced arrangement written over the real
  years).  Read-only: it never writes.

IMPORTING A WHOLE OLD SHAMELA LIBRARY (shamela 3.x database)
-----------------------------------------------------------
  python3 bok2shamela.py oldscan   --old /path/to/shamela3.64
  python3 bok2shamela.py oldimport --old /path/to/shamela3.64 --app-home /path/to/new

  That reads Files/main.mdb (book catalogue + categories), Files/special.mdb
  (the author table) and Books/<id%10>/<id>.mdb (the text of each book), and
  builds the same three pieces as `install` does.  See OLD-LIBRARY-IMPORT.md.

Options:
  --book N        only install the book whose BkId is N (default: every book)
  --id N          book id to use (default: first free id from 900001)
  --category N    master.db category id (default 39 = كتب عامة)
  --author "..."  author name override
  --date N        author death year (hijri) override
  --dry-run       do everything except write
"""

import argparse
import base64
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import datetime
import difflib
import json
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types
import unicodedata

_TOOLS_HERE = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_HERE not in sys.path:
    sys.path.insert(0, _TOOLS_HERE)

import fast_dup
import fastimport
import fastjet

ID_BAND_START = 900001          # book ids we hand out never collide with the library
MINE = ID_BAND_START
DEFAULT_CATEGORY = 39           # كتب عامة
PAGE_SPLITTER = "\r_________\r"

# --------------------------------------------------------------------------
# .bok reading
# --------------------------------------------------------------------------


def decode_bok(value):
    """Access stores the Arabic text as cp1256 bytes surfaced as latin-1."""
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("cp1256", "replace")
    if isinstance(value, str):
        for ch in value:
            if ord(ch) > 255:
                return value
    try:
        return value.encode("latin-1", "ignore").decode("cp1256", "ignore")
    except Exception:
        return value


def _opt_int(val):
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            return int(s)
        except ValueError:
            return None
    try:
        return int(val)
    except Exception:
        return None


def _int_or_zero(val):
    iv = _opt_int(val)
    return 0 if iv is None else iv


def renumber_pages(book):
    """Official book structures number pages 1..N; the reader also asks for
    `SELECT * FROM page WHERE id = 1`, so a book whose first id is 2 would open
    on a missing page.  Remap ids (and the title anchors) in place."""
    valid_pages = []
    missing_pages = []
    max_pid = 0
    for p in book.pages:
        pid = _opt_int(p.get("id"))
        if pid is not None:
            p["id"] = pid
            if pid > max_pid:
                max_pid = pid
            valid_pages.append(p)
        elif ((p.get("nass") or "").strip() or p.get("part") not in (None, "")
              or p.get("page") not in (None, "")):
            missing_pages.append(p)
    for p in missing_pages:
        max_pid += 1
        p["id"] = max_pid
        valid_pages.append(p)
    book.pages = valid_pages

    order = sorted(book.pages, key=lambda p: int(p["id"]))
    remap = {int(p["id"]): i + 1 for i, p in enumerate(order)}

    cleaned_titles = []
    for t in book.titles:
        tid = _opt_int(t.get("id"))
        tpage = _opt_int(t.get("page"))
        if tid is None and tpage is None:
            continue
        if tid is None:
            tid = tpage
        t["id"] = tid
        cleaned_titles.append(t)
    book.titles = cleaned_titles

    if all(k == v for k, v in remap.items()):
        return book
    for p in book.pages:
        p["id"] = remap[int(p["id"])]
    for t in book.titles:
        tid = int(t["id"])
        if tid in remap:
            t["id"] = remap[tid]
        tpage = _opt_int(t.get("page"))
        if tpage is not None and tpage in remap:
            t["page"] = remap[tpage]
        sub = _int_or_zero(t.get("sub"))
        t["sub"] = remap.get(sub, 0)
    return book


def normalize_titles(book):
    """The new title table is (id, page, parent): `id` is unique, `page` is the
    page the title sits on, and `parent` is the *id of the title above it*.
    Both old formats key a title by its page anchor and give the parent as an
    anchor too (several titles can share one page), so translate both here."""
    anchored = []
    for t in book.titles:
        tp = _opt_int(t.get("page"))
        ti = _opt_int(t.get("id"))
        anchor = tp if tp not in (None, 0) else ti
        if anchor is None:
            continue
        tie = ti if ti is not None else anchor
        anchored.append((anchor, tie, t))
    anchored.sort(key=lambda item: (item[0], item[1]))
    out, anchor_to_tid = [], {}
    for i, (anchor, _tie, t) in enumerate(anchored, 1):
        out.append({"id": i, "page": anchor, "lvl": t.get("lvl"),
                    "sub": t.get("sub"), "tit": t.get("tit")})
        anchor_to_tid.setdefault(anchor, i)
    stack = {}
    for t in out:
        pa = t["sub"]
        try:
            pa = int(pa) if pa not in (None, "", 0, "0") else 0
        except Exception:
            pa = 0
        try:
            lvl = max(1, int(t["lvl"] or 1))
        except Exception:
            lvl = 1
        parent = anchor_to_tid.get(pa, 0)
        if not parent:
            # both old formats mostly leave the parent blank and encode the
            # tree as a level number: a level-2 title hangs under the last
            # level-1 title seen, and so on.
            parent = stack.get(lvl - 1, 0)
        t["sub"] = parent
        t["lvl"] = lvl
        stack[lvl] = t["id"]
        for deeper in [k for k in list(stack) if k > lvl]:
            del stack[deeper]
    book.titles = out
    return book


class BokBook:
    def __init__(self, path, book_id, main_row, pages, titles):
        self.path = path
        self.book_id = book_id
        self.main = main_row
        self._name = None
        self.pages = pages        # list of dicts: id, part, page, hno, nass
        self.titles = titles      # list of dicts: id, lvl, sub, tit

    @property
    def name(self):
        if self._name is not None:
            return self._name
        return decode_bok(self.main.get("Bk")) or f"book {self.book_id}"

    @name.setter
    def name(self, value):
        self._name = value

    @property
    def betaka(self):
        return decode_bok(self.main.get("Betaka")) or ""

    @property
    def author(self):
        return decode_bok(self.main.get("Auth")) or ""

    @property
    def author_info(self):
        return decode_bok(self.main.get("AuthInf")) or ""

    @property
    def death(self):
        for key in ("HigriD", "AD"):
            v = self.main.get(key)
            if v not in (None, "", 0):
                try:
                    return int(v)
                except Exception:
                    pass
        m = re.search(r"\d{2,4}", self.author or "")
        return int(m.group()) if m else 99999


def read_bok(path):
    return fastimport.fast_read_bok(path, BokBook, renumber_pages, normalize_titles)


# --------------------------------------------------------------------------
# app layout
# --------------------------------------------------------------------------


def autodetect_home():
    """Walk up from the working directory looking for database/master.db."""
    here = os.getcwd()
    for _ in range(6):
        if os.path.isfile(os.path.join(here, "database", "master.db")):
            return here
        nxt = os.path.dirname(here)
        if nxt == here:
            break
        here = nxt
    return None


def app_paths(app_home):
    if not app_home:
        found = autodetect_home()
        if not found:
            sys.exit("error: could not find database/master.db here or in any parent "
                     "folder — pass --app-home /path/to/the/folder/that/has/database")
        app_home = found
        print(f"app home   : {app_home}  (auto-detected)")
    home = os.path.abspath(app_home)
    p = {
        "home": home,
        "database": os.path.join(home, "database"),
        "master": os.path.join(home, "database", "master.db"),
        "book_dir": os.path.join(home, "database", "book"),
        "store": os.path.join(home, "database", "store"),
    }
    if not os.path.isfile(p["master"]):
        sys.exit(f"error: {p['master']} not found — point --app-home at the folder "
                 f"that contains database/master.db")
    return p


def find_java(home):
    env = os.environ.get("SHAMELA_JAVA")
    jhome = os.environ.get("JAVA_HOME")
    exe = "java.exe" if os.name == "nt" else "java"
    cands = [
        env,
        os.path.join(jhome, "bin", exe) if jhome else None,
        os.path.join(home, "app", "linux", "64", "jre", "bin", exe),
        os.path.join(home, "app", "windows", "64", "jre", "bin", exe),
        os.path.join(home, "app", "mac", "64", "jre", "bin", exe),
        os.path.join(home, "jre", "bin", exe),
        shutil.which("java"),
    ]
    for c in cands:
        if c and os.path.isfile(c):
            try:
                out = subprocess.run([c, "-version"], capture_output=True, text=True,
                                     encoding="utf-8", errors="replace")
                ver = (out.stderr or out.stdout or "").split('"')
                if len(ver) > 1 and int(ver[1].split(".")[0]) >= 21:
                    return c
            except Exception:
                pass
    sys.exit("error: Java 21+ not found (Lucene 10 needs it). "
             "Use the app's own runtime or install a JDK 21.")


def jar_dirs(home):
    """Directories that may hold the jars: the script's own folder, a tools/
    folder next to it, and the app's tools folder."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    out = []
    for d in (script_dir, os.path.join(script_dir, "tools"),
              os.path.join(home, "tools")):
        d = os.path.abspath(d)
        if os.path.isdir(d) and d not in out:
            out.append(d)
    return out


def find_lucene(home):
    cands = []
    for root, _dirs, files in os.walk(os.path.join(home, "app")):
        for f in files:
            if re.match(r"lucene-core-.*\.jar$", f):
                cands.append(os.path.join(root, f))
    for d in jar_dirs(home):
        for f in os.listdir(d):
            if re.match(r"lucene-core-.*\.jar$", f):
                cands.append(os.path.join(d, f))
    if not cands:
        sys.exit("error: lucene-core-*.jar not found (looked in <app>/app and next "
                 "to this script)")
    cands.sort(key=lambda p: [int(x) for x in re.findall(r"\d+", os.path.basename(p))[:3]])
    return cands[-1]


def app_jars(home):
    """Every lucene/helper jar the app ships (lucene-core, analysis-common,
    analysis-icu, shamela-misc, AlKhalil ...)."""
    jars = []
    for root, _dirs, files in os.walk(os.path.join(home, "app")):
        for f in files:
            if f.endswith(".jar"):
                jars.append(os.path.join(root, f))
    for d in jar_dirs(home):
        jars += [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".jar")]
    # lucene-core must come before the add-ons on the classpath
    jars.sort(key=lambda p: (0 if "lucene-core" in os.path.basename(p) else 1, p))
    return jars


def helper_dir(paths):
    """Find (or build) the directory holding ShamelaIndex.class."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [script_dir,
                  os.path.join(script_dir, "tools"),
                  os.path.join(paths["home"], "tools"),
                  os.getcwd(),
                  os.path.join(os.getcwd(), "tools")]
    for d in candidates:
        if os.path.isfile(os.path.join(d, "ShamelaIndex.class")):
            return d
    # no compiled class anywhere: try to compile ShamelaIndex.java with javac
    for d in candidates:
        src = os.path.join(d, "ShamelaIndex.java")
        if not os.path.isfile(src):
            continue
        javac = os.path.join(os.path.dirname(find_java(paths["home"])), "javac")
        javac = javac if os.path.isfile(javac) else shutil.which("javac")
        if not javac:
            break
        lucene = find_lucene(paths["home"])
        print(f"compiling  : {src} -> {d}")
        res = subprocess.run([javac, "-cp", lucene, "-d", d, src],
                             capture_output=True, text=True)
        if res.returncode == 0:
            return d
        sys.exit("error: javac failed\n" + (res.stderr or "")[:800])
    sys.exit("error: ShamelaIndex.class not found.\n"
             "       Copy the whole tools/ folder next to bok2shamela.py "
             "(ShamelaIndex.java + ShamelaIndex.class + the jars),\n"
             "       or put bok2shamela.py inside that tools/ folder.")


def java_tool_args(paths, lucene_jar):
    here = helper_dir(paths)
    java = find_java(paths["home"])
    classpath = os.pathsep.join([here] + app_jars(paths["home"]))
    raw_opts = os.environ.get("SHAMELA_JAVA_OPTS", "")
    opts = shlex.split(raw_opts) if raw_opts.strip() else []
    if not any(o.startswith("-Dfile.encoding") for o in opts):
        opts.append("-Dfile.encoding=UTF-8")
    if not any(o.startswith("-Dstdout.encoding") for o in opts):
        opts.append("-Dstdout.encoding=UTF-8")
    if not any(o.startswith("-Dstderr.encoding") for o in opts):
        opts.append("-Dstderr.encoding=UTF-8")
    return [java] + opts + ["-cp", classpath, "ShamelaIndex"]


def java_tool(paths, lucene_jar):
    here = helper_dir(paths)
    java = find_java(paths["home"])
    classpath = os.pathsep.join([here] + app_jars(paths["home"]))
    opts = os.environ.get("SHAMELA_JAVA_OPTS", "")
    return f'"{java}" {opts} -cp "{classpath}" ShamelaIndex'


# --------------------------------------------------------------------------
# writing the pieces
# --------------------------------------------------------------------------


def free_book_id(master, wanted=None, replace=False):
    cur = sqlite3.connect(master)
    try:
        if wanted:
            if cur.execute("SELECT 1 FROM book WHERE book_id=?", (wanted,)).fetchone():
                if not replace:
                    sys.exit(f"error: book id {wanted} already exists in master.db "
                             f"(use --replace to overwrite it)")
                cur.execute("DELETE FROM book WHERE book_id=?", (wanted,))
                cur.execute("DELETE FROM author_book WHERE book_id=?", (wanted,))
                cur.commit()
            return wanted
        row = cur.execute("SELECT MAX(book_id) FROM book WHERE book_id >= ?",
                          (ID_BAND_START,)).fetchone()
        return (row[0] + 1) if row and row[0] else ID_BAND_START
    finally:
        cur.close()


def write_structure(paths, book, new_id, dry=False):
    folder = os.path.join(paths["book_dir"], str(new_id % 1000).zfill(3))
    target = os.path.join(folder, f"{new_id}.db")
    if dry:
        print(f"  [dry] would write {target}")
        return target
    os.makedirs(folder, exist_ok=True)
    if os.path.exists(target):
        os.unlink(target)
    db = sqlite3.connect(target)
    cur = db.cursor()
    cur.execute("CREATE TABLE page (id INTEGER PRIMARY KEY, part TEXT, page INTEGER, "
                "number INTEGER, services TEXT)")
    cur.execute("CREATE INDEX part on page (part)")
    cur.execute("CREATE INDEX page_id on page (page)")
    cur.execute("CREATE INDEX number on page (number)")
    cur.execute("CREATE TABLE title (id INTEGER PRIMARY KEY, page INTEGER, parent INTEGER)")
    cur.execute("CREATE INDEX parent on title (parent)")
    cur.execute("CREATE INDEX correspond on title (page)")
    for p in book.pages:
        cur.execute("INSERT OR REPLACE INTO page (id, part, page, number, services) "
                    "VALUES (?,?,?,?,NULL)",
                    (int(p["id"]), p["part"], _int_or_none(p["page"]),
                     _int_or_none(p["hno"])))
    for t in book.titles:
        parent = _int_or_zero(t.get("sub"))
        tid = int(t["id"])
        tpage = _opt_int(t.get("page"))
        anchor = tpage if tpage not in (None, 0) else tid
        cur.execute("INSERT OR REPLACE INTO title (id, page, parent) VALUES (?,?,?)",
                    (tid, anchor, parent))
    db.commit()
    db.close()
    print(f"  structure  -> {target}  ({len(book.pages)} pages, {len(book.titles)} titles)")
    return target


def _int_or_none(v):
    if v in (None, "", 0, "0"):
        return None
    try:
        return int(v)
    except Exception:
        return None


def split_page(nass):
    """The app's reader splits body/foot on the classic Shamela separator."""
    if not nass:
        return None, None, None
    text = nass
    if "\u8204" in text[:1]:                      # '舄' marker = whole thing is a footnote
        return None, text[1:], None
    if PAGE_SPLITTER in text:
        body, foot = text.split(PAGE_SPLITTER, 1)
        return body, foot, None
    return text, None, None


def write_payload(paths, book, new_id, out_path, author_id, date):
    b64 = lambda s: "-" if s is None else base64.b64encode(
        s.encode("utf-8")).decode("ascii")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(f"BOOK\t{new_id}\t{date}\t{author_id}\t0\t0\t0\n")
        for p in book.pages:
            body, foot, comment = split_page(p["nass"])
            fh.write(f"PAGE\t{int(p['id'])}\t{b64(body)}\t{b64(foot)}\t{b64(comment)}\n")
        for t in book.titles:
            parent = _int_or_zero(t.get("sub"))
            parent_str = "-" if not parent else str(parent)
            tid = int(t["id"])
            tpage = _opt_int(t.get("page"))
            anchor = tpage if tpage not in (None, 0) else tid
            fh.write(f"TITLE\t{tid}\t{anchor}\t{parent_str}\t{b64(t['tit'])}\n")
        fh.write("END\n")
    return out_path


def _run_tool(tool, *tool_args, env=None):
    if isinstance(tool, (list, tuple)):
        return subprocess.run(
            list(tool) + [str(a) for a in tool_args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env,
        )
    parts = " ".join(f'"{a}"' for a in tool_args)
    return subprocess.run(
        f'{tool} {parts}', shell=True, capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=env,
    )


def index_docs(paths, tool, book, new_id, workdir, author_id, date, dry=False):
    payload = write_payload(paths, book, new_id, os.path.join(workdir, "payload.tsv"),
                            author_id, date)
    if dry:
        print("  [dry] would run:", tool, "add", paths["store"], payload)
        return
    res = _run_tool(tool, "add", paths["store"], payload)
    info = [l for l in (res.stderr or "").splitlines() if "[ShamelaIndex]" in l]
    if info:
        print("  analyzer   -> " + info[-1].split("] ", 1)[-1])
    sys.stdout.write("  lucene     -> " + (res.stdout or "").strip() + "\n")
    if res.returncode != 0:
        err = res.stderr or ""
        if "LockObtainFailedException" in err or "lock" in err.lower():
            sys.exit("error: the index is locked — close Shamela completely "
                     "(check for a running 'shamela' process) and try again")
        sys.exit("error: index write failed\n" + err)


def index_book_meta(paths, tool, book, new_id, workdir, author_id, date, dry=False):
    """engine.Importer.addBook(): the `book` and `s_book` documents.

    The reader looks the book up in the `book` index (body_store = the book's
    bibliography) before it opens a tab, so without this document the book is
    listed but never opens."""
    b64 = lambda v: base64.b64encode((v or "").encode("utf-8")).decode("ascii")
    author_names = book.author or "مؤلف مجهول"
    meta = [
        ("id", str(new_id)),
        ("date", str(date)),
        ("author", str(author_id)),
        ("name", book.name),
        ("author_names", author_names),
        ("bibliography", book.betaka),
    ]
    meta_path = os.path.join(workdir, "bookmeta.tsv")
    with open(meta_path, "w", encoding="utf-8") as fh:
        for k, v in meta:
            fh.write(f"{k}\t{b64(v)}\n")
    if dry:
        print("  [dry] would write book/s_book metadata")
        return
    res = _run_tool(tool, "bookdoc", paths["store"], meta_path)
    out = (res.stdout or "").strip()
    if res.returncode == 0:
        print(f"  metadata   -> {out}")
    else:
        print("  metadata   -> FAILED: " + (res.stderr or "").strip()[:300])


def pick_author(master, name, death, dry=False):
    if not name:
        name = "مؤلف مجهول"
    db = sqlite3.connect(master)
    if dry:
        row = db.execute("SELECT author_id FROM author WHERE author_name=?", (name,)).fetchone()
        db.close()
        return row[0] if row else -1
    cur = db.cursor()
    row = cur.execute("SELECT author_id FROM author WHERE author_name=?", (name,)).fetchone()
    if row:
        db.close()
        return row[0]
    new = (cur.execute("SELECT MAX(author_id) FROM author").fetchone()[0] or 0) + 1
    cur.execute("INSERT INTO author (author_id, author_name, death_number, death_text, alpha) "
                "VALUES (?,?,?,?,NULL)", (new, name, death, str(death)))
    db.commit()
    db.close()
    return new


def resolve_category(master, category_id=None, category_name=None, dry=False):
    """Return a category id, creating the category when a name is given and it
    does not exist yet.  The library lists `SELECT category_id, category_name
    FROM category ORDER BY category_order`, so a new row is all it takes."""
    if not category_name:
        return category_id or DEFAULT_CATEGORY
    db = sqlite3.connect(master)
    cur = db.cursor()
    row = cur.execute("SELECT category_id FROM category WHERE category_name = ?",
                      (category_name,)).fetchone()
    if row:
        db.close()
        return row[0]
    new_id = (cur.execute("SELECT MAX(category_id) FROM category").fetchone()[0] or 0) + 1
    order = (cur.execute("SELECT MAX(CAST(category_order AS INTEGER)) FROM category")
             .fetchone()[0] or 0) + 1
    if dry:
        print(f"  [dry] would create category {new_id} '{category_name}' (order {order})")
        db.close()
        return new_id
    cur.execute("INSERT INTO category (category_id, category_name, category_order) "
                "VALUES (?,?,?)", (new_id, category_name, order))
    db.commit()
    db.close()
    print(f"  category   -> new category {new_id} '{category_name}' (order {order})")
    return new_id


def rename_author(master, author_id, name, death=None, dry=False):
    """Point an existing author row at a different name/death year."""
    if dry or not name:
        return
    db = sqlite3.connect(master)
    existing = db.execute("SELECT author_id FROM author WHERE author_name=?",
                          (name,)).fetchone()
    if existing and existing[0] != author_id:
        db.close()
        return existing[0]
    db.execute("UPDATE author SET author_name=?, death_number=?, death_text=? "
               "WHERE author_id=?", (name, death if death else 99999,
                                     "99999" if not death else str(death), author_id))
    db.commit()
    db.close()
    return author_id


def meta_date(when=None):
    """master.db book.meta_data["date"] is DDMMYYYY, not ISO.

    dbmanager.betakaDate() -> textmanager.displayDate() slices it as
    day=date[0:2], month=months[int(date[2:4])-1], year=date[4:], so an ISO
    string puts 26 into the month lookup and raises IndexError the moment the
    book is opened."""
    when = when or datetime.date.today()
    return f"{when.day:02d}{when.month:02d}{when.year:04d}"


def meta_date_ok(value):
    try:
        data = json.loads(value) if isinstance(value, str) else value
        d = data["date"]
        return isinstance(d, str) and len(d) == 8 and d.isdigit() and 1 <= int(d[2:4]) <= 12
    except Exception:
        return False


def insert_catalogue(paths, book, new_id, author_id, category, death=None, dry=False,
                     backup=True):
    if dry:
        print(f"  [dry] would insert book {new_id} + author {author_id} into master.db")
        return
    master = paths["master"]
    if backup:
        stamp = master + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(master, stamp)
        print(f"  catalogue  -> master.db (backup: {os.path.basename(stamp)})")
    db = sqlite3.connect(master)
    cur = db.cursor()
    cur.execute("""INSERT INTO book
        (book_id, book_name, book_category, book_type, book_date, authors, main_author,
         printed, group_id, hidden, major_online, minor_online, major_ondisk, minor_ondisk,
         pdf_links, pdf_ondisk, pdf_online, cover_ondisk, cover_online, meta_data,
         parent, alpha, group_order, book_up)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (new_id, book.name, category, 1,
                 death if death is not None else book.death, str(author_id), author_id,
                 1, None, 0,
                 1, 0,          # online  = ondisk  -> "already downloaded", never re-fetched
                 1, 0,
                 None, 0, None, None, None,
                 json.dumps({"date": meta_date()}, ensure_ascii=False),
                 None, None, None, None))
    cur.execute("INSERT OR IGNORE INTO author_book (author_id, book_id) VALUES (?,?)",
                (author_id, new_id))
    db.commit()
    db.close()


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------


def cmd_list(args):
    books = read_bok(args.bok)
    print(f"{len(books)} book(s) inside {args.bok}\n")
    for b in books:
        print(f"  BkId {b.book_id}: {b.name}")
        if b.author:
            print(f"        author : {b.author} (d. {b.death})")
        print(f"        pages  : {len(b.pages)}   titles: {len(b.titles)}")


def cmd_install(args):
    if args.native_analyzers:
        os.environ["SHAMELA_JAVA_OPTS"] = "-Dshamela.analyzer=app -Dshamela.analyzer.morph=native"
    paths = app_paths(args.app_home)
    books = read_bok(args.bok)
    if args.book:
        books = [b for b in books if b.book_id == args.book]
        if not books:
            sys.exit(f"error: BkId {args.book} not found in {args.bok}")

    if args.name and len(books) > 1:
        sys.exit(f"error: --name applies to one book, but {args.bok} holds {len(books)}; "
                 f"add --book <BkId> (see `list`) or install them one at a time")

    lucene = find_lucene(paths["home"])
    here = helper_dir(paths)
    java = find_java(paths["home"])
    jars = app_jars(paths["home"])
    print(f"app home : {paths['home']}")
    print(f"lucene   : {lucene}")
    print(f"java     : {java}\n")

    dup_cache = load_catalogue_names(paths["master"])
    dup_idx = fast_dup.FastDupIndex(dup_cache)

    if args.dry_run:
        dry_next = (free_book_id(paths["master"], args.id, args.replace)
                    if (args.id and len(books) == 1)
                    else free_book_id(paths["master"]))
        for book in books:
            title = args.name or book.name
            edition = edition_from_title(title) | edition_from_betaka(book.betaka)
            matches = dup_idx.find(title, args.author or book.author, edition)
            same = [m for m in matches if m["same_edition"]]
            other = [m for m in matches if not m["same_edition"]]
            if same and not args.allow_duplicate:
                print(f"  SKIPPED «{title}» — already in the library as "
                      f"{describe_existing(same[0])}")
                print("          nothing was written; use --allow-duplicate for a "
                      "second copy, or --id N --replace to overwrite that exact id\n")
                continue
            if other and not same and not args.keep_editions:
                shown = "; ".join(describe_existing(m) for m in other[:3])
                print(f"  SKIPPED «{title}» — the library has other editions of this "
                      f"work, not this printing")
                print(f"          your file: {' '.join(sorted(edition)) or 'not stated'}")
                print(f"          library  : {shown}")
                print("          use --keep-editions to add it as an extra edition\n")
                continue
            if matches:
                print(f"  note: the library also has "
                      f"{describe_existing((same or other)[0])} — importing anyway\n")
            new_id = dry_next
            dry_next += 1
            if args.name:
                book.name = args.name
            name = args.author or book.author
            death = args.date or book.death
            category = resolve_category(paths["master"], args.category,
                                        args.category_name, dry=True)
            print(f"[{book.name}]  BkId {book.book_id} -> app book_id {new_id}")
            pick_author(paths["master"], name, death, dry=True)
            write_structure(paths, book, new_id, dry=True)
            print("  [dry] would write search documents and catalogue row\n")
        return

    client = None
    cat_writer = None
    backed_up = False
    resolved_cat = None
    in_flight = {}
    uncommitted_targets = []
    printed_analyzer = False

    def _finish_one():
        nonlocal printed_analyzer
        bid_done, np_done, nt_done = client.wait_one()
        b_name, b_bkid, b_target, b_np, b_nt = in_flight.pop(bid_done)
        if client.analyzer_note and not printed_analyzer:
            printed_analyzer = True
            print(f"  analyzer   -> {client.analyzer_note}")
        print(f"[{b_name}]  BkId {b_bkid} -> app book_id {bid_done}")
        print(f"  structure  -> {b_target}  ({b_np} pages, {b_nt} titles)")
        print(f"  lucene     -> added pages={np_done} titles={nt_done} for book {bid_done}")
        print("  done\n")

    try:
        for book in books:
            title = args.name or book.name
            edition = edition_from_title(title) | edition_from_betaka(book.betaka)
            matches = dup_idx.find(title, args.author or book.author, edition)
            same = [m for m in matches if m["same_edition"]]
            other = [m for m in matches if not m["same_edition"]]
            if same and not args.allow_duplicate:
                print(f"  SKIPPED «{title}» — already in the library as "
                      f"{describe_existing(same[0])}")
                print("          nothing was written; use --allow-duplicate for a "
                      "second copy, or --id N --replace to overwrite that exact id\n")
                continue
            if other and not same and not args.keep_editions:
                shown = "; ".join(describe_existing(m) for m in other[:3])
                print(f"  SKIPPED «{title}» — the library has other editions of this "
                      f"work, not this printing")
                print(f"          your file: {' '.join(sorted(edition)) or 'not stated'}")
                print(f"          library  : {shown}")
                print("          use --keep-editions to add it as an extra edition\n")
                continue
            if matches:
                print(f"  note: the library also has "
                      f"{describe_existing((same or other)[0])} — importing anyway\n")

            if not backed_up:
                stamp = paths["master"] + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
                shutil.copy2(paths["master"], stamp)
                print(f"catalogue  -> master.db (backup: {os.path.basename(stamp)})")
                backed_up = True
            if client is None:
                client = fastimport.FastLuceneClient(
                    java, here, jars, paths["store"],
                    java_opts=os.environ.get("SHAMELA_JAVA_OPTS", ""),
                )
            if cat_writer is None:
                cat_writer = fastimport.FastCatalogueWriter(paths["master"], dry=False)

            replacing = bool(args.replace and args.id and len(books) == 1)
            if args.id and len(books) == 1:
                hit = cat_writer.cur.execute(
                    "SELECT 1 FROM book WHERE book_id=?", (args.id,)
                ).fetchone()
                if hit and not args.replace:
                    cat_writer.close(commit=False)
                    client.abort()
                    sys.exit(f"error: book id {args.id} already exists in master.db "
                             f"(use --replace to overwrite it)")
                if hit and args.replace:
                    cat_writer.delete_book(args.id, paths["book_dir"])
                new_id = args.id
            else:
                new_id = cat_writer.next_book_id()

            if args.name:
                book.name = args.name
            name = args.author or book.author
            death = args.date or book.death

            if resolved_cat is None:
                if args.category_name:
                    norm_c = fast_dup.norm_ar(args.category_name)
                    hit_c = cat_writer.categories_by_norm.get(norm_c)
                    if hit_c is None:
                        cid_n = cat_writer._next_cat_id
                        cord_n = cat_writer._next_cat_order
                        cat_writer._next_cat_id += 1
                        cat_writer._next_cat_order += 1
                        cat_writer.cur.execute(
                            "INSERT INTO category (category_id, category_name, category_order) "
                            "VALUES (?,?,?)", (cid_n, args.category_name, cord_n)
                        )
                        cat_writer.categories_by_norm[norm_c] = cid_n
                        cat_writer._pending_writes += 1
                        print(f"  category   -> new category {cid_n} '{args.category_name}' (order {cord_n})")
                        resolved_cat = cid_n
                    else:
                        resolved_cat = hit_c
                else:
                    resolved_cat = args.category or DEFAULT_CATEGORY
            category = resolved_cat

            author_id = cat_writer.pick_author(name, death)
            target = fastimport.fast_write_structure(paths["book_dir"], book, new_id)
            uncommitted_targets.append(target)
            payload = fastimport.pack_book_all(
                new_id, death, author_id, 0, 0, 0, replacing,
                book.name, name or "مؤلف مجهول", book.betaka, "",
                book.pages, book.titles,
            )
            client.send_book(payload)
            cat_writer.insert_book(new_id, book.name, category, death, author_id)
            in_flight[new_id] = (book.name, book.book_id, target, len(book.pages), len(book.titles))
            if len(in_flight) >= 8:
                _finish_one()

        while in_flight:
            _finish_one()
        if client is not None:
            client.close()
        if cat_writer is not None:
            cat_writer.close(commit=True)
        uncommitted_targets.clear()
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
        raise

    print("Restart Shamela; the book(s) should now appear in the library.")


# --------------------------------------------------------------------------
# merge: several books into one, each as a heading (2.9.6)
# --------------------------------------------------------------------------

def export_book(tool, paths, book_id, workdir):
    """Read one book back out of the index as the tool's own PAGE/TITLE payload.

    `ShamelaIndex export <store> <bookId> <file>` writes exactly the lines
    `ShamelaIndex add` reads, with the text still base64 — so a merge can pass
    body/foot/comment straight through without decoding anything.
    """
    out = os.path.join(workdir, f"export-{book_id}.bok")
    res = _run_tool(tool, "export", paths["store"], book_id, out)
    if res.returncode != 0:
        err = ((res.stderr or "") + (res.stdout or "")).strip()
        if "lock" in err.lower():
            sys.exit("error: the index is locked — close Shamela completely "
                     "(check for a running 'shamela' process) and try again")
        sys.exit(f"error: could not read book {book_id} out of the index\n{err[:600]}")
    head, pages, titles = None, [], []
    with open(out, encoding="utf-8") as fh:
        for line in fh:
            row = line.rstrip("\n").split("\t")
            if not row or not row[0]:
                continue
            if row[0] in ("BOOK", "META"):
                head = row
            elif row[0] == "PAGE" and len(row) >= 5:
                pages.append(row)
            elif row[0] == "TITLE" and len(row) >= 5:
                titles.append(row)
    return head, pages, titles


def parse_id_list(text):
    out = []
    for part in str(text).replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part[1:]:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    seen, unique = set(), []
    for i in out:
        if i not in seen:
            seen.add(i)
            unique.append(i)
    return unique


def cmd_merge(args):
    """Merge several installed books into one new book, each source a heading."""
    paths = app_paths(args.app_home)
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)
    ids = parse_id_list(args.ids)
    if len(ids) < 2:
        sys.exit("error: merging needs at least two books, e.g. --ids 900001,900002")

    db = sqlite3.connect(paths["master"])
    db.row_factory = sqlite3.Row
    rows = {r["book_id"]: dict(r) for r in db.execute(
        "SELECT book_id, book_name, main_author, book_date, book_category FROM book")}
    db.close()
    missing = [i for i in ids if i not in rows]
    if missing:
        sys.exit("error: not in master.db: " + ", ".join(map(str, missing)))

    print(f"app home : {paths['home']}")
    print(f"merging  : {len(ids)} book(s) -> one new book\n")
    for i in ids:
        print(f"  {i:>7}  {rows[i]['book_name']}")
    print()

    new_id = free_book_id(paths["master"], args.id, False)
    if not args.dry_run and os.path.isfile(
            os.path.join(paths["book_dir"], str(new_id % 1000).zfill(3), f"{new_id}.db")):
        sys.exit(f"error: book {new_id} already has a structure file — pick --id")

    first = rows[ids[0]]
    name = args.name or f"{first['book_name']} (مجموع {len(ids)} كتب)"
    author_name = args.author
    if not author_name:
        db = sqlite3.connect(paths["master"])
        row = db.execute("SELECT author_name, death_text FROM author WHERE author_id=?",
                         (first["main_author"],)).fetchone()
        db.close()
        author_name = row[0] if row else "مؤلف مجهول"
    date = args.date if args.date is not None else (first["book_date"] or 99999)
    category = args.category if args.category is not None else (first["book_category"] or DEFAULT_CATEGORY)

    b64 = lambda v: base64.b64encode((v or "").encode("utf-8")).decode("ascii")
    payload_rows = []
    structure_pages, structure_titles = [], []
    page_cursor = title_cursor = 0
    parts, skipped = [], []

    with tempfile.TemporaryDirectory() as tmp:
        for src_id in ids:
            head, pages, titles = export_book(tool, paths, src_id, tmp)
            if not pages:
                skipped.append((src_id, rows[src_id]["book_name"]))
                print(f"  ! {src_id} {rows[src_id]['book_name']}: no pages in the index — skipped")
                continue
            heading_text = rows[src_id]["book_name"]
            if args.heading_prefix:
                heading_text = args.heading_prefix + heading_text
            parts.append((src_id, heading_text, len(pages), len(titles)))

            title_cursor += 1
            heading_id = title_cursor
            first_page_new = page_cursor + 1
            if not args.no_headings:
                payload_rows.append(f"TITLE\t{heading_id}\t{first_page_new}\t-\t"
                                    f"{b64(heading_text)}")
                structure_titles.append({"id": heading_id, "page": first_page_new,
                                         "sub": 0, "lvl": 1, "tit": heading_text})

            remap = {}
            for row in sorted(pages, key=lambda r: int(r[1])):
                page_cursor += 1
                remap[int(row[1])] = page_cursor
                payload_rows.append(f"PAGE\t{page_cursor}\t{row[2]}\t{row[3]}\t{row[4]}")
                structure_pages.append({"id": page_cursor,
                                        "part": str(len(parts)) if args.parts else None,
                                        "page": page_cursor, "hno": page_cursor})

            new_title_ids = {}
            pending = []
            for row in sorted(titles, key=lambda r: (int(r[2]), int(r[1]))):
                title_cursor += 1
                new_title_ids[int(row[1])] = title_cursor
                anchor = remap.get(int(row[2]), first_page_new)
                pending.append((title_cursor, anchor, row[3], row[4]))

            for new_tid, anchor, parent, body in pending:
                if parent in ("-", "", None, "0"):
                    parent = 0 if args.no_headings else heading_id
                else:
                    parent = new_title_ids.get(int(parent), 0 if args.no_headings else heading_id)
                payload_rows.append(f"TITLE\t{new_tid}\t{anchor}\t"
                                    f"{'-' if parent == 0 else parent}\t{body}")
                structure_titles.append({"id": new_tid, "page": anchor, "sub": parent,
                                         "lvl": 1, "tit": ""})

        if not parts:
            sys.exit("error: none of the chosen books has any text in the index — nothing to merge")

        betaka = args.betaka or ("دُمج من: " + " · ".join(p[1] for p in parts))
        # a plain carrier with the four fields the write chain reads
        book = types.SimpleNamespace(path=None, book_id=ids[0], name=name,
                                     author=author_name, death=date,
                                     betaka=betaka, pages=structure_pages,
                                     titles=structure_titles,
                                     main={"HigriD": date})

        print(f"  new book : {new_id}  «{name}»")
        print(f"  parts    : {len(parts)} heading(s), {page_cursor} page(s), "
              f"{title_cursor} title(s)")
        if skipped:
            print(f"  skipped  : {len(skipped)} book(s) with no text")

        payload_path = os.path.join(tmp, "merge.tsv")
        with open(payload_path, "w", encoding="utf-8") as fh:
            fh.write(f"BOOK\t{new_id}\t{date}\t0\t0\t0\t0\n")
            fh.write("\n".join(payload_rows) + "\n")
            fh.write("END\n")

        author_id = pick_author(paths["master"], author_name, date,
                                dry=args.dry_run)
        write_structure(paths, book, new_id, dry=args.dry_run)
        if args.dry_run:
            print("  [dry] would write the search documents and the catalogue row")
        else:
            res = subprocess.run(f'{tool} add "{paths["store"]}" "{payload_path}"',
                                 shell=True, capture_output=True, text=True)
            if res.returncode != 0:
                err = ((res.stderr or "") + (res.stdout or "")).strip()
                if "lock" in err.lower():
                    sys.exit("error: the index is locked — close Shamela completely "
                             "and run the merge again")
                sys.exit("error: writing the search documents failed\n" + err[:600])
            print("  lucene     -> " + (res.stdout or "").strip().replace("\n", " · "))
            index_book_meta(paths, tool, book, new_id, tmp, author_id, date)
            insert_catalogue(paths, book, new_id, author_id, category, death=date)
            head, pages, titles = export_book(tool, paths, new_id, tmp)
            ok = len(pages) == page_cursor
            print(f"  check      -> the new book answers with {len(pages)} pages and "
                  f"{len(titles)} titles  {'OK' if ok else 'MISMATCH'}")
            if not ok:
                print("               (the merge is written; run `remove --id "
                      f"{new_id}` and try again if the app shows it wrong)")

    if args.hide_source and not args.dry_run:
        db = sqlite3.connect(paths["master"])
        db.execute(f"UPDATE book SET hidden=1 WHERE book_id IN ({','.join('?' * len(ids))})",
                   ids)
        db.commit()
        db.close()
        print(f"  sources    -> hidden ({len(ids)} book(s), still in the library)")
    if args.delete_source and not args.dry_run:
        print("  sources    -> removing")
        for src_id in ids:
            cmd_remove = f'{sys.executable} "{os.path.abspath(__file__)}" remove ' \
                         f'--app-home "{paths["home"]}" --id {src_id}'
            res = subprocess.run(cmd_remove, shell=True, capture_output=True, text=True)
            print("     " + (res.stdout or res.stderr or "").strip().splitlines()[-1])
    print(f"\nDone. Give the new book its name and details in the editor: book id {new_id}.")


def cmd_verify(args):
    paths = app_paths(args.app_home)
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)
    book_id = args.id
    db = sqlite3.connect(paths["master"])
    row = db.execute("SELECT book_name, main_author, major_ondisk FROM book WHERE book_id=?",
                     (book_id,)).fetchone()
    db.close()
    if not row:
        print(f"book {book_id}: NOT in master.db")
        return
    print(f"book {book_id}: {row[0]}  (author {row[1]}, ondisk={row[2]})")
    structure = os.path.join(paths["book_dir"], str(book_id % 1000).zfill(3), f"{book_id}.db")
    if os.path.isfile(structure):
        s = sqlite3.connect(structure)
        pages = s.execute("SELECT COUNT(*) FROM page").fetchone()[0]
        titles = s.execute("SELECT COUNT(*) FROM title").fetchone()[0]
        s.close()
        print(f"  structure: {structure}  pages={pages} titles={titles}")
    else:
        print("  structure: MISSING")
    for idx, limit in (("page", 1), ("title", 2)):
        cmd = f'{tool} dumpbook "{os.path.join(paths["store"], idx)}" {book_id} {limit}'
        res = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                             env=dict(os.environ,
                                      JAVA_TOOL_OPTIONS="-Dstdout.encoding=UTF-8"))
        out = (res.stdout or "").strip()
        print(f"  {idx:6}: {out if out else 'EMPTY'}")



def cmd_doctor(args):
    """Replay the lookups the reader performs when a book is opened, using the
    app's own indexes, so a failure can be located without the GUI."""
    paths = app_paths(args.app_home)
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)
    book_id = args.id
    ok = True

    def check(label, condition, detail=""):
        nonlocal ok
        ok = ok and bool(condition)
        print(("  PASS  " if condition else "  FAIL  ") + label + ("  " + detail if detail else ""))

    def jget(index_dir, _id, *fields):
        cmd = f'{tool} get "{index_dir}" "{_id}" ' + " ".join(fields)
        res = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                             env=dict(os.environ, JAVA_TOOL_OPTIONS="-Dstdout.encoding=UTF-8"))
        return (res.stdout or "").strip()

    # 1. catalogue ---------------------------------------------------------
    db = sqlite3.connect(paths["master"])
    row = db.execute("SELECT book_name, book_category, book_date, main_author, "
                     "authors, major_ondisk, printed, hidden FROM book WHERE book_id=?",
                     (book_id,)).fetchone()
    if not row:
        print(f"  FAIL  book {book_id} is not in master.db")
        return
    name, category, date, main_author, authors, ondisk, printed, hidden = row
    print(f"book {book_id}: {name}")
    check("major_ondisk > 0  (CoreDb.isOnDisk -> the library offers it)", ondisk and ondisk > 0,
          f"major_ondisk={ondisk}")
    cat = db.execute("SELECT category_name FROM category WHERE category_id=?", (category,)).fetchone()
    check(f"category {category} exists  (bookBetaka reads its name)", cat, cat[0] if cat else "")
    auth = db.execute("SELECT author_name FROM author WHERE author_id=?", (main_author,)).fetchone()
    check(f"author {main_author} exists  (fillBookCache)", auth, auth[0] if auth else "")
    meta = db.execute("SELECT meta_data FROM book WHERE book_id=?", (book_id,)).fetchone()
    check("meta_data date is DDMMYYYY  (betakaDate/displayDate)",
          meta and meta_date_ok(meta[0]), str(meta[0] if meta else None))
    db.close()

    # 2. structure db ------------------------------------------------------
    structure = os.path.join(paths["book_dir"], str(book_id % 1000).zfill(3), f"{book_id}.db")
    if not os.path.isfile(structure):
        check("structure database", False, structure)
        return
    s = sqlite3.connect(structure)
    first = s.execute("SELECT id FROM page ORDER BY id LIMIT 1").fetchone()
    last = s.execute("SELECT MAX(id) FROM page").fetchone()
    check("structure database exists", True, structure)
    check("page id = 1 exists  (reader opens at page 1)", first and first[0] == 1,
          f"first id={first[0] if first else None}")
    check("page table is not empty", last and last[0], f"last id={last[0] if last else None}")
    s.close()

    # 3. the three indexes ------------------------------------------------
    store = paths["store"]
    body = jget(os.path.join(store, "page"), f"{book_id}-1", "body")
    check(f"page index has '<book>-1' with stored body  (PageText)", body.startswith("body=") and len(body) > 6,
          body[:60].replace("\n", " "))
    biblio = jget(os.path.join(store, "book"), str(book_id), "body_store")
    check("book index has the book doc with body_store  (bookBetaka/getElement)",
          biblio.startswith("body_store=") and "<null>" not in biblio,
          biblio[:70])
    short = jget(os.path.join(store, "s_book"), str(book_id), "id")
    check("s_book index has the short-name doc  (book name filter)", short.startswith("id="), short)

    # 4. the analysis chain: can a hamza word find itself? ---------------- #
    # `check` pulls a word with أ/ؤ/ة/ى out of the book, analyses it the way the
    # reader analyses a query, and searches for it.  An index written by the old
    # importer answers 0 here even though every other gate passes — that is the
    # "after import some words are not searchable" report.
    res = subprocess.run(f'{tool} check "{store}" {book_id}', shell=True,
                         capture_output=True, text=True,
                         env=dict(os.environ, JAVA_TOOL_OPTIONS="-Dstdout.encoding=UTF-8"))
    out = (res.stdout or "").strip().splitlines()
    res = out[-1] if out else ""
    if res.startswith("word=") or res.startswith("NOSAMPLE"):
        parts = dict(kv.split("=", 1) for kv in res.split("\t") if "=" in kv)
        if res.startswith("NOSAMPLE"):
            check("index analysis: no hamza word sampled (book too short to test)", True,
                  "pagestotal=" + parts.get("pagestotal", "?"))
        else:
            hits = int(parts.get("hits", "0"))
            check("index is analysed the way the app searches  (hamza words findable)",
                  hits > 0,
                  f"«{parts.get('word', '?')}» -> {parts.get('tokens', '?')} terms, "
                  f"{hits} page(s)  [0 means: run `reindex`]")
    else:
        check("index analysis check available", True,
              "skipped (the app's analyzer jars were not loadable)")

    print()
    print("all checks passed — the data side matches what the reader expects."
          if ok else
          "at least one check failed: that is the step to fix (re-run install).")



# --------------------------------------------------------------------------
# searchcheck — why a book does not show up in the app's search
# --------------------------------------------------------------------------

# CoreDb.allowedBooks(context=2) — the SQL the reader uses to decide which books
# a search may return.  A book that fails any of these is invisible to search
# even though it is listed, opens and reads perfectly.
SEARCH_SCOPE_SQL = """SELECT book_id FROM book
        INNER JOIN author ON book.main_author = author.author_id
        WHERE  major_ondisk > 0 AND hidden in (0, 2, 4, 6, 8, 10, 12, 14)"""

HIDDEN_VISIBLE = (0, 2, 4, 6, 8, 10, 12, 14)


def search_gates(db, book_id):
    """Return (ok, [ (gate, passed, detail) ]) exactly as the app evaluates them."""
    row = db.execute("""SELECT book_name, book_category, book_date, main_author, authors,
                               major_ondisk, minor_ondisk, hidden, book_type, printed
                          FROM book WHERE book_id=?""", (book_id,)).fetchone()
    if not row:
        return False, [("book exists in master.db", False, "no row", True)]
    gates = []
    name, category, date, main_author, authors, ondisk, minor, hidden, btype, printed = row
    author = db.execute("SELECT author_name, death_number, death_text FROM author "
                        "WHERE author_id=?", (main_author,)).fetchone()
    gates.append(("catalogue row exists", True, name, True))
    gates.append(("main_author has a row in `author`  (INNER JOIN — otherwise silently dropped)",
                  author is not None, f"main_author={main_author}", True))
    # BookCache.fillBookCache() splits `authors` and looks every id up; a missing
    # id raises inside the cache and the result row cannot be drawn.
    bad_authors, ids = [], []
    for part in str(authors or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            aid = int(part)
        except ValueError:
            bad_authors.append(part)
            continue
        ids.append(aid)
        if db.execute("SELECT 1 FROM author WHERE author_id=?", (aid,)).fetchone() is None:
            bad_authors.append(aid)
    gates.append(("every id in `authors` exists  (fillBookCache)", not bad_authors,
                  f"authors={authors!r}" + (f" missing={bad_authors}" if bad_authors else ""), True))
    gates.append(("major_ondisk > 0  (getOnline -> downloaded)", bool(ondisk) and ondisk > 0,
                  f"major_ondisk={ondisk}", True))
    gates.append(("hidden in the search view set  (getHidden)",
                  hidden in HIDDEN_VISIBLE, f"hidden={hidden}", True))
    cat = db.execute("SELECT category_name FROM category WHERE category_id=?",
                     (category,)).fetchone()
    gates.append(("category row exists", cat is not None, f"category={category}", True))
    meta = db.execute("SELECT meta_data FROM book WHERE book_id=?", (book_id,)).fetchone()
    gates.append(("meta_data date is DDMMYYYY  (betakaDate/displayDate)",
                  meta and meta_date_ok(meta[0]), str(meta[0] if meta else None), True))
    # the arrangement signature -------------------------------------------------
    detail = f"book_date={date!r}"
    if author and author[1] is not None:
        try:
            same = int(date) == int(author[1])
        except (TypeError, ValueError):
            same = False
        gates.append(("book_date equals the author's death year  (real date kept; a"
                      " rewritten date does not block a search, it only hides the book"
                      " from period/century-scoped ones)",
                      same, f"book_date={date!r} death_number={author[1]!r}", False))
    hard = [g for g in gates if g[3]]
    return all(g[1] for g in hard), gates


def arrangement_signature(db):
    """A category whose book_date values are exactly 1..N has had a forced order
    written over the real years — the editor's «Apply my order» does that."""
    found = []
    cats = db.execute("SELECT category_id, category_name FROM category ORDER BY category_order").fetchall()
    for cid, cname in cats:
        dates = [r[0] for r in db.execute(
            "SELECT book_date FROM book WHERE book_category=?", (cid,)).fetchall()]
        if len(dates) < 3:
            continue
        try:
            nums = sorted(int(d) for d in dates if d is not None)
        except (TypeError, ValueError):
            continue
        if len(nums) == len(dates) and nums == list(range(1, len(nums) + 1)):
            found.append((cid, cname, len(nums)))
    return found


def control_word(paths, tool):
    """A common word from the index that has no letter the char filters split on."""
    res = subprocess.run(f'{tool} control "{paths["store"]}"', shell=True,
                         capture_output=True, text=True)
    line = (res.stdout or "").strip().splitlines()
    line = line[-1] if line else ""
    if not line or line.startswith("NONE") or "\t" not in line:
        return None
    raw = line.split("\t")[0]
    try:
        return base64.b64decode(raw).decode("utf-8", "replace")
    except Exception:
        return None


def query_word(paths, tool, word, book_id=None):
    """Run one search the way the reader runs it, and say where the word is.

    Returns a dict: hits (pages the app's query returns), stored (pages whose
    stored text contains the word as typed), terms (what the analyzer made of
    it), books ({book_id: hits}).  The word travels as base64 so the answer does
    not depend on the machine's locale.
    """
    encoded = base64.b64encode(word.encode("utf-8")).decode("ascii")
    cmd = f'{tool} query "{paths["store"]}" {encoded}'
    if book_id:
        cmd += f' {book_id}'
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    out = (res.stdout or "").strip().splitlines()
    line = out[-1] if out else ""
    if not line.startswith("hits="):
        return None
    parts = dict(kv.split("=", 1) for kv in line.split("\t") if "=" in kv)
    terms = ""
    if parts.get("terms_b64"):
        try:
            terms = base64.b64decode(parts["terms_b64"]).decode("utf-8", "replace")
        except Exception:
            terms = ""
    books = {}
    for item in (parts.get("books") or "").split(","):
        if ":" in item:
            bid, n = item.split(":", 1)
            books[bid] = int(n)
    fields = {}
    for item in (parts.get("fields") or "").split():
        if ":" in item:
            fname, n = item.rsplit(":", 1)
            fields[fname] = int(n)
    roots = ""
    if parts.get("roots_b64") and parts["roots_b64"] != "-":
        try:
            roots = base64.b64decode(parts["roots_b64"]).decode("utf-8", "replace")
        except Exception:
            roots = ""
    mfields = {}
    for item in (parts.get("morph_fields") or "").split():
        if ":" in item:
            fname, n = item.rsplit(":", 1)
            try:
                mfields[fname] = int(n)
            except ValueError:
                pass
    return {"hits": int(parts.get("hits", 0)), "stored": int(parts.get("stored", 0)),
            "terms": terms, "books": books, "fields": fields,
            "roots": roots, "morph_hits": int(parts.get("morph_hits", -1)),
            "raw_hits": int(parts.get("raw_hits", -1)),
            "fold_hits": int(parts.get("fold_hits", -1)),
            "morph_fields": mfields,
            "ids": [i for i in (parts.get("ids") or "").split(",") if i]}


def search_word_report(args):
    paths = app_paths(args.app_home)
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)
    word = args.word
    book_id = args.id if args.id and "," not in str(args.id) else None
    print(f"app home : {paths['home']}")
    print(f"word     : «{word}»" + (f"  (book {book_id} only)" if book_id else ""))
    control = None if book_id else control_word(paths, tool)
    res = query_word(paths, tool, word, book_id)
    if res is None:
        print("could not run the query (java refused) — run `doctor --id N` first")
        return
    print(f"analysed as : {res['terms']!r}  ({len(res['terms'].split())} term(s) — "
          f"the app splits a word wherever it folds a hamza or a ta-marbuta)")
    print(f"pages whose stored text contains «{word}» : {res['stored']}")
    print(f"pages the app's search returns           : {res['hits']}")
    if res["fields"]:
        print(f"  by field (المتن/الحاشية/التعليق)          : "
              + "  ".join(f"{k}:{v}" for k, v in res["fields"].items()))
    if res["ids"]:
        shown = res["ids"][:12]
        print(f"  page ids (open one in Shamela)          : " + ", ".join(shown)
              + (f"  … +{len(res['ids']) - len(shown)}" if len(res["ids"]) > len(shown) else ""))
    if res["books"]:
        shown = ", ".join(f"{b}:{n}" for b, n in sorted(res["books"].items()) if n)
        print(f"per book (only books with hits)          : {shown or '—'}")
    # the three shapes a query for this word can take
    if res.get("raw_hits", -1) >= 0:
        print(f"query shapes: split into fragments (what this index stores) : {res['hits']}"
              f"   ·  whole words as typed : {res['raw_hits']}"
              f"   ·  whole words, hamza folded : {res['fold_hits']}")
        if min(res["hits"], res["raw_hits"], res["fold_hits"]) == 0:
            print("              ^ one of those shapes finds nothing, and the reader may be")
            print("                using that one: a word kept whole («أسامة») never matches")
            print("                an index that stored it as the fragments [ا][سام][ه].")
            print("                reindex (2.9) writes all three shapes into the same field.")
        print()
    # root search («بحث صرفي» / «متشابه»): a second, different analyser over m_*
    if res.get("morph_hits", -1) >= 0:
        roots = res.get("roots") or ""
        print(f"root search : «{word}» as the app's root analyser reads it -> {roots!r}")
        print(f"              pages found in the m_* mirrors (بحث صرفي / متشابه) : "
              f"{res['morph_hits']}"
              + ("  (" + "  ".join(f"{k}:{v}" for k, v in res["morph_fields"].items()) + ")"
                 if res["morph_fields"] else ""))
        if res["morph_hits"] == 0 and res["hits"] > 0:
            print("              ^ the word is in these books for the normal search, but the")
            print("                m_* mirrors hold no root for it: with «بحث صرفي» (or")
            print("                «متشابه») switched ON the reader searches only m_*, finds")
            print("                nothing, and shows an empty pane. The app's own books have")
            print("                real roots in m_*, so the same word works there.")
            print("                -> turn «بحث صرفي» and «متشابه» OFF and search again; if the")
            print("                   word appears, this line is the whole explanation.")
        print()
    # the spelling people actually mistype: the hamza dropped, everything else kept
    plain = "".join({"أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و", "ئ": "ي"}.get(ch, ch)
                    for ch in word)
    if plain != word and "*" not in word and "?" not in word:
        vres = query_word(paths, tool, plain, book_id)
        if vres is not None:
            print(f"spelling : «{plain}» (the same word typed without hamza) -> "
                  f"{vres['stored']} page(s) contain it, the app's query returns "
                  f"{vres['hits']}")
            if vres["hits"] != res["hits"]:
                print("           the two spellings are NOT the same word to the app —")
                print("           its char filters split at the hamza, so the fragments")
                print("           differ. Type the spelling that is printed in the book.")
    print()
    if control and control != word:
        cres = query_word(paths, tool, control)
        if cres:
            verdict = "hits" if cres["hits"] else "NO hits"
            print(f"control  : «{control}» (no hamza, no ة/ى) — "
                  f"{cres['stored']} page(s) contain it, the app's query returns "
                  f"{cres['hits']}  ->  {verdict}")
            print("           a plain word must hit; if it does not, the reader is not")
            print("           reading this index at all (restart the app) and the word")
            print("           above is not the thing to blame.")
            print()
    if res["hits"] > 0:
        print("This word IS searchable in the index, so the reading end is the problem:")
        print("  1. QUIT Shamela completely and start it again — it holds its index reader")
        print("     open, and a foreign writer's documents appear only on reopen;")
        print("  2. search the bare word, with no asterisks, in «المتن»:")
        print("       أسامة        not  *أسامة*")
        print("  3. leave «متشابه» / root search off — that mode reads the m_* fields;")
        print("  4. open one of the page ids above: if you can read the word on that page")
        print("     and the search still misses it, it is the app's search path, not the")
        print("     index. Two instruments say which half:")
        print("       python3 tools/bok2shamela.py doccompare        # do the documents differ?")
        print("       tools/run-logged.sh  → search → quit →  python3 tools/bok2shamela.py logscan")
        print("                                                      # did the search throw?")
    elif res["stored"] > 0:
        print("The word is in the stored text but the query returns nothing: the index was")
        print("written the old way. Run:  reindex --id <book>  (or --all), then this again.")
    else:
        print("The word is NOT in the stored text of these books at all — an empty result is")
        print("correct. Pick a word you can actually see on a page and run this again; if")
        print("that one hits, the index is fine and the word simply is not in your books.")


# --------------------------------------------------------------------------
# v2.7 — the reading end: compare documents, read the app's own log
# --------------------------------------------------------------------------

def page_index(paths):
    return os.path.join(paths["store"], "page")


def doc_dump(paths, tool, page_id):
    """One page document as the reader sees it: field flags + doc-values values.

    Returns a dict {field: flags}, the string "MISSING", or None if java refused.
    A field that is reported as missing here is really missing from the document;
    non-stored fields are read the way the reader reads them (doc-values), not
    from the stored document, so nothing is hidden by them being unstored.
    """
    cmd = f'{tool} docdump "{page_index(paths)}" {page_id}'
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    lines = [ln for ln in (res.stdout or "").strip().splitlines() if ln.strip()]
    if not lines:
        return None
    if lines[-1].startswith("MISSING"):
        return "MISSING"
    out = {}
    for ln in lines:
        if "\t" in ln:
            key, val = ln.split("\t", 1)
            out[key.strip()] = val.strip()
    return out


def pick_page(paths, book_id):
    """First page id of a book — the page the reader opens first."""
    return f"{book_id}-1"


def imported_books(db):
    return [r[0] for r in db.execute(
        "SELECT book_id FROM book WHERE book_id >= 900001 ORDER BY book_id")]


def in_scope(db):
    return [r[0] for r in db.execute(SEARCH_SCOPE_SQL)]


# --------------------------------------------------------------------------
# v2.8 — the root mirrors (m_*) and the app's own stem store
# --------------------------------------------------------------------------

AR_FOLD = {"أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و", "ئ": "ي", "ة": "ه", "ى": "ي",
           "ً": "", "ٌ": "", "ٍ": "", "َ": "", "ُ": "", "ِ": "", "ّ": "", "ْ": ""}


def fold_word(w):
    return "".join(AR_FOLD.get(ch, ch) for ch in w)


def book_words(paths, db, tool, limit_books=3, pages_per_book=40):
    """Words sampled from the stored text of the books this tool installed.

    The structure file keeps page numbering only (its text columns are empty), so
    the text is read back out of the index — the same source `reindex` uses.
    """
    ids = imported_books(db)
    words, seen = [], set()
    for bid in ids[:limit_books]:
        cmd = f'{tool} sample "{paths["store"]}" {bid} {pages_per_book}'
        res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        for line in (res.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                text = base64.b64decode(line).decode("utf-8", "replace")
            except Exception:
                continue
            for w in text.split():
                w = w.strip("،.؛:!؟()[]«»\"'\u200f\u200e-")
                if len(w) < 3 or not any("\u0621" <= ch <= "\u064a" for ch in w):
                    continue
                if w in seen:
                    continue
                seen.add(w)
                words.append(w)
    return words


def cmd_stems(args):
    """Read-only: does the app's own root cache exist, and does it cover real words?

    The reader's «بحث صرفي» / «متشابه» modes search the m_* mirrors, which the app
    fills with *roots*.  Its root analyser is slow (about 5 s per page), but it
    consults database/service/S2.db (table `roots`) first and only analyses what
    is not already there.  So: if that file is populated and covers the words in
    your books, the mirrors can be rebuilt quickly from it instead of re-analysed.
    """
    paths = app_paths(args.app_home)
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)
    path = os.path.join(paths["home"], "database", "service", "S2.db")
    print(f"stem store : {path}")
    if not os.path.isfile(path):
        print("             NOT FOUND")
        service = os.path.join(paths["home"], "database", "service")
        if os.path.isdir(service):
            others = sorted(os.listdir(service))
            print(f"             folder contents: {', '.join(others) if others else '(empty)'}")
        else:
            print("             (there is no database/service folder — wrong home?)")
        print("             Without it the app has to analyse every word itself the first")
        print("             time it meets it, and this tool cannot borrow its answers.")
        return
    size = os.path.getsize(path)
    print(f"             {size / 1048576:.1f} MB")
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")]
        rows = distinct = 0
        if "roots" in tables:
            rows = con.execute("SELECT COUNT(*) FROM roots").fetchone()[0]
            distinct = con.execute("SELECT COUNT(DISTINCT token) FROM roots").fetchone()[0]
    except Exception as exc:
        print(f"             cannot read it: {exc}")
        return
    print(f"rows       : {rows}  (distinct words: {distinct})")
    if rows == 0:
        print("             it is empty — the app fills it as it works, so a fresh install")
        print("             has nothing to borrow and every page must be analysed.")
        con.close()
        return

    db = sqlite3.connect(paths["master"])
    words = book_words(paths, db, tool)
    db.close()
    if not words:
        print("no installed books to sample words from (no id >= 900001 with a structure file)")
        con.close()
        return
    found = found_folded = 0
    checked = 0
    for w in words[:args.sample]:
        checked += 1
        hit = con.execute("SELECT 1 FROM roots WHERE token=? LIMIT 1", (w,)).fetchone()
        if hit:
            found += 1
            continue
        fw = fold_word(w)
        if fw != w:
            hit = con.execute("SELECT 1 FROM roots WHERE token=? LIMIT 1", (fw,)).fetchone()
        if hit:
            found_folded += 1
    con.close()
    covered = found + found_folded
    print(f"coverage   : {covered}/{checked} sampled words from your books are already in it"
          f"  ({100.0 * covered / max(1, checked):.0f}%)")
    print()
    if covered >= checked * 0.6:
        print("Good news: most of the vocabulary is already answered there, so the m_*")
        print("mirrors can be rebuilt by lookup, not by the slow analyser. Send this")
        print("report back and the next version will do exactly that.")
    else:
        print("Most words are NOT in it, so a rebuild would fall back to the slow")
        print("analyser for them (about 5 s per page). Send this report back anyway:")
        print("the percentage decides whether a rebuild is minutes or hours.")


def index_books(paths, tool):
    """Which books really have documents in store/page: {book_id: (docs, sample_id)}.

    A book can be in master.db, have a structure file, and still have no documents
    (never written).  This asks the index itself, which is the only source that
    matters to a reader.
    """
    cmd = f'{tool} pages "{paths["store"]}"'
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    line = ""
    for ln in (res.stdout or "").strip().splitlines():
        if ln.startswith("books="):
            line = ln
    out = {}
    if not line:
        return out
    parts = dict(kv.split("=", 1) for kv in line.split("\t") if "=" in kv)
    for item in (parts.get("list") or "").split():
        bits = item.split(":")
        if len(bits) == 3:
            try:
                out[int(bits[0])] = (int(bits[1]), bits[2])
            except ValueError:
                continue
    return out


def cmd_selfcheck(args):
    """One command, one verdict: are these the 2.9 tools, and is the index rewritten?"""
    here = os.path.dirname(os.path.abspath(__file__))
    src_path = os.path.join(here, "ShamelaIndex.java")
    new_engine = False
    if os.path.isfile(src_path):
        with open(src_path, "r", encoding="utf-8", errors="replace") as fh:
            new_engine = "addWordForms" in fh.read()
    print(f"tools      : {here}")
    print(f"indexer    : {'2.9+ (writes three query shapes)' if new_engine else 'OLD — not the 2.9 indexer'}")
    paths = app_paths(args.app_home)
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)
    words = args.word or ["أسامة", "إخواني"]
    ok = True
    stored_zero = []
    for word in words:
        res = query_word(paths, tool, word)
        if res is None:
            print("could not run the query (java refused) — run `doctor` first")
            return
        w_ok = min(res["hits"], res["raw_hits"], res["fold_hits"]) > 0
        ok = ok and w_ok
        if res["stored"] == 0:
            stored_zero.append(word)
        print(f"word       : «{word}»   stored {res['stored']} page(s)")
        print(f"shapes     : split {res['hits']} · as typed {res['raw_hits']}"
              f" · folded {res['fold_hits']}   {'OK' if w_ok else 'NOT FOUND'}")
    print()
    all_absent = bool(stored_zero) and len(stored_zero) == len(words)
    if not new_engine:
        print("VERDICT: these are not the 2.9 tools. Copy tools/ from the v2.9 zip")
        print("         into the app folder, then run:  reindex --all")
    elif ok:
        print("VERDICT: the index answers all three shapes, so the file the reader")
        print("         opens holds this word for any of them. If Shamela still shows")
        print("         nothing: quit it completely (it holds its index reader open),")
        print("         start it again, and search the bare word with «بحث صرفي»,")
        print("         «متشابه», «مراعاة الهمزات» and «مراعاة التشكيل» all OFF.")
        if stored_zero:
            print("         Note: not in the stored text of your books at all: "
                  + ", ".join("«%s»" % w for w in stored_zero)
                  + " — for those, an empty result is correct.")
    else:
        print("VERDICT: the tools are current but this word still has a shape that")
        print("         finds nothing — most likely the book was indexed before 2.9.")
        print("         Run:  reindex --all     (app closed)")


def _sig_rows(paths, tool, word):
    """Run `sig` on one page index and hand back its lines, labelled."""
    enc = base64.b64encode(word.encode("utf-8")).decode("ascii")
    res = subprocess.run(f'{tool} sig "{paths["store"]}" {enc}',
                         shell=True, capture_output=True, text=True)
    rows = {"field": {}, "page": {}, "top": {}, "prefix": []}
    for line in (res.stdout or "").splitlines():
        parts = line.split("\t")
        if parts[0] == "field" and len(parts) >= 3:
            rows["field"][parts[1]] = parts[2:]
        elif parts[0] == "prefix" and len(parts) >= 4:
            rows["prefix"].append((parts[1], parts[2], parts[3]))
        elif parts[0] == "page" and len(parts) >= 3:
            rows["page"][parts[1]] = parts[2]
        elif "=" in line:
            for item in line.split("\t"):
                if "=" in item:
                    k, v = item.split("=", 1)
                    rows["top"][k] = v
    return rows


def _book_fields(tool, store_root, index_name, book_id):
    """{field: flags,len} for the metadata document of one book."""
    res = subprocess.run(f'{tool} bookdump "{store_root}" {index_name} {book_id}',
                         shell=True, capture_output=True, text=True)
    out = {}
    for line in (res.stdout or "").splitlines():
        parts = line.split("\t")
        if parts[0] == "meta" and len(parts) >= 3:
            name = parts[1]
            rest = ",".join(parts[2:])
            if "len=0" in rest:
                rest += " EMPTY"
            out[name] = rest
    return out

def _doc_fields(tool, store_root, doc_id):
    """{field: flags} for one page document, as the index really holds it."""
    res = subprocess.run(f'{tool} docdump "{os.path.join(store_root, "page")}" {doc_id}',
                         shell=True, capture_output=True, text=True)
    out = {}
    for line in (res.stdout or "").splitlines():
        if "\t" not in line:
            continue
        name, rest = line.split("\t", 1)
        bits = []
        for token in ('DOCS_AND_FREQS_AND_POSITIONS', 'DOCS_AND_FREQS', 'DOCS',
                      'stored', 'tokenized', 'positions', 'norms'):
            if token in rest:
                bits.append(token)
        if 'dv=' in rest:
            bits.append(rest[rest.index('dv='):].split()[0])
        if 'SCOPE-OK' in rest:
            bits.insert(0, 'book_key')
        out[name] = ",".join(bits) or rest[:40]
    return out


def cmd_refdiff(args):
    """Compare the page index the app wrote with the one this tool wrote."""
    def resolve(value):
        if value and os.path.isdir(os.path.join(value, "database", "store", "page")):
            return app_paths(value)
        if value and os.path.isdir(os.path.join(value, "store", "page")):
            return {"home": value, "store": os.path.join(value, "store")}
        if value and os.path.isdir(os.path.join(value, "page")):
            return {"home": os.path.dirname(os.path.dirname(value)) or value,
                    "store": value}
        return app_paths(value)

    a_paths, b_paths = resolve(args.a), resolve(args.b)
    word = args.word or "أسامة"
    print(f"A (the app wrote it) : {a_paths['store']}")
    print(f"B (this tool wrote it): {b_paths['store']}")
    print(f"word                 : «{word}»")
    print()
    a_tool = java_tool(a_paths, find_lucene(a_paths["home"]))
    b_tool = java_tool(b_paths, find_lucene(b_paths["home"]))
    A, B = _sig_rows(a_paths, a_tool, word), _sig_rows(b_paths, b_tool, word)
    for label, side in (("A", A), ("B", B)):
        t = side["top"]
        print(f"{label}: docs={t.get('docs','?')}  segments={t.get('segments','?')}"
              f"  tokens={t.get('tokens','?')}  phrase_hits={t.get('phrase_hits','?')}"
              f"  stored={t.get('stored','?')}"
              f"  shapes: split={t.get('split','?')} as_typed={t.get('as_typed','?')}"
              f" folded={t.get('folded','?')}")
    tok = (A["top"].get("tokens_b64") or "").split()
    if tok and tok == (B["top"].get("tokens_b64") or "").split():
        print("   the app's analyser makes the same tokens out of the word in both")
    else:
        print("   ! the analyser tokens differ between the two indexes")
    print()
    fields = sorted(set(A["field"]) | set(B["field"]))
    print(f"   {'field':10} {'A index':22} {'B index':22} A phrase / B phrase")
    for f in fields:
        ra, rb = A["field"].get(f), B["field"].get(f)
        ia = ra[0] if ra and len(ra) > 0 else "ABSENT"
        ib = rb[0] if rb and len(rb) > 0 else "ABSENT"
        pa = next((x for x in (ra or []) if x.startswith("phrase=")), "-")
        pb = next((x for x in (rb or []) if x.startswith("phrase=")), "-")
        print(f"   {f:10} {ia:22} {ib:22} {pa:12} {pb:12}"
              + ("   <-- differs" if ia != ib or pa != pb else ""))
    print()
    print("documents in each index")
    for index_name in ("page", "title", "book", "s_book"):
        counts = []
        for side_paths in (a_paths, b_paths):
            res = subprocess.run(f'{java_tool(side_paths, None)} count '
                                 f'"{os.path.join(side_paths["store"], index_name)}"',
                                 shell=True, capture_output=True, text=True)
            value = "?"
            for line in (res.stdout or "").splitlines():
                if line.startswith("numDocs="):
                    value = line.split("numDocs=")[1].split()[0]
            counts.append(value)
        mark = "   <-- differs" if counts[0] != counts[1] else ""
        print(f"   {index_name:8} A: {counts[0]:>8}   B: {counts[1]:>8}{mark}")
    print()
    if A["prefix"] or B["prefix"]:
        print("terms that start like the word (look for a hidden character in the hex)")
        for label, side in (("A", A), ("B", B)):
            for field, term, hexbits in side["prefix"][:8]:
                print(f"   {label} {field:7} {term:14} {hexbits}")
    print()
    ids = {"A": A["top"].get("sample_id", "-"), "B": B["top"].get("sample_id", "-")}
    if ids["A"] != "-" or ids["B"] != "-":
        fa = _doc_fields(a_tool, a_paths["store"], ids["A"]) if ids["A"] != "-" else {}
        fb = _doc_fields(b_tool, b_paths["store"], ids["B"]) if ids["B"] != "-" else {}
        print(f"fields of one page document (A {ids['A']} / B {ids['B']})")
        for name in sorted(set(fa) | set(fb)):
            mark = ""
            if name not in fb:
                mark = "   <-- only in A"
            elif name not in fa:
                mark = "   <-- only in B"
            elif fa[name] != fb[name]:
                mark = "   <-- differs"
            print(f"   {name:12} A: {fa.get(name, '-'):46} B: {fb.get(name, '-')}{mark}")
        book_a = (A["top"].get("sample_id") or "-").split("-")[0]
    book_b = (B["top"].get("sample_id") or "-").split("-")[0]
    if book_a != "-" and book_b != "-" and book_a != book_b:
        print(f"note: the sample page comes from a different book on each side "
              f"(A {book_a}, B {book_b}), so the two are not the same pages")
    if book_a != "-" and book_a == book_b:
        print()
        for index_name in ("book", "s_book"):
            da = _book_fields(a_tool, a_paths["store"], index_name, book_a)
            db = _book_fields(b_tool, b_paths["store"], index_name, book_a)
            print(f"{index_name} document of book {book_a}")
            for name in sorted(set(da) | set(dd_ := db)):
                mark = ""
                if name not in db:
                    mark = "   <-- only in A"
                elif name not in da:
                    mark = "   <-- only in B"
                elif da[name] != db[name]:
                    mark = "   <-- differs"
                print(f"   {name:14} A: {da.get(name,'-'):34} B: {db.get(name,'-')}{mark}")
    print()
    for label, side in (("A", A), ("B", B)):
        if not side["page"]:
            print(f"{label}: no page containing the word was found to compare")
            continue
        print(f"{label}: what the page itself holds, per field")
        for f in ("body", "single", "double", "hint", "m_body"):
            if f in side["page"]:
                print(f"   {f:8} {side['page'][f][:400]}")
    print()
    print("term@positions, base64 terms. A whole word as a single token means the page")
    print("holds it unsplit; [ا][سام][ه] means it holds the analyser's fragments.")


def _refdiff_wire():
    return None


def cmd_pages(args):
    """Read-only: the books that really have documents in store/page.

    Not the same as the catalogue: a book can be listed, have a structure file, and
    still have no documents.  The sample id is what `doccompare --other` wants.
    """
    paths = app_paths(args.app_home)
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)
    have = index_books(paths, tool)
    if not have:
        print("no book has documents in store/page — is this the right app folder?")
        return
    total = sum(n for n, _ in have.values())
    print(f"page index : {page_index(paths)}")
    print(f"books      : {len(have)}   documents: {total}")
    print()
    print(f"{'book':>10}  {'pages':>7}  sample page id")
    for b in sorted(have):
        n, sample = have[b]
        tag = "  (installed by this tool)" if b >= 900001 else ""
        print(f"{b:>10}  {n:>7}  {sample}{tag}")


def cmd_doccompare(args):
    """Read-only: put a page this tool wrote next to a page the app wrote, field by
    field.  Same index, same reader, one difference in origin — which is what a
    search that returns nothing on one book and everything on another looks like."""
    paths = app_paths(args.app_home)
    db = sqlite3.connect(paths["master"])
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)

    have = index_books(paths, tool)
    mine = str(args.id) if args.id else None
    theirs = str(args.other) if args.other else None
    if not mine:
        ids = imported_books(db)
        if args.book:
            mine = pick_page(paths, args.book)
        elif ids:
            mine = pick_page(paths, ids[0])
    if not mine and have:
        low = sorted(b for b in have if b >= 900001)
        if low:
            mine = have[low[0]][1]
    if not theirs:
        other = args.other_book
        if not other:
            candidates = sorted(b for b in have if b < 900001)
            if candidates:
                other = candidates[0]
        if other:
            theirs = have[other][1] if other in have else pick_page(paths, other)

    print(f"page index: {page_index(paths)}")
    if not mine:
        print("\nNothing installed by this tool to compare (no book id >= 900001) —")
        print("pass one with --id, e.g.  --id 900001-1")
        db.close()
        return
    print(f"imported  : {mine}")
    print(f"app's own : {theirs or '—  (no other book has pages here; pass --other <id>-1)'}")
    if have:
        low = sorted(b for b in have if b < 900001)[:4]
        if low:
            print("            (books with pages in this index: "
                  + ", ".join(f"{b}→{have[b][1]}" for b in low) + ")")
    print()

    a = doc_dump(paths, tool, mine)
    b = doc_dump(paths, tool, theirs) if theirs else None
    if a is None:
        print("could not read the index (java refused) — run `doctor` first")
        db.close()
        return
    if a == "MISSING":
        print(f"! the imported page {mine} is NOT in the page index.")
        print("  The structure file is fine, the index is not: run  reindex --all")
        db.close()
        return

    if isinstance(b, dict):
        names = sorted(set(a) | set(b), key=lambda k: (k not in ("id", "book_key"), k))
        w = max(len(n) for n in names) + 1
        cells = [a.get(n, "") for n in names] + [b.get(n, "") for n in names]
        cw = min(72, max(len(c) for c in cells) + 1)
        print(f"{'field'.ljust(w)} {'imported':<{cw}} {'app\'s own book'}")
        print(f"{'-' * w} {'-' * cw} {'-' * cw}")
        for n in names:
            left = a.get(n, "— absent —")
            right = b.get(n, "— absent —")
            print(f"{n.ljust(w)} {left[:cw]:<{cw}} {right[:cw]}")
    else:
        if b == "MISSING":
            print(f"! the page {theirs} is not in the page index: book {str(theirs).split('-')[0]}")
            print("  is in master.db but has no documents there (never downloaded).")
            if have:
                others = sorted(b for b in have if b < 900001)
                if others:
                    print("  Books that DO have pages here: "
                          + ", ".join(f"{b} (try --other {have[b][1]})" for b in others[:5]))
                else:
                    print("  No book other than the ones this tool installed has documents")
                    print("  in this index, so there is nothing to compare against yet:")
                    print("  download one book in Shamela, then run this again.")
            print()
        names = sorted(a)
        w = max(len(n) for n in names) + 1
        print(f"{'field'.ljust(w)} value as the reader sees it")
        print("-" * (w + 30))
        for n in names:
            print(f"{n.ljust(w)} {a[n]}")

    print()
    # ---- verdict -----------------------------------------------------------
    problems = []
    scope = a.get("book_key", "")
    if "SCOPE-OK" not in scope:
        problems.append("scope term:  the document has no `book_key` term for its own "
                        "book id, so every scoped search filters it out.")
    if isinstance(b, dict):
        only_mine = [n for n in a if n not in b]
        only_theirs = [n for n in b if n not in a]
        mine_noval = [n for n in a if "MISSING-VALUE" in a[n]]
        their_vals = [n for n in b if " dv=" in b[n] or "value=" in b[n]]
        for n in their_vals:
            if n in a and ("dv=" in a[n]) and "value=" not in a[n]:
                problems.append(f"doc-values: `{n}` has a value in the app's own document "
                                f"but a MISSING value in the imported one.")
        if "book_key" in b and "SCOPE-OK" in b["book_key"] and "SCOPE-OK" not in scope:
            problems.append("scope term:  the app's own document carries `book_key`, "
                            "the imported one does not.")
        if only_theirs:
            problems.append("fields only the app's own document has: "
                            + ", ".join(only_theirs))
        if only_mine:
            print("fields only the imported document has: " + ", ".join(only_mine))
            print("  (the reader ignores fields it does not ask for — harmless)")
            print()
    if problems:
        print("DIFFERENCE FOUND")
        for prob in problems:
            print(f"  - {prob}")
        print()
        print("That is the reading end rejecting one document and not the other, not a")
        print("missing word. Send this table back — it says exactly which field to fix.")
    else:
        print("The two documents carry the same fields and the imported one's scope term")
        print("is intact, so the difference is not in the document. Next: run the app")
        print("with its output kept (tools/run-logged.sh), search the word, quit, then")
        print("  python3 tools/bok2shamela.py logscan")
    db.close()


ERROR_MARKERS = (
    "Traceback (most recent call last)",
    "java.lang.", "java.lang.NullPointerException", "Exception in thread",
    "Caused by:", "SEVERE", "ERROR:",
    "org.apache.lucene.index.", "org.apache.lucene.search.",
    "IndexNotFoundException", "IllegalStateException", "ArrayIndexOutOfBounds",
    "KeyError", "AttributeError", "TypeError", "ValueError",
    "sqlite3.", "IndexError",
)


def cmd_logscan(args):
    """Read the output the app printed while you searched.

    The GUI installs no error hook: a worker thread that throws prints its
    traceback to the terminal that started it and then simply returns nothing —
    which is exactly what an empty result pane looks like.  This prints those
    tracebacks out of the captured log.
    """
    path = args.file or os.path.join(os.path.expanduser("~"), "shamela-run.log")
    if not os.path.isfile(path):
        print(f"no log at {path}")
        print("start the app with:  tools/run-logged.sh        (then search, then quit)")
        return
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    print(f"log     : {path}  ({len(lines)} lines)")
    hits = []
    for i, ln in enumerate(lines):
        if any(m in ln for m in ERROR_MARKERS):
            hits.append(i)
    if not hits:
        print()
        print("No exception, no traceback, no ERROR line was printed at all.")
        print("So the search did not fail loudly — it returned an empty list quietly.")
        print("In that case the difference is in the documents, not in the code path:")
        print("  python3 tools/bok2shamela.py doccompare")
        return
    # group neighbouring lines
    blocks, cur = [], [hits[0]]
    for i in hits[1:]:
        if i - cur[-1] <= 6:
            cur.append(i)
        else:
            blocks.append(cur)
            cur = [i]
    blocks.append(cur)
    print(f"errors  : {len(blocks)} block(s)")
    print()
    for n, block in enumerate(blocks[-6:], 1):
        lo = max(0, block[0] - 2)
        hi = min(len(lines), block[-1] + 6)
        print(f"--- block {n}  (line {lo + 1}) " + "-" * 40)
        for ln in lines[lo:hi]:
            print("   " + ln[:200])
        print()
    if len(blocks) > 6:
        print(f"(showing the last 6 of {len(blocks)} blocks)")
    print("A traceback that mentions `lucene`, `index` or `NoneType` while the word is")
    print("being searched is the answer: it names the field or the call the reader died on.")


def cmd_searchcheck(args):
    if getattr(args, "word", None):
        return search_word_report(args)
    """Read-only: show, for every gate the app applies before a search may return
    a book, whether that book passes — so a missing result can be explained
    without guessing."""
    paths = app_paths(args.app_home)
    db = sqlite3.connect(paths["master"])
    db.row_factory = sqlite3.Row

    total = db.execute("SELECT COUNT(*) FROM book").fetchone()[0]
    in_scope = [r[0] for r in db.execute(SEARCH_SCOPE_SQL)]
    print(f"library    : {paths['master']}")
    print(f"books      : {total}   reachable by search (app scope SQL): {len(in_scope)}")
    print("scope SQL  : " + " ".join(SEARCH_SCOPE_SQL.split()))
    no_author = db.execute("""SELECT COUNT(*) FROM book b
                              LEFT JOIN author a ON a.author_id=b.main_author
                              WHERE a.author_id IS NULL""").fetchone()[0]
    not_downloaded = db.execute("SELECT COUNT(*) FROM book WHERE COALESCE(major_ondisk,0) <= 0").fetchone()[0]
    hidden_out = db.execute("SELECT COUNT(*) FROM book WHERE hidden NOT IN "
                            "(0,2,4,6,8,10,12,14)").fetchone()[0]
    print(f"  - excluded because main_author has no author row : {no_author}")
    print(f"  - excluded because major_ondisk <= 0            : {not_downloaded}")
    print(f"  - excluded because hidden is not a 'show' value  : {hidden_out}")

    structures = 0
    if os.path.isdir(paths["book_dir"]):
        for _root, _dirs, files in os.walk(paths["book_dir"]):
            structures += sum(1 for f in files if f.endswith(".db"))
    print(f"  - books with a structure file on disk            : {structures}")
    downloaded = total - not_downloaded
    if structures and abs(structures - downloaded) > max(10, downloaded * 0.1):
        print(f"    note: the catalogue says {downloaded} book(s) are downloaded but {structures}")
        print("          structure file(s) exist. If the app reads books that it does not count")
        print("          as downloaded here, this build marks them some other way and the")
        print("          'reachable by search' number above understates your library.")

    forced = arrangement_signature(db)
    if forced:
        print()
        print("! FORCED ARRANGEMENT DETECTED (book_date rewritten as 1..N):")
        for cid, cname, n in forced:
            print(f"    category {cid} «{cname}» — all {n} books now carry dates 1..{n}")
        print("    the real years are gone from book_date; any search scoped by")
        print("    period/century hides these books, and the book card shows a wrong")
        print("    'تاريخ النشر'. Undo it in the editor: rail → «الترتيب» / Order tab")
        print("    → «إرجاع التواريخ الحقيقية» / Restore the real dates.")

    # which books to inspect ------------------------------------------------
    if args.id:
        ids = [int(x) for x in str(args.id).replace(",", " ").split()]
    else:
        ids = [r[0] for r in db.execute(
            "SELECT book_id FROM book WHERE book_id >= 900001 ORDER BY book_id")]
        if not ids:
            ids = [r[0] for r in db.execute("SELECT book_id FROM book ORDER BY book_id DESC")]
    ids = ids[:args.limit]
    if not ids:
        print("\nno book to inspect")
        db.close()
        return

    # index side (needs java 21 + the tool) ---------------------------------
    tool = store = None
    try:
        lucene = find_lucene(paths["home"])
        tool = java_tool(paths, lucene)
        store = paths["store"]
        if not os.path.isdir(os.path.join(store, "page")):
            print(f"\n(index not found at {store} — is this the right app folder?)")
            tool = None
    except SystemExit:
        tool = None

    JVM_NOISE = ("Picked up JAVA_TOOL_OPTIONS", "Picked up _JAVA_OPTIONS", "WARNING",
                 "OpenJDK", "Java HotSpot", "restricted method")

    def clean(text):
        keep = [ln for ln in (text or "").splitlines()
                if ln.strip() and not any(n in ln[:70] for n in JVM_NOISE)]
        return "\n".join(keep).strip()

    def jrun(*cmd):
        res = subprocess.run(" ".join(cmd), shell=True, capture_output=True, text=True,
                             env=dict(os.environ, JAVA_TOOL_OPTIONS="-Dstdout.encoding=UTF-8"))
        return clean(res.stdout), clean(res.stderr)

    def jcount(index_dir):
        """numDocs of one Lucene index, or None when it does not exist."""
        if not os.path.isdir(index_dir):
            return None
        out, _err = jrun(f'{tool} count "{index_dir}"')
        m = re.search(r"numDocs=(\d+)", out)
        return int(m.group(1)) if m else None

    if tool:
        print()
        print("index totals — what a search can actually read")
        totals = {}
        for leaf in ("page", "title", "book", "s_book"):
            totals[leaf] = jcount(os.path.join(store, leaf))
            print(f"    store/{leaf:<7}: " +
                  ("missing" if totals[leaf] is None else f"{totals[leaf]} documents"))
        if totals.get("page") == 0:
            print("    !! the page index is EMPTY: no book text is indexed at all, so no text")
            print("       search can return a hit — from any book, imported or official.")
        elif totals.get("page"):
            print(f"    {totals['page']} page documents are searchable, and {structures} book(s) have")
            print("    a structure file on disk. A wide gap between those two numbers means the")
            print("    catalogue and the index disagree about which books are really available.")

    print()
    print(f"inspecting {len(ids)} book(s){'' if args.id else ' (installed by this tool, newest first)'}")
    failures = 0
    for book_id in ids:
        head = db.execute("SELECT book_name, book_date, book_category FROM book WHERE book_id=?",
                          (book_id,)).fetchone()
        if head is None:
            print()
            print(f"[MISS] {book_id}  is not in master.db at all — nothing to search for")
            failures += 1
            continue
        ok, gates = search_gates(db, book_id)
        label = head[0]
        print()
        print(f"[{'OK  ' if ok else 'FAIL'}] {book_id}  {label}   (category {head[2] if head else '?'}, date {head[1] if head else '?'})")
        for gate, passed, detail, soft in gates:
            label = "PASS" if passed else ("WARN" if not soft else "FAIL")
            print(f"   {label}  {gate}")
            if detail:
                print(f"         {detail}")
        if not ok:
            failures += 1
        if tool:
            page_dir = os.path.join(store, "page")
            out, err = jrun(f'{tool} dumpbook "{page_dir}" {book_id} 1')
            m = re.search(r"docs for book \d+: (\d+)", out or "")
            in_index = int(m.group(1)) if m else None
            struct = os.path.join(paths["book_dir"], str(book_id % 1000).zfill(3),
                                  f"{book_id}.db")
            pages = None
            if os.path.isfile(struct):
                try:
                    sdb = sqlite3.connect(struct)
                    pages = sdb.execute("SELECT COUNT(*) FROM page").fetchone()[0]
                    sdb.close()
                except sqlite3.Error:
                    pages = None
            detail = (f"{in_index} docs in the index" if in_index is not None
                      else (out or err or "the index tool gave no answer")[:90])
            if pages is not None:
                detail += (f", {pages} pages in the structure file"
                           + ("" if in_index == pages else "   <- MISMATCH"))
            print(f"   {'PASS' if in_index else 'FAIL'}  page index holds this book's pages   ({detail})")
            body, _ = jrun(f'{tool} get "{page_dir}" "{book_id}-1" body')
            print(f"   {'PASS' if body.startswith('body=') else 'FAIL'}  first page text is stored (search can read it back)")
            biblio, _ = jrun(f'{tool} get "{os.path.join(store, "book")}" {book_id} body_store')
            print(f"   {'PASS' if biblio.startswith('body_store=') else 'FAIL'}  book-info document exists")
            short, _ = jrun(f'{tool} get "{os.path.join(store, "s_book")}" {book_id} id')
            print(f"   {'PASS' if short.startswith('id=') else 'FAIL'}  short-name document exists (book-name filter)")
        else:
            print("   (index checks skipped: java 21 / lucene jar / store/ not found here)")

    print()
    if failures:
        print(f"{failures} of {len(ids)} book(s) cannot be returned by a search. Read the FAIL lines:")
        print("  * missing `author` row / major_ondisk / hidden -> `repair` or re-run `install`")
        print("  * book_date no longer the author's death year -> a forced arrangement is in the")
        print("    way; undo it in the editor: rail -> «الترتيب» / Order tab -> «إرجاع التواريخ")
        print("    الحقيقية» / Restore the real dates, then search again.")
    else:
        print("every inspected book passes the catalogue gates the search uses.")
        if tool:
            print("The documents are in the index too, so if a *text* search still misses them the")
            print("query itself differs: Shamela's default search is exact-word, the «متشابه»")
            print("(stemmed) mode matches m_body — see HOW-TO-ADD-BOOKS.md §7.")
    db.close()


def remove_one(paths, tool, book_id):
    master = paths["master"]
    db = sqlite3.connect(master)
    try:
        db.execute("DELETE FROM book WHERE book_id=?", (book_id,))
        db.execute("DELETE FROM author_book WHERE book_id=?", (book_id,))
        try:
            db.execute("DELETE FROM coauthor_book WHERE book_id=?", (book_id,))
        except sqlite3.Error:
            pass
        db.commit()
    finally:
        db.close()
    structure = os.path.join(paths["book_dir"], str(book_id % 1000).zfill(3),
                             f"{book_id}.db")
    if os.path.exists(structure):
        os.unlink(structure)
    subprocess.run(f'{tool} delete "{paths["store"]}" {book_id}',
                   shell=True, capture_output=True, text=True)
    try:
        old_state_prune_app_ids([book_id], app_home=paths.get("home"))
    except Exception:
        pass




def cmd_relabel(args):
    """Change a book's title, author and category without reinstalling it."""
    paths = app_paths(args.app_home)
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)
    book_id = args.id

    db = sqlite3.connect(paths["master"])
    row = db.execute("SELECT book_name, book_category, book_date, main_author, authors "
                     "FROM book WHERE book_id=?", (book_id,)).fetchone()
    db.close()
    if not row:
        sys.exit(f"error: book {book_id} is not in master.db")
    old_name, old_cat, old_date, old_author, old_authors = row

    name = args.name or old_name
    death = args.date or (old_date if old_date not in (None, 99999) else None)

    author_id = old_author
    if args.author:
        author_id = pick_author(paths["master"], args.author, death or 99999)
        if author_id == old_author:
            rename_author(paths["master"], author_id, args.author, death)
    elif args.date:
        rename_author(paths["master"], author_id, None, death)

    category = old_cat
    if args.category is not None or args.category_name:
        category = resolve_category(paths["master"], args.category, args.category_name)

    author_names = (db_name := args.author) or ""
    if not author_names:
        d = sqlite3.connect(paths["master"])
        r = d.execute("SELECT author_name FROM author WHERE author_id=?", (author_id,)).fetchone()
        d.close()
        author_names = r[0] if r else "مؤلف مجهول"

    db = sqlite3.connect(paths["master"])
    db.execute("UPDATE book SET book_name=?, book_category=?, book_date=?, "
               "main_author=?, authors=? WHERE book_id=?",
               (name, category, death or old_date, author_id, str(author_id), book_id))
    db.execute("DELETE FROM author_book WHERE book_id=?", (book_id,))
    db.execute("INSERT OR IGNORE INTO author_book (author_id, book_id) VALUES (?,?)",
               (author_id, book_id))
    db.commit()
    db.close()
    print(f"book {book_id}: name='{name}'  author='{author_names}' ({author_id})  "
          f"category={category}")

    # the book index carries the same strings, so refresh it
    betaka = ""
    res = subprocess.run(f'{tool} get "{os.path.join(paths["store"], "book")}" {book_id} body_store',
                         shell=True, capture_output=True, text=True,
                         env=dict(os.environ, JAVA_TOOL_OPTIONS="-Dstdout.encoding=UTF-8"))
    out = (res.stdout or "").strip()
    if out.startswith("body_store="):
        betaka = out.split("=", 1)[1]
        if betaka == "<null>":
            betaka = ""
    if args.betaka is not None:
        betaka = args.betaka
    elif betaka:
        # keep the .bok's bibliography text but restate the title/author lines
        lines = betaka.replace("\r", "\n").split("\n")
        for i, line in enumerate(lines):
            if line.strip().startswith("الكتاب") and ":" in line:
                lines[i] = "الكتاب : " + name
            elif line.strip().startswith("المؤلف") and ":" in line:
                lines[i] = "المؤلف : " + author_names
        betaka = "\r".join(lines)
    with tempfile.TemporaryDirectory() as tmp:
        book = type("B", (), {})()
        book.name, book.author, book.betaka = name, author_names, betaka
        index_book_meta(paths, tool, book, book_id, tmp, author_id, death or 99999)
    print("Restart Shamela to see the change.")

def cmd_repair(args):
    """Fix the catalogue metadata of books that are already installed, without
    touching the structure file or the indexes."""
    paths = app_paths(args.app_home)
    master = paths["master"]
    if args.date:
        d, m, y = (int(x) for x in args.date.replace("-", "/").split("/"))
        stamp = f"{d:02d}{m:02d}{y:04d}"
    else:
        stamp = meta_date()
    db = sqlite3.connect(master)
    if args.id:
        ids = [args.id]
    else:
        ids = [r[0] for r in db.execute(
            "SELECT book_id FROM book WHERE book_id >= ? ORDER BY book_id", (MINE,))]
    if not ids:
        print("nothing to repair (no book had an id >= 900001)")
        return
    shutil.copy2(master, master + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    fixed = 0
    for book_id in ids:
        row = db.execute("SELECT meta_data, book_date FROM book WHERE book_id=?",
                         (book_id,)).fetchone()
        if not row:
            print(f"  book {book_id}: not in master.db, skipped")
            continue
        if meta_date_ok(row[0]):
            print(f"  book {book_id}: meta_data already fine ({row[0]})")
            continue
        db.execute("UPDATE book SET meta_data=? WHERE book_id=?",
                   (json.dumps({"date": stamp}, ensure_ascii=False), book_id))
        fixed += 1
        print(f"  book {book_id}: meta_data -> {stamp}")
    db.commit()
    db.close()
    print(f"{fixed} book(s) repaired; restart Shamela.")



def cmd_installed(args):
    """List the books this tool installed, with the id the app uses for them."""
    paths = app_paths(args.app_home)
    db = sqlite3.connect(paths["master"])
    rows = db.execute("""
        SELECT b.book_id, b.book_name, b.book_category, c.category_name,
               a.author_name, b.book_date
          FROM book b
          LEFT JOIN category c ON c.category_id = b.book_category
          LEFT JOIN author   a ON a.author_id   = b.main_author
         WHERE b.book_id >= ?
         ORDER BY b.book_id""", (MINE,)).fetchall()
    db.close()
    if not rows:
        print("no books installed by this tool yet (ids >= 900001)")
        return
    print(f"{len(rows)} book(s) installed by this tool:\n")
    for book_id, name, cat_id, cat_name, author, date in rows:
        structure = os.path.join(paths["book_dir"], str(book_id % 1000).zfill(3),
                                 f"{book_id}.db")
        pages = "-"
        if os.path.isfile(structure):
            try:
                s = sqlite3.connect(structure)
                pages = s.execute("SELECT COUNT(*) FROM page").fetchone()[0]
                s.close()
            except Exception:
                pages = "?"
        print(f"  id {book_id}  {name}")
        print(f"      author   : {author or '?'}"
              f"{'' if date in (None, 99999) else f'  (ت {date})'}")
        print(f"      category : {cat_id} {cat_name or ''}")
        print(f"      pages    : {pages}   file: database/book/"
              f"{book_id % 1000:03d}/{book_id}.db")

def cmd_remove(args):
    paths = app_paths(args.app_home)
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)
    master = paths["master"]
    shutil.copy2(master, master + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    if args.all:
        db = sqlite3.connect(master)
        ids = [r[0] for r in db.execute(
            "SELECT book_id FROM book WHERE book_id >= ? ORDER BY book_id", (MINE,))]
        db.close()
        if not ids:
            print("nothing to remove (no book had an id >= 900001)")
            return
        print(f"removing {len(ids)} book(s): {ids[0]}..{ids[-1]}")
        for i in ids:
            remove_one(paths, tool, i)
        print(f"{len(ids)} book(s) removed")
        return
    book_id = args.id
    structure = os.path.join(paths["book_dir"], str(book_id % 1000).zfill(3),
                             f"{book_id}.db")
    db = sqlite3.connect(master)
    row = db.execute("SELECT book_name FROM book WHERE book_id=?",
                     (book_id,)).fetchone()
    db.close()
    if not row and not os.path.exists(structure):
        print(f"book {book_id}: nothing to remove (no catalogue row, no structure file)")
        return
    if args.keep_index:
        # leave the search index alone, drop the catalogue row + structure file
        db = sqlite3.connect(master)
        try:
            db.execute("DELETE FROM book WHERE book_id=?", (book_id,))
            db.execute("DELETE FROM author_book WHERE book_id=?", (book_id,))
            try:
                db.execute("DELETE FROM coauthor_book WHERE book_id=?", (book_id,))
            except sqlite3.Error:
                pass
            db.commit()
        finally:
            db.close()
        if os.path.exists(structure):
            os.unlink(structure)
        try:
            old_state_prune_app_ids([book_id], app_home=paths.get("home"))
        except Exception:
            pass
    else:
        remove_one(paths, tool, book_id)
    print(f"book {book_id} removed" + (f"  «{row[0]}»" if row else ""))


def structure_titles(paths, book_id):
    """{title_id: (page, parent)} from the book's own structure database."""
    path = os.path.join(paths["book_dir"], str(book_id % 1000).zfill(3),
                        f"{book_id}.db")
    if not os.path.isfile(path):
        return {}
    try:
        db = sqlite3.connect(path)
        rows = db.execute("SELECT id, page, parent FROM title").fetchall()
        db.close()
    except Exception:
        return {}
    return {int(r[0]): (r[1], r[2]) for r in rows}


def run_tool(cmd, what):
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if res.returncode != 0:
        sys.exit(f"error: {what} failed\n{(res.stderr or res.stdout or '').strip()[:800]}")
    return res


def reindex_one(paths, tool, book_id, backup_dir, dry=False):
    """Rewrite one installed book's index documents with the app's analyzers.

    The page text is not taken from the .bok: body/foot/comment are *stored*
    fields, so the book can be exported straight out of the index and written
    back through the app's own analysis chain.  The export is saved under
    database/backups/ first — that file is the rollback (the text, page ids and
    titles are all in it).
    """
    store = paths["store"]
    dump = os.path.join(backup_dir, f"{book_id}.tsv")
    if dry:
        print(f"  [dry] would export book {book_id} to {dump} and re-add it")
        return
    res = run_tool(f'{tool} export "{store}" {book_id} "{dump}"',
                   f"export of book {book_id}")
    pages, titles, meta = [], [], None
    with open(dump, encoding="utf-8") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if parts[0] == "META":
                meta = parts[1:6]
            elif parts[0] == "PAGE":
                pages.append(parts)
            elif parts[0] == "TITLE":
                titles.append(parts)
    if not meta:
        sys.exit(f"error: book {book_id}: the export has no META line")

    # titles: text from the index, parent/order from the structure database
    struct = structure_titles(paths, book_id)
    payload = os.path.join(backup_dir, f"{book_id}.payload.tsv")
    with open(payload, "w", encoding="utf-8") as fh:
        fh.write("BOOK\t{}\t{}\t{}\t{}\t{}\t{}\n".format(book_id, *meta))
        for p in pages:
            fh.write("\t".join(p) + "\n")
        for t in titles:
            title_id = int(t[1])
            page = struct.get(title_id, (t[2], 0))[0] or t[2]
            parent = struct.get(title_id, (None, 0))[1] or 0
            fh.write(f"TITLE\t{title_id}\t{page}\t{parent}\t{t[4]}\n")
        fh.write("END\n")

    run_tool(f'{tool} delete "{store}" {book_id}', f"delete of book {book_id}")
    add = run_tool(f'{tool} add "{store}" "{payload}"', f"re-add of book {book_id}")
    info = [l for l in (add.stderr or "").splitlines() if "[ShamelaIndex] analyzer" in l]
    print("  " + (add.stdout or "").strip()
          + ("   [" + info[-1].split("analyzer: ", 1)[-1] + "]" if info else ""))


def book_doc_text(paths, tool, book_id):
    """The bibliography (body_store) and hint text stored in the book index.

    `delete` drops the book/s_book documents as well, so this has to be read
    *before* the page documents are rewritten.
    """
    out = {}
    res = subprocess.run(f'{tool} getb64 "{os.path.join(paths["store"], "book")}" '
                         f'{book_id} body_store hint', shell=True,
                         capture_output=True, text=True)
    for line in (res.stdout or "").splitlines():
        if "=" not in line:
            continue
        name, raw = line.split("=", 1)
        raw = raw.strip()
        if raw in ("", "-", "MISSING"):
            out[name] = ""
        else:
            out[name] = base64.b64decode(raw).decode("utf-8", "replace")
    return {"body_store": out.get("body_store", ""), "hint": out.get("hint", "")}


def reindex_meta(paths, tool, book_id, saved=None):
    """Re-write the `book` / `s_book` documents (title + author search) from the
    catalogue, reusing the bibliography text already stored in the book index."""
    saved = saved if saved is not None else book_doc_text(paths, tool, book_id)
    stored = saved.get
    db = sqlite3.connect(paths["master"])
    row = db.execute("SELECT b.book_name, b.book_date, b.main_author, "
                     "(SELECT author_name FROM author WHERE author_id=b.main_author) "
                     "FROM book b WHERE b.book_id=?", (book_id,)).fetchone()
    db.close()
    if not row:
        return
    name, date, author, author_name = row
    b64 = lambda v: base64.b64encode((v or "").encode("utf-8")).decode("ascii")
    meta = [("id", str(book_id)), ("date", str(date if date not in (None, "") else 99999)),
            ("author", str(author or 0)), ("name", name or ""),
            ("author_names", author_name or "مؤلف مجهول"),
            ("bibliography", stored("body_store", "")), ("hint", stored("hint", ""))]
    meta_path = os.path.join(paths["store"], "..", f".reindex-meta-{book_id}.tsv")
    meta_path = os.path.abspath(meta_path)
    with open(meta_path, "w", encoding="utf-8") as fh:
        for k, v in meta:
            fh.write(f"{k}\t{b64(v)}\n")
    subprocess.run(f'{tool} bookdoc "{os.path.join(paths["store"])}" "{meta_path}"',
                   shell=True, capture_output=True, text=True)
    os.unlink(meta_path)


HAMZA_LETTERS = "أإآؤئةى"


def sample_hamza_word(paths, tool, book_id, pages=4):
    """A word from this book that carries one of the letters the analyser splits
    on — the kind of word that used to answer 0 hits."""
    cmd = f'{tool} sample "{paths["store"]}" {book_id} {pages}'
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    for line in (res.stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            text = base64.b64decode(line).decode("utf-8", "replace")
        except Exception:
            continue
        for w in text.split():
            w = w.strip("،.؛:!؟()[]«»\"'\u200f\u200e-")
            if len(w) < 4:
                continue
            if any(ch in HAMZA_LETTERS for ch in w):
                return w
    return None


def shapes_report(paths, tool, book_id):
    """(word, split, as typed, folded) for one word of this book, or None."""
    word = sample_hamza_word(paths, tool, book_id)
    if not word:
        return None
    res = query_word(paths, tool, word, book_id)
    if not res:
        return None
    return word, res["hits"], res["raw_hits"], res["fold_hits"]


def cmd_reindex(args):
    """Make already-installed books searchable the way the app searches them."""
    paths = app_paths(args.app_home)
    lucene = find_lucene(paths["home"])
    tool = java_tool(paths, lucene)
    if args.all or getattr(args, "mine", False):
        ids = []
        if not getattr(args, "mine", False):
            # every book that really has page documents, whatever its id:
            # a library also holds books this tool never installed, and those
            # are left in the old whole-word shape by a --mine run.
            res = subprocess.run(f'{tool} pages "{paths["store"]}"', shell=True,
                                 capture_output=True, text=True)
            for line in (res.stdout or "").splitlines():
                if not line.startswith("books="):
                    continue
                for item in line.split("\t"):
                    if not item.startswith("list="):
                        continue
                    # list=2632:5:2632-1 900001:5:900001-1
                    for pair in item[5:].replace(",", " ").split():
                        if ":" in pair:
                            try:
                                ids.append(int(pair.split(":", 1)[0]))
                            except ValueError:
                                pass
        if getattr(args, "mine", False) or not ids:
            db = sqlite3.connect(paths["master"])
            ids = [r[0] for r in db.execute(
                "SELECT book_id FROM book WHERE book_id >= ? ORDER BY book_id", (MINE,))]
            db.close()
        ids = sorted(set(ids))
    else:
        ids = [args.id]
    if not ids:
        print("no books with page documents in this index — nothing to reindex")
        return
    backup_dir = os.path.join(paths["home"], "database", "backups",
                              "reindex-" + time.strftime("%Y%m%d-%H%M%S"))
    if not args.dry_run:
        os.makedirs(backup_dir, exist_ok=True)
        shutil.copy2(paths["master"], paths["master"] + ".bak-"
                     + time.strftime("%Y%m%d-%H%M%S"))
    print(f"app home : {paths['home']}")
    print(f"java     : {tool.split()[0]}")
    print(f"books    : {len(ids)}  ({ids[0]}..{ids[-1]})")
    if not args.dry_run:
        print(f"backup   : {backup_dir}   (one .tsv per book: the text as indexed)")
    print()
    ghosts = []
    for book_id in ids:
        db = sqlite3.connect(paths["master"])
        row = db.execute("SELECT book_name FROM book WHERE book_id=?",
                         (book_id,)).fetchone()
        db.close()
        structure = os.path.join(paths["book_dir"], str(book_id % 1000).zfill(3),
                                 f"{book_id}.db")
        if not row and not os.path.exists(structure):
            ghosts.append(book_id)
            print(f"  {book_id}  (deleted from the library — only its index "
                  f"documents are left)")
            continue
        print(f"  {book_id}  {row[0] if row else '(not in the catalogue)'}")
        saved = {} if args.dry_run else book_doc_text(paths, tool, book_id)
        reindex_one(paths, tool, book_id, backup_dir, args.dry_run)
        if not args.dry_run:
            reindex_meta(paths, tool, book_id, saved)
            shaped = shapes_report(paths, tool, book_id)
            if shaped:
                word, split, raw, fold = shaped
                ok = min(split, raw, fold) > 0
                print(f"       shapes  «{word}»  split {split} · as typed {raw}"
                      f" · folded {fold}   {'OK' if ok else 'FAILED'}")
                if not ok:
                    print("       ^ this book was NOT written with the 2.9 indexer —")
                    print("         check that tools/ is the folder from the 2.9 zip")
    if ghosts:
        print()
        if args.purge_ghosts:
            for book_id in ghosts:
                subprocess.run(f'{tool} delete "{paths["store"]}" {book_id}',
                               shell=True, capture_output=True, text=True)
            print(f"dropped the documents of {len(ghosts)} deleted book(s): "
                  + ", ".join(str(g) for g in ghosts))
        else:
            print(f"{len(ghosts)} book(s) in the index are no longer in the library.")
            print("Their documents make counts lie and can sit in the results.")
            print("Add --purge-ghosts to drop them:")
            print("  reindex --all --purge-ghosts")
    print("\ndone — restart Shamela and try the words that used to answer 0 hits.")
    if not args.dry_run:
        print(f"if anything looks wrong, the exported text is in {backup_dir}")


def cmd_sync_sbook(args):
    """Fast-rebuild database/store/s_book (book-name search index) with whole-word
    forms so searches with ة / أ / إ / آ / ى / ؤ / ئ work without needing a trailing
    space in Shamela's book picker."""
    paths = app_paths(args.app_home)
    tools = helper_dir(paths)
    java = find_java(paths["home"])
    jars = app_jars(paths["home"])
    if fastimport is not None:
        fastimport.ensure_fast_index_class(tools, java, jars)

    db = sqlite3.connect(paths["master"])
    try:
        authors = dict(db.execute("SELECT author_id, author_name FROM author").fetchall())
        ab = {}
        for aid, bid in db.execute("SELECT author_id, book_id FROM author_book").fetchall():
            ab.setdefault(bid, []).append(aid)
        rows = db.execute(
            "SELECT book_id, book_name, main_author, authors, major_ondisk FROM book ORDER BY book_id"
        ).fetchall()
    finally:
        db.close()

    ondisk_files = set()
    bdir = paths.get("book_dir")
    if bdir and os.path.isdir(bdir):
        for root_d, _, files in os.walk(bdir):
            for fn in files:
                if fn.endswith(".db") and fn[:-3].isdigit():
                    ondisk_files.add(int(fn[:-3]))

    b64 = lambda s: base64.b64encode((s or "").encode("utf-8")).decode("ascii")
    tsv_fd, tsv_path = tempfile.mkstemp(prefix="sbook-sync-", suffix=".tsv")
    ondisk_count = 0
    try:
        with os.fdopen(tsv_fd, "w", encoding="utf-8") as fh:
            for bid, name, main_a, auth_str, major_ondisk in rows:
                aids = []
                if main_a:
                    aids.append(int(main_a))
                for tok in str(auth_str or "").replace("،", ",").split(","):
                    tok = tok.strip()
                    if tok.isdigit() and int(tok) not in aids:
                        aids.append(int(tok))
                for aid in ab.get(bid, []):
                    if aid not in aids:
                        aids.append(aid)
                anames = " ".join(authors.get(a, "") for a in aids if authors.get(a))
                is_on = bool((major_ondisk or 0) > 0 or bid in ondisk_files)
                if is_on:
                    ondisk_count += 1
                fh.write(f"{bid}\t{b64(name or '')}\t{b64(anames)}\t{'1' if is_on else '0'}\n")

        print(f"app home  : {paths['home']}")
        print(f"catalogue : {len(rows)} books ({ondisk_count} on-disk)")
        if args.dry_run:
            print("dry-run   : would rewrite s_book entries with whole-word + app-analyzer forms")
            return
        sbook_dir = os.path.join(paths["store"], "s_book")
        if os.path.isdir(sbook_dir):
            bak_dir = os.path.join(paths["home"], "database", "backups",
                                   "sbook-" + time.strftime("%Y%m%d-%H%M%S"))
            os.makedirs(os.path.dirname(bak_dir), exist_ok=True)
            shutil.copytree(sbook_dir, bak_dir)
            print(f"backup    : {bak_dir}")
        cp = os.pathsep.join([tools] + jars)
        raw_opts = os.environ.get("SHAMELA_JAVA_OPTS", "")
        opts = shlex.split(raw_opts) if raw_opts.strip() else []
        for flag in ("-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8"):
            if not any(o.startswith(flag.split("=")[0]) for o in opts):
                opts.append(flag)
        cmd = [java] + opts + ["-cp", cp, "ShamelaFastIndex", "sync-sbook", paths["store"], tsv_path]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0:
            err = ((res.stderr or "") + "\n" + (res.stdout or "")).strip()
            if "LockObtainFailed" in err or "Lock held" in err:
                sys.exit("error: s_book is locked — close Shamela completely and try again")
            sys.exit(f"error: sync-sbook failed ({res.returncode}):\n{err[:800]}")
        print((res.stdout or "").strip())
    finally:
        try:
            os.unlink(tsv_path)
        except OSError:
            pass


def _match_key(text):
    """Fold a title down to something comparable: no diacritics, no hamza
    variants, no punctuation, single spaces."""
    s = norm_ar(text or "")
    s = re.sub(r"[^\w\s\u0600-\u06FF]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_catalogue_names(master):
    """[(book_id, book_name, author_name, title_key, author_key)] for the whole
    catalogue, folded once so the per-book comparison stays cheap."""
    db = sqlite3.connect(master)
    rows = db.execute("""
        SELECT b.book_id, b.book_name, COALESCE(a.author_name, '')
          FROM book b LEFT JOIN author a ON a.author_id = b.main_author""").fetchall()
    db.close()
    return [(bid, name or "", author or "", _match_key(name), _match_key(author))
            for bid, name, author in rows]


EDITION_STOP = {
    # publishing boilerplate
    "دار", "مؤسسة", "مكتبه", "شركه", "الطبعه", "طبعه", "نسخه", "الاولي",
    "الاولي", "الاولى", "الثانيه", "الثالثه", "الرابعه", "الخامسه", "الاخيره",
    "عدد", "الاجزاء", "جزء", "الكتاب", "المؤلف", "المحقق", "الناشر", "تحقيق",
    "تعليق", "شرح", "ومعه", "مع", "عن", "باضافه", "مصوره", "ترقيم", "كالتالي",
    "وهو", "ضمن", "خدمه", "التخريج", "ومتن", "مرتبط", "بشرحيه", "الطبعه",
    # markers and particles
    "ط", "ت", "ن", "ص", "د", "ا", "بن", "ابن", "ابو", "ابي", "ام",
    # given names too common to identify an edition
    "محمد", "احمد", "علي", "حسن", "حسين", "عبد", "عبدالله", "الله", "مصطفي",
    "المتوفي", "توفي", "هـ", "ه",
}


def edition_tokens(text):
    """Distinctive words that identify a *printing* of a book: publisher,
    editor (muhaqqiq) and the «- ط …» / «- ت …» tags the library puts in titles."""
    s = norm_ar(text or "")
    s = re.sub(r"[^\w\s\u0600-\u06FF]", " ", s)
    out = set()
    for word in s.split():
        w = word.strip("_")
        if len(w) < 3 or w in EDITION_STOP or w.isdigit():
            continue
        out.add(w)
    return out


def edition_from_betaka(betaka):
    """The old files describe their printing in betaka lines: الناشر / المحقق /
    الطبعة.  «مع الكتاب» is a *companion* commentary, not this printing, so it
    is deliberately ignored."""
    tokens = set()
    for line in (betaka or "").splitlines():
        head = line.strip()
        for field in ("الناشر", "المحقق", "الطبعة"):
            if head.startswith(field):
                tokens |= edition_tokens(head.split(":", 1)[-1])
    return tokens


def edition_from_title(name):
    """«صحيح البخاري - ط السلطانية» -> {السلطانية}; the base title alone -> {}."""
    parts = re.split(r"\s+-\s+", name or "")
    return edition_tokens(" ".join(parts[1:])) if len(parts) > 1 else set()


def _word_aligned(short, long_):
    """True when `short` appears in `long_` on whole-word boundaries."""
    i = long_.find(short)
    if i < 0:
        return False
    return (i == 0 or long_[i - 1] == " ") and \
           (i + len(short) == len(long_) or long_[i + len(short)] == " ")


def find_existing_books(cache, title, author=None, edition=None, threshold=0.9):
    """Books already in the catalogue that this one would duplicate.

    Returns a list of dicts {id, name, author, edition, same_edition}, the
    same-printing ones first.  `edition` is the token set of *this* file; a
    match carries the library entry's own tokens so the caller can tell
    «the library has this exact printing» from «the library has another
    publisher's edition of the same work».
    """
    key = _match_key(title)
    if not key:
        return []
    akey = _match_key(author) if author else ""
    out = []
    for bid, name, aname, k, their in cache:
        if not k:
            continue
        authors_compatible = (not akey or not their or akey == their
                              or akey in their or their in akey)
        if k == key:
            if authors_compatible:
                out.append((bid, name, aname, True))
            continue
        ratio = None
        if (abs(len(k) - len(key)) <= max(8, len(key) // 3)
                and (key[:2] == k[:2] or key[-2:] == k[-2:])):
            ratio = difflib.SequenceMatcher(None, key, k).ratio()
        short, long_ = (key, k) if len(key) <= len(k) else (k, key)
        same_work = False
        if ratio is not None and ratio >= threshold:
            same_work = True
        elif long_.startswith(short) and (len(long_) == len(short)
                                          or long_[len(short)] == " "):
            same_work = len(short) >= 8 and authors_compatible
        elif len(short) >= 15 and authors_compatible and _word_aligned(short, long_):
            same_work = True
        if same_work:
            out.append((bid, name, aname, False))

    matches = []
    for bid, name, aname, is_exact in out:
        lib_tokens = edition_from_title(name)
        if not edition or not lib_tokens:
            same_edition = True          # printing unknown on one side: be safe
        else:
            same_edition = bool(edition & lib_tokens)
        matches.append({"id": bid, "name": name, "author": aname,
                        "edition": lib_tokens, "same_edition": same_edition,
                        "exact": is_exact})
    matches.sort(key=lambda m: (not m["same_edition"], m["id"]))
    return matches


def describe_existing(hit):
    """`hit` is a match dict from find_existing_books (or an old tuple)."""
    if isinstance(hit, dict):
        bid, name, aname = hit["id"], hit["name"], hit["author"]
    else:
        bid, name, aname = hit[0], hit[1], hit[2]
    origin = "official" if bid < ID_BAND_START else "imported earlier"
    who = f" — {aname}" if aname else ""
    return f"id {bid} «{name}»{who} ({origin})"


# --------------------------------------------------------------------------
# old Shamela 3.x library  (Files/main.mdb + Books/<id % 10>/<id>.mdb)
# --------------------------------------------------------------------------
#
# The old desktop Shamela kept a whole library in four places:
#
#   Files/main.mdb        catalogue:  table 0bok  one row per book
#                                     (bkid, cat, bk, betaka, auth, authno, ...)
#                                     table 0cat  the category list
#   Files/special.mdb     shared data: table Auth  (authid, auth, AD, inf, Lng)
#                                     plus Quran text, matn/sharh links, rijal
#   Books/<id % 10>/<id>.mdb
#                         the text of one book:  table book  (id, page, Hno, nass, Part)
#                                                table title (id, lvl, sub, tit)
#   Files/user.mdb        bookmarks, searches, history (not imported)
#
# Author ids are the same numbers the new app keeps in master.db author.author_id
# (the new app grew out of the old one), so a book keeps its author whenever that
# id already exists; only unknown authors are created.

AUTO_SUFFIX = " - مرقم آليا"      # old category twin for books without page numbers
OLD_STATE_NAME = "old-import-state.json"

# old 0cat name  ->  new app category name.  Names missing here are matched
# literally first (العقيدة, التاريخ, النحو والصرف, ...) and, when that fails,
# created as a new category so nothing is silently lumped together.
OLD_CAT_SYNONYM = {
    "التفاسير": "التفسير",
    "علوم القرآن": "علوم القرآن وأصول التفسير",
    "متون الحديث": "كتب السنة",
    "الأجزاء الحديثية": "كتب السنة",
    "كتب التخريج والزوائد": "التخريج والأطراف",
    "العلل والسؤالات": "العلل والسؤلات الحديثية",
    "مصطلح الحديث": "علوم الحديث",
    "أصول الفقه والقواعد الفقهية": "أصول الفقه",
    "فقه حنفي": "الفقه الحنفي",
    "فقه مالكي": "الفقه المالكي",
    "فقه شافعي": "الفقه الشافعي",
    "فقه حنبلي": "الفقه الحنبلي",
    "فقه عام": "الفقه العام",
    "الأخلاق والرقاق والأذكار": "الرقائق والآداب والأذكار",
    "السيرة والشمائل": "السيرة النبوية",
    "البلدان والجغرافيا": "البلدان والرحلات",
    "الغريب والمعاجم ولغة الفقه": "الغريب والمعاجم",
    "الأدب والبلاغة": "الأدب",
    "الدواوين الشعرية": "الشعر ودواوينه",
    "الجوامع والمجلات ونحوها": "الجوامع",
    "كتب إسلامية عامة": "كتب عامة",
}

_TASHKEEL = "\u064B\u064C\u064D\u064E\u064F\u0650\u0651\u0652\u0640"


def norm_ar(text):
    """Fold an Arabic name down to something that compares equal across the
    two applications' spelling habits (hamza forms, taa marbuta, diacritics)."""
    s = unicodedata.normalize("NFC", text or "")
    for ch in _TASHKEEL:
        s = s.replace(ch, "")
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ٱ", "ا"),
                 ("ى", "ي"), ("ة", "ه"), ("ؤ", "و"), ("ئ", "ي")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()


def _as_access(text):
    """Wrap ordinary unicode so decode_bok() hands it back untouched."""
    if not text:
        return text
    try:
        return text.encode("cp1256", "replace").decode("latin-1")
    except Exception:
        return text


def _col(table, name):
    """Column lookup that ignores the case differences between old book files."""
    for key in table:
        if key.lower() == name.lower():
            return table[key]
    return None


def find_old_root(path):
    """Locate the folder of an old Shamela install (the one holding Books/ and
    Files/main.mdb).  Accepts the root itself, or Files/, or Books/."""
    path = os.path.abspath(os.path.expanduser(path))
    seen = []
    for cand in (path, os.path.dirname(path), os.path.dirname(os.path.dirname(path))):
        if not cand or cand in seen:
            continue
        seen.append(cand)
        if not os.path.isdir(os.path.join(cand, "Books")):
            continue
        files = os.path.join(cand, "Files")
        names = {f.lower() for f in os.listdir(files)} if os.path.isdir(files) else set()
        if "main.mdb" in names or "main.mdb" in {f.lower() for f in os.listdir(cand)}:
            return cand
    return None


class OldLibrary:
    """Read-only view of an old Shamela install (powered by `fastjet`)."""

    CONTAINER_BYTES = 100 * 1024 * 1024

    def __init__(self, root):
        self.root = root
        self.books_dir = os.path.join(root, "Books")
        self.files_dir = os.path.join(root, "Files")
        self.archive_dir = os.path.join(root, "Archive")
        self.main_path = self._find("main.mdb")
        self.special_path = self._find("special.mdb")
        self._cat = None
        self._cats = None
        self._auth = None
        self._files = None
        self._containers = {}
        self._vol_readers = {}
        self._vol_lock = threading.RLock()

    def _find(self, name):
        for folder in (self.files_dir, self.root):
            if not os.path.isdir(folder):
                continue
            for entry in os.listdir(folder):
                if entry.lower() == name:
                    return os.path.join(folder, entry)
        return None

    def _volume_reader(self, path):
        olddb_mod = sys.modules.get("olddb")
        if olddb_mod is not None and hasattr(olddb_mod, "volume_reader"):
            return olddb_mod.volume_reader(path)
        with self._vol_lock:
            vr = self._vol_readers.get(path)
            if vr is None:
                import hashlib
                key = hashlib.sha1(os.path.abspath(path).encode("utf-8")).hexdigest()[:12]
                cache = os.path.join(tempfile.gettempdir(), f"shamela-editor-volpage-{key}.pickle")
                vr = fastjet.FastVolumeReader(path, cache_path=cache, decode_cp1256=False)
                self._vol_readers[path] = vr
            return vr

    def close_volumes(self):
        with self._vol_lock:
            for vr in self._vol_readers.values():
                try:
                    vr.close()
                except Exception:
                    pass
            self._vol_readers.clear()

    # -- catalogue ---------------------------------------------------------
    def catalogue(self):
        if self._cat is None:
            with fastjet.FastMDB(self.main_path, decode_cp1256=False) as db:
                if not db.has_table("0bok"):
                    sys.exit(f"error: no '0bok' table inside {self.main_path} — "
                             f"is this really an old Shamela folder?")
                t = db.parse_table("0bok")
            cols = list(t)
            if not cols:
                self._cat = []
            else:
                n = len(t["bkid"]) if "bkid" in t else len(next(iter(t.values())))
                self._cat = [{k: t[k][i] for k in cols} for i in range(n)]
        return self._cat

    def categories(self):
        if self._cats is None:
            out = {}
            with fastjet.FastMDB(self.main_path, decode_cp1256=False) as db:
                if db.has_table("0cat"):
                    t = db.parse_table("0cat")
                    ids = _col(t, "id") or []
                    names = _col(t, "name") or []
                    ords = _col(t, "catord")
                    for i in range(len(ids)):
                        cid = _opt_int(ids[i])
                        if cid is None:
                            continue
                        out[cid] = {
                            "name": decode_bok(names[i]) if i < len(names) else "",
                            "order": ords[i] if ords and i < len(ords) else None,
                        }
            self._cats = out
        return self._cats

    def authors(self):
        if self._auth is None:
            out = {}
            if self.special_path:
                with fastjet.FastMDB(self.special_path, decode_cp1256=False) as db:
                    if db.has_table("Auth"):
                        t = db.parse_table("Auth")
                        aids = _col(t, "authid") or []
                        anames = _col(t, "auth") or []
                        ads = _col(t, "AD")
                        infs = _col(t, "inf")
                        for i in range(len(aids)):
                            aid = _opt_int(aids[i])
                            if aid is None:
                                continue
                            ad = None
                            if ads and i < len(ads) and ads[i] not in (None, ""):
                                ad = _opt_int(ads[i])
                            out[aid] = {
                                "name": decode_bok(anames[i]) if i < len(anames) else "",
                                "death": ad,
                                "info": decode_bok(infs[i]) if infs and i < len(infs) else "",
                            }
            self._auth = out
        return self._auth

    def book_files(self, include_volumes=None):
        """{bkid: path} for every book whose text is actually present."""
        if self._files is None:
            files = {}
            volumes = {}
            olddb_mod = sys.modules.get("olddb")
            if include_volumes is None:
                # When olddb.scan() is caller, olddb.volume_index() handles volumes cleanly
                include_volumes = (olddb_mod is None or bool(getattr(olddb_mod, "_CONTAINERS", None)))

            def _scan_folder(folder):
                try:
                    entries = sorted(os.listdir(folder))
                except OSError:
                    return
                for entry in entries:
                    stem, ext = os.path.splitext(entry)
                    if ext.lower() not in (".mdb", ".accdb"):
                        continue
                    full = os.path.join(folder, entry)
                    if not os.path.isfile(full):
                        continue
                    try:
                        size = os.path.getsize(full)
                    except OSError:
                        size = 0
                    if size >= self.CONTAINER_BYTES:
                        volumes[full] = size
                    elif stem.isdigit():
                        files[int(stem)] = full

            if os.path.isdir(self.books_dir):
                for folder in sorted(os.listdir(self.books_dir)):
                    sub = os.path.join(self.books_dir, folder)
                    if os.path.isdir(sub):
                        _scan_folder(sub)
                _scan_folder(self.books_dir)

            if os.path.isdir(self.archive_dir):
                _scan_folder(self.archive_dir)
                for folder in sorted(os.listdir(self.archive_dir)):
                    sub = os.path.join(self.archive_dir, folder)
                    if os.path.isdir(sub):
                        _scan_folder(sub)

            if olddb_mod is not None and getattr(olddb_mod, "_CONTAINERS", None):
                self._containers.update(olddb_mod._CONTAINERS)
                for bkid, vpath in olddb_mod._CONTAINERS.items():
                    files[int(bkid)] = vpath
            elif include_volumes and volumes:
                try:
                    import olddb as _olddb
                    idx = _olddb.volume_index(self.books_dir)
                    self._containers.update(idx)
                    for bkid, vpath in idx.items():
                        files[int(bkid)] = vpath
                except Exception:
                    for vpath in sorted(volumes):
                        vr = self._volume_reader(vpath)
                        for bkid in vr.book_ids():
                            self._containers[int(bkid)] = vpath
                            files[int(bkid)] = vpath
            self._files = files
        return self._files


def read_old_book(lib, row, path, auto_number=True):
    """Turn one old <bkid>.mdb (or book inside a volume) into BokBook."""
    olddb_mod = sys.modules.get("olddb")
    cmap = dict(getattr(lib, "_containers", {}) or {})
    if olddb_mod is not None and getattr(olddb_mod, "_CONTAINERS", None):
        cmap.update(olddb_mod._CONTAINERS)
    return fastimport.fast_read_old_book(
        lib, row, path, BokBook, renumber_pages, normalize_titles,
        volume_reader_fn=lib._volume_reader, container_map=cmap,
        auto_number=auto_number,
    )


def old_author_id(master, lib, row, dry=False, prefer_name=False):
    """Pick the master.db author for an old catalogue row.

    The id space is shared with the old app, so `authno` wins whenever that id
    exists and the names do not actively contradict each other.  Everything
    else falls back to the name (and .betaka's «المؤلف:» line)."""
    authno = _opt_int(row.get("authno")) or 0
    name = decode_bok(row.get("auth")) or ""
    old = lib.authors().get(authno) if authno else None
    if old:
        name = name or old.get("name") or ""
    if not name:
        m = re.search(r"المؤلف\s*:?\s*([^\r\n]+)", decode_bok(row.get("betaka")) or "")
        if m:
            name = m.group(1).strip()
    if authno and not prefer_name:
        db = sqlite3.connect(master)
        hit = db.execute("SELECT author_name FROM author WHERE author_id=?",
                         (authno,)).fetchone()
        db.close()
        if hit:
            have, want = norm_ar(hit[0]), norm_ar(name)
            if not want or want in have or have in want:
                return authno
            print(f"    note: author id {authno} is «{hit[0]}» but the book says "
                  f"«{name}» — using the name")
    return pick_author(master, name, (old or {}).get("death") or 99999, dry=dry)


def old_category_id(master, lib, old_cat, cache, dry=False, force=None,
                    create=True, merge_auto=True):
    """Map one old 0cat id onto a new master.db category id."""
    if force:
        return force
    if old_cat in cache:
        return cache[old_cat]
    info = lib.categories().get(_opt_int(old_cat) or 0, {})
    name = (info.get("name") or "").strip()
    if merge_auto and name.endswith(AUTO_SUFFIX):
        name = name[: -len(AUTO_SUFFIX)].strip()
    target = OLD_CAT_SYNONYM.get(name, name)
    db = sqlite3.connect(master)
    hit = db.execute("SELECT category_id, category_name FROM category").fetchall()
    if target:
        for cid, cname in hit:
            if norm_ar(cname) == norm_ar(target):
                db.close()
                cache[old_cat] = cid
                return cid
    db.close()
    if not target or not create:
        cache[old_cat] = DEFAULT_CATEGORY
        return DEFAULT_CATEGORY
    cid = resolve_category(master, None, target, dry=dry)
    cache[old_cat] = cid
    return cid


def _state_norm_path(path):
    if not path:
        return ""
    try:
        return os.path.normcase(os.path.abspath(os.path.expanduser(str(path))))
    except Exception:
        return str(path)


def _state_context_key(app_home=None, root=None):
    return f"{_state_norm_path(app_home)}||{_state_norm_path(root)}"


def _state_entry_app_id(info):
    if not isinstance(info, dict):
        return None
    val = info.get("app_id")
    if val is None:
        val = info.get("new_id")
    if val is None:
        val = info.get("id")
    return _opt_int(val)


def _state_read_master_books(master_path):
    """Return {book_id: (book_name, major_ondisk)} or None if master.db has no book table."""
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
            int(bid): (bname or "", _int_or_zero(maj))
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
    rn = norm_ar(rec_name)
    ln = norm_ar(lib_name)
    if not rn or not ln:
        return True
    if rn == ln or rn in ln or ln in rn:
        return True
    return difflib.SequenceMatcher(None, rn, ln).ratio() >= 0.55


def _state_entry_matches_scope(info, state_root="", state_home="", root=None, app_home=None):
    if not isinstance(info, dict):
        return False
    want_root = _state_norm_path(root)
    want_home = _state_norm_path(app_home)
    if want_root:
        eroot = _state_norm_path(info.get("root") or state_root)
        if eroot and eroot != want_root:
            return False
    if want_home:
        ehome = _state_norm_path(info.get("app_home") or state_home)
        if ehome and ehome != want_home:
            return False
    return True


def old_state_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), OLD_STATE_NAME)


def old_state_load():
    try:
        with open(old_state_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {"books": {}, "failed": {}}
        data.setdefault("books", {})
        data.setdefault("failed", {})
        return data
    except Exception:
        return {"books": {}, "failed": {}}


def old_state_save(state):
    path = old_state_path()
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def old_state_load_for(app_home=None, root=None):
    """Load state scoped to (app_home, root), preserving multi-library contexts cleanly."""
    raw = old_state_load()
    contexts = raw.get("contexts")
    if not isinstance(contexts, dict):
        contexts = {}
    state_root = raw.get("root") or ""
    state_home = raw.get("app_home") or ""
    key = _state_context_key(app_home, root) if (app_home and root) else ""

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

    # Include top-level entries that match this scope (for legacy files or manual edits)
    top_same = True
    if root and state_root and _state_norm_path(state_root) != _state_norm_path(root):
        top_same = False
    if app_home and state_home and _state_norm_path(state_home) != _state_norm_path(app_home):
        top_same = False
    for bkey, info in (raw.get("books") or {}).items():
        if _state_entry_matches_scope(info, state_root, state_home, root=root, app_home=app_home):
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
    if state_root and state_home and key:
        prev_key = _state_context_key(state_home, state_root)
        if prev_key != key and prev_key not in out["contexts"]:
            out["contexts"][prev_key] = {
                "books": dict(raw.get("books") or {}),
                "failed": dict(raw.get("failed") or {}),
                "skipped": dict(raw.get("skipped") or {}),
                "root": state_root,
                "app_home": state_home,
            }
    elif state_root and not state_home and key and _state_norm_path(state_root) != _state_norm_path(root):
        # Preserve previous single-library root under its partial key if switching old libraries
        prev_key = _state_context_key(app_home, state_root)
        if prev_key != key and prev_key not in out["contexts"]:
            out["contexts"][prev_key] = {
                "books": dict(raw.get("books") or {}),
                "failed": dict(raw.get("failed") or {}),
                "skipped": dict(raw.get("skipped") or {}),
                "root": state_root,
                "app_home": app_home or "",
            }
    if root:
        out["root"] = root
    if app_home:
        out["app_home"] = app_home
    return out


def old_state_save_for(state, app_home=None, root=None):
    data = dict(state)
    if root:
        data["root"] = root
    if app_home:
        data["app_home"] = app_home
    if app_home and root:
        contexts = dict(data.get("contexts") or {})
        key = _state_context_key(app_home, root)
        contexts[key] = {
            "books": dict(data.get("books") or {}),
            "failed": dict(data.get("failed") or {}),
            "skipped": dict(data.get("skipped") or {}),
            "root": root,
            "app_home": app_home,
        }
        data["contexts"] = contexts
    old_state_save(data)


def old_state_filter_live(books, master_path, app_home=None, root=None, text_ids=None):
    """Filter state['books'] to entries whose target book still exists in master.db."""
    master_books = _state_read_master_books(master_path)
    live = {}
    stale = []
    for bkey, info in (books or {}).items():
        if not _state_entry_matches_scope(info, root=root, app_home=app_home):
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


def old_state_prune_app_ids(app_ids, app_home=None):
    """Remove state entries matching `app_ids` (or all for `app_home` if `app_ids is None`)."""
    path = old_state_path()
    if not os.path.isfile(path):
        return 0
    state = old_state_load()
    want_home = _state_norm_path(app_home)
    state_home = _state_norm_path(state.get("app_home"))
    target_ids = None if app_ids is None else {_opt_int(x) for x in app_ids} - {None}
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
    if removed:
        old_state_save(state)
    return removed


def old_state_reconcile_with_master(master_path, app_home=None):
    """Prune any old-import-state entries whose app_id is absent or mismatched in master.db."""
    path = old_state_path()
    if not os.path.isfile(path):
        return 0
    master_books = _state_read_master_books(master_path)
    if master_books is None:
        return 0
    state = old_state_load()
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
            if rid is None or rid not in master_books or not _state_title_compatible(info.get("name"), master_books[rid][0]):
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
        old_state_save(state)
    return removed


def _prepare_old_categories(master, lib, rows, args):
    """Create the old library's needed categories in 0cat order before writing books."""
    if getattr(args, "no_new_categories", False) or getattr(args, "category", None):
        return 0
    needed = {_int_or_zero(r.get("cat")) for r in (rows or ())}
    needed.discard(0)
    if not needed:
        return 0
    categories = lib.categories() or {}
    if not categories:
        return 0

    def _cat_key(item):
        cat_id, meta = item
        raw = (meta or {}).get("order")
        try:
            number = int(float(raw))
        except (TypeError, ValueError):
            number = None
        return (0, number, cat_id) if (number is not None and number > 0) else (1, cat_id, cat_id)

    merge_auto = not getattr(args, "keep_auto_categories", False)
    db = sqlite3.connect(master, timeout=15)
    made = 0
    existed = 0
    try:
        cur = db.cursor()
        have = {}
        for cname, cid in cur.execute("SELECT category_name, category_id FROM category"):
            raw_name = (cname or "").strip()
            if raw_name:
                have.setdefault(raw_name, cid)
                have.setdefault(norm_ar(raw_name), cid)
        existed = cur.execute("SELECT COUNT(*) FROM category").fetchone()[0] or 0
        order = cur.execute("SELECT MAX(CAST(category_order AS INTEGER)) FROM category").fetchone()[0] or 0
        new_id = cur.execute("SELECT MAX(category_id) FROM category").fetchone()[0] or 0
        for cat_id, meta in sorted(categories.items(), key=_cat_key):
            if cat_id not in needed:
                continue
            name = ((meta or {}).get("name") or "").strip()
            if merge_auto and name.endswith(AUTO_SUFFIX):
                name = name[:-len(AUTO_SUFFIX)].strip()
            name = OLD_CAT_SYNONYM.get(name, name)
            norm = norm_ar(name) if name else ""
            if not name or name in have or norm in have:
                continue
            order += 1
            new_id += 1
            cur.execute("INSERT INTO category (category_id, category_name, category_order) VALUES (?,?,?)",
                        (new_id, name, order))
            have[name] = new_id
            have[norm] = new_id
            made += 1
        if made:
            db.commit()
    finally:
        db.close()
    if made:
        print(f"note: {made} category(ies) created in the old library's own order — {existed} were already there")
    return made


def parse_id_spec(spec):
    """'1,2,5-9' -> {1,2,5,6,7,8,9}"""
    out = set()
    for chunk in (spec or "").replace(" ", "").split(","):
        if not chunk:
            continue
        if "-" in chunk:
            a, b = chunk.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        else:
            out.add(int(chunk))
    return out


def cmd_oldscan(args):
    """Show what an old Shamela folder holds and how it would map."""
    root = find_old_root(args.old)
    if not root:
        sys.exit(f"error: no old Shamela install found at {args.old}\n"
                 f"       (expected a folder with Books/ and Files/main.mdb)")
    lib = OldLibrary(root)
    cat = lib.catalogue()
    files = lib.book_files()
    print(f"old install : {root}")
    print(f"catalogue   : {lib.main_path}  ({len(cat)} book rows)")
    print(f"authors     : {lib.special_path or '(no special.mdb)'}"
          f"  ({len(lib.authors())} rows)")
    print(f"text files  : {lib.books_dir}  ({len(files)} books present)\n")

    have = [r for r in cat if int(r["bkid"]) in files]
    print(f"{len(have)} of {len(cat)} catalogued books have their text here")
    missing = len(cat) - len(have)
    if missing:
        print(f"  ({missing} are listed in the catalogue but not downloaded)")
    if args.missing:
        print("\nmissing book ids:")
        print("  " + ", ".join(str(int(r['bkid'])) for r in cat
                               if int(r["bkid"]) not in files))

    # categories
    per_cat = {}
    for r in have:
        per_cat[int(r.get("cat") or 0)] = per_cat.get(int(r.get("cat") or 0), 0) + 1
    print(f"\ncategories in use ({len(per_cat)}):")
    cache = {}
    master = None
    if args.app_home or autodetect_home():
        master = app_paths(args.app_home)["master"]
    for cid, cnt in sorted(per_cat.items(), key=lambda kv: -kv[1]):
        name = (lib.categories().get(cid, {}).get("name") or "?").strip()
        if master:
            base = name[:-len(AUTO_SUFFIX)].strip() if name.endswith(AUTO_SUFFIX) else name
            target = OLD_CAT_SYNONYM.get(base, base)
            db = sqlite3.connect(master)
            hit = db.execute("SELECT category_id, category_name FROM category").fetchall()
            db.close()
            new = next((f"{i} {n}" for i, n in hit
                        if norm_ar(n) == norm_ar(target)), "create")
            print(f"  {cnt:>5} books  old {cid:>2} {name:<34} -> {new}")
        else:
            print(f"  {cnt:>5} books  old {cid:>2} {name}")

    # authors
    if master:
        db = sqlite3.connect(master)
        ids = {r[0] for r in db.execute("SELECT author_id FROM author")}
        db.close()
        known = sum(1 for r in have if _int_or_zero(r.get("authno")) in ids)
        print(f"\nauthors: {known} books already have their author in master.db, "
              f"{len(have) - known} need a new author row")
    print("\nfirst books:")
    for r in sorted(have, key=lambda r: _int_or_zero(r.get("bkid")))[:args.show]:
        print(f"  bkid {_int_or_zero(r.get('bkid')):<6} cat {_int_or_zero(r.get('cat')):<3} "
              f"{decode_bok(r.get('bk'))}")


def cmd_oldimport(args):
    """Import an old Shamela library into the new app (pipelined fast path)."""
    if args.native_analyzers:
        os.environ["SHAMELA_JAVA_OPTS"] = "-Dshamela.analyzer=app -Dshamela.analyzer.morph=native"
    root = find_old_root(args.old)
    if not root:
        sys.exit(f"error: no old Shamela install found at {args.old}\n"
                 f"       (expected a folder with Books/ and Files/main.mdb)")
    lib = OldLibrary(root)
    paths = app_paths(args.app_home)
    master = paths["master"]

    files = lib.book_files()
    rows = [r for r in lib.catalogue()
            if _opt_int(r.get("bkid")) is not None and int(r["bkid"]) in files]
    if args.include_orphans:
        known = {_opt_int(r.get("bkid")) for r in lib.catalogue()} - {None}
        orphans = sorted(set(files) - known)
        if orphans:
            print(f"note: {len(orphans)} book file(s) have no catalogue row "
                  f"(will be imported as كتاب <bkid>): {orphans[:10]}"
                  f"{' …' if len(orphans) > 10 else ''}\n")
            rows += [{"bkid": b, "cat": 0, "bkord": 0,
                      "bk": _as_access(f"كتاب {b}")} for b in orphans]
    if args.bkid:
        want = parse_id_spec(args.bkid)
        rows = [r for r in rows if int(r["bkid"]) in want]
        if not rows:
            sys.exit(f"error: none of the ids in --bkid {args.bkid} are present")
    rows.sort(key=lambda r: (_int_or_zero(r.get("cat")), _int_or_zero(r.get("bkord")),
                             int(r["bkid"])))

    state = old_state_load_for(paths["home"], root)
    live_books, stale_keys = old_state_filter_live(
        state["books"], master, app_home=paths["home"], root=root
    )
    if stale_keys:
        state["books"] = live_books
        if not args.dry_run:
            old_state_save_for(state, paths["home"], root)
        print(f"note: {len(stale_keys)} deleted/missing book(s) cleared from import state")

    done = {} if args.dry_run else state["books"]
    state.setdefault("skipped", {})

    if not args.force:
        todo = [r for r in rows if str(int(r["bkid"])) not in done]
        skipped = len(rows) - len(todo)
        rows = todo
    else:
        skipped = 0
    if args.limit:
        rows = rows[: args.limit]
    if not rows:
        lib.close_volumes()
        extra = ""
        if args.on_duplicate == "import" and skipped:
            extra = "\n      (pass --force to re-import despite the state file)"
        print(f"nothing to do — all {skipped} selected book(s) are already imported{extra}\n"
              f"state file: {old_state_path()}")
        return

    lucene = find_lucene(paths["home"])
    here = helper_dir(paths)
    java = find_java(paths["home"])
    jars = app_jars(paths["home"])
    print(f"app home : {paths['home']}")
    print(f"old lib  : {root}")
    print(f"lucene   : {lucene}")
    print(f"java     : {java}")
    print(f"plan     : {len(rows)} book(s)"
          + (f", {skipped} already imported (skipped)" if skipped else "") + "\n")

    old_authors = lib.authors()
    old_categories = lib.categories()
    dup_cache = load_catalogue_names(master)
    dup_idx = fast_dup.FastDupIndex(dup_cache)

    ok = fail = skipped_dup = 0
    started = time.time()

    if args.dry_run:
        cat_cache = {}
        for n, row in enumerate(rows, 1):
            bkid = int(row["bkid"])
            title = decode_bok(row.get("bk")) or f"bkid {bkid}"
            try:
                book = read_old_book(lib, row, files[bkid],
                                     auto_number=not args.keep_page_numbers)
            except Exception as exc:
                print(f"[{n}/{len(rows)}] bkid {bkid}: SKIPPED — {exc}  — {title}")
                fail += 1
                if args.stop_on_error:
                    break
                continue
            if not book.pages:
                print(f"[{n}/{len(rows)}] bkid {bkid}: SKIPPED — no pages  — {title}")
                fail += 1
                continue
            author_name = book.author or (old_authors.get(_int_or_zero(row.get("authno"))) or {}).get("name") or ""
            edition = edition_from_title(book.name) | edition_from_betaka(book.betaka)
            matches = dup_idx.find(book.name, author_name, edition)
            same = [m for m in matches if m["same_edition"]]
            other = [m for m in matches if not m["same_edition"]]
            if matches and args.on_duplicate != "import":
                if same and not (args.overwrite and same[0]["id"] >= ID_BAND_START):
                    print(f"[{n}/{len(rows)}] bkid {bkid}: SKIPPED — already in the "
                          f"library as {describe_existing(same[0])}")
                    skipped_dup += 1
                    continue
                if other and not args.keep_editions:
                    print(f"[{n}/{len(rows)}] bkid {bkid}: SKIPPED — other editions exist")
                    skipped_dup += 1
                    continue
            new_id = free_book_id(master, None)
            author_id = old_author_id(master, lib, row, dry=True, prefer_name=args.by_name)
            category = old_category_id(master, lib, row.get("cat"), cat_cache,
                                       dry=True, force=args.category,
                                       create=not args.no_new_categories,
                                       merge_auto=not args.keep_auto_categories)
            print(f"[{n}/{len(rows)}] bkid {bkid} -> {new_id}  {title}")
            print(f"    {len(book.pages)} pages, {len(book.titles)} titles, "
                  f"author id {author_id}, category {category}")
            print("  [dry] would write structure, search docs and catalogue row\n")
            ok += 1
        lib.close_volumes()
        spent = time.time() - started
        print(f"{ok} imported, {skipped_dup} already in the library (skipped), "
              f"{fail} failed, {skipped} imported before (skipped)  "
              f"({spent / 60:.1f} min)")
        return

    cpu_cnt = os.cpu_count() or 2
    read_workers = max(1, min(getattr(args, "workers", None) or min(4, cpu_cnt), len(rows)))
    index_threads = max(1, getattr(args, "threads", None) or min(8, cpu_cnt))
    ram_mb = max(64, getattr(args, "ram_mb", None) or 256)
    commit_every = getattr(args, "commit_every", 200)
    if commit_every is None:
        commit_every = 200
    commit_every = max(0, commit_every)
    max_in_flight = max(4, min(16, index_threads * 2))
    read_ahead = max(2, read_workers * 2)

    client = None
    cat_writer = None
    in_flight = {}
    uncommitted_targets = []
    uncommitted_books = {}
    since_commit = 0
    printed_analyzer = False
    writers_prepared = False

    def _ensure_writers():
        nonlocal client, cat_writer, writers_prepared
        if client is None:
            client = fastimport.FastLuceneClient(
                java, here, jars, paths["store"],
                java_opts=os.environ.get("SHAMELA_JAVA_OPTS", ""),
                threads=index_threads, ram_mb=ram_mb,
            )
        if not writers_prepared:
            writers_prepared = True
            stamp = master + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
            shutil.copy2(master, stamp)
            print(f"catalogue: master.db backed up to {os.path.basename(stamp)}\n", flush=True)
            _prepare_old_categories(master, lib, rows, args)
        if cat_writer is None:
            cat_writer = fastimport.FastCatalogueWriter(master, dry=False)

    def _drain_one():
        nonlocal ok, since_commit, printed_analyzer
        bid_done, _np, _nt = client.wait_one()
        item = in_flight.pop(bid_done)
        n_i, bkid_i, new_id_i, title_i, npages_i, ntitles_i, aid_i, cat_i, notes_i = item
        if client.analyzer_note and not printed_analyzer:
            printed_analyzer = True
            print(f"  analyzer -> {client.analyzer_note}")
        for note_ln in notes_i:
            print(note_ln)
        print(f"[{n_i}/{len(rows)}] bkid {bkid_i} -> {new_id_i}  {title_i}")
        print(f"    {npages_i} pages, {ntitles_i} titles, author id {aid_i}, category {cat_i}")
        print("    done\n", flush=True)
        bkey = str(bkid_i)
        if bkey not in uncommitted_books:
            uncommitted_books[bkey] = state["books"].get(bkey)
        state["books"][bkey] = {
            "app_id": new_id_i, "name": title_i,
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "root": root, "app_home": paths["home"],
        }
        state["failed"].pop(bkey, None)
        state.get("skipped", {}).pop(bkey, None)
        state["root"] = root
        state["app_home"] = paths["home"]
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
        old_state_save_for(state, paths["home"], root)
        since_commit = 0

    def _read_worker(row_item):
        bkid_w = int(row_item["bkid"])
        return read_old_book(lib, row_item, files[bkid_w],
                             auto_number=not args.keep_page_numbers)

    try:
        with ThreadPoolExecutor(max_workers=read_workers) as reader_pool:
            prefetch = deque()
            row_iter = enumerate(rows, 1)
            for _ in range(read_ahead):
                nxt = next(row_iter, None)
                if nxt is None:
                    break
                n_r, row_r = nxt
                prefetch.append((n_r, row_r, reader_pool.submit(_read_worker, row_r)))

            while prefetch:
                n, row, fut = prefetch.popleft()
                nxt = next(row_iter, None)
                if nxt is not None:
                    n_r, row_r = nxt
                    prefetch.append((n_r, row_r, reader_pool.submit(_read_worker, row_r)))

                bkid = int(row["bkid"])
                title = decode_bok(row.get("bk")) or f"bkid {bkid}"
                try:
                    book = fut.result()
                except Exception as exc:
                    print(f"[{n}/{len(rows)}] bkid {bkid}: SKIPPED — {exc}  — {title}", flush=True)
                    state["failed"][str(bkid)] = str(exc)
                    fail += 1
                    if args.stop_on_error:
                        break
                    continue
                if not book.pages:
                    print(f"[{n}/{len(rows)}] bkid {bkid}: SKIPPED — no pages  — {title}", flush=True)
                    state["failed"][str(bkid)] = "no pages"
                    fail += 1
                    continue

                author_name = book.author
                if not author_name:
                    old_rec = old_authors.get(_int_or_zero(row.get("authno")))
                    author_name = (old_rec or {}).get("name") or ""
                edition = edition_from_title(book.name) | edition_from_betaka(book.betaka)
                matches = dup_idx.find(book.name, author_name, edition)
                same = [m for m in matches if m["same_edition"]]
                other = [m for m in matches if not m["same_edition"]]
                book_notes = []

                if matches and args.on_duplicate != "import":
                    if same:
                        hit = same[0]
                        if args.overwrite and hit["id"] >= ID_BAND_START:
                            _ensure_writers()
                            _drain_all()
                            book_notes.append(
                                f"    overwrite  -> removing earlier copy {describe_existing(hit)}"
                            )
                            client.delete_book(hit["id"])
                            cat_writer.delete_book(hit["id"], paths["book_dir"])
                            dup_idx.remove_id(hit["id"])
                        else:
                            extra = ""
                            if args.overwrite:
                                extra = ("  (official book — the tool will not overwrite "
                                         "that; use --on-duplicate import for a second copy)")
                            print(f"[{n}/{len(rows)}] bkid {bkid}: SKIPPED — already in the "
                                  f"library as {describe_existing(hit)}{extra}", flush=True)
                            state["skipped"][str(bkid)] = {
                                "reason": "same edition", "existing_id": hit["id"],
                                "existing_name": hit["name"],
                                "edition": " ".join(sorted(edition))}
                            skipped_dup += 1
                            continue
                    elif other and not args.keep_editions:
                        shown = "; ".join(describe_existing(m) for m in other[:3])
                        more = f" (+{len(other) - 3} more)" if len(other) > 3 else ""
                        mine = " ".join(sorted(edition)) or "not stated in the file"
                        print(f"[{n}/{len(rows)}] bkid {bkid}: SKIPPED — the library has "
                              f"other editions of this work, not this printing")
                        print(f"    your file : {mine}")
                        print(f"    library   : {shown}{more}")
                        print(f"    (--keep-editions imports it as an extra edition)", flush=True)
                        state["skipped"][str(bkid)] = {
                            "reason": "other edition", "edition": mine,
                            "library_editions": [{"id": m["id"], "name": m["name"]}
                                                 for m in other]}
                        skipped_dup += 1
                        continue
                    elif other:
                        book_notes.append(
                            f"    note: importing as another edition — the library has "
                            f"{describe_existing(other[0])}"
                        )
                elif matches:
                    book_notes.append(
                        f"    note: importing anyway; the library also has "
                        f"{describe_existing(same[0] if same else other[0])}"
                    )

                _ensure_writers()
                new_id = cat_writer.next_book_id()
                author_id = cat_writer.old_author_id(
                    old_authors, row, decode_bok, prefer_name=args.by_name
                )
                category = cat_writer.old_category_id(
                    row.get("cat"), old_categories,
                    force=args.category,
                    create=not args.no_new_categories,
                    merge_auto=not args.keep_auto_categories,
                )
                death = book.death

                target_path = None
                sent_to_index = False
                try:
                    target_path = fastimport.fast_write_structure(paths["book_dir"], book, new_id)
                    uncommitted_targets.append(target_path)
                    payload = fastimport.pack_book_all(
                        new_id, death, author_id, 0, 0, 0, False,
                        book.name, author_name or "مؤلف مجهول",
                        book.betaka, "", book.pages, book.titles,
                    )
                    client.send_book(payload)
                    sent_to_index = True
                    cat_writer.insert_book(new_id, book.name, category, death, author_id)
                except SystemExit:
                    raise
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
                        print(f"[{n}/{len(rows)}] bkid {bkid} -> {new_id}  {title}")
                        print(f"    FAILED — {exc}", flush=True)
                        state["failed"][str(bkid)] = str(exc)
                        fail += 1
                        if args.stop_on_error:
                            break
                        continue
                    raise

                in_flight[new_id] = (
                    n, bkid, new_id, title,
                    len(book.pages), len(book.titles), author_id, category, book_notes,
                )
                if len(in_flight) >= max_in_flight:
                    _drain_one()
                    if commit_every and since_commit >= commit_every:
                        _checkpoint()

        _drain_all()
        if client is not None:
            client.close()
        if cat_writer is not None:
            cat_writer.close(commit=True)
        uncommitted_targets.clear()
        uncommitted_books.clear()
        old_state_save_for(state, paths["home"], root)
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
        try:
            old_state_save_for(state, paths["home"], root)
        except Exception:
            pass
        raise
    finally:
        lib.close_volumes()

    spent = time.time() - started
    print(f"{ok} imported, {skipped_dup} already in the library (skipped), "
          f"{fail} failed, {skipped} imported before (skipped)  "
          f"({spent / 60:.1f} min)")
    if skipped_dup:
        print("the books that were left alone are listed in "
              f"{old_state_path()} under \"skipped\"")
    if fail:
        print(f"failures recorded in {old_state_path()} — rerun to retry them")
    print("Restart Shamela; the books should now appear in the library.")


def main():
    ap = argparse.ArgumentParser(description="Install .bok books into the new Shamela app")
    sub = ap.add_subparsers(dest="cmd", required=True)


    lp = sub.add_parser("list", help="show the books inside a .bok file")
    lp.add_argument("bok")
    lp.set_defaults(func=cmd_list)

    ip = sub.add_parser("install", help="install a .bok into the app")
    ip.add_argument("bok")
    ip.add_argument("--app-home", nargs="?", const=None, default=None,
                    help="folder containing database/master.db "
                         "(default: auto-detect from the current directory)")
    ip.add_argument("--book", type=int, default=None)
    ip.add_argument("--id", type=int, default=None)
    ip.add_argument("--category", type=int, default=DEFAULT_CATEGORY)
    ip.add_argument("--name", default=None, help="book title to show instead of the .bok one")
    ip.add_argument("--author", default=None)
    ip.add_argument("--category-name", default=None,
                    help="category name; created if it does not exist")
    ip.add_argument("--date", type=int, default=None)
    ip.add_argument("--dry-run", action="store_true")
    ip.add_argument("--replace", action="store_true",
                    help="overwrite --id if it is already installed")
    ip.add_argument("--allow-duplicate", action="store_true",
                    help="install even when the library already has this printing "
                         "(default: skip it and say so)")
    ip.add_argument("--keep-editions", action="store_true",
                    help="install even when the library has only OTHER printings "
                         "of the same work")
    ip.add_argument("--native-analyzers", action="store_true",
                    help="also build the m_* mirrors with the app's AlKhalil "
                         "morphology analyzer, so root search (بحث بالجذور) is exact. "
                         "Slow: roughly 5 s per page — a 1400-page book takes hours")
    ip.set_defaults(func=cmd_install)

    mp = sub.add_parser("merge",
                        help="merge several installed books into one book, "
                             "each source becoming a heading")
    mp.add_argument("--app-home", nargs="?", const=None, default=None,
                    help="folder containing database/master.db (default: auto-detect)")
    mp.add_argument("--ids", required=True,
                    help="the books to merge, in order: 900001,900002,900003 (or 900001-900005)")
    mp.add_argument("--id", type=int, default=None,
                    help="id for the new book (default: the next free id >= 900001)")
    mp.add_argument("--name", default=None, help="title of the new book")
    mp.add_argument("--author", default=None,
                    help="author of the new book (default: the first book's author)")
    mp.add_argument("--date", type=int, default=None,
                    help="death year / date of the new book (default: the first book's)")
    mp.add_argument("--category", type=int, default=None,
                    help="category id (default: the first book's category)")
    mp.add_argument("--betaka", default=None,
                    help="the book card text (default: lists the merged books)")
    mp.add_argument("--heading-prefix", default=None,
                    help="put this text before every heading, e.g. \"كتاب \"")
    mp.add_argument("--parts", action="store_true",
                    help="give every source its own volume number (جزء 1, 2, 3 …) "
                         "so the reader's volume navigation walks the sources")
    mp.add_argument("--no-headings", action="store_true",
                    help="do not add a heading for each source; just join the pages")
    mp.add_argument("--hide-source", action="store_true",
                    help="hide the source books afterwards (nothing is deleted)")
    mp.add_argument("--delete-source", action="store_true",
                    help="remove the source books afterwards (text, structure and row)")
    mp.add_argument("--dry-run", action="store_true")
    mp.set_defaults(func=cmd_merge)

    vp = sub.add_parser("verify", help="check an installed book")
    vp.add_argument("--app-home", nargs="?", const=None, default=None,
                    help="folder containing database/master.db (default: auto-detect)")
    vp.add_argument("--id", type=int, required=True)
    vp.set_defaults(func=cmd_verify)

    lsp = sub.add_parser("installed", help="list the books this tool installed, with app ids")
    lsp.add_argument("--app-home", nargs="?", const=None, default=None,
                     help="folder containing database/master.db (default: auto-detect)")
    lsp.set_defaults(func=cmd_installed)

    np_ = sub.add_parser("relabel", help="change title / author / category of an installed book")
    np_.add_argument("--app-home", nargs="?", const=None, default=None,
                     help="folder containing database/master.db (default: auto-detect)")
    np_.add_argument("--id", type=int, required=True)
    np_.add_argument("--name", default=None)
    np_.add_argument("--author", default=None)
    np_.add_argument("--date", type=int, default=None, help="author death year (hijri)")
    np_.add_argument("--category", type=int, default=None)
    np_.add_argument("--category-name", default=None,
                     help="category name; created if it does not exist")
    np_.add_argument("--betaka", default=None,
                     help="replace the book's bibliography text shown in the info panel")
    np_.set_defaults(func=cmd_relabel)

    fp = sub.add_parser("repair", help="fix catalogue metadata of installed books in place")
    fp.add_argument("--app-home", nargs="?", const=None, default=None,
                    help="folder containing database/master.db (default: auto-detect)")
    fp.add_argument("--id", type=int, default=None)
    fp.add_argument("--all", action="store_true",
                    help="repair every book installed by this tool (ids >= 900001)")
    fp.add_argument("--date", default=None, help="publication date as DD/MM/YYYY")
    fp.set_defaults(func=cmd_repair)

    scp = sub.add_parser("searchcheck",
                         help="explain why a book is missing from the app's search")
    scp.add_argument("--app-home", nargs="?", const=None, default=None,
                     help="folder containing database/master.db (default: auto-detect)")
    scp.add_argument("--id", default=None,
                     help="book id or list of ids, e.g. 900001 or 900001,900004")
    scp.add_argument("--limit", type=int, default=10, help="how many books to inspect")
    scp.add_argument("--word", default=None,
                     help="test one word instead: how many pages contain it and how many "
                          "the app's own query returns, per book")
    scp.set_defaults(func=cmd_searchcheck)

    dcp = sub.add_parser("doccompare",
                         help="compare a page this tool wrote with one the app wrote")
    dcp.add_argument("--app-home", nargs="?", const="", default=None)
    dcp.add_argument("--id", help="page id written by this tool, e.g. 900001-1")
    dcp.add_argument("--other", help="page id from a book that already worked, e.g. 1234-1")
    dcp.add_argument("--book", type=int, help="imported book id (first page is used)")
    dcp.add_argument("--other-book", type=int, help="default book id (first page is used)")
    dcp.set_defaults(func=cmd_doccompare)

    slp = sub.add_parser("selfcheck",
                         help="one verdict: are these the 2.9 tools, is the index rewritten")
    slp.add_argument("--app-home", nargs="?", const="", default=None)
    slp.add_argument("--word", action="append", default=None,
                     help="word to test; repeat it for several (default: أسامة and إخواني)")
    slp.set_defaults(func=cmd_selfcheck)

    rdfp = sub.add_parser("refdiff",
                          help="compare the page index the app wrote with the one "
                               "this tool wrote (field schema, tokens, positions)")
    rdfp.add_argument("--a", required=True,
                      help="app home (or store/page) written by the app itself")
    rdfp.add_argument("--b", required=True,
                      help="app home (or store/page) written by this tool")
    rdfp.add_argument("--word", default="أسامة")
    rdfp.set_defaults(func=cmd_refdiff)
    pgp = sub.add_parser("pages",
                         help="which books really have pages in the index, with a sample id")
    pgp.add_argument("--app-home", nargs="?", const="", default=None)
    pgp.set_defaults(func=cmd_pages)

    stp = sub.add_parser("stems",
                         help="report the app's own root cache (database/service/S2.db)")
    stp.add_argument("--app-home", nargs="?", const="", default=None)
    stp.add_argument("--sample", type=int, default=1500,
                     help="words to test against the cache (default 1500)")
    stp.set_defaults(func=cmd_stems)

    lgp = sub.add_parser("logscan",
                         help="find the tracebacks in the output the app printed")
    lgp.add_argument("file", nargs="?", default=None,
                     help="log file (default: ~/shamela-run.log)")
    lgp.set_defaults(func=cmd_logscan)

    rxp = sub.add_parser("reindex",
                         help="rewrite installed books with the app's own analyzers "
                              "(fixes words that answer 0 hits after import)")
    rxp.add_argument("--app-home", nargs="?", const=None, default=None,
                     help="folder containing database/master.db (default: auto-detect)")
    rxp.add_argument("--id", type=int, default=None)
    rxp.add_argument("--mine", action="store_true",
                     help="only the books this tool installed (ids >= 900001); "
                          "the old meaning of --all")
    rxp.add_argument("--all", action="store_true",
                     help="every book that has page documents in the index, whatever its id (use --mine for the old behaviour)")
    rxp.add_argument("--purge-ghosts", action="store_true",
                     help="also drop the index documents of books that were "
                          "deleted from the library (they are not searchable "
                          "and only make counts lie)")
    rxp.add_argument("--dry-run", action="store_true")
    rxp.set_defaults(func=cmd_reindex)

    ssbp = sub.add_parser("sync-sbook",
                          help="fast-rebuild store/s_book with whole-word forms "
                               "(fixes ة/hamza book-name search in Shamela)")
    ssbp.add_argument("--app-home", nargs="?", const=None, default=None,
                      help="folder containing database/master.db (default: auto-detect)")
    ssbp.add_argument("--dry-run", action="store_true")
    ssbp.set_defaults(func=cmd_sync_sbook)

    dp = sub.add_parser("doctor", help="check an installed book the way the reader does")
    dp.add_argument("--app-home", nargs="?", const=None, default=None,
                    help="folder containing database/master.db (default: auto-detect)")
    dp.add_argument("--id", type=int, required=True)
    dp.set_defaults(func=cmd_doctor)

    rp = sub.add_parser("remove", help="uninstall a book installed by this tool")
    rp.add_argument("--app-home", nargs="?", const=None, default=None,
                    help="folder containing database/master.db (default: auto-detect)")
    rp.add_argument("--id", type=int)
    rp.add_argument("--all", action="store_true",
                    help="remove every book installed by this tool (ids >= 900001)")
    rp.add_argument("--keep-index", action="store_true")
    rp.set_defaults(func=cmd_remove)

    # ---- old Shamela 3.x database -----------------------------------------
    sp = sub.add_parser("oldscan",
                        help="inspect an old Shamela folder (Books/ + Files/main.mdb)")
    sp.add_argument("--old", required=True,
                    help="the old Shamela folder (or its Files/ or Books/ subfolder)")
    sp.add_argument("--app-home", nargs="?", const=None, default=None,
                    help="folder containing database/master.db (default: auto-detect)")
    sp.add_argument("--show", type=int, default=10, help="how many titles to list")
    sp.add_argument("--missing", action="store_true",
                    help="also list the catalogued books whose text is missing")
    sp.set_defaults(func=cmd_oldscan)

    op = sub.add_parser("oldimport",
                        help="import an old Shamela library into the new app")
    op.add_argument("--old", required=True,
                    help="the old Shamela folder (or its Files/ or Books/ subfolder)")
    op.add_argument("--app-home", nargs="?", const=None, default=None,
                    help="folder containing database/master.db (default: auto-detect)")
    op.add_argument("--bkid", default=None,
                    help="only these old book ids, e.g. 20 or 1,5,100-120")
    op.add_argument("--limit", type=int, default=None,
                    help="stop after this many books (good for a first test)")
    op.add_argument("--category", type=int, default=None,
                    help="put every book in this category instead of mapping the old one")
    op.add_argument("--no-new-categories", action="store_true",
                    help="do not create categories; unmapped books go to كتب عامة")
    op.add_argument("--keep-auto-categories", action="store_true",
                    help='keep the old «- مرقم آليا» category twins separate')
    op.add_argument("--keep-page-numbers", action="store_true",
                    help="do not number books whose pages are all blank")
    op.add_argument("--by-name", action="store_true",
                    help="match authors by name instead of reusing the old author id")
    op.add_argument("--force", action="store_true",
                    help="re-import books already recorded in the state file")
    op.add_argument("--on-duplicate", choices=("skip", "import"), default="skip",
                    help="when the library already has this book: skip it "
                         "(default) or import a second copy")
    op.add_argument("--keep-editions", action="store_true",
                    help="also import a book when the library has only OTHER "
                         "printings of the same work (different tahqiq/publisher)")
    op.add_argument("--overwrite", action="store_true",
                    help="replace a copy this tool installed earlier instead of "
                         "skipping it (official books are never overwritten)")
    op.add_argument("--include-orphans", action="store_true",
                    help="also import book files that have no row in Files/main.mdb")
    op.add_argument("--stop-on-error", action="store_true",
                    help="abort on the first failing book instead of skipping it")
    op.add_argument("--dry-run", action="store_true")
    op.add_argument("--native-analyzers", action="store_true",
                    help="also build the m_* mirrors with the app's AlKhalil "
                         "morphology analyzer (slow: roughly 5 s per page)")
    op.add_argument("--workers", type=int, default=None,
                    help="parallel .mdb/.bok reader threads (default: auto, up to 4)")
    op.add_argument("--threads", type=int, default=None,
                    help="parallel Lucene indexing threads in ShamelaFastIndex (default: auto)")
    op.add_argument("--ram-mb", type=int, default=256,
                    help="Lucene IndexWriter RAM buffer in MB (default: 256)")
    op.add_argument("--commit-every", type=int, default=200,
                    help="checkpoint Lucene + SQLite + state every N books (default: 200)")
    op.set_defaults(func=cmd_oldimport)

    args = ap.parse_args()
    def _on_term(_signum, _frame):
        raise KeyboardInterrupt("cancelled (SIGTERM)")
    sig = getattr(signal, "SIGTERM", None)
    if sig is not None:
        try:
            signal.signal(sig, _on_term)
        except Exception:
            pass
    args.func(args)


if __name__ == "__main__":
    main()
