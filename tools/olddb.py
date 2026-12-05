#!/usr/bin/env python3
"""Read an old Shamela (3.x) installation and say what importing it would do.  (4.10)

The old catalogue — Files/main.mdb — is an Access database, so this has to run under the
python that has the `access_parser` wheel. The editor finds that interpreter itself (the same
one it uses for .bok files) and runs this file with it.

It prints ONE json object on stdout. Everything is read-only: nothing is written to the old
library, and nothing to the new one either — the import itself is done by bok2shamela.py,
driven by the editor, so the decisions shown here are the importer's own decisions:
`bok2shamela.OldLibrary` reads the catalogue, `bok2shamela.find_existing_books` decides what
counts as already in the library, and its state file says what an earlier run took.

    olddb.py scan --old PATH --app-home HOME --importer TOOLS [--limit N] [--text-ids F]

`--text-ids` is the editor's answer to «which of my books are really in the database?»:
the ids whose structure file (database/book/NNN/<id>.db) exists. A book that is only a
row in the catalogue table is reported separately (dup_notext) instead of being counted
as «you already have it» — 4.10.1.
"""

import argparse
import json
import logging
import os
import sys
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)


def fail(message, **extra):
    payload = {"ok": False, "error": message}
    payload.update(extra)
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    sys.stdout.flush()
    return 1


def load_importer(folder):
    """bok2shamela as a module, without letting it print on our stdout."""
    folder = os.path.abspath(os.path.expanduser(folder or ""))
    script = os.path.join(folder, "bok2shamela.py")
    if not os.path.isfile(script):
        raise RuntimeError(f"bok2shamela.py was not found in {folder}")
    sys.path.insert(0, folder)
    real_stdout, sys.stdout = sys.stdout, sys.stderr          # keep the json channel clean
    try:
        import bok2shamela                                        # noqa: PLC0415
    finally:
        sys.stdout = real_stdout
    for need in ("OldLibrary", "find_old_root", "find_existing_books", "decode_bok",
                 "edition_from_title"):
        if not hasattr(bok2shamela, need):
            raise RuntimeError(f"this bok2shamela.py has no {need}() — the editor needs "
                               "importer 2.6 or newer for the old-library import")
    return bok2shamela


def existing_entry(match, reason=None, has_text=None):
    """One «the library already has this» row, json-safe.

    The importer's matches carry an `edition` SET, which json cannot write — that is why
    the fields are copied out one by one instead of dumping the dict it handed us.
    """
    item = {"id": match.get("id"),
            "name": match.get("name") or "",
            "author": match.get("author") or "",
            "same_edition": bool(match.get("same_edition"))}
    edition = match.get("edition")
    if edition:
        item["edition"] = sorted(str(x) for x in edition)[:8]
    if reason:
        item["reason"] = reason
    if has_text is not None:
        item["has_text"] = bool(has_text)
    return item


def state_books(B):
    """The importer's own record of what an earlier run took: {bkid: {...}}."""
    try:
        path = B.old_state_path()
    except Exception:                                             # noqa: BLE001
        return {}, None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:                                             # noqa: BLE001
        return {}, path
    books = data.get("books") if isinstance(data, dict) else None
    return (books or {}), path


def live_state(B, master=None, app_home=None, root=None, text_ids=None):
    """Scoped, live-validated (books, failed, state_path, stale_keys) from state file."""
    try:
        path = B.old_state_path()
    except Exception:                                             # noqa: BLE001
        return {}, {}, None, []
    try:
        if hasattr(B, "old_state_load_for"):
            data = B.old_state_load_for(app_home, root)
        else:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
    except Exception:                                             # noqa: BLE001
        return {}, {}, path, []
    if not isinstance(data, dict):
        return {}, {}, path, []
    books = data.get("books") if isinstance(data.get("books"), dict) else {}
    failed = data.get("failed") if isinstance(data.get("failed"), dict) else {}
    if hasattr(B, "old_state_filter_live"):
        live, stale = B.old_state_filter_live(
            books, master, app_home=app_home, root=root, text_ids=text_ids
        )
    else:
        live, stale = dict(books), []
    return live, dict(failed), path, stale

CONTAINER_BYTES = 100 * 1024 * 1024     # no single old Shamela book is this big
_CONTAINERS = {}                        # {bkid: volume path}, filled by volume_index()
_VOLUME_READERS = {}                    # {path: oldvol.VolumeReader}, opened once, kept
_VOLUME_INDEX = None                    # {bkid: volume path} for this machine, built once


def find_volumes(books_root):
    """Files under Books/ (and Archive/) that are too big to be one old book: the library's volumes.

    A 1440 library keeps whole shelves in files of ~650 MB (1.mdb, 2.mdb, … inside Books/1,
    Books/2, … and sometimes Archive/2.mdb, …). Four of them read row by row is 2.5 GB of
    memory — that is what made the scan look stuck — so they are recognised by SIZE and
    indexed by page headers in ~0.25 s each.
    """
    volumes = {}

    def _scan_dir(folder):
        try:
            entries = sorted(os.listdir(folder))
        except OSError:
            return
        for name in entries:
            _stem, ext = os.path.splitext(name)
            if ext.lower() not in (".mdb", ".accdb"):
                continue
            full = os.path.join(folder, name)
            if not os.path.isfile(full):
                continue
            try:
                size = os.path.getsize(full)
            except OSError:
                continue
            if size >= CONTAINER_BYTES:
                volumes[full] = size

    try:
        for sub in sorted(os.listdir(books_root)):
            folder = os.path.join(books_root, sub)
            if os.path.isdir(folder):
                _scan_dir(folder)
        _scan_dir(books_root)
    except OSError:
        pass

    archive_dir = os.path.join(os.path.dirname(os.path.abspath(books_root)), "Archive")
    if os.path.isdir(archive_dir):
        _scan_dir(archive_dir)
        try:
            for sub in sorted(os.listdir(archive_dir)):
                folder = os.path.join(archive_dir, sub)
                if os.path.isdir(folder):
                    _scan_dir(folder)
        except OSError:
            pass

    return volumes


_VR_LOCK = threading.RLock()


def volume_reader(path):
    """A page-on-demand reader for one volume file, opened once and reused (4.11.10).

    The maps it builds are kept beside it in the temp folder, so the next book read out of
    the same volume opens at once — importing a shelf of books from a volume does not re-read
    the file for every book.
    """
    with _VR_LOCK:
        reader = _VOLUME_READERS.get(path)
        if reader is None:
            import hashlib
            import tempfile
            import oldvol
            key = hashlib.sha1(os.path.abspath(path).encode("utf-8")).hexdigest()[:12]
            cache = os.path.join(tempfile.gettempdir(), f"shamela-editor-volpage-{key}.pickle")
            reader = oldvol.VolumeReader(path, cache_path=cache)
            _VOLUME_READERS[path] = reader
        return reader


def _volume_cache_path(books_root):
    import hashlib
    import tempfile
    key = hashlib.sha1(os.path.abspath(books_root).encode("utf-8")).hexdigest()[:12]
    return os.path.join(tempfile.gettempdir(), f"shamela-editor-volumes-{key}.json")


def _volume_signature(volumes):
    signature = {}
    for path in sorted(volumes):
        try:
            stat = os.stat(path)
            signature[path] = [stat.st_size, int(stat.st_mtime)]
        except OSError:
            return None
    return signature


def _load_volume_cache(books_root, signature):
    """The index of a previous run, if no volume has been added or changed since."""
    if signature is None:
        return None
    try:
        with open(_volume_cache_path(books_root), encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:                                             # noqa: BLE001
        return None
    if not isinstance(data, dict) or data.get("signature") != signature:
        return None
    index = data.get("index")
    if not isinstance(index, dict):
        return None
    out = {}
    for key, value in index.items():
        try:
            out[int(key)] = str(value)
        except (TypeError, ValueError):
            return None
    return out


def _save_volume_cache(books_root, signature, index):
    if signature is None:
        return
    try:
        with open(_volume_cache_path(books_root), "w", encoding="utf-8") as fh:
            json.dump({"signature": signature,
                       "index": {str(k): v for k, v in index.items()}}, fh)
    except Exception:                                             # noqa: BLE001
        pass


def volume_index(books_root, debug=False):
    """{bkid: volume path} — which volume holds which book, read in 0.2 s per file.

    Only the page headers and the catalogue of each volume are read, never a book: a 640 MB
    volume costs about 30 MB of memory instead of the 3 GB it used to ask for. The result is
    kept in the temp folder, so importing 3 000 books does not index the volumes 3 000 times.
    """
    global _VOLUME_INDEX
    if _VOLUME_INDEX is not None and not debug:
        return _VOLUME_INDEX
    index = {}
    try:
        volumes = find_volumes(books_root)
    except Exception as exc:                                      # noqa: BLE001
        if debug:
            print(f"note: the Books/ folder could not be measured: {exc}")
        volumes = {}
    signature = _volume_signature(volumes)
    cached = None if debug else _load_volume_cache(books_root, signature)
    if cached is not None:
        _VOLUME_INDEX = cached
        _CONTAINERS.update(cached)
        if debug:
            print(f"note: {len(set(cached.values()))} volume file(s), {len(cached)} book(s) "
                  f"— from the index kept by the previous run")
        return cached
    # 4.11.12: the volumes are read in parallel. Reading one is a few hundred MB of paging and
    # a header parse per page table — waiting on the disk, not on the CPU — so four files at
    # once (or as many as the machine has cores) turns a ten-minute first scan into a couple of
    # minutes. SHAMELA_VOLUME_WORKERS overrides it; 1 gives the old one-file-at-a-time run.
    order = sorted(volumes.items())
    try:
        workers = int(os.environ.get("SHAMELA_VOLUME_WORKERS") or 0)
    except ValueError:
        workers = 0
    if not workers:
        workers = min(4, max(1, (os.cpu_count() or 2)))
    workers = max(1, min(workers, len(order) or 1))

    def read_one(item):
        path, size = item
        name = os.path.basename(path)
        try:
            return path, size, name, list(volume_reader(path).book_ids()), None
        except Exception as exc:                                  # noqa: BLE001
            return path, size, name, None, f"{type(exc).__name__}: {exc}"

    if workers == 1:
        results = []
        for item in order:
            print(f"note: reading {os.path.basename(item[0])} "
                  f"({item[1] // (1024 * 1024)} MB) …", flush=True)
            results.append(read_one(item))
    else:
        print(f"note: {len(order)} volume file(s) read {workers} at a time", flush=True)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(read_one, order))

    for path, size, name, ids, error in results:
        if error is not None:
            print(f"note: {name} ({size // (1024 * 1024)} MB) could not be indexed: {error}")
            continue
        for bkid in ids:
            index.setdefault(bkid, path)
        # its page map is on disk now; the open file and its memory are not needed any more
        stale = _VOLUME_READERS.pop(path, None)
        if stale is not None:
            try:
                stale.close()
            except Exception:                                     # noqa: BLE001
                pass
        if debug:
            print(f"note: volume {name} ({size // (1024 * 1024)} MB) holds {len(ids)} book(s)"
                  + (f", ids {ids[0]}–{ids[-1]}" if ids else ""))
    if _VOLUME_INDEX is None:
        _VOLUME_INDEX = index
    _CONTAINERS.update(index)
    if not debug:
        _save_volume_cache(books_root, signature, index)
    return index


class _LazyDefs(object):
    """access_parser's _table_defs map, answered by the volume reader (4.11.10)."""

    def __init__(self, reader):
        self._reader = reader

    def get(self, offset, default=None):
        page = self._reader._pages.get(offset)
        return page if page is not None else default

    def __contains__(self, offset):
        try:
            return int(offset) in self._reader._defs
        except (TypeError, ValueError):
            return False

    def __getitem__(self, offset):
        page = self.get(offset)
        if page is None:
            raise KeyError(offset)
        return page

    def keys(self):
        return list(self._reader._defs)

    def __iter__(self):
        return iter(self._reader._defs)

    def __len__(self):
        return len(self._reader._defs)


def patch_access_parser(containers=None):
    """Stop access_parser 0.0.x dying on a table whose index data it could not read.

    The wheel builds a table's primary keys like this (access_parser/access_parser.py,
    AccessTable._get_table_columns):

        primary_keys = [
            column_dict[col.col_id].col_name_str
            for idx in table_header.all_indexes
            for col in table_header.real_index_2[idx.idx_col_num].unk_struct
            if idx.idx_type == 1 and col.col_id ^ 0xFFFF
        ]

    and parse_table_data() hands back ``real_index_2 = None`` when it read no index
    entries at all. Subscripting that None is exactly

        TypeError: 'NoneType' object is not subscriptable

    which is why one table (0bok, the catalogue — the one table with an index) refuses to
    parse while its neighbours (0cat, MSysObjects — no index) read fine. A catalogue does
    not need primary keys, so both index lists are emptied *only* when there is no index
    data to name them with; column definitions and row parsing stay the wheel's own code,
    untouched.

    Returns True when the patch is in place.
    """
    if containers:
        _CONTAINERS.update({int(k): v for k, v in containers.items()})
    try:
        import struct

        from access_parser import access_parser as ap
    except Exception:                                             # noqa: BLE001
        try:
            import fastjet  # noqa: F401
            return True
        except Exception:                                         # noqa: BLE001
            return False
    if getattr(ap, "_shamela_index_patch", False):
        return True

    # (1) an index whose index data could not be read
    original_parse_table_data = ap.parse_table_data

    def parse_table_data_safe(*args, **kwargs):
        out = original_parse_table_data(*args, **kwargs)
        try:
            if isinstance(out, dict) and out.get("real_index_2") is None:
                out["real_index_2"] = []
                out["all_indexes"] = []
        except Exception:                                         # noqa: BLE001
            pass
        return out

    ap.parse_table_data = parse_table_data_safe

    cls = ap.AccessTable

    # (2) the memo cell whose overflow page is gone  ← the one that stopped 0bok
    #
    #     _parse_memo does, for LVAL type 2:
    #         rec_data = self._get_overflow_record(parsed_memo.record_pointer)
    #         next_page = struct.unpack("I", rec_data[:4])[0]
    #     and _get_overflow_record returns None when that page is not in the file
    #     («Could not find overflow record data page»). rec_data[:4] on None is exactly
    #     «TypeError: 'NoneType' object is not subscriptable», and it kills the whole table
    #     at the first row whose long text (bk, betaka) lived on a page that is no longer
    #     there. A cell that cannot be read is worth an empty cell, not a dead catalogue.
    original_parse_memo = cls._parse_memo
    stats = {"memo": 0, "rows": 0}

    def parse_memo_safe(self, relative_obj_data, return_raw=False):
        try:
            return original_parse_memo(self, relative_obj_data, return_raw=return_raw)
        except (TypeError, struct.error, IndexError, KeyError, ValueError,
                OverflowError, AttributeError):
            stats["memo"] += 1
            return None

    cls._parse_memo = parse_memo_safe

    # (3) one unreadable row must not take the table with it — and, just as important,
    #     must not shift every later row by one. _parse_row appends column by column, and
    #     it can stop halfway (a bad column offset makes it «return» without raising), so a
    #     half-written row would leave some columns one value longer than others: row i of
    #     bkid would then belong to a different book than row i of bk. Every row is padded
    #     to the same length right after it is parsed, which is the invariant the callers
    #     rely on.
    original_parse_row = cls._parse_row

    def _pad_columns(table):
        if not table:
            return
        target = max(len(values) for values in table.values())
        for values in table.values():
            if len(values) < target:
                values.extend([None] * (target - len(values)))

    def parse_row_safe(self, record):
        try:
            original_parse_row(self, record)
        except Exception:                                         # noqa: BLE001
            stats["rows"] = stats.get("rows", 0) + 1
        _pad_columns(self.parsed_table)

    cls._parse_row = parse_row_safe

    # (3b) table names differ in case between old installs ("book" / "Book" / "BOOK"),
    #      and Shamela 1440 is not written by the same tool as Shamela 3.x. A library whose
    #      files say Book is not a library without books: the catalogue becomes
    #      case-insensitive, so "book" finds "Book" instead of failing as if it were absent.
    class _CaseDict(dict):
        def _key(self, item):
            low = str(item).lower()
            for key in self.keys():
                if str(key).lower() == low:
                    return key
            return None

        def __contains__(self, item):
            try:
                return dict.__contains__(self, item) or self._key(item) is not None
            except Exception:                                     # noqa: BLE001
                return dict.__contains__(self, item)

        def get(self, item, default=None):
            if dict.__contains__(self, item):
                return dict.__getitem__(self, item)
            key = self._key(item)
            return default if key is None else dict.__getitem__(self, key)

        def __getitem__(self, item):
            if dict.__contains__(self, item):
                return dict.__getitem__(self, item)
            key = self._key(item)
            if key is None:
                raise KeyError(item)
            return dict.__getitem__(self, key)

    class _CaseList(list):
        def __contains__(self, item):
            low = str(item).lower()
            return any(str(name).lower() == low for name in self)

    def _resolve_catalog_name(catalog, name):
        try:
            keys = catalog.keys() if hasattr(catalog, "keys") else catalog
        except Exception:                                         # noqa: BLE001
            return name
        for candidate in keys:
            if candidate == name:
                return candidate
        low = str(name).lower()
        for candidate in keys:
            if str(candidate).lower() == low:
                return candidate
        return name

    # what an old Shamela file is expected to hold: the library (0bok/0cat), its authors
    # (Auth), or one book (book/page/title)
    known_tables = {"book", "page", "title", "0bok", "0cat", "auth"}

    parser_cls = ap.AccessParser
    original_parser_init = parser_cls.__init__

    def init_safe(self, *args, **kwargs):
        path = args[0] if args else ""
        # a volume file (hundreds of MB, many books inside) is NOT read the old way — that
        # copies the whole file into memory and is what looked like a stuck scan. It becomes
        # a page-on-demand reader instead (4.11.10): same catalogue, same tables, ~30 MB.
        size = 0
        try:
            if isinstance(path, str) and os.path.isfile(path):
                size = os.path.getsize(path)
        except OSError:
            size = 0
        if size >= CONTAINER_BYTES:
            try:
                reader = volume_reader(path)
            except Exception as exc:                              # noqa: BLE001
                raise RuntimeError(
                    f"{os.path.basename(path)} ({size // (1024 * 1024)} MB) could not be read "
                    f"page by page: {type(exc).__name__}: {exc}")
            self.db_data = b""
            self.version = reader.version
            self.page_size = reader.page_size
            self._data_pages = reader._pages
            self._table_defs = _LazyDefs(reader)
            self._tables_with_data = {}
            self.catalog = _CaseDict(dict(reader.catalog))
            self.extra_props = {}
            self._shamela_path = path
            self._shamela_volume = path
            return
        # a book that lives inside a container has no file of its own: build a stand-in that
        # answers only what the importer asks (its catalogue and its pages)
        if isinstance(path, str) and _CONTAINERS:
            stem = os.path.splitext(os.path.basename(path))[0]
            if stem.isdigit() and int(stem) in _CONTAINERS and not os.path.isfile(path):
                self.db_data = b""
                self.version = 3
                self.page_size = 2048
                self._data_pages = {}
                self._table_defs = {}
                self._tables_with_data = {}
                self.catalog = _CaseDict({"book": 0, "title": 0})
                self.extra_props = {}
                self._shamela_path = path
                self._shamela_container = (_CONTAINERS[int(stem)], int(stem))
                self._shamela_aliased = {"book", "title"}
                return
        original_parser_init(self, *args, **kwargs)
        try:
            path = args[0] if args else ""
            if isinstance(path, str):
                self._shamela_path = path
        except Exception:                                         # noqa: BLE001
            pass
        try:
            catalog = self.catalog
            if isinstance(catalog, dict) and not isinstance(catalog, _CaseDict):
                self.catalog = _CaseDict(catalog)
            elif isinstance(catalog, list) and not isinstance(catalog, _CaseList):
                self.catalog = _CaseList(catalog)
        except Exception:                                         # noqa: BLE001
            pass
        # (3e) a book that lives INSIDE a container file. The importer asks for
        #      Books/<x>/<bkid>.mdb, which does not exist for such a book; when the container
        #      index knows where b<bkid> is, this parser serves book/title from there.
        try:
            path = args[0] if args else ""
            if isinstance(path, str) and _CONTAINERS:
                stem = os.path.splitext(os.path.basename(path))[0]
                if stem.isdigit() and int(stem) in _CONTAINERS:
                    source = _CONTAINERS[int(stem)]
                    if not os.path.isfile(path) or os.path.abspath(path) != os.path.abspath(source):
                        self._shamela_container = (source, int(stem))
                        try:
                            self.catalog["book"] = 0
                            self.catalog["title"] = 0
                            self._shamela_aliased = getattr(self, "_shamela_aliased",
                                                             set()) | {"book", "title"}
                        except Exception:                         # noqa: BLE001
                            pass
        except Exception:                                         # noqa: BLE001
            pass
        # (3d) a book whose pages live in «b<bkid>» / «t<bkid>» instead of «book» / «title» —
        #      the newer Shamela layout, and the layout of the big container files of a 1440
        #      library (2.mdb holds b1009, b10184, … and no «book» table). When the file is
        #      named <bkid>.mdb those tables ARE this book, so they enter the catalogue under
        #      the names the importer asks for. No b<bkid>, no alias — nothing is invented.
        try:
            path = args[0] if args else ""
            stem = os.path.splitext(os.path.basename(path))[0] if isinstance(path, str) else ""
            if stem.isdigit():
                catalog = self.catalog
                if "book" not in catalog:
                    for candidate in list(catalog):
                        if str(candidate).lower() == f"b{int(stem)}":
                            catalog["book"] = catalog[candidate]
                            self._shamela_aliased = getattr(self, "_shamela_aliased",
                                                             set()) | {"book"}
                            stats["aliased"] = stats.get("aliased", 0) + 1
                            break
                if "title" not in catalog:
                    for candidate in list(catalog):
                        if str(candidate).lower() == f"t{int(stem)}":
                            catalog["title"] = catalog[candidate]
                            self._shamela_aliased = getattr(self, "_shamela_aliased",
                                                             set()) | {"title"}
                            break
        except Exception:                                         # noqa: BLE001
            pass
        try:
            path = args[0] if args else getattr(self, "path", "") or ""
            # only Access files: a .bok in the new format has Main/b… tables by design and
            # must not be reported as suspicious
            if not isinstance(path, str) or not path.lower().endswith((".mdb", ".accdb")):
                return
            names = [str(name) for name in self.catalog]
            lowered = {name.lower() for name in names}
            # a book file is one that should hold 'book'; the library files hold 0bok.
            # Either way, if the table the caller needs is not there, describe the file NOW:
            # the importer only says «no 'book' table», which names no cause at all.
            if "book" in lowered:
                return
            if "0bok" in lowered or "auth" in lowered:
                return                      # a library file, not a book file
            in_books = any(part.lower() == "books"
                           for part in str(path).replace("\\", "/").split("/"))
            if not (in_books or ({"page", "title"} & lowered) or not names):
                return
            if path in probed:
                return
            probed.add(path)
            print(f"note: {describe_file(path)}")
            print(f"      {len(names)} table(s) inside")
            if names:
                print(f"      first of them: {', '.join(names[:12])}"
                      f"{' …' if len(names) > 12 else ''}")
                ids = []
                for name in names:
                    low = str(name).lower()
                    if low.startswith("b") and low[1:].isdigit():
                        ids.append(int(low[1:]))
                if ids:
                    mine = os.path.splitext(os.path.basename(str(path)))[0]
                    holds = mine.isdigit() and int(mine) in ids
                    print(f"      it holds the pages of {len(ids)} book(s), ids "
                          f"{min(ids)}–{max(ids)}; 'b{mine}' is "
                          f"{'there' if holds else 'NOT there'}")
                    if not holds:
                        print(f"      so book {mine} has no pages in the old library — this "
                              f"file is a container of other books, nothing to import from it")
            else:
                print("      tables inside: none — the file opens, but its list of tables "
                      "cannot be read (that is what a damaged or half-written file looks like)")
        except Exception:                                         # noqa: BLE001
            pass

    parser_cls.__init__ = init_safe

    # (3c) when a book file turns out not to hold the tables an old Shamela book has, say
    #      what it does hold, right there in the log — the alternative is another round of
    #      guessing from a one-line error.
    probed = set()

    def describe_file(path):
        try:
            size = os.path.getsize(path)
        except OSError:
            return f"{path}: cannot be read"
        try:
            with open(path, "rb") as fh:
                head = fh.read(40)
        except OSError:
            head = b""
        signature = head[:4]
        # both Jet 3 and Jet 4 start with 00 01 00 00 "Standard Jet DB"; the engine byte at
        # offset 0x14 is 0 for Jet 3 and 1 for Jet 4
        if signature == b"\x00\x01\x00\x00":
            engine = head[0x14] if len(head) > 0x14 else 0
            kind = ("Jet 4 (Access 2000+)" if engine == 1 else "Jet 3 (Access 95/97)")
        elif signature == b"Standard":
            kind = "Jet 4 (Access 2000+)"
        elif signature.startswith(b"SQLite"):
            kind = "SQLite, not Access"
        elif signature[:2] in (b"PK", b"\x1f\x8b"):
            kind = "a zip/gzip archive, not a database"
        else:
            kind = f"unknown signature {signature!r}"
        return f"{os.path.basename(path)}: {size} bytes, {kind}"

    # (4) rows that carry nothing usable: a row of all None is a misparse, and a catalogue
    #     row with no bkid cannot be matched to a book file — int(None) is what stopped the
    #     import in 4.11.3. They are dropped here, once, with a count.
    original_parse_table = ap.AccessParser.parse_table

    def _row_usable(row):
        if all(value is None for value in row.values()):
            return "blank"
        for name, value in row.items():
            if name.lower() == "bkid":
                if value is None:
                    return "no bkid"
                try:
                    int(value)
                except (TypeError, ValueError):
                    return "no bkid"
        return None

    def parse_table_safe(self, table_name):
        wanted = str(table_name).lower()
        source = getattr(self, "_shamela_container", None)
        if source and wanted in ("book", "title"):
            where, bkid = source
            try:
                real = f"b{bkid}" if wanted == "book" else f"t{bkid}"
                return volume_reader(where).parse_table(real)
            except Exception as exc:                              # noqa: BLE001
                raise RuntimeError(f"b{bkid} could not be read from "
                                   f"{os.path.basename(where)}: {type(exc).__name__}: {exc}")
        volume = getattr(self, "_shamela_volume", None)
        if volume:
            mapped = {"book": None, "title": None}
            if wanted in mapped:
                raise RuntimeError(f"{os.path.basename(volume)} holds many books; the importer "
                                   f"should have asked for {wanted} of one book, not the volume")
            try:
                return volume_reader(volume).parse_table(table_name)
            except Exception as exc:                              # noqa: BLE001
                raise RuntimeError(f"{table_name} could not be read from "
                                   f"{os.path.basename(volume)}: {type(exc).__name__}: {exc}")
        try:
            table_name = _resolve_catalog_name(self.catalog, table_name)
        except Exception:                                         # noqa: BLE001
            pass
        table = original_parse_table(self, table_name)
        try:
            if str(table_name).lower() == "book" and table:
                height = max(len(values) for values in table.values())
                if height == 0:
                    key = getattr(self, "_shamela_path", "") or "?"
                    if key not in probed:
                        probed.add(key)
                        print(f"note: {describe_file(key)}")
                        print("      its 'book' table is EMPTY (0 pages) — this file holds no "
                              "text, only the shell of a book")
            if not table:
                return table
            height = max(len(values) for values in table.values())
            keep, blank, no_id = [], 0, 0
            for index in range(height):
                row = {name: (values[index] if index < len(values) else None)
                       for name, values in table.items()}
                why = _row_usable(row)
                if why == "blank":
                    blank += 1
                    continue
                if why:
                    no_id += 1
                    continue
                keep.append(index)
            if blank or no_id:
                stats["blank_rows"] = stats.get("blank_rows", 0) + blank
                stats["no_id_rows"] = stats.get("no_id_rows", 0) + no_id
                if no_id:
                    print(f"note: {no_id} row(s) of {table_name} have no book id and cannot "
                          f"be imported — skipped")
                if blank:
                    print(f"note: {blank} empty row(s) of {table_name} skipped")
            if len(keep) != height:
                table = {name: [values[i] if i < len(values) else None for i in keep]
                         for name, values in table.items()}
            return table
        except Exception:                                         # noqa: BLE001
            return table

    ap.AccessParser.parse_table = parse_table_safe

    # (6) the wheel's catalogue drops any table whose Flags look like a system table
    #     (SYSTEM_TABLE_FLAGS). A file written by another tool can mark an ordinary table
    #     that way, and then «book» is missing from the catalogue although the table is there
    #     and readable — nobody can ask for it. Everything MSysObjects names is added back.
    original_parse_catalog = ap.AccessParser._parse_catalog

    def parse_catalog_safe(self):
        out = original_parse_catalog(self)
        try:
            page = self._tables_with_data[2 * self.page_size]
            catalog_table = ap.AccessTable(page, self.version, self.page_size,
                                           self._data_pages, self._table_defs)
            parsed = catalog_table.parse() or {}
            names = parsed.get("Name") or []
            ids = parsed.get("Id") or []
            added = []
            for index, name in enumerate(names):
                if index >= len(ids) or not isinstance(name, str) or name in out:
                    continue
                if name.lower().startswith("msys"):
                    continue                # system tables are not what a reader asks for
                try:
                    where = int(ids[index]) * self.page_size
                except (TypeError, ValueError):
                    continue
                # only a name that points at a real table page: system containers such as
                # «Tables» or «MSysDb» name offsets that are not tables at all
                if where not in self._table_defs and where not in self._tables_with_data:
                    continue
                out[name] = ids[index]
                added.append(name)
            if added:
                stats["hidden_tables"] = stats.get("hidden_tables", 0) + len(added)
                print("note: the catalogue filter had hidden "
                      f"{len(added)} table(s): {', '.join(added[:8])}")
        except Exception:                                         # noqa: BLE001
            pass
        return out

    ap.AccessParser._parse_catalog = parse_catalog_safe

    # (5) the wheel's own chatter, which says nothing the reader can act on. Counted, not
    #     printed: in a real 7 000-book file these lines bury the actual error.
    noise = (
        "Error while parsing MSysObjects table chunk.",
        "Failed to parse memo field. Using data as bytes",
        "Inline memo field has invalid length using full data",
        "Could not find overflow record data page",
        "Failed parsing overflow record offset",
        "Overflow record flag is not present",
    )

    class _Quiet(logging.Filter):
        def filter(self, record):
            try:
                message = record.getMessage()
            except Exception:                                     # noqa: BLE001
                return True
            for text in noise:
                if text in message:
                    key = text.split(".")[0].split(" overflow ")[0][:24]
                    stats["quiet"] = stats.get("quiet", 0) + 1
                    return False
            return True

    try:
        ap.LOGGER.addFilter(_Quiet())
    except Exception:                                             # noqa: BLE001
        pass

    ap._shamela_patch_stats = stats
    ap._shamela_index_patch = True
    return True


def _open_fast_or_ap(path):
    try:
        import fastjet
        return fastjet.FastMDB(path), True
    except Exception:                                             # noqa: BLE001
        from access_parser import AccessParser
        return AccessParser(path), False


def describe_old_file(path, B=None):
    """What is actually inside that .mdb — used only when reading it fails.

    A bare «'NoneType' object is not subscriptable» from the Access reader says nothing
    about which table or column upset it, so this lists the tables, their columns and their
    row counts. It never raises: if even this cannot read the file, it says so.
    """
    if not path:
        return "no main.mdb was found next to Books/"
    bits = []
    db = None
    try:
        db, is_fast = _open_fast_or_ap(path)
        names = list(getattr(db, "catalog", {}) or {})
    except Exception as exc:                                      # noqa: BLE001
        return (f"{os.path.basename(path)} could not be opened at all "
                f"({type(exc).__name__}: {exc}) — the file may be a newer Access format "
                f"(.accdb renamed) or damaged")
    try:
        for name in names[:8]:
            try:
                table = db.parse_table(name)
            except Exception as exc:                                  # noqa: BLE001
                bits.append(f"{name}: UNREADABLE ({type(exc).__name__}: {exc})")
                continue
            if table is None:
                bits.append(f"{name}: the reader returned nothing for this table")
                continue
            try:
                cols = ", ".join(list(table)[:12])
                rows = len(next(iter(table.values()))) if table else 0
                bits.append(f"{name} ({rows} rows): {cols}")
            except Exception:                                         # noqa: BLE001
                bits.append(f"{name}: columns could not be listed")
    finally:
        if hasattr(db, "close"):
            db.close()
    more = "" if len(names) <= 8 else f" … and {len(names) - 8} more table(s)"
    return f"{os.path.basename(path)} holds {len(names)} table(s): " + \
           ("; ".join(bits) or "none could be read") + more


def patch_stats():
    """What the repair had to swallow while reading (memo cells, unreadable rows)."""
    try:
        from access_parser import access_parser as ap
        return dict(getattr(ap, "_shamela_patch_stats", {}) or {})
    except Exception:                                             # noqa: BLE001
        return {}


def probe_table(path, name):
    """Which stage of the Access read fails for one table: the header, or the rows."""
    try:
        import fastjet
        with fastjet.FastMDB(path) as db:
            if not db.has_table(name):
                return f"table {name} not found"
            cols = db.table_columns(name)
            table = db.parse_table(name)
            rows = len(next(iter(table.values()))) if table else 0
            return f"both stages read {rows} rows ({len(cols)} columns) — the failure is elsewhere"
    except Exception:                                             # noqa: BLE001
        pass
    try:
        from access_parser import AccessParser
    except Exception as exc:                                      # noqa: BLE001
        return f"neither fastjet nor access_parser could read {name} ({exc})"
    try:
        db = AccessParser(path)
    except Exception as exc:                                      # noqa: BLE001
        return f"the file will not open ({type(exc).__name__}: {exc})"
    try:
        table = db.get_table(name)
    except Exception as exc:                                      # noqa: BLE001
        return (f"the table HEADER cannot be read ({type(exc).__name__}: {exc}) — the "
                f"column definitions, before any row is touched")
    columns = getattr(table, "columns", None) or {}
    try:
        table.parse()
    except Exception as exc:                                      # noqa: BLE001
        return (f"the header is fine ({len(columns)} columns: "
                f"{', '.join(list(columns.values())[:0])}{len(columns)}) but the ROWS cannot "
                f"be read ({type(exc).__name__}: {exc})")
    rows = len(next(iter(table.parsed_table.values()))) if table.parsed_table else 0
    return f"both stages read {rows} rows — the failure is elsewhere"


def find_catalogue_elsewhere(lib):
    """Other .mdb files next to main.mdb that DO hold a 0bok table (4.11.1).

    Some old installs keep the catalogue in shamela.mdb or a copy left by a backup; if
    main.mdb will not parse, saying where 0bok really is turns a dead end into a fix.
    """
    folder = getattr(lib, "files_dir", None)
    if not folder or not os.path.isdir(folder):
        return []
    found = []
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith((".mdb", ".accdb")):
            continue
        path = os.path.join(folder, name)
        if os.path.abspath(path) == os.path.abspath(getattr(lib, "main_path", "") or ""):
            continue
        try:
            db, _ = _open_fast_or_ap(path)
            try:
                if "0bok" in (getattr(db, "catalog", {}) or {}):
                    found.append(name)
            finally:
                if hasattr(db, "close"):
                    db.close()
        except Exception:                                         # noqa: BLE001
            continue
        if len(found) >= 5:
            break
    return found


BKid_ALIASES = ("bkid", "bokid", "bookid", "id", "book_id")


def fix_bkid_column(rows):
    """Some catalogue variants name the id column differently — find it, do not crash."""
    if not rows:
        return rows, None
    first = rows[0]
    for alias in BKid_ALIASES:
        for key in first:
            if str(key).lower() == alias:
                if key == "bkid":
                    return rows, None
                for row in rows:
                    row["bkid"] = row.get(key)
                return rows, key
    return rows, False


def read_catalogue(B, lib):
    """0bok, with a message that names the table instead of a bare TypeError (4.11.1)."""
    try:
        rows = lib.catalogue()
    except SystemExit as exc:                     # the importer's own wording is good
        raise RuntimeError(str(exc) or "the importer stopped while reading the catalogue")
    except Exception as exc:                                      # noqa: BLE001
        # one retry with a fresh reader: access_parser keeps state between calls and a
        # second attempt on a clean object sometimes reads a table the first one choked on
        try:
            rows = B.OldLibrary(lib.root).catalogue()
        except Exception:                                         # noqa: BLE001
            rows = None
        if rows:
            fixed, alias = fix_bkid_column(rows)
            if alias:
                notes_local = f"the id column is «{alias}» in this catalogue"
                return fixed
            return rows
        others = find_catalogue_elsewhere(lib)
        hint = ("" if not others else
                " — but these file(s) beside it DO hold a 0bok table: "
                + ", ".join(others) + "; point the editor at the folder that has the "
                "catalogue it should read, or rename that file to main.mdb")
        where = probe_table(getattr(lib, "main_path", None), "0bok")
        raise RuntimeError(
            f"the catalogue table 0bok could not be read: {type(exc).__name__}: {exc}. "
            + where + ". "
            + describe_old_file(getattr(lib, "main_path", None)) + hint)
    if not rows:
        raise RuntimeError("the catalogue table 0bok came back empty — "
                           + describe_old_file(getattr(lib, "main_path", None)))
    rows, alias = fix_bkid_column(rows)
    if alias is False:
        cols = ", ".join(list(rows[0])[:12]) if rows and isinstance(rows[0], dict) else "?"
        raise RuntimeError(f"the 0bok table has no book-id column (bkid) — its columns are: "
                           f"{cols}")
    return rows


def progress(done, total):
    """A line the editor can read while the scan is still running (7363 titles take a while:
    every title is compared with every book in the new library)."""
    sys.stderr.write(f"SCAN {done} {total}\n")
    sys.stderr.flush()


def load_text_ids(path):
    """The ids the editor says really have text; None when the editor could not tell."""
    if not path:
        return None, "unknown"
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:                                             # noqa: BLE001
        return None, "unknown"
    ids = data.get("ids") if isinstance(data, dict) else data
    try:
        return {int(x) for x in ids}, (data.get("source") if isinstance(data, dict) else None)
    except (TypeError, ValueError):
        return None, "unknown"


def scan(B, old, app_home, limit=0, text_ids_path=None):
    patched = patch_access_parser()          # 4.11.2: before any AccessParser is built
    root = B.find_old_root(old)
    if not root:
        raise RuntimeError(f"no old Shamela installation at {old} — expected a folder holding "
                           "Books/ and Files/main.mdb (the folder you installed the old "
                           "Shamela into, or its Files/ or Books/ subfolder)")

    lib = B.OldLibrary(root)
    catalogue = read_catalogue(B, lib)                            # 4.11.1: names the table
    try:
        present = lib.book_files()
    except Exception as exc:                                      # noqa: BLE001
        raise RuntimeError(f"the Books/ folder could not be listed: "
                           f"{type(exc).__name__}: {exc}")
    # 4.11.9: a big file in Books/ can hold MANY books (pages in b<bkid>), and then it is not
    # the book its own name suggests. Those files are found by size, read once, and their
    # contents replace the raw file names: a book counts as having text only if a page table
    # for it really exists somewhere.
    # 4.11.10: a big file in Books/ is a volume — hundreds of books inside one .mdb. It is
    # indexed by page headers (0.2 s, ~30 MB) and its books are added to the list, so a book
    # that lives in a volume is as visible as one with a file of its own.
    try:
        root_books = getattr(lib, "books_dir", None) or os.path.join(root, "Books")
        index = volume_index(root_books)
    except Exception as exc:                                      # noqa: BLE001
        print(f"note: the volume files could not be indexed: {type(exc).__name__}: {exc}")
        index = {}
    if index:
        stems = set()
        for volume_path in set(index.values()):
            stem = os.path.splitext(os.path.basename(volume_path))[0]
            if stem.isdigit():
                stems.add(int(stem))
        inside = [bkid for bkid in index]
        dropped = [bkid for bkid in present if bkid in stems and bkid not in index]
        present = {bkid: path for bkid, path in present.items()
                   if bkid not in stems or bkid in index}
        for bkid, path in index.items():
            present.setdefault(bkid, path)
        print(f"note: {len(set(index.values()))} volume file(s) hold {len(inside)} book(s) — "
              f"indexed in a moment and imported book by book, one at a time")
        if dropped:
            print(f"note: {len(dropped)} book file(s) named like a volume are the volume "
                  f"itself — no book of that number lives inside it, so it is not counted "
                  f"as text")
    categories = {}
    try:
        categories = lib.categories() or {}
    except Exception:                                             # noqa: BLE001
        pass
    authors = {}
    try:
        authors = lib.authors() or {}
    except Exception:                                             # noqa: BLE001
        pass

    master = None
    if app_home:
        candidate = os.path.join(os.path.abspath(os.path.expanduser(app_home)),
                                 "database", "master.db")
        if os.path.isfile(candidate):
            master = candidate
    cache = B.load_catalogue_names(master) if master else []
    dup_index = None
    if cache and getattr(B, "__name__", "") == "bok2shamela":
        try:
            import fast_dup
            dup_index = fast_dup.FastDupIndex(cache)
        except Exception:                                         # noqa: BLE001
            dup_index = None
    text_ids, text_source = load_text_ids(text_ids_path)
    taken, prev_failed, state_path, stale_state = live_state(
        B, master=master, app_home=app_home, root=root, text_ids=text_ids
    )

    books, counts = [], {"catalogue": len(catalogue), "present": 0, "new": 0,
                         "dup_library": 0, "dup_edition": 0, "dup_state": 0,
                         "notext": 0, "missing": 0, "orphans": 0, "skipped_rows": 0,
                         "stale_state": len(stale_state)}
    notes = []
    if stale_state:
        notes.append(f"{len(stale_state)} previously imported book(s) are no longer in "
                     f"the library — marked as importable again")
    seen = set()
    overall = len(catalogue)
    progress(0, overall)
    for index, row in enumerate(catalogue, 1):
        if index % 25 == 0:
            progress(index, overall)
        try:
            bkid = int(row.get("bkid"))
        except (TypeError, ValueError):
            continue
        if bkid in seen:
            continue
        seen.add(bkid)
        try:
            title = (B.decode_bok(row.get("bk")) or "").strip() or f"bkid {bkid}"
        except Exception as exc:                                  # noqa: BLE001
            counts["skipped_rows"] += 1
            notes.append(f"bkid {bkid}: the title could not be decoded "
                         f"({type(exc).__name__}: {exc})")
            continue
        # 4.10.1: the same two fields the importer compares with — the row's own author
        # name (0bok.auth), falling back to special.mdb, and the printing from both the
        # title and the betaka. Name only was too weak a reference.
        author = (B.decode_bok(row.get("auth")) or "").strip()
        if not author:
            try:
                author = ((authors.get(int(row.get("authno") or 0)) or {})
                          .get("name") or "").strip()
            except (TypeError, ValueError):
                pass
        try:
            betaka = B.decode_bok(row.get("betaka")) or ""
        except Exception:                                         # noqa: BLE001
            betaka = ""
        printing = set()
        for maker in ("edition_from_title", "edition_from_betaka"):
            func = getattr(B, maker, None)
            if func is None:
                continue
            try:
                printing |= set(func(title if maker.endswith("title") else betaka) or ())
            except Exception:                                     # noqa: BLE001
                pass
        cat_id = row.get("cat")
        try:
            cat_id = int(cat_id or 0)
        except (TypeError, ValueError):
            cat_id = 0
        cat_name = ((categories.get(cat_id) or {}).get("name") or "").strip()

        has_text = bkid in present
        counts["present" if has_text else "missing"] += 1
        if not has_text:
            books.append({"bkid": bkid, "name": title, "author": author, "cat": cat_id,
                          "cat_name": cat_name, "present": False, "kind": "missing",
                          "existing": []})
            continue

        already = taken.get(str(bkid)) if isinstance(taken, dict) else None
        matches = []
        if cache:
            try:
                if dup_index is not None:
                    matches = dup_index.find(title, author, printing)
                else:
                    matches = B.find_existing_books(cache, title, author, printing)
            except Exception as exc:                              # noqa: BLE001
                counts["skipped_rows"] += 1
                notes.append(f"bkid {bkid}: comparing with the library failed "
                             f"({type(exc).__name__}: {exc})")
                continue
        # 4.10.1: a match only counts as «you already have it» when that book is really in
        # the database. A row without text is its own group, shown, not silently believed.
        def in_library(match):
            return True if text_ids is None else match.get("id") in text_ids
        same = [m for m in matches if m.get("same_edition") and in_library(m)]
        other = [m for m in matches if not m.get("same_edition") and in_library(m)]
        bare = [m for m in matches if not in_library(m)]

        if already:
            rec_id = already.get("app_id")
            if rec_id is None:
                rec_id = already.get("new_id")
            if rec_id is None:
                rec_id = already.get("id")
            kind = "dup_state"
            existing = [existing_entry({"id": rec_id,
                                        "name": already.get("name") or "",
                                        "author": already.get("author") or "",
                                        "same_edition": True}, reason="state",
                                       has_text=True)]
        elif same:
            kind = "dup_library"
            existing = [existing_entry(m, has_text=True) for m in same[:3]]
        elif other:
            kind = "dup_edition"
            existing = [existing_entry(m, has_text=True) for m in other[:3]]
        elif bare:
            # 4.10.2: a catalogue row is NOT the book. «مكرر» means «in the library»,
            # so these are NEW — they will be added — and they are flagged so the screen
            # can say why the importer would otherwise leave them alone.
            kind = "new"
            existing = [existing_entry(m, has_text=False) for m in bare[:3]]
        else:
            kind = "new"
            existing = []
        counts[kind if kind in counts else "new"] += 1
        if bare and kind == "new":
            counts["notext"] += 1
        prev_err = prev_failed.get(str(bkid)) if isinstance(prev_failed, dict) else None
        item = {"bkid": bkid, "name": title, "author": author, "cat": cat_id,
                "cat_name": cat_name, "present": True, "kind": kind,
                "printing": " ".join(sorted(printing))[:120], "existing": existing,
                "notext": bool(bare) and kind == "new"}
        if prev_err:
            item["prev_error"] = str(prev_err)
        books.append(item)
        if limit and len(books) >= limit:
            break
    progress(overall, overall)

    # book files with no catalogue row — the importer can take them with --include-orphans
    try:
        counts["orphans"] = len([b for b in present if b not in seen])
    except Exception:                                             # noqa: BLE001
        counts["orphans"] = 0

    cat_summary = []
    per_cat = {}
    for item in books:
        if item["present"]:
            per_cat[item["cat"]] = per_cat.get(item["cat"], 0) + 1
    for cat_id, count in sorted(per_cat.items(), key=lambda kv: -kv[1])[:12]:
        cat_summary.append({"old_id": cat_id, "books": count,
                            "name": ((categories.get(cat_id) or {}).get("name") or "")
                            .strip() or "—"})

    # 4.11.12: the categories in the SOURCE library's own order, not by number of books.
    # 0cat carries `catord`; when it does not, the row order of the table is the order the old
    # app shows. The editor saves the order it is given (`category_order`), so handing this list
    # to the importer is what keeps «تاريخ» before «تراجم» because the old library had it so.
    def _order_key(item):
        cat_id, meta = item
        raw = (meta or {}).get("order")
        try:
            number = int(float(raw))
        except (TypeError, ValueError):
            number = None
        if number is not None and number > 0:
            return (0, number, cat_id)
        return (1, cat_id, cat_id)

    cat_order = []
    for cat_id, meta in sorted((categories or {}).items(), key=_order_key):
        name = ((meta or {}).get("name") or "").strip()
        cat_order.append({"old_id": cat_id, "name": name,
                          "order": _order_key((cat_id, meta))[1],
                          "books": per_cat.get(cat_id, 0)})

    return {"ok": True,
            "root": root,
            "text_source": text_source,
            "text_books": None if text_ids is None else len(text_ids),
            "catalogue": lib.main_path,
            "books_dir": lib.books_dir,
            "authors_file": lib.special_path,
            "master": master,
            "state_file": state_path,
            "access_patch": patched,
            "access_swallowed": patch_stats(),
            "counts": counts,
            "notes": notes[:12],
            "categories": cat_summary,
            # the whole catalogue order, so the screen can list the categories as the old
            # library lists them and the import can create them in that order
            "cat_order": cat_order,
            "books": books}


def probe_book(path, bkid=None):
    """What is inside one old book file?  (4.11.5 — for a file the importer rejects)"""
    out = [f"file: {path}"]
    try:
        out.append(f"size: {os.path.getsize(path)} bytes")
    except OSError as exc:
        out.append(f"size: cannot be read ({exc})")
    try:
        with open(path, "rb") as fh:
            head = fh.read(32)
        out.append("first bytes: " + " ".join(f"{b:02x}" for b in head))
    except OSError as exc:
        return "\n".join(out + [f"error: {exc}"])
    db = None
    is_fast = False
    try:
        import fastjet
        size = os.path.getsize(path) if os.path.isfile(path) else 0
        if size >= CONTAINER_BYTES:
            db = fastjet.FastVolumeReader(path)
        else:
            db = fastjet.FastMDB(path)
        is_fast = True
    except Exception:                                             # noqa: BLE001
        try:
            from access_parser import AccessParser
            patch_access_parser()
            db = AccessParser(path)
        except Exception as exc:                                  # noqa: BLE001
            return "\n".join(out + [f"the file will not open: {type(exc).__name__}: {exc}"])
    try:
        pages_cnt = (len(getattr(db, '_data_pages', {}) or {}) if not is_fast
                     else sum(len(v) for v in (getattr(db, '_owned', {}) or {}).values()))
        out.append(f"jet version: {getattr(db, 'version', '?')}, "
                   f"page size: {getattr(db, 'page_size', '?')}, "
                   f"pages in file: {pages_cnt}")
    except Exception:                                             # noqa: BLE001
        pass
    aliased = set(getattr(db, "_shamela_aliased", set()) or set())
    names = [str(name) for name in db.catalog if str(name) not in aliased]
    out.append(f"tables: {', '.join(names) or '(none)'}")
    if aliased:
        out.append(f"served under these names by the repair: {', '.join(sorted(aliased))} "
                   f"(from b/t tables, not present in the file under that spelling)")
    try:
        if is_fast:
            parsed = db.parse_table_at(2 * db.page_size, decode_cp1256=False, filter_usable=False) or {}
        else:
            from access_parser import access_parser as _ap
            page = db._tables_with_data[2 * db.page_size]
            raw = _ap.AccessTable(page, db.version, db.page_size, db._data_pages, db._table_defs)
            parsed = raw.parse() or {}
        rows = list(zip(parsed.get("Name") or [], parsed.get("Type") or [],
                        parsed.get("Flags") or []))
        out.append(f"catalogue rows ({len(rows)}):")
        for name, kind, flags in rows[:40]:
            mark = "  <-- what the importer wants" if str(name).lower() == "book" else ""
            out.append(f"  {name!r} type={kind} flags={flags}{mark}")
    except Exception as exc:                                      # noqa: BLE001
        out.append(f"catalogue rows: cannot be read ({type(exc).__name__}: {exc})")
    for name in names[:15]:
        try:
            table = db.parse_table(name)
            height = max((len(values) for values in table.values()), default=0)
            out.append(f"  {name}: {height} rows, columns "
                       f"{', '.join(list(table)[:10]) or '(none)'}")
        except Exception as exc:                                  # noqa: BLE001
            out.append(f"  {name}: unreadable ({type(exc).__name__}: {exc})")
    if bkid:
        for wanted in (f"b{int(bkid)}", f"t{int(bkid)}"):
            hit = [name for name in names if str(name).lower() == wanted]
            if not hit:
                out.append(f"'{wanted}' table: NO — this file does not hold that book")
                continue
            try:
                table = db.parse_table(hit[0])
                height = max((len(values) for values in table.values()), default=0)
                out.append(f"'{wanted}' table: yes — {height} rows, columns "
                           f"{', '.join(list(table)[:8]) or '(none)'}")
            except Exception as exc:                              # noqa: BLE001
                out.append(f"'{wanted}' table: present but unreadable "
                           f"({type(exc).__name__}: {exc})")
    for wanted in ("book", "page", "title"):
        hit = [name for name in names if name.lower() == wanted]
        if hit:
            out.append(f"'{wanted}' table: yes — {hit[0]}")
        elif wanted in aliased:
            out.append(f"'{wanted}' table: not in the file, but the reader serves it "
                       f"(see above)")
        else:
            out.append(f"'{wanted}' table: NO")
    if hasattr(db, "close"):
        db.close()
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="scan an old Shamela library (read-only)")
    ap.add_argument("cmd", choices=("scan", "probe-book"))
    ap.add_argument("--file", default=None, help="probe-book: one .mdb/.bok to describe")
    ap.add_argument("--bkid", default=None, help="probe-book: also look for b<bkid>/t<bkid>")
    ap.add_argument("--old", default=None,
                    help="scan: the old Shamela folder (or Files/ or Books/)")
    ap.add_argument("--app-home", default=None,
                    help="folder containing database/master.db (used for duplicate detection)")
    ap.add_argument("--importer", default=None, help="folder holding bok2shamela.py")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many catalogue rows")
    ap.add_argument("--text-ids", default=None,
                    help="json file written by the editor: the book ids that really have text")
    ap.add_argument("--debug", action="store_true",
                    help="write the full traceback on stderr (the editor turns this on)")
    args = ap.parse_args(argv)

    if args.cmd == "probe-book":
        if not args.file:
            return fail("probe-book needs --file")
        print(probe_book(args.file, args.bkid))
        return 0
    if not args.old or not args.importer:
        return fail("scan needs --old and --importer")

    try:
        toolkit = load_importer(args.importer)
        result = scan(toolkit, args.old, args.app_home, args.limit, args.text_ids)
    except Exception as exc:                                      # noqa: BLE001
        if args.debug:
            import traceback
            traceback.print_exc(file=sys.stderr)          # the editor keeps it in its log
        return fail(str(exc))
    sys.stdout.write(json.dumps(result, ensure_ascii=False, default=str))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
