# shamela editor 2.0 — diagnosis, one page

Run these from the editor folder (`shamela-editor-v2`). They replace the interface,
they do not run it.

```bash
./run.sh --diagnose              # the full report — read this first
./run.sh --selftest              # try every save on a COPY of your library
./run.sh --list-errors           # the errors recorded so far, newest last
./run.sh --verbose               # work normally, print every request live
./run.sh --fix-dates --dry-run   # what the Shamela cannot render (then drop --dry-run)
```

Always add the library if the editor does not remember it:

```bash
./run.sh --diagnose --app-home ~/shamela
```

## Reading the marks

```
[ ok ]   checked and fine
[info]   a fact — nothing to do
[warn]   works, but something is incomplete
[FAIL]   a real defect; the ↳ line underneath says what to do
```

`--diagnose` ends with a RESULT line and the path of `editor.log`. Send the whole
output when you ask for help — it has ids, counts and paths, no book text.

## What the report covers

1. **the editor itself** — python version, interface files, writability
2. **the library folder** — `database/master.db` present, real SQLite, disk space
3. **the catalogue** — `PRAGMA integrity_check`, both tables and all the columns the
   Shamela reads, and a write test that is rolled back
4. **data sanity** — the faults that make the Shamela throw or hide books:
   `meta_data` not JSON · date not `DDMMYYYY` / month > 12 · book without an author
   record · book in a deleted category · empty title · duplicate category names ·
   `category_order` empty or duplicated · `hidden` not 0/1
5. **book files** — does `database/book/XXX/<id>.db` exist for every row
6. **index and tools** — `store/book`, `store/s_book`, java 21, the tool folder,
   `bok2shamela.py`
7. **state, backups, port** — forced orders still valid, backups present, port free
8. **the last errors** — the tail of `editor.log`

## Error ids

Every unexpected failure in the interface shows an id:

```
… [error id E-1113-174147-1 — see editor.log]
```

Search it in `editor.log` (next to `run.sh`) for the Python traceback, the request and
the payload. The Health-check tab shows the same log inside the interface.

## The two repairs the editor can do for you

```bash
./run.sh --fix-dates --dry-run   # list them: book id, old value, new value, title
./run.sh --fix-dates             # write the fixes (a full backup is taken first)
```

It turns `1944-12-31` → `31121944`, `12/31/1944` → `31121944`, a month of `13` →
`0101YYYY`, and anything hopeless keeps its year with day/month `01/01`. Books whose
`meta_data` is not JSON at all are listed but not touched — correct those in the Books
tab, where the editor validates the JSON before saving.

## When the fault is in the editor, not the data

```bash
./run.sh --selftest
```

It copies your library to a temporary folder, then performs: rename category → restore,
save an order, rename a book, change its year, hide/show, move to another category and
back, give it a new author, merge that author, force an order (dry run), take a backup,
run the health check, and — if java 21 exists — rewrite the book card. Every step is
printed `[ ok ]`, `[skip]` or `[FAIL]`. Your own database is never touched; if a step
fails the copy is kept and its path is printed.

## Something still wrong?

```bash
./run.sh --diagnose > report.txt 2>&1
./run.sh --list-errors >> report.txt
```

and send `report.txt`.


## Added in 3.0

* section 6 now performs a **real read-only round trip**: java → Lucene → your
  `database/store/book` index. If that fails, the report shows the java error itself,
  which is exactly what the editor used to swallow when you renamed a book.
* section 6 also compares the compiled `ShamelaIndex.class` with the java in `PATH`
  (`class version 65` needs java 21), so a wrong java is named, not guessed.
* every index failure during normal work is written to `editor.log` with the book id
  and the java message; the interface shows the same reason in its error message.

## The death field is not a number

`author.death_number` sorts, `author.death_text` is displayed. The Shamela's own
library uses `بعد 272`, `نحو 543`, `ق 4`, `2011 م`, and `99999` for unknown — so the
editor now accepts free text in both the bulk bar and the Authors tab, and shows what
it understood. A plain number input was the reason a typed `معاصر` was sent as *empty*
(the field silently lost it) in editor 2.0.

## "name 'java' is not defined" in editor.log (fixed in 4.2)

A code defect in 4.0/4.1, not a fault in your library: the java call used a variable
that was never defined. Symptoms:

```
ERROR ... GET /api/book/900001: NameError: name 'java' is not defined
WARN  index refresh failed for book 900001: NameError: name 'java' is not defined
```

Effects: the book card's betaka text could not be read, and a book's index documents
(`book`, `s_book`) were not refreshed after a title/author/year change. Nothing was
lost and `master.db` was written correctly. Install 4.2, then select the books you
edited and press «تحديث الفهرسة» once.
`./run.sh --selftest` is the check: in 4.1 it reported `[FAIL] rewrite the book card
+ index documents`, in 4.2 that line is `[ ok ]`.

## The import fails, or a file comes out empty (4.6)

Read the message first — the import names every file it could not use, with the reason,
in the same panel. The four you will actually meet:

| message | what it means | what to do |
|---|---|---|
| `a .doc (Word 97-2003) file needs LibreOffice or antiword` | the old binary Word format cannot be read without a converter installed | open it in Word and «Save as» `.docx` (one click), then import that |
| `this .zip cannot be opened (damaged?)` | truncated or password-protected archive | unpack it yourself, add the files |
| `no text came through` | the document holds only images (a scan pasted into Word) or empty paragraphs | run OCR first, or use the `.bok` route for scanned books |
| `the search index is locked` | the Shamela is running and holds the index | close the Shamela completely, then press «استيراد» again |

A book that exists but shows almost no pages is a page-size question, not a defect: raise
«حجم الصفحة» (or lower it) and inspect again — «فحص الملفات» writes nothing, so you can try
several shapes before importing.

`--selftest` covers the import: the line `import text documents as a book` writes two small
text files and one damaged file on a copy of your library and checks that the good ones
become one book with its titles and text in the index, and that the damaged one is
*reported*, not silently dropped. `[skip]` there means java 21 or the tools folder was not
found, not that the import is broken.

## A .bok refuses to import, or the scan says nothing (4.7)

| message | what it means | what to do |
|---|---|---|
| `a .bok file needs the access_parser package` | a .bok is an Access database and the wheel is missing | `pip install access_parser`, then press «استيراد» again |
| `a .bok file is read by bok2shamela.py, which was not found` | `--tools` does not point at the importer's tools folder | `--tools /path/to/shamela-v2.9.6/tools` |
| `SKIPPED «…» — already in the library as id N` | the importer's duplicate guard did its job | nothing to fix; tick «اقبل نسخة ثانية من كتاب موجود» only if you want a second copy |
| the scan shows «تُرك هذا الملف» rows | those files are not text documents — each row says why | convert them (a scan needs OCR), unpack the archive, or use the importer for `.bok` |

That last table row is not a fault: from 4.7 a folder scan reports every file it leaves
out, so an empty import of a folder of PDFs tells you exactly why it was empty.

## «.bok import is disabled» — no python has access_parser (4.8)

```
[ ok ] importer present (needed to remove books)  (…/tools/bok2shamela.py)
[warn] no python here can import access_parser — .bok import is disabled
       (python3 -m venv /home/you/shamela/.venv && /home/you/shamela/.venv/bin/pip install
        access_parser, then start with run.sh or run.bat. Tried: …)
```

`--diagnose` prints the interpreters it tried, in this order: `$SHAMELA_PYTHON`,
`<editor>/.venv`, `<app-home>/.venv`, `python3`. The fix is one venv beside the library:

```bash
python3 -m venv <app-home>/.venv
<app-home>/.venv/bin/pip install access_parser
./run.sh --diagnose --app-home <app-home>     # the line should now be [ ok ]
```

The same line on Windows is `run.bat --diagnose`; the venv lives in
`<app-home>\.venv\Scripts\`. If you installed the wheel into a *different* python on
purpose, point at it: `SHAMELA_PYTHON=/path/to/python ./run.sh …` (Windows:
`set SHAMELA_PYTHON=C:\Python313\python.exe` before `run.bat`).

Only `.bok` files are affected — text documents, merging, the book card and everything else
keep working, because they do not need that wheel.

## «the dialog is a pale box, the text nearly invisible» (4.9)

Fixed in 4.9, but if you see any dialog washed out in the dark theme, check the stylesheet:

```bash
./run.sh --diagnose         # look for the interface lines
```

```
[ ok ] interface files present (ui/index.html, app.js, style.css)
[ ok ] interface colours are consistent (every colour the stylesheet uses is defined in both themes)
```

If that second line says **fail** and names a colour, the file `ui/style.css` is asking for a
colour that no theme defines — the browser then falls back to white, which is exactly the
4.5–4.8 merge dialog: white box, near-white text. Re-unpack the archive; if you edited the
stylesheet yourself, add the missing name to both `:root` and `html[data-theme="dark"]`.

```bash
./run.sh --selftest         # the same check as the last step, on a copy of your library
```

## «importing needs java 21 and the tool folder» (4.9.1)

From 4.9.1 the message names the piece that is actually missing, not all three at once:

```
a book is written into the search index, so importing needs java 21 and the importer's tool
folder. Still missing: the java that was found is java 17 at C:\Program Files\Java\jdk-17\
bin\java.exe — the index tool needs java 21 or newer
```

Read the three cases it can print:

| what it says | what to do |
|---|---|
| `java 21 was not found (install it, or set SHAMELA_JAVA …)` | set `SHAMELA_JAVA=C:\Program Files\Java\jdk-21\bin\java.exe`, or `set SHAMELA_JAVA=…` before `run.bat` |
| `the java that was found is java 17 at …` | an older JDK comes first on PATH; point `SHAMELA_JAVA` at the 21 |
| `the tool folder (ShamelaIndex.class + the Lucene jars) was not found` | it is `tools` inside the importer's zip: `--tools "C:\…\shamela-v2.9.6\tools"` (or `set SHAMELA_TOOLS=…`) |
| `this library has no …\database\store\page folder` | open the Shamela once, or fix `--app-home` |

`--diagnose` prints the same lists under **6) search index and tools**, including the places it
looked in, so a screenshot of that section is enough to solve it.

The importer is also started with `SHAMELA_JAVA`/`SHAMELA_TOOLS` set from what the editor found,
and with UTF-8 forced (`PYTHONIOENCODING`/`PYTHONUTF8`) — Windows' cp1252 default used to turn
Arabic book titles into mojibake or abort the decode and report "the importer failed".

## macOS: the launcher will not open, or java is «not found» (4.9.2)

**«cannot be opened because it is from an unidentified developer»** — the file is fine, macOS is
being careful about an unsigned download:

```bash
xattr -d com.apple.quarantine run.command
xattr -d com.apple.quarantine run.sh
```

or right-click the file → **Open** once. Double-clicking `run.command` is the whole launch
procedure; `./run.sh` in Terminal is the same program.

**`the java at /usr/bin/java does not run`** — on macOS `/usr/bin/java` exists before any JDK
and only prints an error. Install a real JDK 21:

```bash
brew install --cask temurin@21
/usr/libexec/java_home -V          # lists what macOS can see
./run.command --diagnose           # the line must now read  [ ok ] java 21+ found
```

**`java 11 is too old`, but a JDK 21 is installed** — from 4.9.2 the editor *tests* the
candidates and takes the first that runs and is 21+, in this order: `SHAMELA_JAVA` ·
`JAVA_HOME/bin/java` · `<library>/jre/bin/java` · `/usr/libexec/java_home -v 25…21` ·
Homebrew (`/opt/homebrew/opt/openjdk@21/bin`, `/usr/local/opt/openjdk@21/bin`) ·
`/Library/Java/JavaVirtualMachines/*/Contents/Home/bin/java` · `java` on PATH.
If the wrong one still wins, an explicit choice settles it:

```bash
SHAMELA_JAVA="$(/usr/libexec/java_home -v 21)/bin/java" ./run.command --app-home ~/shamela
```

**`python3 was not found`** — `xcode-select --install` (Apple's command line tools), or
`brew install python`.

**The window closes before I can read the error** — use `run.command`, not `open run.sh`: it
waits for a key press when the editor exits non-zero and prints the `--diagnose` command.

## «the scan is just stuck» on an old library with 600 MB files (4.11.10)

If `Books/1/1.mdb`, `Books/2/2.mdb`, … are 630–660 MB each, they are **volumes** — hundreds of books
in one file. Up to 4.11.9 the reader read such a file whole (640 MB in memory, plus a copy of every
page: several GB), so the scan swapped the machine to a standstill and looked frozen; on a fast
machine it died outright (killed by the system, exit 137).

From 4.11.10 a volume is read page by page and never whole: 0.2 s and ~30 MB per file, cached in the
temp folder. The first lines of the scan now say what is happening:

```
note: N volume file(s) hold M book(s) — indexed in a moment and imported book by book, one at a time
```

What to do if it still seems slow:

```bash
# which volumes are there, and what is inside them (read-only, writes nothing)
python tools/olddb.py scan --old "<OLD>" --importer "<TOOLS>" --debug --limit 5
```

- the first scan of a 20-volume library reads the headers of ~13 GB once — minutes on a hard disk,
  seconds on an SSD; every later scan takes the cached index and starts at once;
- if a volume cannot be indexed the scan says so and names it: that file is either not Jet or is
  locked by a running Shamela;
- nothing is written into your library; the caches live in the temp folder
  (`shamela-editor-volumes-*.json`, `shamela-editor-volpage-*.pickle`) and can be deleted any time.

## The scan is instant — and I want it to read the library again (4.11.11)

From 4.11.11 the answer of a scan is kept in `<library>/cache/old-scan-<key>.json` and reused while
it still describes the library (the catalogue files, the `Books/` tree, and this library's
`master.db`). The screen says «من الفهرس المحفوظ — آخر فحص: …» when you are looking at a saved answer.

- **to read the library again now:** press «إعادة الفحص» beside the scan button. It always scans.
- **to forget every saved answer:** delete the `cache` folder inside the library folder; the next
  visit scans and writes a fresh one.
- **nothing is written into the old library itself** — the cache lives with your new library.
- if a scan seems not to notice something you changed in the old library, check the three things the
  fingerprint looks at: `Files/main.mdb`, `special.mdb`, and the `Books/` tree (a file replaced with
  the same name and the same size *and* date would not be noticed — «إعادة الفحص» settles it).

## A repaired author is still missing from the app's author list (4.11.12 → fixed in 4.11.13)

The author browser of the Shamela is an **index**, not the table: `database/store/author/`, one
Lucene document per author, and `bok2shamela.py` never wrote it. Since 4.11.13 the editor does —
«أضف المؤلفين إلى فهرس البرنامج» at the end of «القديمة». If a name is still absent, work
through these in order:

1. **Did the index step actually run, and did it say 0 missing?** Press «تجربة بلا كتابة
   (الفهرس)»: it prints `في الفهرس: N بطاقة — وفي قاعدة البيانات: M مؤلفًا` and
   `مؤلفون بلا بطاقة: K`. If `K` is not 0, press the write button.
2. **«الفهرس مقفل»** — the Shamela was still open. Close it completely (check the task bar, not
   just the window) and run again; nothing was written the first time, so nothing is broken.
3. **The row itself.** `SELECT author_id, author_name, death_number, alpha FROM author WHERE
   author_name LIKE '%…%'` — `alpha` filled by the repair, and at least one `author_book` row
   (the repair reports authors with none as «بلا رابط»). An author no book points at cannot be
   reached from the book list, index or no index.
4. **The book, not the author** — `hidden` set on the book hides the book, and the author then
   looks absent too.
5. If all of that is right, send me the whole `--diagnose` output plus
   `ls "<library>/database/store/author"` and the two lines the editor printed. The index can be
   read on my side exactly as the app reads it, card by card.

Read-back, for the record: `AuthorDoc find <store/author> <words.txt>` prints the documents whose
card matches, so "the name is in the index" is a fact rather than a hope.

## The author index is locked / `AuthorDoc.class` missing (4.11.13)

```
reason: index_locked   → the Shamela is open and holds database/store/author/write.lock.
                         LockObtainFailedException in editor.log. Nothing was written.
reason: tools          → "Could not find or load main class AuthorDoc": tools/AuthorDoc.class
                         was left behind by a partial unzip. Unpack the whole zip again.
reason: no_author_index→ database/store/author is not there: open the Shamela once so it builds
                         its indexes, then run the step again.
```

The index folder is copied to `<library>/cache/author-index-YYYY-MM-DD-HHMM/` before the first
card is written (the last three copies are kept), so a manual restore is a folder copy — the app
must be closed for that too.

## The wipe deleted everything — where did it go? (4.11.12)

`POST /api/library/nuke` takes a backup of master.db first (the backups screen restores it in one
click) and writes `logs/nuke-YYYY-MM-DD-HHMM.log` with the row counts and the files it removed.
What a backup does NOT bring back is the page text: the structure files under `database/book/`
are deleted, so restoring the backup returns the catalogue rows without text. Import the books
again from the old library (the scan is cached, and a saved profile makes it instant).

