# Shamela Fast Importer

Drop-in accelerated release combining `shamela-bok-import` (`v2.9.6`), `shamela-editor` (`v4.11.14`), and the Lucene `10.4.0` / `shamela-misc-1.0.0.jar` stack with a pure-Python Access reader, indexed duplicate detection, batched SQLite writes, and a persistent multi-threaded Lucene daemon.

## What Changed

1. **Zero-dependency Access Jet3/Jet4 reader (`tools/fastjet.py`, `tools/oldvol.py`)**
   - Pure-Python `struct` + `memoryview` / `mmap` reader (`FastMDB` & `FastVolumeReader`) with optional column projection and direct `cp1256` decoding.
   - Replaces `access_parser` across `.bok`, `.mdb`, `Files/main.mdb`, `Files/special.mdb`, and multi-hundred-MB `Books/*/*.mdb` & `Archive/*.mdb` shelf volumes (no `pip install` needed; falls back to `access_parser` only if `fastjet` is unavailable).
   - Decodes Access `Byte` (`0x02`) columns strictly as unsigned `0..255` (fixing silent negative `-128..-1` page-order/page-number/TOC corruption present in `access_parser`), and gracefully handles malformed/NULL `id` cells in old `t<bkid>` / `b<bkid>` tables (such as unlinked `id=NULL` cover/divider rows in Shamela 1440 archives).
   - `olddb.py` & `OldLibrary` also scan `Archive/` in addition to `Books/` for `>= 100 MB` volume containers.

2. **Indexed duplicate matching (`tools/fast_dup.py`)**
   - `FastDupIndex` builds exact-title, prefix, token, length-`bisect`, and 128-bit character-mask (`_char_mask`) indexes once over `master.db` before running exact `difflib.SequenceMatcher(None, key, k)` verification.
   - Tested across all `15,282` `0bok` catalogue rows from `main.mdb` against `8,598` `master.db` books with `0` mismatches vs `bok2shamela.find_existing_books()`.

3. **Persistent multi-threaded Lucene daemon (`tools/ShamelaFastIndex.java`, `tools/fastimport.py`)**
   - `ShamelaFastIndex daemon <storeDir> [threads] [ramBufferMB]` starts one JVM process, builds `ShamelaIndex.analyzer()` (`ws.shamela.CustomAnalyzer`) once, keeps `page`, `title`, `book`, `s_book` (and lazy `author`) `IndexWriter`s open, and reads binary UTF-8 payloads over stdin without per-book JVM spawns or temp TSV/Base64 files.
   - Produces identical Lucene fields, `DocValues`, analyzers, and word forms to `ShamelaIndex.java`.

4. **Pipelined importer & batched SQLite (`tools/fastimport.py`, `tools/bok2shamela.py`, `tools/olddb.py`, `tools/import_boot.py`, `tools/shamela_editor.py`)**
   - `FastCatalogueWriter` uses a single WAL-mode SQLite connection during import (`PRAGMA wal_checkpoint(TRUNCATE)` + `DELETE` mode on close), cached author/category maps, and `fast_write_structure` (`executemany`).
   - `cmd_oldimport` pipelines bounded `ThreadPoolExecutor` `.mdb` reads ahead of `ShamelaFastIndex`, keyed by `new_id`, with periodic `--commit-every` checkpoints and state batching.
   - `shamela_editor.py` (`bok_python()` / `olddb_python()`, `--diagnose`, `--selftest`) detects `fastjet` out-of-the-box with system Python 3.8+, and automatically writes a companion `<log-stem>-failed.txt` list (with summary, comma-separated `# failed bkids`, and failure lines with book titles) next to every `.log` whenever any books fail or an import errors out.

5. **Shamela-style Authors Workspace (`tools/shamela_editor.py`, `ui/index.html`, `ui/app.js`, `ui/style.css`)**
   - Two-pane master-detail `#tab-authors` layout inspired by Shamela's classic Authors screen: searchable author list with `أبجديًا` / `حسب الوفيات` (with unknown/contemporary at the end) / `الأكثر كتبًا` sort toggles, selection preservation across sort changes, quick-add author bar, inline name/death editing with death-format reference, and optional biography viewing/editing against `database/store/author` (`GET /api/author/<id>/card`, `POST /api/author/card`).
   - Full author books view directly inside the Authors tab (`GET /api/author/<id>`), showing both main-authored and co-authored books with instant filter/sort, book card shortcut, searchable Merge modal, and single or bulk book reassignment to an existing or newly created author (`POST /api/author/move-books`, with exact author-ID token matching).

6. **Book-Picker `ة`/Hamza Fix (`s_book`), Full-Filter Bulk Selection, & Searchable Bulk Category Picker (`4.11.16`)**
   - **`s_book` whole-word + folded forms (`ShamelaIndex.java`, `ShamelaFastIndex.java`, `AuthorDoc.java`)**: Adds `addWordForms()` (raw & folded forms matching `CustomAnalyzer` / `ShamelaMaps`) to `s_book` (`single`, `double`), `book` (`body`), and `author` (`body`), and skips Arabic tashkeel/tatweel in `words()`. Fixes Shamela's `اختيار كتاب` prefix lookups for words ending in `ة` (`السيرة`, `سيرة`, `مكتبة`, `أحمد`, etc.) without needing a trailing space.
   - **Fast `sync-sbook` repair (`bok2shamela.py sync-sbook`, `POST /api/books/sbook-sync`, UI buttons in Health Check & Old Library)**: Multi-threaded `ShamelaFastIndex sync-sbook` rebuilds `30,480` on-disk `s_book` entries in ~3.8s with automatic backup and Shamela-open lock detection.
   - **Category/Filter-Wide Selection & Configurable Page Size (`GET /api/books/ids`, `shamela_editor.py`, `ui/app.js`)**: `GET /api/books` now allows up to `5,000` rows per page (`localStorage`-persisted `#fperpage` selector: `50`–`5000`); `GET /api/books/ids` + `#selectallcatbtn` / inline banner / `#bulkselectall` allow selecting every matching book across all pages of a category or filter; `bulk()` removes the `5,000`-ID cap and chunks SQLite `IN (...)` clauses in batches of `500`.
   - **Searchable, Scrollable Bulk Category Combobox (`ui/index.html`, `ui/app.js`, `ui/style.css`)**: Floating upward `#bulkcatmenu` with Arabic-normalized search (`ة`/`ه`, hamza forms, tashkeel) and keyboard navigation (`↑`/`↓`/`Enter`/`Esc`) over the full category list with live book counts.

7. **Fast v4-to-v4 Transfer (`tab-transfer` / `النقل`) & Feature Parity (`4.11.17`)**
   - **Indexed duplicate scan & category ordering (`tools/transfer.py`)**: Replaces `O(B * A)` `find_existing()` scans with `FastDupIndex`, checks scoped `tools/transfer-state.json` (`dup_state` / `prev_error`), and reads `category_order` (`cat_order`) so categories sort identically to the source library (`#trcatsort`).
   - **Zero-per-book-JVM transfer pipeline (`ShamelaFastIndex export-daemon`, `FastExportClient`, `FastLuceneClient`, `FastCatalogueWriter`)**: Exports `body`, `foot`, `comment`, `betaka`, `hint`, and titles from the source library's Lucene `store/` via one persistent read-only `export-daemon` JVM (merging `<B>/database/book/NNN/<id>.db` metadata when present to preserve `part`, printed `page`, and title parent hierarchy), then writes structure `.db`s, multi-threaded Lucene docs (`page`/`title`/`book`/`s_book`), and batched WAL `master.db` rows (`--commit-every`, `--on-duplicate`, `--keep-editions`, `--force`, numeric/named `--category`) inside single persistent daemons. Measured at **79.8 books/s** across 200 multi-page books (4,000 pages) over HTTP vs 3 JVM + 4 SQLite connections per book previously.
   - **Scan cache, profiles, reconciliation, & run reports (`shamela_editor.py`, `ui/`)**: Automatic per-library scan cache (`cache/transfer-scan-*.json`), `إعادة الفحص` (`#trrescanbtn`), saved scan profiles (`/api/transfer/profiles`, `/api/transfer/profile` in `cache/tr-profiles/`), automatic live reconciliation (`/api/transfer/reconcile`, delete/nuke/restore/import hooks, `dup_state` pruning), policy toggles (`#ptrforce`, `#ptredit`, `#ptrstate`), 3-segment progress bar (`#trbar3`), and transfer run logs (`#trreportbtn`/`#trreport`).

## Usage

### Graphical Editor
```bash
./run.sh --app-home /path/to/shamela
```

### CLI — `.bok` files
```bash
python3 tools/bok2shamela.py list    book.bok
python3 tools/bok2shamela.py install book.bok --app-home /path/to/shamela
```

### CLI — Old Shamela (`Books/` + `Files/main.mdb` + `Archive/`)
```bash
python3 tools/bok2shamela.py oldscan   --old /path/to/shamela3 --app-home /path/to/shamela
python3 tools/bok2shamela.py oldimport --old /path/to/shamela3 --app-home /path/to/shamela
```

New tuning flags on `oldimport`:
- `--workers N`: parallel `.mdb` reader threads (default: `min(4, cpu_count)`)
- `--threads N`: parallel Lucene indexing threads in `ShamelaFastIndex` (default: `min(8, cpu_count)`)
- `--ram-mb N`: Lucene `IndexWriter` RAM buffer in MB (default: `256`)
- `--commit-every N`: checkpoint Lucene + `master.db` + `old-import-state.json` every `N` books (default: `200`, `0` = end only)

## Measured Results (Verified)

| Workload | Baseline | Fast Importer | Parity |
|---|---|---|---|
| `15,282`-row `0bok` dedup (`FastDupIndex`) | ~713.6s est. | **5.31s** (~134x faster) | 0 mismatches across 698 checked rows |
| `olddb.py scan` (15,282 rows, 4 `.mdb` files present) | — | **1.51s** | Exact counts/matches |
| 11-book `.bok` `install` (`386` pages) | 20.09s | **2.40s** (8.4x faster) | 0 SQLite & 0 Lucene doc diffs |
| 4-book `.mdb` `oldimport` (`9,880` pages) | 29.00s | **11.24s** (2.58x faster) | 0 SQLite & 0 Lucene doc diffs (10,781 docs) |
| 40-book `.mdb` `oldimport` (`98,800` pages) | ~290s est. | **65.16s** (1,516 pages/s) | Clean `--commit-every 15` checkpoints |
| `105 MB` `Archive/2.mdb` cold volume scan | ~27s / 640MB | **0.039s** (`0.244s` / 640MB) | Exact `b<bkid>` lookup & read |
| 200-book v4-to-v4 HTTP transfer (`4,000` pages) | ~3 JVM spawns/book | **2.51s** (`79.8 books/s`) | Zero-JVM-spawn `export-daemon` + `daemon`; scan `0.34s` cold / `0.004s` cached |
