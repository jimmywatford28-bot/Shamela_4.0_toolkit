"""High-speed pipelined importer core for Shamela (.bok & old Shamela 3.x/1440).

Coordinates:
  * `fastjet`: pure-Python Jet3/Jet4 `.mdb`/`.bok` + shelf volume reader (~10-40x).
  * `fast_dup.FastDupIndex`: O(1)/sub-linear duplicate check (~130x).
  * `FastCatalogueWriter`: single-connection batched SQLite `master.db` writer.
  * `FastLuceneClient`: persistent multi-threaded `ShamelaFastIndex` JVM daemon
    communicating over length-prefixed binary stdin/stdout (no per-book JVM
    spawning, no temp TSV/Base64 files).
"""

import datetime
import json
import os
import queue
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import threading

import fast_dup
import fastjet

PAGE_SPLITTER = "\r_________\r"
ID_BAND_START = 900001
DEFAULT_CATEGORY = 1
AUTO_SUFFIX = " - مرقم آليا"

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

OP_SHUTDOWN = 0
OP_BOOK_ALL = 1
OP_AUTHOR = 4
OP_DELETE = 5
OP_COMMIT = 6

_I32_BE = struct.Struct(">i")
_Q_BE = struct.Struct(">q")
_BOOK_HDR = struct.Struct(">B i q q q q q B")


def _put_str(buf, s):
    if s is None:
        buf.extend(_I32_BE.pack(-1))
        return
    if not s:
        buf.extend(_I32_BE.pack(0))
        return
    b = s.encode("utf-8")
    buf.extend(_I32_BE.pack(len(b)))
    buf.extend(b)


def _split_page(nass):
    if not nass:
        return None, None, None
    if "\u8204" in nass[:1]:
        return None, nass[1:], None
    if PAGE_SPLITTER in nass:
        body, foot = nass.split(PAGE_SPLITTER, 1)
        return body, foot, None
    return nass, None, None


def pack_book_all(book_id, date, author_id, book_up, group, group_order,
                  replace, name, author_names, biblio, hint, pages, titles):
    """Serialize one complete book (pages + titles + book/s_book meta) for ShamelaFastIndex."""
    buf = bytearray()
    buf.extend(_BOOK_HDR.pack(
        OP_BOOK_ALL,
        int(book_id),
        int(date),
        int(author_id),
        int(book_up),
        int(group),
        int(group_order),
        1 if replace else 0,
    ))
    _put_str(buf, name or "")
    _put_str(buf, author_names or "")
    _put_str(buf, biblio or "")
    _put_str(buf, hint or "")

    buf.extend(_I32_BE.pack(len(pages)))
    for p in pages:
        buf.extend(_I32_BE.pack(int(p["id"])))
        body, foot, comment = _split_page(p["nass"])
        _put_str(buf, body)
        _put_str(buf, foot)
        _put_str(buf, comment)

    buf.extend(_I32_BE.pack(len(titles)))
    for t in titles:
        tid = int(t["id"])
        tpage = _opt_int(t.get("page"))
        anchor = tpage if tpage not in (None, 0) else tid
        buf.extend(_I32_BE.pack(tid))
        buf.extend(_Q_BE.pack(anchor))
        parent = _int_or_zero(t.get("sub"))
        p_str = "-" if not parent else str(parent)
        _put_str(buf, p_str)
        _put_str(buf, t.get("tit"))

    return buf


def pack_exported_book(book_id, date, author_id, book_up, group, group_order,
                       replace, name, author_names, biblio, hint, pages, titles):
    """Serialize a v4 exported book (pre-split body/foot/comment + title tuples) for ShamelaFastIndex."""
    buf = bytearray()
    buf.extend(_BOOK_HDR.pack(
        OP_BOOK_ALL,
        int(book_id),
        int(date),
        int(author_id),
        int(book_up),
        int(group),
        int(group_order),
        1 if replace else 0,
    ))
    _put_str(buf, name or "")
    _put_str(buf, author_names or "")
    _put_str(buf, biblio or "")
    _put_str(buf, hint or "")

    buf.extend(_I32_BE.pack(len(pages)))
    for pid, body, foot, comment in pages:
        buf.extend(_I32_BE.pack(int(pid)))
        _put_str(buf, body)
        _put_str(buf, foot)
        _put_str(buf, comment)

    buf.extend(_I32_BE.pack(len(titles)))
    for tid, anchor, parent_str, tit in titles:
        buf.extend(_I32_BE.pack(int(tid)))
        buf.extend(_Q_BE.pack(int(anchor)))
        _put_str(buf, parent_str)
        _put_str(buf, tit)

    return buf


def _opt_int(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        try:
            return int(s)
        except ValueError:
            return None
    try:
        return int(v)
    except Exception:
        return None


def _int_or_none(v):
    if v in (None, "", 0, "0"):
        return None
    try:
        return int(v)
    except Exception:
        return None


def _int_or_zero(v):
    iv = _opt_int(v)
    return 0 if iv is None else iv


def fast_write_structure(book_dir, book, new_id):
    """Write `<book_dir>/<id%1000:03d>/<id>.db` in a single fast batch."""
    folder = os.path.join(book_dir, f"{new_id % 1000:03d}")
    target = os.path.join(folder, f"{new_id}.db")
    os.makedirs(folder, exist_ok=True)
    if os.path.exists(target):
        os.unlink(target)
    db = sqlite3.connect(target)
    try:
        cur = db.cursor()
        cur.execute("PRAGMA journal_mode=OFF").fetchall()
        cur.execute("PRAGMA synchronous=OFF")
        cur.execute("PRAGMA temp_store=MEMORY")
        cur.execute(
            "CREATE TABLE page (id INTEGER PRIMARY KEY, part TEXT, page INTEGER, "
            "number INTEGER, services TEXT)"
        )
        cur.execute("CREATE INDEX part on page (part)")
        cur.execute("CREATE INDEX page_id on page (page)")
        cur.execute("CREATE INDEX number on page (number)")
        cur.execute("CREATE TABLE title (id INTEGER PRIMARY KEY, page INTEGER, parent INTEGER)")
        cur.execute("CREATE INDEX parent on title (parent)")
        cur.execute("CREATE INDEX correspond on title (page)")

        page_rows = [
            (int(p["id"]), p["part"], _int_or_none(p["page"]), _int_or_none(p["hno"]))
            for p in book.pages
        ]
        if page_rows:
            cur.executemany(
                "INSERT OR REPLACE INTO page (id, part, page, number, services) "
                "VALUES (?,?,?,?,NULL)",
                page_rows,
            )

        title_rows = [
            (
                int(t["id"]),
                _opt_int(t.get("page")) if _opt_int(t.get("page")) not in (None, 0) else int(t["id"]),
                _int_or_zero(t.get("sub")),
            )
            for t in book.titles
        ]
        if title_rows:
            cur.executemany(
                "INSERT OR REPLACE INTO title (id, page, parent) VALUES (?,?,?)",
                title_rows,
            )
        db.commit()
    finally:
        db.close()
    return target


def _meta_date(when=None):
    when = when or datetime.date.today()
    return f"{when.day:02d}{when.month:02d}{when.year:04d}"


class FastCatalogueWriter:
    """Single-connection cached writer for Shamela `master.db`."""

    def __init__(self, master_path, dry=False):
        self.master_path = master_path
        self.dry = dry
        self.db = sqlite3.connect(master_path)
        self.cur = self.db.cursor()
        if not dry:
            self.cur.execute("PRAGMA journal_mode=WAL").fetchall()
            self.cur.execute("PRAGMA synchronous=NORMAL")
            self.cur.execute("PRAGMA temp_store=MEMORY")
            self.cur.execute("PRAGMA cache_size=-65536")

        row = self.cur.execute(
            "SELECT MAX(book_id) FROM book WHERE book_id >= ?", (ID_BAND_START,)
        ).fetchone()
        self._next_book_id = (row[0] + 1) if row and row[0] else ID_BAND_START

        self.authors_by_id = {}
        self.authors_by_name = {}
        max_aid = 0
        for aid, aname in self.cur.execute("SELECT author_id, author_name FROM author"):
            an = aname or ""
            self.authors_by_id[aid] = (an, fast_dup.norm_ar(an))
            if an not in self.authors_by_name:
                self.authors_by_name[an] = aid
            if aid > max_aid:
                max_aid = aid
        self._next_author_id = max_aid + 1

        self.categories_by_norm = {}
        self.categories_by_id = set()
        max_cid = 0
        max_corder = 0
        for cid, cname, corder in self.cur.execute(
            "SELECT category_id, category_name, category_order FROM category"
        ):
            self.categories_by_id.add(int(cid))
            self.categories_by_norm[fast_dup.norm_ar(cname or "")] = cid
            if cid > max_cid:
                max_cid = cid
            try:
                co = int(corder)
                if co > max_corder:
                    max_corder = co
            except (TypeError, ValueError):
                pass
        self._next_cat_id = max_cid + 1
        self._next_cat_order = max_corder + 1
        self._cat_cache = {}
        self._stamp = _meta_date()
        self._meta_json = json.dumps({"date": self._stamp}, ensure_ascii=False)
        self._pending_writes = 0

    def next_book_id(self):
        bid = self._next_book_id
        self._next_book_id += 1
        return bid

    def pick_author(self, name, death, death_text=None):
        if not name:
            name = "مؤلف مجهول"
        hit = self.authors_by_name.get(name)
        if hit is not None:
            return hit
        if self.dry:
            return -1
        new_id = self._next_author_id
        self._next_author_id += 1
        dtext = death_text if death_text is not None else str(death)
        self.cur.execute(
            "INSERT INTO author (author_id, author_name, death_number, death_text, alpha) "
            "VALUES (?,?,?,?,NULL)",
            (new_id, name, death, dtext),
        )
        self.authors_by_id[new_id] = (name, fast_dup.norm_ar(name))
        self.authors_by_name[name] = new_id
        self._pending_writes += 1
        return new_id

    def old_author_id(self, lib_authors, row, decode_fn, prefer_name=False):
        authno = _opt_int(row.get("authno")) or 0
        name = decode_fn(row.get("auth")) or ""
        old = lib_authors.get(authno) if authno else None
        if old:
            name = name or old.get("name") or ""
        if not name:
            m = re.search(r"المؤلف\s*:?\s*([^\r\n]+)", decode_fn(row.get("betaka")) or "")
            if m:
                name = m.group(1).strip()
        if authno and not prefer_name:
            hit = self.authors_by_id.get(authno)
            if hit is not None:
                have_name, have_norm = hit
                want = fast_dup.norm_ar(name)
                if not want or want in have_norm or have_norm in want:
                    return authno
                print(
                    f"    note: author id {authno} is «{have_name}» but the book says "
                    f"«{name}» — using the name"
                )
        return self.pick_author(name, (old or {}).get("death") or 99999)

    def old_category_id(self, old_cat, lib_categories, force=None, create=True, merge_auto=True):
        if force:
            return force
        if old_cat in self._cat_cache:
            return self._cat_cache[old_cat]
        info = lib_categories.get(_opt_int(old_cat) or 0, {})
        name = (info.get("name") or "").strip()
        if merge_auto and name.endswith(AUTO_SUFFIX):
            name = name[: -len(AUTO_SUFFIX)].strip()
        target = OLD_CAT_SYNONYM.get(name, name)
        if target:
            hit = self.categories_by_norm.get(fast_dup.norm_ar(target))
            if hit is not None:
                self._cat_cache[old_cat] = hit
                return hit
        if not target or not create:
            self._cat_cache[old_cat] = DEFAULT_CATEGORY
            return DEFAULT_CATEGORY
        new_id = self._next_cat_id
        order = self._next_cat_order
        if self.dry:
            print(f"  [dry] would create category {new_id} '{target}' (order {order})")
            self._cat_cache[old_cat] = new_id
            return new_id
        self._next_cat_id += 1
        self._next_cat_order += 1
        self.cur.execute(
            "INSERT INTO category (category_id, category_name, category_order) VALUES (?,?,?)",
            (new_id, target, order),
        )
        self.categories_by_norm[fast_dup.norm_ar(target)] = new_id
        self.categories_by_id.add(int(new_id))
        self._cat_cache[old_cat] = new_id
        self._pending_writes += 1
        print(f"  category   -> new category {new_id} '{target}' (order {order})")
        return new_id

    def resolve_category_name(self, category_arg, fallback=DEFAULT_CATEGORY):
        """Resolve a category name OR numeric category_id (string/int) in master.db, creating if needed."""
        if category_arg is not None:
            s = str(category_arg).strip()
            if s.isdigit():
                cid = int(s)
                if cid in self.categories_by_id:
                    return cid
            name = s
        else:
            name = ""
        if not name:
            return fallback if fallback in self.categories_by_id else DEFAULT_CATEGORY
        key = fast_dup.norm_ar(name)
        if key in self._cat_cache:
            return self._cat_cache[key]
        hit = self.categories_by_norm.get(key)
        if hit is not None:
            self._cat_cache[key] = hit
            return hit
        new_id = self._next_cat_id
        order = self._next_cat_order
        if self.dry:
            self._cat_cache[key] = new_id
            return new_id
        self._next_cat_id += 1
        self._next_cat_order += 1
        self.cur.execute(
            "INSERT INTO category (category_id, category_name, category_order) VALUES (?,?,?)",
            (new_id, name, order),
        )
        self.categories_by_norm[key] = new_id
        self.categories_by_id.add(int(new_id))
        self._cat_cache[key] = new_id
        self._pending_writes += 1
        print(f"  category   -> new category {new_id} '{name}' (order {order})")
        return new_id

    def insert_book(self, new_id, name, category, death, author_id, hidden=0, printed=1):
        if self.dry:
            return
        self.cur.execute(
            """INSERT INTO book
            (book_id, book_name, book_category, book_type, book_date, authors, main_author,
             printed, group_id, hidden, major_online, minor_online, major_ondisk, minor_ondisk,
             pdf_links, pdf_ondisk, pdf_online, cover_ondisk, cover_online, meta_data,
             parent, alpha, group_order, book_up)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                new_id, name, category, 1, death, str(author_id), author_id,
                printed, None, 1 if hidden else 0,
                1, 0,
                1, 0,
                None, 0, None, None, None,
                self._meta_json,
                None, None, None, None,
            ),
        )
        self.cur.execute(
            "INSERT OR IGNORE INTO author_book (author_id, book_id) VALUES (?,?)",
            (author_id, new_id),
        )
        self._pending_writes += 1

    def delete_book(self, book_id, book_dir):
        if self.dry:
            return
        self.cur.execute("DELETE FROM book WHERE book_id=?", (book_id,))
        self.cur.execute("DELETE FROM author_book WHERE book_id=?", (book_id,))
        try:
            self.cur.execute("DELETE FROM coauthor_book WHERE book_id=?", (book_id,))
        except sqlite3.Error:
            pass
        self._pending_writes += 1
        structure = os.path.join(book_dir, f"{book_id % 1000:03d}", f"{book_id}.db")
        if os.path.exists(structure):
            os.unlink(structure)

    def commit(self):
        if not self.dry and self._pending_writes:
            self.db.commit()
            self._pending_writes = 0

    def rollback(self):
        if not self.dry:
            try:
                self.db.rollback()
            except Exception:
                pass
            self._pending_writes = 0

    def close(self, commit=True):
        try:
            if not self.dry:
                if commit:
                    self.db.commit()
                else:
                    self.db.rollback()
                self.cur.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
                self.cur.execute("PRAGMA journal_mode=DELETE").fetchall()
        except Exception:
            pass
        finally:
            try:
                self.cur.close()
            except Exception:
                pass
            self.db.close()


def ensure_fast_index_class(tools_dir, java_exe, classpath_jars):
    """Ensure `ShamelaFastIndex.class` (and `ShamelaIndex.class`) are up to date."""
    pairs = [
        ("ShamelaIndex.java", "ShamelaIndex.class"),
        ("ShamelaFastIndex.java", "ShamelaFastIndex.class"),
    ]
    sources_to_compile = []
    for src_name, cls_name in pairs:
        src_path = os.path.join(tools_dir, src_name)
        cls_path = os.path.join(tools_dir, cls_name)
        need = not os.path.isfile(cls_path)
        if not need and os.path.isfile(src_path):
            try:
                need = os.path.getmtime(src_path) > os.path.getmtime(cls_path)
            except OSError:
                pass
        if need and os.path.isfile(src_path):
            sources_to_compile.append(src_path)
    if not sources_to_compile:
        return True
    javac_name = "javac.exe" if os.name == "nt" else "javac"
    javac = os.path.join(os.path.dirname(java_exe), javac_name)
    if not os.path.isfile(javac):
        javac = shutil.which("javac")
    if not javac:
        return os.path.isfile(os.path.join(tools_dir, "ShamelaFastIndex.class"))
    cp = os.pathsep.join([tools_dir] + classpath_jars)
    all_srcs = [os.path.join(tools_dir, s) for s, _ in pairs
                if os.path.isfile(os.path.join(tools_dir, s))]
    res = subprocess.run(
        [javac, "--release", "21", "-cp", cp, "-d", tools_dir] + all_srcs,
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError("javac failed for ShamelaFastIndex:\n" + (res.stderr or "")[:800])
    return True


class FastLuceneClient:
    """Client for the persistent `ShamelaFastIndex` daemon."""

    def __init__(self, java_exe, tools_dir, jars, store_dir, java_opts="",
                 threads=None, ram_mb=256):
        ensure_fast_index_class(tools_dir, java_exe, jars)
        if threads is None:
            threads = max(1, min(8, os.cpu_count() or 2))
        classpath = os.pathsep.join([tools_dir] + jars)
        opts = java_opts.split() if isinstance(java_opts, str) and java_opts.strip() else []
        if not any(o.startswith("-Xmx") for o in opts):
            opts.append(f"-Xmx{max(1536, int(ram_mb) * 4)}m")
        if not any(o.startswith("-Dfile.encoding") for o in opts):
            opts.append("-Dfile.encoding=UTF-8")
        if not any(o.startswith("-Dstdout.encoding") for o in opts):
            opts.append("-Dstdout.encoding=UTF-8")
        if not any(o.startswith("-Dstderr.encoding") for o in opts):
            opts.append("-Dstderr.encoding=UTF-8")

        cmd = [java_exe] + opts + [
            "-cp", classpath, "ShamelaFastIndex", "daemon",
            store_dir, str(threads), str(int(ram_mb)),
        ]
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        self.analyzer_note = None
        self._stderr_lines = []
        self._reply_q = queue.Queue()
        self._closed = False

        self._err_thread = threading.Thread(target=self._read_stderr, daemon=True)
        self._err_thread.start()
        self._out_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._out_thread.start()

        # Wait for READY
        try:
            kind, msg = self._reply_q.get(timeout=120)
        except queue.Empty:
            self.abort()
            raise RuntimeError("ShamelaFastIndex daemon timed out on startup")
        if kind != "READY":
            err = "\n".join(self._stderr_lines)
            self.abort()
            if "lock" in err.lower():
                sys.exit("error: the index is locked — close Shamela completely "
                         "(check for a running 'shamela' process) and try again")
            raise RuntimeError(f"ShamelaFastIndex failed to start ({kind}: {msg})\n{err[:800]}")

    def _read_stderr(self):
        assert self.proc.stderr is not None
        for raw in iter(self.proc.stderr.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if "[ShamelaIndex] analyzer:" in line:
                self.analyzer_note = line.split("] ", 1)[-1]
            self._stderr_lines.append(line)

    def _read_stdout(self):
        assert self.proc.stdout is not None
        for raw in iter(self.proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            parts = line.split(" ", 1)
            self._reply_q.put((parts[0], parts[1] if len(parts) > 1 else ""))
        self._reply_q.put(("EOF", ""))

    def send_raw(self, payload_bytes):
        self.proc.stdin.write(payload_bytes)
        self.proc.stdin.flush()

    def send_book(self, payload_bytes):
        self.proc.stdin.write(payload_bytes)
        self.proc.stdin.flush()

    def delete_book(self, book_id):
        self.proc.stdin.write(struct.pack(">Bi", OP_DELETE, int(book_id)))
        self.proc.stdin.flush()
        while True:
            kind, msg = self._reply_q.get()
            if kind == "DELETED":
                return
            if kind in ("ERR", "EOF"):
                err_tail = "\n".join(self._stderr_lines[-10:])
                raise RuntimeError(f"ShamelaFastIndex delete failed ({kind}: {msg})\n{err_tail[:800]}")
            # Pass unexpected OK/other? Should never happen if caller drains first.

    def wait_one(self):
        kind, msg = self._reply_q.get()
        if kind == "OK":
            parts = msg.split()
            return int(parts[0]), int(parts[1]), int(parts[2])
        err_tail = "\n".join(self._stderr_lines[-10:])
        if "lock" in err_tail.lower():
            sys.exit("error: the index is locked — close Shamela completely "
                     "(check for a running 'shamela' process) and try again")
        raise RuntimeError(f"ShamelaFastIndex error ({kind}: {msg})\n{err_tail[:800]}")

    def commit(self):
        self.proc.stdin.write(bytes((OP_COMMIT,)))
        self.proc.stdin.flush()
        kind, msg = self._reply_q.get()
        if kind != "COMMITTED":
            err_tail = "\n".join(self._stderr_lines[-10:])
            raise RuntimeError(f"ShamelaFastIndex commit failed ({kind}: {msg})\n{err_tail[:800]}")

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            if self.proc.stdin:
                self.proc.stdin.write(bytes((OP_SHUTDOWN,)))
                self.proc.stdin.flush()
                self.proc.stdin.close()
        except Exception:
            pass
        while True:
            try:
                kind, _msg = self._reply_q.get(timeout=300)
                if kind in ("DONE", "EOF"):
                    break
            except queue.Empty:
                break
        rc = self.proc.wait(timeout=30)
        self._err_thread.join(timeout=2)
        if rc != 0:
            err = "\n".join(self._stderr_lines[-15:])
            raise RuntimeError(f"ShamelaFastIndex exited {rc}:\n{err[:800]}")

    def abort(self):
        if self._closed:
            return
        self._closed = True
        for stream in (getattr(self.proc, "stdin", None),):
            if stream:
                try:
                    stream.close()
                except Exception:
                    pass
        try:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
                self.proc.wait(timeout=5)
            except Exception:
                pass
        for stream in (getattr(self.proc, "stdout", None), getattr(self.proc, "stderr", None)):
            if stream:
                try:
                    stream.close()
                except Exception:
                    pass


# --------------------------------------------------------------------------
# Fast .bok & old-library readers returning BokBook-compatible objects
# --------------------------------------------------------------------------


def _col(table, name):
    for k in table:
        if k.lower() == name.lower():
            return table[k]
    return None


def _as_access(text):
    if not text:
        return text
    try:
        return text.encode("cp1256", "replace").decode("latin-1")
    except Exception:
        return text


def _build_pages_titles_fast(t_book, t_title, auto_number=True):
    """Build pages & titles lists from cp1256-decoded table dicts."""
    n = len(_col(t_book, "id") or ())
    ids = _col(t_book, "id") or []
    parts = _col(t_book, "Part") or [None] * n
    pages_ = _col(t_book, "page") or [None] * n
    hnos = _col(t_book, "Hno") or [None] * n
    nass = _col(t_book, "nass") or [None] * n

    pages = []
    missing_id_pages = []
    max_pid = 0
    for i in range(n):
        pid = _opt_int(ids[i])
        row_p = {"id": pid, "part": parts[i], "page": pages_[i], "hno": hnos[i], "nass": nass[i]}
        if pid is not None:
            if pid > max_pid:
                max_pid = pid
            pages.append(row_p)
        elif (nass[i] or "").strip() or parts[i] not in (None, "") or pages_[i] not in (None, ""):
            missing_id_pages.append(row_p)
    for row_p in missing_id_pages:
        max_pid += 1
        row_p["id"] = max_pid
        pages.append(row_p)

    titles = []
    if t_title:
        tids = _col(t_title, "id") or []
        tpages = _col(t_title, "page")
        nt = len(tids)
        lvls = _col(t_title, "lvl") or [None] * nt
        subs = _col(t_title, "sub") or [0] * nt
        tits = _col(t_title, "tit") or [None] * nt
        for i in range(nt):
            tid = _opt_int(tids[i])
            tpg = _opt_int(tpages[i]) if tpages and i < len(tpages) else None
            if tid is None and tpg is None:
                continue
            item = {"id": tid if tid is not None else tpg, "lvl": lvls[i],
                    "sub": subs[i], "tit": tits[i]}
            if tpg is not None:
                item["page"] = tpg
            titles.append(item)

    if auto_number and pages and all(p["page"] in (None, "", 0) for p in pages):
        for label, p in enumerate(sorted(pages, key=lambda x: int(x["id"])), 1):
            p["page"] = label
    return pages, titles


def fast_read_bok(path, BokBookCls, renumber_fn, normalize_fn):
    """Fast replacement for `bok2shamela.read_bok(path)`."""
    with fastjet.FastMDB(path, decode_cp1256=False) as db:
        main = db.parse_table("Main")
        bkids = main.get("BkId") or []
        rows = len(bkids)
        books = []
        for i in range(rows):
            main_row = {k: main[k][i] for k in main}
            book_id = _opt_int(main_row.get("BkId"))
            if book_id is None:
                continue
            bname = f"b{book_id}"
            tname = f"t{book_id}"
            t_book = (
                db.parse_table(
                    bname, wanted_cols=["id", "part", "page", "hno", "nass"], decode_cp1256=True
                )
                if db.has_table(bname)
                else {}
            )
            t_title = (
                db.parse_table(
                    tname, wanted_cols=["id", "page", "lvl", "sub", "tit"], decode_cp1256=True
                )
                if db.has_table(tname)
                else {}
            )
            pages, titles = _build_pages_titles_fast(t_book, t_title, auto_number=False)
            books.append(
                normalize_fn(renumber_fn(BokBookCls(path, book_id, main_row, pages, titles)))
            )
        return books


def fast_read_old_book(lib, row, path, BokBookCls, renumber_fn, normalize_fn,
                       volume_reader_fn=None, container_map=None, auto_number=True):
    """Fast replacement for `bok2shamela.read_old_book()` supporting both single files and volumes."""
    bkid = int(row["bkid"])
    size = 0
    is_volume = False
    if container_map and bkid in container_map:
        cpath = container_map[bkid]
        is_volume = True
        if not os.path.isfile(path) or os.path.abspath(path) != os.path.abspath(cpath):
            path = cpath
    try:
        if os.path.isfile(path):
            size = os.path.getsize(path)
    except OSError:
        size = 0

    if size >= 100 * 1024 * 1024:
        is_volume = True
    if is_volume and volume_reader_fn is not None:
        db = volume_reader_fn(path)
        close_after = False
    elif not os.path.isfile(path):
        raise FileNotFoundError(path)
    else:
        db = fastjet.FastMDB(path, decode_cp1256=False)
        close_after = True

    try:
        # Volume files store books in b<bkid>/t<bkid>; single files store book/title (or b<bkid>/t<bkid>).
        if is_volume:
            if db.has_table(f"b{bkid}"):
                b_tbl = f"b{bkid}"
                t_tbl = f"t{bkid}" if db.has_table(f"t{bkid}") else None
            elif db.has_table("book"):
                b_tbl = "book"
                t_tbl = "title" if db.has_table("title") else None
            else:
                raise ValueError(f"no 'b{bkid}' or 'book' table inside volume {os.path.basename(path)}")
        else:
            b_tbl = t_tbl = None
            if db.has_table("book"):
                b_tbl = "book"
                t_tbl = "title" if db.has_table("title") else None
            elif db.has_table(f"b{bkid}"):
                b_tbl = f"b{bkid}"
                t_tbl = f"t{bkid}" if db.has_table(f"t{bkid}") else None
            else:
                tbls = [t for t in db.table_names() if not t.lower().startswith("msys")]
                for t in tbls:
                    ts = t.strip().lower()
                    if ts == "book":
                        b_tbl = t
                        t_tbl = next((x for x in tbls if x.strip().lower() == "title"), None)
                        break
                    if re.fullmatch(rf"b0*{bkid}", ts):
                        b_tbl = t
                        t_tbl = next((x for x in tbls if re.fullmatch(rf"t0*{bkid}", x.strip(), re.I)), None)
                        break
                if b_tbl is None and len(tbls) <= 12:
                    nass_tbls = [
                        t for t in tbls
                        if "nass" in {c.lower() for c in db.table_columns(t)}
                    ]
                    if len(nass_tbls) == 1:
                        b_tbl = nass_tbls[0]
                        m_num = re.fullmatch(r"b(\d+)", b_tbl.strip(), re.I)
                        if m_num:
                            cand_t = f"t{m_num.group(1)}"
                            t_tbl = next((x for x in tbls if x.strip().lower() == cand_t.lower()), None)
                        if t_tbl is None:
                            tit_tbls = [
                                t for t in tbls
                                if t != b_tbl and "tit" in {c.lower() for c in db.table_columns(t)}
                            ]
                            if len(tit_tbls) == 1:
                                t_tbl = tit_tbls[0]
                if b_tbl is None:
                    found = ", ".join(sorted(tbls)[:8]) if tbls else "none"
                    raise ValueError(
                        f"no 'book' table (not an old Shamela book file; tables found: {found})"
                    )

        t_book = db.parse_table(
            b_tbl, wanted_cols=["id", "part", "page", "hno", "nass"], decode_cp1256=True
        )
        t_title = (
            db.parse_table(
                t_tbl, wanted_cols=["id", "page", "lvl", "sub", "tit"], decode_cp1256=True
            )
            if t_tbl
            else {}
        )
    finally:
        if close_after:
            db.close()

    pages, titles = _build_pages_titles_fast(t_book, t_title, auto_number=auto_number)

    authno = _opt_int(row.get("authno")) or 0
    old_author = lib.authors().get(authno) if authno else None
    death = old_author.get("death") if old_author else None
    main = {
        "BkId": bkid,
        "Bk": row.get("bk"),
        "Betaka": row.get("betaka"),
        "Auth": row.get("auth") or _as_access((old_author or {}).get("name")),
        "AuthInf": row.get("AuthInf") or _as_access((old_author or {}).get("info")),
        "AD": death,
    }
    return normalize_fn(renumber_fn(BokBookCls(path, bkid, main, pages, titles)))
