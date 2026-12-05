# Adding your own `.bok` books to the new Shamela (shamela.ws)

**Short answer: yes, it is possible — and the tool in `tools/` does it.**
The import menu is gone from the app, but the storage it uses can be written from
outside. Below is what the new version actually does with a book (verified against
your own `shamela` folder and against the program's own code), and then how to use
the converter.

---

## 1. What the new app is

Your `shamela` folder is a *portable* install: the program (`app/`), the data
(`database/`) and your `.bok` files sit side by side.

The program itself is a **PyInstaller bundle of Python 3.7 + PySide2 (Qt)** that
talks to a **Java virtual machine via JPype**, and that JVM runs **Apache Lucene
10.4.0**. So there are three different storage systems in play:

| Path | What it holds |
|---|---|
| `database/master.db` (SQLite) | the catalogue: `book` (8 598 rows), `author` (3 190), `author_book`, `category` (41), `coauthor_book` |
| `database/cover.db` | book covers |
| `database/book/<id % 1000>/<id>.db` | **one small SQLite per book — structure only** |
| `database/store/{page,title,book,s_book,author,aya,esnad,memoir}` | **Lucene 10.4 indexes — this is where the text lives** |
| `database/service/{S1,S2}.db` | the narrator (رجال) databases, ~150 MB |
| `database/update/`, `database/user/` | downloaded patches, sessions, favourites, memoirs |

Two details worth knowing, because they explain what you were seeing:

* `dirs.py` says `bookPath(book_id) = database/book/<book_id % 1000 zero-padded>/<book_id>.db`.
  So the file `6387.db` in the folder `387` is book **6387**, not book 387.
* The per-book SQLite contains **no text at all**. In the six books you downloaded,
  `page(id, part, page, number, services)` has 2 234 / 1 402 / 685 … rows and every
  `services` value is `NULL`, and there is no content column. Copying a `.bok` into
  `database/book/` therefore can never work — this is why the old trick stopped
  working, not just because the menu entry disappeared.

The text of a page is a **stored field in the Lucene `page` index**, read by
`engine.PageText` with the key `<book_id>-<page_id>`.

## 2. Why the import feature is gone

I unpacked the program (`pyinstxtractor-ng`, 289 modules) and searched everything:
**the string `.bok` does not occur anywhere in the application**, and neither does
the old Access-reading code. What *is* still there is the machinery the app uses to
download books from its own server:

```
dbmanager.importMajor(book_id, patch_path, major, minor, ...)
    pextract(patch_path)                       # unzip the download
    os.renames(<name>.sqlite, bookPath(id))    # structure file
    Book(book_id).inject(extract_path)         # <-- page/ and title/ Lucene dirs
    BookDb(book_id).freshServices()
```

and `engine.Book.inject()` is literally:

```python
for leaf in ('page', 'title'):
    directory = FSDirectory.open(Paths.get(patch_path, leaf))
    addPatchIndex(leaf, directory)   # fold that index into database/store/<leaf>
    Index.commit(leaf)
```

So a book package from the server is: a `.sqlite` with the page/title structure +
two ready-made Lucene indexes. That is the only way content enters the program —
and it is exactly what we can produce ourselves.

### Categories, titles, authors

The library's category list is just `SELECT category_id, category_name FROM
category ORDER BY category_order`, so a category is a single row:

```
category(category_id, category_name, category_order)
```

`install --category-name "مكتبتي"` (or `relabel --category-name …`) inserts it if
it is missing. The 41 official categories are unchanged; new ones are appended
after them. To file a book under an existing category use its id instead, e.g.
`--category 6` for كتب السنة.

Displayed author comes from `book.main_author` → `author(author_name,
death_number, death_text)`; the «(ت 99999)» you see is `death_text` = 99999, which
is what `--date 1434` replaces. Books whose `.bok` has an empty `Auth` column fall
back to the shared «مؤلف مجهول» author row, which is why all of them show that name
until you set `--author` (or `relabel --author`).

## 3. The document schema (reverse-engineered from `engine.py`)

`Book._getDoc()`, `Book.updatePage()`, `Book.updateTitle()` and `engine.FieldType`
define the documents byte for byte:

`FieldType` (values → Lucene options)

| kind | Lucene options |
|---|---|
| `ORD` | numeric DocValues only, not indexed, not stored |
| `ID` | stored + one term |
| `TEXT` | stored + tokenized (DOCS_AND_FREQS_AND_POSITIONS) |
| `ANALYSE` | tokenized, not stored |
| `STORE` | stored only |
| `KEY` | one term, not stored |

All types: `omitNorms = true`, no term vectors.

**page document** (`database/store/page`)

```
id       ID      "<book_id>-<page_id>"        <- the reader looks pages up by this
book_key KEY     "<book_id>"                  <- scope queries use TermQuery on this
date     ORD     book date (for sorting)
author   ORD     author id
book     ORD     book id
page     ORD     page id
body     TEXT    the page text   (stored -> what you read on screen)
foot     TEXT    footnote part
comment  TEXT    user comment
m_* / n_* ANALYSE  morphology / digits-only mirrors of the three above
```

**title document** (`database/store/title`): same base fields plus
`page ORD`, `body TEXT`, `m_body`, `n_body`, `parent KEY`.

The writer wraps everything in a `PerFieldAnalyzerWrapper`: `body/foot/comment/hint`
get Lucene's `WhitespaceAnalyzer`, the `m_*`/`n_*` mirrors get
`ws.shamela.MorphologyAnalyzer` (AlKhalil). Those classes ship in
`app/lucene/2/shamela-misc-1.0.0.jar`, so we can use exactly the same ones.

**Catalogue**: a book is listed when `major_ondisk > 0`; the app offers a download
when `major_online > major_ondisk`. Setting both to `1` marks the book as
"already on disk", so the app will never try to fetch or overwrite it.

## 4. What a `.bok` is

`file` says *MS Access Jet DB* (that is why Drive labelled it
`application/msaccess`). Inside:

```
Main        BkId, Bk (title), Betaka (book info), Auth, AuthInf, cat, HigriD, Pdf ...
b<BkId>     id, part, page, hno, nass     <- pages; nass is the text (cp1256)
t<BkId>     id, lvl, sub, tit             <- titles; id == anchor page, sub == parent
men_b/men_u/men_h, Shorts, Shrooh, com, abc, nBound, oShr, oShrooh, avPdf, sPdf
```

One `.bok` can hold many books: your `علماء في الشجون.bok` contains **5** and
`مغرب الأسلام ومالي.bok` contains **11**.

## 5. The converter

`tools/bok2shamela.py` (Python) + `tools/ShamelaIndex.java` (Lucene writer).

For every book it

1. reads the Access file,
2. writes `database/book/<id%1000>/<id>.db` with `page(id, part, page, number, services)`
   and `title(id, page, parent)` + the same indexes the app creates,
3. appends the page and title documents to `database/store/page` and `store/title`
   using **the app's own `lucene-core-10.4.0.jar`** (so the index format is identical),
4. inserts the `book` / `author` / `author_book` rows into `master.db`
   (with a timestamped `.bak-…` backup),
5. gives the book an id from **900001 upward**, which the official library never uses.

### Requirements

* Python 3 with `access_parser` → `pip install access_parser`
* **Java 21+** — the app ships one: `app/linux/64/jre/bin/java` (Lucene 10 needs 21).
  The script finds it automatically, or use `JAVA_HOME`, or `SHAMELA_JAVA=/path/to/java`.
* the files in `tools/` (the Lucene jars the app uses are bundled there as a fallback;
  the script prefers the ones inside your `app/` folder)
* **the app must be closed** while you run it (Lucene holds `write.lock`).

### Use

```bash
cd /path/to/shamela                 # the folder containing database/ and app/
pip install access_parser

python3 tools/bok2shamela.py list  /path/to/your.bok
python3 tools/bok2shamela.py install /path/to/your.bok
python3 tools/bok2shamela.py verify  --id 900001
```

Keep `bok2shamela.py` in the same folder as `ShamelaIndex.class` and the jars
(i.e. in `tools/`). If you copy the script somewhere else, copy `tools/` along with
it — the script looks for its jar + helper in its own folder, in a `tools/` folder
beside it, and in the app folder, and will compile `ShamelaIndex.java` itself if only
the source is present.

`--app-home` is optional: the script looks for `database/master.db` in the current
directory and then in its parents, so running it from the Shamela folder (or from
`tools/`) is enough. Pass it explicitly if you keep the app elsewhere:

```bash
python3 bok2shamela.py install mybooks.bok --app-home /path/to/shamela
```

Useful options

```
--book N             only the book whose BkId is N
--id N               use this book id (default: next free from 900001)
--name "..."         book title to display (needs --book if the file holds several)
--author "..."       author name to display
--date 1386          author death year (hijri) — shown as «(ت 1386)»
--category N         existing master.db category id (default 39 = كتب عامة)
--category-name "…"  category by name; created if it does not exist
--betaka "…"         (relabel only) bibliography text for the info panel
--replace            overwrite the book already installed under --id
--native-analyzers   use the app's AlKhalil morphology analyzer for m_*/n_*
                     (experimental: slower, may hang on some input)
--dry-run            show what would happen, write nothing
--app-home PATH      Shamela folder (default: auto-detected)
```

Check an installed book the way the reader does, without starting the GUI:

```bash
python3 tools/bok2shamela.py doctor --id 900001
```

```
book 900001: الشيخ أبو مصعب السوري
  PASS  major_ondisk > 0  (CoreDb.isOnDisk -> the library offers it)  major_ondisk=1
  PASS  category 39 exists  (bookBetaka reads its name)  كتب عامة
  PASS  author 3193 exists  (fillBookCache)  مؤلف مجهول
  PASS  structure database exists  .../database/book/001/900001.db
  PASS  page id = 1 exists  (reader opens at page 1)  first id=1
  PASS  page table is not empty  last id=1402
  PASS  page index has '<book>-1' with stored body  (PageText)  body=...
  PASS  book index has the book doc with body_store  (bookBetaka/getElement)  body_store=...
  PASS  s_book index has the short-name doc  (book name filter)  id=900001
```

Rename / re-attribute / re-file a book that is already installed, without
touching its text, structure or index documents:

```bash
python3 tools/bok2shamela.py relabel --id 900001 \
        --name "ديوان الشيخ" --author "أبو يحيى الشنقيطي" --date 1434 \
        --category-name "كتبي"
```

`relabel` rewrites the catalogue row, the `author`/`author_book` rows and the
`book`/`s_book` documents, so the library, the tab title and the info panel all
agree. A category that does not exist yet is created (new id, `category_order` =
highest+1, so it appears at the end of the category list). The bibliography text
in the info panel keeps its body; its «الكتاب :» / «المؤلف :» lines are restated.

Repair the catalogue metadata of books that are already installed, without
touching the structure file or the indexes (use it after updating the tool):

```bash
python3 tools/bok2shamela.py repair --all        # or --id 900001 [--date DD/MM/YYYY]
```

Remove a book again (catalogue row, structure file and its Lucene documents),
or all books this tool installed:

```bash
python3 tools/bok2shamela.py remove --id 900001
python3 tools/bok2shamela.py remove --all          # every id >= 900001
```

Categories (the ids the app uses): 1 العقيدة · 3 التفسير · 6 كتب السنة ·
7 شروح الحديث · 10 علوم الحديث · 11 أصول الفقه · 18 الفقه العام · 23 الرقائق والآداب ·
25 التاريخ · 26 التراجم والطبقات · 29 كتب اللغة · 32 الأدب · 34 الشعر · 39 كتب عامة · 40 علوم أخرى.

Then **start Shamela**. The book appears in the library under the category you chose,
marked as already downloaded, and opens like any official book.

## 6. What I verified, and what I could not

Verified here on copies of your data:

* both `.bok` files parse correctly (5 + 11 books, 1 402-page book takes ~3 s to convert);
* 16 books were installed into a copy of `master.db` with an empty Lucene store;
* afterwards: catalogue rows correct, structure files correct
  (`pages=1402 titles=11`), `database/store/page` holds exactly 1 402 documents for
  that book, `store/title` 11, each with the stored `id`, `body`, `book_key` and the
  numeric doc values, Arabic text intact;
* `verify` and `remove` round-trip cleanly.

Not verified: the GUI itself — only the sandbox's copies of your files are available
here, not a running Qt desktop. So the first launch on your machine is the real test.

## 7. Limitations / caveats

* **Search inside your own books.** The page *text* is stored exactly as in the
  `.bok`, so reading, navigation and titles are fine. Matching by search depends on
  the analyzer: the default path reproduces the app's `body` (whitespace) index
  exactly; the `m_*`/`n_*` mirrors use a built-in Arabic normalizer instead of
  AlKhalil (option `--native-analyzers` switches to the app's own class, but it was
  slow/blocking in my tests). Expect search over personal books to be narrower than
  over official ones.
* **The `author` index** is not written (it only feeds the author browser). The
  `book` and `s_book` indexes *are* written, so the title / bibliography panel and
  the book-name filter work.
* **Services** (Quran/hadith links, `services` JSON, `tafseer`/`hadeeth` tables) are
  not generated; books open without those overlays.
* **The app's own updates.** `master.db` is merged (never replaced) when the app
  downloads a catalogue update, so your rows should survive. If a future update ever
  drops them, the structure file and the Lucene documents are still there — re-running
  `install … --id <same id> --replace` puts the catalogue row back.
* This is writing into the app's private indexes. **Try it on a copy of the folder
  the first time** (`cp -a shamela shamela-test`); every run also keeps
  `master.db.bak-<timestamp>` next to `master.db`.

## 8. Why a book could be listed but not open

This happened with the first builds of the tool, and it is worth knowing because
the app gives no message at all.

`mainwindow.showBook()` does this **before** it creates the reader tab:

```python
betaka = conditioned(CoreDb().bookBetaka(book_id, True, True, truncated=True))
frame  = DisplayBook(book_id, page_id, ...)
self.showInTab(frame, icon, title, betaka, pane)
```

and `bookBetaka()` reads the book's bibliography through
`getElement('bibliography', id)` → `getField("book", "body_store", id)`, i.e. **from
the `book` Lucene index**. `getField` answers `None` when the document is missing,
and the very next line does `len(betaka)` — `TypeError: object of type 'NoneType'
has no len()` — so `showBook` dies before the tab exists. The book is in the
catalogue, selecting it does nothing at all, and nothing is printed.

A complete install therefore needs the `book` and `s_book` documents as well
(`engine.Importer.addBook` builds them from name, author names, bibliography,
hint, date and author), which the current version writes.

**The date field.** `bookBetaka()` also calls `betakaDate()`, which reads
`book.meta_data` → `{"date": ...}` and passes it to `textmanager.displayDate()`:

```python
day   = arabize(int(date_string[0:2]))
month = months[int(date_string[2:4]) - 1]
year  = arabize(date_string[4:], True)
```

so the value must be **DDMMYYYY** (e.g. `04112026` = 4 November 2026), the date the
book was added to Shamela — *not* ISO. An ISO string like `20261104` puts `26` into
the month lookup and raises `IndexError: list index out of range` inside `showBook`,
with the same silent result. The tool now writes `DDMMYYYY`, and `doctor` checks it
(`meta_data date is DDMMYYYY`).

The second thing that can make a book open on a blank page: official structures
number pages from 1 and the reader's first-page lookup is
`SELECT * FROM page WHERE id = 1`. A `.bok` whose page ids start at 2 (one of
yours did) gets its pages renumbered 1..N before writing.

## 9. Why a book is listed, opens, reads — and search never finds it

New in 2.0 (`searchcheck`). A search does not ask the index first. The reader asks
`master.db` for the books that are *allowed* to appear (`CoreDb.allowedBooks(context=2)`):

```sql
SELECT book_id FROM book
  INNER JOIN author ON book.main_author = author.author_id
 WHERE major_ondisk > 0 AND hidden IN (0,2,4,6,8,10,12,14)
```

Four things follow from that one sentence, and all four are silent:

| Gate | Why it bites an imported book | Fix |
|---|---|---|
| `INNER JOIN author` | `main_author` points at an author id that has no row — the book is dropped from every result, yet the list still shows it | create the row (`relabel --author`), or `repair` |
| `authors` column | `BookCache.fillBookCache()` splits the column and fetches each id; a missing id raises while the result row is drawn | `repair` rewrites the column to the main author |
| `major_ondisk > 0` | `0` = never downloaded, `-1` = removed in the app; both are out of the search scope | re-run `install` (or `repair`), and do not remove the book from inside the app |
| `hidden` | only `0,2,4,6,8,10,12,14` are in the search view set | unhide it in the app, or in the editor |

Then the index side, which decides whether a *text* query can match at all: page text
in `store/page`, book info in `store/book`, short name in `store/s_book`. `doctor`
checks the reader's opening path, `searchcheck` checks the search path — run both when
a book misbehaves:

```
python3 tools/bok2shamela.py searchcheck --id 900001        # every gate, PASS/FAIL
python3 tools/bok2shamela.py searchcheck                    # newest 10 imported books
```

`searchcheck` is read-only: `master.db` is opened for reading and only `get` /
`dumpbook` are run against the index, so it is safe with the app open.

### The date column is not decoration

`book_date` is the app's sort key **and** its year of the book:

* `ORDER BY book_date, author.alpha, book.alpha, book.book_id` — the whole book list;
* `bookCentury()` — century = `ceil(book_date / 100)` for the century selector;
* `getPeriodBooks(llimit, ulimit)` — `book_date BETWEEN llimit AND ulimit`, i.e. the
  period filter that scopes a search (unioned with authors whose `death_number` is in
  the range);
* `bookBetaka()` — printed in the card as «تاريخ النشر».

So anything that rewrites `book_date` into a sequence silently moves books to the first
century and out of every period-scoped search. The editor's forced arrangement does
exactly that (it has no other sort column to use), which is why `searchcheck` looks for
the signature — a category whose dates are exactly `1..N` — and names the categories
it finds. Undo it in the editor — the «الترتيب» (Order) tab on the right-hand rail,
choose the category, then «إرجاع التواريخ الحقيقية» / Restore the real dates — not here.
The button only knows categories whose forced order is still recorded in
`database/shamela-editor.json`; if that file is gone, restore a `master.db.bak-*`
copy from the editor's Backups tab instead.

## 10. If something goes wrong

| Symptom | Cause / fix |
|---|---|
| `error: the index is locked` | Shamela is still running — quit it (`pkill -f shamela`) and retry |
| `error: Java 21+ not found` | install OpenJDK 21, or `JAVA_HOME=/path/to/jdk21 python3 tools/bok2shamela.py …` |
| `Could not find or load main class ShamelaIndex` | the script is being run from a folder that cannot see `tools/` — keep `bok2shamela.py` **inside** `tools/`, or copy the whole `tools/` folder next to it (the script now searches both places) |
| `argument --app-home: expected one argument` | old copy of the script — pass a path, or use the current version where the flag is optional |
| `FileNotFoundError: … access_parser` | `pip install access_parser` |
| book not in the library | wrong category filter in the library pane (the printed/numbered toggles), or the app was open during install — restart it |
| book is listed, clicking it does nothing | the `book`/`s_book` metadata documents are missing → re-run `install` with the current version (`remove --all` first), then `doctor --id …` |
| book opens but the page is blank | `doctor --id …`: if the page-index check fails, the page documents are missing or the page ids shifted — re-install |
| `IndexError: list index out of range` at `textmanager.py … displayDate` | `meta_data` date is not DDMMYYYY → `repair --all` |
| anything else | run the app from a terminal (`./shamela`), click the book, and read the traceback it prints |
| want to undo | `remove --id …`, or restore `database/master.db.bak-…` and delete `database/book/<xxx>/<id>.db` |

---

## 11. Why some words were not searchable after import (fixed in 2.4)

Symptom: an imported book opens and reads perfectly, most searches find it, but a
few words answer 0 hits — «أسامة», «مؤسسة» — while the same `.bok` searches fine in
the old Shamela and the app's own books search fine in the new one. Words without
hamza, e.g. «المتسببين», always worked.

The catalogue was never the problem. The importer was writing the text in a form
the app's query side cannot match.

The app indexes `body`/`foot`/`comment` (and `single`/`double` in `store/s_book`)
with its own analyzer, `Analyzer.shamela()`:

```python
CustomAnalyzer("letter", charFilters(False, False, False), [{'ابن': 'بن'}])
```

Every replacement in those char maps is written with quotes — `'أ': '"ا"'` — and
`NormalizeCharMap` inserts those quote characters as literal text. The letter
tokenizer then splits the word on them, so what the app stores is not the word but
its fragments:

| word | what the app indexes | what 2.3 and older indexed |
|---|---|---|
| أسامة | `ا` · `سام` · `ه` | `أسامة` (one raw term) |
| مؤسسة | `م` · `و` · `سس` · `ه` | `مؤسسة` |
| المتسببين | `المتسببين` | `المتسببين` |

A query is analysed the same way, so «أسامة» is a phrase over `ا سام ه`. Against
the app's own index that matches; against a raw whole-word index it can never
match. That is why the missing words all contained أ/إ/آ/ؤ/ئ/ة/ى and why the only
queries that ever returned anything were short prefix wildcards
(`*أسا*`, `*مؤ*`), which can still land on a fragment by accident.

Since 2.4 `ShamelaIndex` uses the app's analyzer for those fields. The char maps
are generated from the app's own `engine.py`:

```bash
python3 tools/gen_maps.py path/to/shamela/src/engine.py > tools/ShamelaMaps.java
javac -cp "lucene-core-*.jar" -d tools tools/ShamelaIndex.java tools/ShamelaMaps.java
```

and every install prints the chain it used:

```
analyzer -> analyzer: app CustomAnalyzer(letter) (body/foot/comment/hint/single/double)
            + ArabicAnalyzer(m_*) + whitespace(n_*)
```

`m_*` (the mirrors used by «بحث بالجذور») keep the cheap built-in normalizer: the
app's `MorphologyAnalyzer` needs its stem-store cache and costs about 5 s per page
otherwise. `--native-analyzers` asks for the real AlKhalil roots anyway — useful,
and slow.

### Repairing books that were already imported

Their text is stored inside the page index, so nothing has to be re-imported:

```bash
python3 tools/bok2shamela.py reindex --app-home ~/Documents/shamela --id 940001
python3 tools/bok2shamela.py reindex --app-home ~/Documents/shamela --all
```

It exports each book to `database/backups/reindex-<timestamp>/<id>.tsv` first
(that export is the rollback: text, page ids, titles), then rewrites the page,
title, `book` and `s_book` documents through the app's analysis chain. It leaves
the `.bok`, the structure databases and every other book alone, and copies
`master.db` before it starts. Quit Shamela first — the indexes are locked while it
runs.

Verify with `doctor`: the last block takes a word containing a hamza out of the
book and searches for it.

```
PASS  index is analysed the way the app searches  (hamza words findable)
      «مؤسسة» -> 4 terms, 26 page(s)  [0 means: run `reindex`]
```

## 12. Merging several books into one book (2.9.6)

When a category holds many small books and you want them as **one** book whose
chapters are the books themselves — each one a heading (عنوان) in the reader's
title list — the `merge` command builds that book for you.

Quit Shamela first (Lucene write lock), then:

```bash
python3 tools/bok2shamela.py merge --ids 900012,900013,900014 \
        --name "مجموع الرسائل" --author "إياد قنيبي" --category 39 --date 1445
```

`--ids` takes the books in the order you want them inside the volume (comma list,
or a range like `900001-900005`). Everything else is optional: without `--name`
the title is the first book's name plus «(مجموع N كتب)»; without `--author`,
`--date`, `--category` the first book's values are used.

What you get:

* one catalogue row, one structure file, one set of Lucene documents — a normal
  library book, so the editor renames it, re-authors it and moves it between
  categories exactly like any other;
* a root heading per source, at that source's first page, carrying the source's
  name, with the source's own titles re-parented underneath;
* pages renumbered 1..N and titles re-anchored to them, so the reader opens on
  page 1 and the title jumps land on the right pages;
* body, footnotes and comments copied base64-for-base64 out of the index, so no
  text is re-wrapped or re-segmented — the words are the words.

Useful variants:

| what you want | add |
|---|---|
| each source also a volume (جزء) so volume navigation walks them | `--parts` |
| plain joining, no headings at all | `--no-headings` |
| headings decorated, e.g. «كتاب …» | `--heading-prefix "كتاب "` |
| hide the originals (nothing deleted) | `--hide-source` |
| delete the originals after the merge | `--delete-source` |
| see the counts first, write nothing | `--dry-run` |
| choose the id yourself | `--id 900050` |

The command ends with a read-back:

```
  check      -> the new book answers with 243 pages and 61 titles  OK
```

If that line ever says `MISMATCH`, the merge was still written — run
`remove --id <new id>` and do it again.

The book card text («بطاقة الكتاب») is filled with the list of merged books
(«دُمج من: …»); edit it in the editor afterwards if you prefer your own wording.

A limitation worth knowing: `ShamelaIndex export` does not carry title *parent*
information, so if you merge a book that was itself produced by `merge`, its
inner headings come out flat under the new heading. Pages and texts are not
affected.

## Importing an old Shamela library (whole database, not one .bok)

If what you have is not a `.bok` but an old **Shamela 3.64 / 3.65 install**
(the Windows program), the tool can read that library directly and rebuild it in
the new app — text, titles, authors and categories included:

```bash
python3 tools/bok2shamela.py oldscan   --old ~/Downloads/shamela3.64
python3 tools/bok2shamela.py oldimport --old ~/Downloads/shamela3.64
```

It reads `Files/main.mdb` (catalogue + categories), `Files/special.mdb` (author
table) and `Books/<id%10>/<id>.mdb` (each book's pages), and hands out app ids
from 900001 — the same band `.bok` imports use, so `remove --all` undoes it.

Everything about that route — the exact table layout of the old files, the
author-id shortcut, the category mapping table, resuming, speed and what is *not*
carried over — is in **OLD-LIBRARY-IMPORT.md**. The rest of this document is about
single `.bok` files.

---

### Files in this workspace

```
shamela/
├── HOW-TO-ADD-BOOKS.md          <- this document
├── tools/
│   ├── bok2shamela.py           <- converter / installer
│   ├── ShamelaIndex.java        <- Lucene writer (fields identical to the app)
│   ├── ShamelaIndex.class …     <- compiled classes
│   └── lucene-core-10.4.0.jar, lucene-analysis-common-10.4.0.jar,
│       shamela-misc-1.0.0.jar, AlKhalil-*.jar   (fallback copies of the app's jars)
├── src/, consts/, engine.disasm <- decompiled app modules used for the analysis
├── master.db, S1.db, testapp/   <- copies of your data used for the experiments
└── books_to_add/                <- the two .bok files
```

Side note: the `books_to_add` folder is not referenced anywhere in the app — it is a
leftover staging folder, the program never reads it.
