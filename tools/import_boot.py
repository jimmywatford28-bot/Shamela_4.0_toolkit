#!/usr/bin/env python3
"""Run bok2shamela.py with the Access-reader repair applied first.  (4.11.2)

    import_boot.py <importer-folder> oldimport --old … --app-home … --bkid …

Why this file exists
--------------------
`bok2shamela.py oldimport` reads the old catalogue through `access_parser`, and that wheel
has one bug that stops real Shamela catalogues dead: when a table declares an index whose
index data it could not read, `AccessTable._get_table_columns` does

    for col in table_header.real_index_2[idx.idx_col_num].unk_struct

with `real_index_2` set to None — «TypeError: 'NoneType' object is not subscriptable». It
happens on 0bok (the catalogue, the one table with an index) and leaves 0cat and
MSysObjects readable, which is exactly the shape of the failure the editor's scan reports.

`tools/olddb.py` carries the repair (`patch_access_parser`); this launcher applies it and
then hands the command line to the importer unchanged, so `oldimport` writes into the
library exactly as before — only the catalogue read is repaired.

Nothing else is altered: the arguments after the importer folder are passed through
byte-for-byte, and the importer's own `main()` does the work.
"""

import os
import runpy
import signal
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _say(message):
    sys.stdout.write(str(message) + "\n")
    sys.stdout.flush()


def _option(args, name):
    for index, item in enumerate(args):
        if item == name and index + 1 < len(args):
            return args[index + 1]
    return None


def _books_root(old):
    """The Books/ folder of an old install (accepting the root, Files/ or Books/)."""
    path = os.path.abspath(os.path.expanduser(old))
    for candidate in (path, os.path.dirname(path), os.path.dirname(os.path.dirname(path))):
        if not candidate:
            continue
        books = candidate if os.path.basename(candidate).lower() == "books" else \
            os.path.join(candidate, "Books")
        if os.path.isdir(books):
            return books
    return None


def _virtual_entries(containers):
    """Let the importer see <bkid>.mdb for books that live inside a volume.

    bok2shamela builds its list of books from the file names under Books/<x>/, so a book whose
    pages are inside 2.mdb is invisible to it. The names are added to the listing; opening one
    is handled by the Access reader, which serves b<bkid> from the volume.
    """
    real = os.listdir
    extra = {}
    for bkid, path in containers.items():
        extra.setdefault(os.path.dirname(os.path.abspath(path)), set()).add(f"{bkid}.mdb")

    def listdir(path="."):
        names = list(real(path))
        try:
            wanted = extra.get(os.path.abspath(path))
        except Exception:                                         # noqa: BLE001
            wanted = None
        if wanted:
            names.extend(sorted(name for name in wanted if name not in names))
        return names

    os.listdir = listdir


def _order_categories(old_path, app_home, args, importer, only_cat_ids=None):
    """Create the old library's categories in ITS order before the importer runs.  (4.11.12)

    `bok2shamela.py` creates a category the first time a book of that category is imported, so
    the library ends up ordered by «the order the books happened to be listed in». He wants the
    order of the library he is importing from: the source's 0cat keeps that order (`catord`, or
    the row order of the table), and the app lists categories `ORDER BY category_order`. So the
    rows are created here first, in that order, and the importer then finds them by name and
    keeps using them — nothing else changes.
    """
    if "--no-new-categories" in args or "--dry-run" in args:
        return 0
    if _option(args, "--category"):
        return 0                                   # everything goes into one chosen category
    needed = None if only_cat_ids is None else {int(x) for x in only_cat_ids}
    if needed is not None and not needed:
        return 0
    master = os.path.join(os.path.abspath(os.path.expanduser(app_home or "")),
                          "database", "master.db")
    if not app_home or not os.path.isfile(master):
        return 0
    try:
        import olddb
        toolkit = olddb.load_importer(importer)
        root = toolkit.find_old_root(old_path)
        if not root:
            return 0
        categories = toolkit.OldLibrary(root).categories() or {}
    except Exception as exc:                                      # noqa: BLE001
        _say(f"note: the old categories could not be read ({type(exc).__name__}: {exc}) — "
             f"the importer will create them as it meets them")
        return 0

    def key(item):
        cat_id, meta = item
        raw = (meta or {}).get("order")
        try:
            number = int(float(raw))
        except (TypeError, ValueError):
            number = None
        return (0, number, cat_id) if (number is not None and number > 0) else (1, cat_id, cat_id)

    try:
        import sqlite3
        import fast_dup
        auto_suffix = getattr(toolkit, "AUTO_SUFFIX", " - تلقائي")
        synonyms = getattr(toolkit, "OLD_CAT_SYNONYM", {})
        merge_auto = "--keep-auto-categories" not in args
        db = sqlite3.connect(master, timeout=15)
        try:
            cur = db.cursor()
            have = {}
            for row in cur.execute("SELECT category_name, category_id FROM category"):
                raw_name = (row[0] or "").strip()
                if raw_name:
                    have.setdefault(raw_name, row[1])
                    have.setdefault(fast_dup.norm_ar(raw_name), row[1])
            rows = cur.execute("SELECT COUNT(*) FROM category").fetchone()[0] or 0
            order = cur.execute("SELECT MAX(CAST(category_order AS INTEGER)) FROM category"
                                ).fetchone()[0] or 0
            new_id = cur.execute("SELECT MAX(category_id) FROM category").fetchone()[0] or 0
            made = 0
            for cat_id, meta in sorted(categories.items(), key=key):
                if needed is not None and cat_id not in needed:
                    continue
                name = ((meta or {}).get("name") or "").strip()
                if merge_auto and name.endswith(auto_suffix):
                    name = name[: -len(auto_suffix)].strip()
                name = synonyms.get(name, name)
                norm = fast_dup.norm_ar(name) if name else ""
                if not name or name in have or norm in have:
                    continue
                order += 1
                new_id += 1
                cur.execute("INSERT INTO category (category_id, category_name, category_order) "
                            "VALUES (?,?,?)", (new_id, name, order))
                have[name] = new_id
                have[norm] = new_id
                made += 1
            db.commit()
        finally:
            db.close()
    except Exception as exc:                                      # noqa: BLE001
        _say(f"note: the categories of the old library were not prepared: "
             f"{type(exc).__name__}: {exc}")
        return 0
    if made:
        _say(f"note: {made} category(ies) created in the old library's own order — "
             f"{rows} were already there")
    return made


def _install_sigterm_handler():
    def _on_term(_signum, _frame):
        raise KeyboardInterrupt("cancelled (SIGTERM)")

    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _on_term)
            except Exception:                                     # noqa: BLE001
                pass


def main(argv):
    _install_sigterm_handler()
    if len(argv) < 2:
        sys.stderr.write("import_boot.py needs the importer folder, then the importer's "
                         "own arguments\n")
        return 2
    importer = os.path.abspath(os.path.expanduser(argv[1]))
    script = os.path.join(importer, "bok2shamela.py")
    if not os.path.isfile(script):
        sys.stderr.write(f"bok2shamela.py was not found in {importer}\n")
        return 2
    args = list(argv[2:])
    old_path = _option(args, "--old")
    books_root = _books_root(old_path) if old_path else None
    try:
        import olddb
        # 4.11.10: a volume file (hundreds of MB, many books inside) is read page by page, not
        # whole: it is indexed here (~0.25 s per 640 MB) and each book inside it appears under
        # Books/<n>/ as <bkid>.mdb, so bok2shamela imports it like any other book.
        if books_root:
            index = olddb.volume_index(books_root)
            if index:
                _say(f"note: {len(set(index.values()))} volume file(s) hold {len(index)} "
                     f"book(s) — each one is imported on its own, read page by page")
                _virtual_entries(index)
        repaired = olddb.patch_access_parser()
    except Exception as exc:                                      # noqa: BLE001
        sys.stderr.write(f"the Access repair could not be applied: {exc}\n")
        repaired = False
    if not repaired:
        try:
            import fastjet  # noqa: F401
            repaired = True
        except Exception:                                         # noqa: BLE001
            pass
    if not repaired:
        sys.stderr.write("note: neither fastjet nor access_parser is available for this "
                         "python — the catalogue may fail to read\n")
    # 4.11.12: for oldimport, bok2shamela creates needed categories lazily after Lucene lock
    # and master.db backup succeed; keep eager prep only for non-oldimport subcommands.
    if old_path and not ((args and args[0] == "oldimport") or ("--dry-run" in args)):
        _order_categories(old_path, _option(args, "--app-home"), args, importer)
    sys.argv = [script] + list(argv[2:])
    runpy.run_path(script, run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
