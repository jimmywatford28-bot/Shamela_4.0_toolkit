# shamela editor 4.11.14 — guide

The editor is a separate program that changes the catalogue of the new Shamela:
categories, the books inside them, and the authors. The importer (`shamela-v1`)
adds books; the editor arranges them afterwards. Both work on the same file,
`database/master.db`, and both back it up before touching it.

Nothing about it is hidden magic: every field the editor writes is a field the
Shamela program itself reads, and this guide names each one.

---

## 0. The window, in one page

The editor looks like the old Shamela **غرفة التحكم**, modernised: one screen, three
panels, and a rail for everything else.

```
  nothing open (two panels, the books get the whole width)
┌───────────────────────────────────────────────────────────────────────────┐
│ brand │ library path · counts │ global search │ index chip · 🌙 · English  │  top bar
├────┬──────────────────────────────────────────┬───────────────────────────┤
│rail│ 2. books of the chosen category          │ 1. categories             │
│ ▦  │    search · hidden filter · sort         │    + «كل الكتب» on top    │
│ ✍  │    tick boxes → bulk tray                │    drag to reorder        │
│ ↕  │    100 per page                          │    add / rename / delete  │
│ 🩺 │                                          │                           │
│ 🗄  │                                          │                           │
└────┴──────────────────────────────────────────┴───────────────────────────┘

  a book is open (the card panel slides in and takes 470 px)
┌────┬───────────────────────┬──────────────────┬───────────────────────────┐
│rail│ 3. the book card      │ 2. books         │ 1. categories             │
│    │    sections + save    │                  │                           │
└────┴───────────────────────┴──────────────────┴───────────────────────────┘
   Arabic right-to-left by default; English flips the whole window.
```

* **Top bar** — the library folder, the counts, a global search box (press `/`),
  a chip that says whether the search index can be refreshed, the theme switch and
  the language switch.
* **Rail** — the library (the three panels), the authors, the book order, the health
  check, the backups. The button you are on stays lit.
* **Panel 1 (right)** — categories, each with its number of books; «كل الكتب» on top.
  Click a category and the middle panel fills with its books. Drag to reorder, `↑ ↓`
  to nudge, `✎` rename, `⇤` merge, `✕` delete, ＋ to add, and **Save order**.
* **Panel 2 (middle)** — the books of that category: search, hidden filter, sort,
  100 per page, tick boxes for the bulk tray, and a chevron to open a book.
* **Panel 3 (left)** — the book card in sections, with **Save**. Nothing is written
  until you press it. **The panel only exists while a book is open**: with no book
  selected the window is just the two panels above and the book list uses the whole
  width. `✕`, **Cancel**, `Esc` or a successful **Save** puts the card away again.
* **Keys** — `/` jumps to the global search, `Esc` closes the card.
* **Theme** — the 🌙 / ☀ button switches light/dark and remembers your choice.
* **Phone / narrow window** — the card slides in from the side as a sheet; the rail
  becomes a bar of icons at the top.

---

## 1. What you need

| | |
|---|---|
| **Program** | Python 3.8 or newer — nothing else to install. |
| **Optional** | Java 21 (`/usr/bin/java`) — only for refreshing the search index and for editing the book card (بطاقة الكتاب). Everything else works without it. |
| **Optional** | `bok2shamela.py` from shamela-v1, in the folder with `ShamelaIndex.class` — only needed to *remove* a book from the library. |
| **Always** | The Shamela program **closed** while you edit, and restarted afterwards. |

Where is the library? It is the folder that contains `database/master.db`, i.e. the
folder you see when you open the Shamela's own folder (next to its program files).
If you are not sure, start the editor without arguments — it looks around and shows
you the folders it found.

```
~/shamela/                      <- example library folder (--app-home)
├── database/
│   ├── master.db               <- the catalogue, the file being edited
│   ├── book/                   <- the books' page files (000/ … 999/)
│   ├── store/                  <- the search index
│   └── backups/                <- the editor's safety copies
└── ...
```

## 2. Starting it

```bash
cd ~/shamela-editor-v1        # wherever you unpacked it
./run.sh                      # finds the library by itself
# or
./run.sh --app-home ~/shamela
```

The terminal prints the address and the browser opens it:

```
shamela editor 1.0
  library : /home/you/shamela
  database: /home/you/shamela/database/master.db
  tools   : /home/you/shamela-v1/tools
  java    : /usr/bin/java
  interface: http://127.0.0.1:8765/   (Ctrl+C to stop)
```

If it cannot find the library you get a **connect screen**: paste the folder that
holds `database/master.db` (or click one of the folders it suggests). The choice is
remembered in `~/.shamela-editor.json`, so next time `./run.sh` alone is enough.

| option | meaning |
|---|---|
| `--app-home DIR` | the library folder (contains `database/master.db`) |
| `--port N` | port, default 8765 (`--port 9000` if 8765 is busy) |
| `--host ADDR` | default `127.0.0.1` = this computer only; `0.0.0.0` = also reachable from your phone on the same wifi |
| `--tools DIR` | folder with `ShamelaIndex.class` + Lucene jars (auto-detected next to the editor, in `~/shamela-v1/tools`, `~/shamela/tools`, …) |
| `--no-backup` | do not copy master.db before edits (**not** recommended) |
| `--no-open` | do not open the browser |
| `--verbose` | print every request to the terminal and to `editor.log` |
| `--diagnose` | check everything and exit (see §13) |
| `--selftest` | try every save on a copy of the library and exit |
| `--fix-dates` | repair `meta_data` dates the Shamela cannot render |
| `--list-errors` | print the recorded errors and exit |
| `--log FILE` | write the log somewhere else |

Stop it with `Ctrl+C` in the terminal.

## 3. Safety — what happens when you press Save

1. The editor checks that no other program holds the database. If the Shamela is
   open you get “the database is locked — close Shamela and try again”.
2. It writes the change inside one SQL transaction (all or nothing).
3. It copies `master.db` to `database/backups/master-<date>-<time>-<reason>.db`, and
   if that folder is empty it already wrote one when the editor started — so the
   state *before* your change is always there.
4. It optionally refreshes the search index of the books it touched (Java 21).
5. The interface tells you the name of the backup it just made.

The newest 25 backups are kept (the number is set in the **Backups** tab). Restoring
one replaces the catalogue completely, and the current state is backed up first — so
even a restore can be undone.

> A backup covers the catalogue only, not book files or indexes. Removing books and the
> library wipe delete files. Before a wipe, copy the whole connected library elsewhere.

## 4. Panel 1 — the categories

The list shows every category with its position, its name, how many books it holds,
and whether a forced book order is active on it (see §6). «كل الكتب» at the top shows
the whole library in the middle panel. The box above the list filters the categories
you see — it does not touch the database.

* **Reorder** — drag a row, or use ↑ ↓. The order is not saved until you press
  **Save order**.
* **＋ Add category** — a new category always goes to the end of the list; drag it
  where you want it, then save.
* **✎ Rename** — renames the category only; the books stay where they are.
* **⇤ Merge** — type the id of the target category; all books move there and the
  now-empty category is deleted.
* **✕ Delete** — refused while the category still holds books; the editor then asks
  for a category to move them to, so a delete can never lose books.
* **Alphabetical** — sorts the *displayed* list by name; press **Save order** to
  apply it.
* **A library from zero…** (4.11.14) — the red button under the category tools opens the
  wipe dialog: one category can stay, type «حذف» to confirm, and the same endpoint as the
  card at the end of «القديمة» runs (backup first, then rows, page files and search
  documents deleted, folders kept, report in `logs/nuke-*.log`). Close the Shamela first.

Written field: `category.category_order` (1, 2, 3, …). The Shamela lists categories
with `ORDER BY category_order`, so this is exactly the order you will see.

## 5. Panel 2 — the books of the category

The header shows which category you are in and how many books it holds. Filters:
free text (name, author or book id), hidden/visible, **in the library only / missing
only** (4.11.14: this one also narrows the category column — see the «In the library
only» section below), and sort order (id, name, publish year, author). 100 books per
page, with ‹ › at the bottom.

Tick the boxes to open the bulk tray at the bottom of the panel:

| button | what it writes |
|---|---|
| **Move to category** | `book.book_category` for every ticked book |
| **Set author** | `book.main_author` + `book.authors` + rows in `author_book`; type a name and the editor reuses that author if he exists, otherwise creates him (death year optional) |
| **Hide / Show** | `book.hidden` = 1 / 0 — hidden books stay in the database but the list filters can drop them |
| **Append to end of category** | gives the books the highest publish years of the category, so they land at the bottom of the list (only useful in a forced-order category) |
| **Refresh search index** | rewrites the `book`/`s_book` documents of the ticked books (needs Java 21) |
| **Delete from library** | runs `bok2shamela.py remove --id` for each book: catalogue rows, structure file and index documents — irreversible except through the backup |

## 5b. Panel 3 — the book card

Click any book in the middle panel (or its chevron) and the left panel fills with its
card, grouped into sections: **main data**, **author**, **publication and display**,
**extra data (meta_data)**, and **بطاقة الكتاب**. Nothing is written until you press
**Save the changes**; **Cancel** / `Esc` / `✕` puts the card away without touching
the database. The sections hold:

| field | column | note |
|---|---|---|
| Name | `book.book_name` | the title shown everywhere |
| Category | `book.book_category` | or type a name in “new category” to create it on the fly |
| Author | `book.main_author`, `book.authors` | type a name; **Find the author** shows the existing matches to pick, or creates one |
| Death | `author.death_text` + `author.death_number` | free text: `1443`, `بعد 272`, `نحو 543`, `ق 4`, `2011 م`, `معاصر` — see below |
| Publish year | `book.book_date` | the Shamela shows it as «تاريخ النشر بالشاملة»; also the *first* sorting key (§6) |
| Printed | `book.printed` | 1/2/3 — the Shamela's own printed-online flags |
| Hidden | `book.hidden` | |
| meta_data | `book.meta_data` | JSON, e.g. `{"date":"17011442"}`; the editor shows the real year from it next to the publish year |
| Book card | `store/book` index field `body_store` | the بطاقة text; needs Java 21 |

The window also shows the page count, the number of titles and whether the
structure file (`database/book/XXX/<id>.db`) is present.

### The death field — two columns, one shown

The Shamela stores a death twice: `author.death_number` is the number it sorts and
filters by, `author.death_text` is what the reader sees next to the name. The library
itself uses free text — `بعد 272`, `نحو 543`, `ق 4`, `2011 م` — and `99999` as “unknown”.
The editor writes **both** from whatever you type:

| you type | `death_number` | `death_text` |
|---|---|---|
| `1443` or `١٤٤٣` | 1443 | `1443` |
| `بعد 272` | 272 | `بعد 272` |
| `نحو 543` | 543 | `نحو 543` |
| `ق 4` (4th century) | 350 | `ق 4` |
| `ق 12 هـ` | 1150 | `ق 12 هـ` |
| `2011 م` (Gregorian) | 1432 | `2011 م` |
| `معاصر` (contemporary) | 99999 | `معاصر` |
| *(empty)* | 99999 | *nothing shown* |

In the **Authors** tab the text is editable and the number is shown next to it,
read-only: if you do not change the text, the number the library already had is kept
exactly (`بعد 1208` keeps its `1209`). Setting an author *and* a death on a selection
of books updates an existing author too, and before a new author is created the editor
shows look-alike names so you do not create `أسامة` twice.

## 6. Book order inside a category — read this part

The Shamela sorts the books of a category with one fixed rule, in
`dbmanager.py`:

```sql
ORDER BY book_date, author.alpha, book.alpha, book.book_id
```

meaning: **publish year → author (alphabetically, within the same death year) →
title (alphabetically, within the same author) → book id**. There is no column for a
hand-made order in this version of the program (the old 3.64 had `bkord`; this one
does not), so a custom order can only be produced by changing these keys.

The editor does exactly that, in a controlled and reversible way:

1. In the **Order** tab pick a category and drag its books into the order you want.
2. Press **Apply my order**. The editor writes publish years `1, 2, 3 …` in your
   sequence. Because they are all different, the sorting rule above reduces to
   “sort by publish year” and the list appears exactly as you arranged it.
3. Every real year is stored in `database/shamela-editor.json` before it is
   overwritten. **Restore the real years** puts them all back in one click.
4. The category is marked with a gold «forced order» badge everywhere in the editor
   so you always know which categories have rewritten years.

**The price, plainly:** the book card of a forced book shows
«تاريخ النشر بالشاملة: 3» instead of a real year, and the publish year no longer
answers date filters or the author's book list correctly. That is why the restore
button exists and why the editor never forces an order without you pressing the
button yourself. Books you add to a forced category later are appended with
**Append to end of category**, or you re-arrange the whole list again.

## 7. Authors tab

Search by name or id; tick «بلا كتب / no books» to find the leftovers.

* Edit the name or the death year and press **Save** — the author's name is also
  corrected inside every one of his books (`book.authors` holds the ids, the name
  itself lives in `author`).
* **Merge into…** — type the target id: the books, the `author_book`/`coauthor_book`
  links and the `book.authors` strings all move to the target, the source row is
  deleted. Use this to kill duplicates such as «ابن كثير» twice.
* **His books** — jumps to the Books tab filtered by that author.
* **Delete** — only possible when no book uses the author.

## 8. Health check tab

| check | why it matters | what to do |
|---|---|---|
| Books without an author record | the Shamela joins `book` to `author`, so such a book never appears in a list | open the book and give it an author |
| Books in a missing category | the category row was deleted | move them to a real category |
| Empty categories | harmless | delete them |
| Books without a structure file | listed but cannot be opened | reinstall with the importer, or remove the row |
| Authors without books | harmless | merge or delete |
| Duplicates (same name + author) | two copies of one book | check whether they are different printings before deleting |

## 9. Backups tab

* list of backups with size and time, **Restore** per row;
* **Backup now** for a manual copy before a big operation;
* how many copies to keep;
* whether to refresh the search index automatically after a change.

## 10. When the search index matters

The Shamela's search reads Lucene documents built when the book was installed
(`database/store/book`, `s_book`). They carry the title, the author's name and the
book card text. If you rename a book or an author and do **not** refresh the index,
the book list and the book itself are correct, but search results still show the old
title. The editor refreshes the index automatically when Java 21 is available
(tick-box in the Backups tab), and the **Refresh search index** button does it on
demand for the books you select.

## 11. Everyday recipes

**Move 300 books to another category** — Books tab → filter by the old category →
tick all (`#` column header) → *Move to category* → choose the target → done.

**Delete an empty category** — Categories tab → 🗑. If it still holds books the
editor asks where to move them.

**Merge two categories** — ⇤ on the category you want to disappear, type the id of
the one that stays.

**Fix a wrong author name everywhere** — Authors tab → search → correct the name →
Save. One change, all his books.

**Two «ابن كثير» entries** — Authors tab → note the two ids → *Merge into…* on the
wrong one, type the right id.

**Put a special book at the top of its category** — Order tab → pick the category →
drag the book to the first place → **Apply my order**. (The publish year of the books
of that category becomes 1, 2, 3 … until you restore.)

**Undo a mistake** — Backups tab → restore the copy taken just before the mistake.
The state you are leaving is backed up too, so nothing is a dead end.

**Take a book out of the library** — Books tab → tick → *Delete from library*
(needs `bok2shamela.py` and Java 21; the importer's own backup is taken as well).

## 12. Troubleshooting

| message / symptom | cause and fix |
|---|---|
| «the database is locked» | the Shamela program is running — close it, press again |
| The Shamela does not show my change | it was started before the change — close and start it again |
| Search still shows the old title | index not refreshed — Java 21 missing, or tick the auto-refresh box |
| «java 21 or the V1 tools were not found» | editing the book card / refreshing the index needs both; use `--tools ~/shamela-v1/tools` and a JDK 21 |
| «bok2shamela.py was not found next to ShamelaIndex.class» | point `--tools` at the `shamela-v1/tools` folder to be able to remove books |
| Port already in use | `./run.sh --port 9000` |
| I cannot open it from my phone | start with `--host 0.0.0.0 --port 9000` and use the computer's LAN address |
| Wrong library opened | connect screen → paste the right folder, or delete `~/.shamela-editor.json` |

## 13. When something goes wrong — diagnosis in the terminal

The interface can only say *what* failed. The terminal says *why*. These commands run
instead of the interface (or alongside it):

```bash
./run.sh --diagnose              # full report: program, library, data, tools, port
./run.sh --selftest              # every save operation, executed on a COPY of your library
./run.sh --list-errors           # the errors recorded so far
./run.sh --verbose               # work normally, printing every request as it happens
./run.sh --fix-dates --dry-run   # what the Shamela cannot render — then --fix-dates to repair
```

`--diagnose` prints eight sections and marks every line:

| mark | meaning |
|---|---|
| `[ ok ]` | checked and fine |
| `[info]` | a fact, nothing to do |
| `[warn]` | works, but something is incomplete (java too old, no backup yet, …) |
| `[FAIL]` | this is a real defect — the `↳` line under it says what to do |

The sections are: (1) the editor itself, (2) the library folder, (3) the catalogue —
integrity, tables, columns, a write test, (4) **data sanity**, (5) book files, (6) the
search index and the tools, (7) state/backups/port, (8) the last errors from
`editor.log`.

### The five faults that actually break the Shamela

These come from the program's own code, so they are the first thing to rule out:

| fault | what the Shamela does | fix |
|---|---|---|
| `meta_data` is not valid JSON | raises an error the moment the book card is built (`json.loads` is unguarded in `getMeta`) | Books tab → meta_data field → correct it; `--diagnose` names the book ids |
| `meta_data.date` is not `DDMMYYYY` with month `01..12` | `displayDate()` splits the string and indexes a 12-month table → `IndexError` | `./run.sh --fix-dates` (keeps the year, sets a safe day/month, takes a backup) |
| a book's `main_author` has no row in `author` | the book is joined to `author`, so it never appears in any list | Books tab → give it an author |
| `book_category` points at a deleted category | the book is in the database but in no visible place | move it to a real category |
| `category_order` empty or duplicated | the categories show, but in an undefined order | Categories tab → Save order once |
| the search index cannot be refreshed | renaming works in the database but search keeps the old title | `--diagnose` section 6 says why (java too old, `store/book` missing, the java error), and every failure is written to `editor.log` |

Two more that are about the machine rather than the data: **java older than 21** (index
refresh and book-card editing are disabled — the report says so), and **master.db locked**
(the Shamela is running; close it).

### Error ids

Every unexpected failure in the interface now carries an id, for example:

```
the database refused the change: database disk image is malformed  [error id E-1113-174147-1 — see editor.log]
```

Search that id in `editor.log` (next to `run.sh`) and you get the exact Python
traceback, the request and the payload. The **Health check** tab shows the error log
inside the interface too, with the path of the file.

### Sending a report

```bash
./run.sh --diagnose > report.txt 2>&1
./run.sh --list-errors >> report.txt
```

`report.txt` is everything needed to understand the problem — it contains ids, counts
and file paths, no book contents.

## 14. Files it writes

```
<library>/database/master.db                the catalogue itself
<library>/database/backups/                 master-<date>-<time>-<reason>.db
<library>/database/shamela-editor.json      forced orders (book id -> real year), settings
<library>/database/store/…                  only when the index is refreshed
~/.shamela-editor.json                      last library folder used
<editor folder>/editor.log                  every error, warn and (with --verbose) request
```

Uninstalling the editor changes nothing in the library except the two files above
(and the backups, which you may keep or delete).


## The search index, and what "refresh" does (4.2)

The catalogue lives in `master.db`; the searchable copies live in the Lucene index
(`database/store`). Changing a title, an author, a year or a category in the editor
writes `master.db` at once, and then asks the index tool to rewrite that book's
`book` / `s_book` documents so the two agree. In 4.0/4.1 that second step crashed
(`name 'java' is not defined`), so the catalogue changed and the index's copy of the
book did not. 4.2 fixes the call.

Two different things, do not confuse them:

| what you changed | what repairs the index |
|---|---|
| title · author · year · category · betaka text | the editor's «تحديث الفهرسة» (it rewrites the book's metadata documents) |
| the *text* of the book, or books written before v2.9.5 | `bok2shamela.py reindex --all --purge-ghosts`, with the app closed |

The editor's refresh never rewrites page text — and never can.


## "In the library only" — what it means (4.3)

A catalogue row and a book with text are two different things. The old Shamela
catalogue lists books it never downloaded; after an import the reverse can also
happen (text in the index, row deleted). The list now answers "which is this?":

| filter | rows shown |
|---|---|
| كل الكتب / all books | every row of `book`, as before |
| في المكتبة فقط / in the library only | rows whose `database/book/NNN/<id>.db` exists |
| غير الموجودة فقط / missing only | rows without that file |

The structure file is what the program opens to render pages, so its presence is the
honest test; `major_ondisk` is only a flag in `master.db` and is used as a fallback
when the folder is absent (the chip's tooltip then says so). Books without text keep
a «بلا نص / no text» badge in the list even under "all books".

The folder is read once and cached for 30 s — with 8 000–11 000 books a filter change
costs 10–20 ms. Nothing is written; this is a read-only view.

4.11.14 — the category column follows the same filter. Before, choosing «في المكتبة
فقط» narrowed the books list only: the categories kept their full counts, so a category
with no text at all still read «37» and opened on an empty list. Now the filter travels
to `/api/categories?text=in|out`, the counts are recomputed from the same set of books,
and a category with nothing left in it is not drawn. The header chip shows «4/41» and its
tooltip names the filter and how many categories it hid. The dropdowns (bulk move, order,
import) still offer every category. If the category you had open vanishes under the
filter, the screen steps back to «كل الكتب». Verified on a real library: 8 618 books,
24 with text, in 4 categories; «في المكتبة فقط» shows exactly those 4 (1, 2, 1, 20 = 24).


## Attaching an author without creating a duplicate (4.4)

The bulk bar's author box is now a picker:

* «قائمة» lists the library's authors, most books first (ties broken by name). Typing
  in the box filters that list; the number on each row is how many books already point
  at that author.
* Typing in the box also offers the browser's own suggestions, matched anywhere in the
  name — «عثيمين» finds «ابن عثيمين» without the alif.
* Picking a row fills the box and remembers the id; the chip reads
  «مختار: ابن عثيمين (رقم 57)».

Two different things, and the difference is the point:

| what you do | what is sent | result |
|---|---|---|
| pick from the list | `author_id` | the book is attached to **that** author |
| type a name that exists exactly | `new_author_name` | the existing author is reused |
| type a name that does not exist | `new_author_name` | a new author is created |

Only the typed path can go wrong, and only by creating a second author with a very
similar spelling — which the book card's author search has always warned about.
Picking from the list cannot.

## Merging several books into one book (4.5)

Sometimes a category holds a handful of small books that really belong together: the
same author's epistles, one work split into parts, a series of lectures. The merge
button turns them into **one** book whose chapters are the books themselves.

1. In the book list tick the books you want (Ctrl+click / the checkboxes), in any order.
   The bulk bar appears.
2. Press «دمج المحدد…» / "Merge selected…".
3. In the dialog:
   * the list shows the chosen books **in the order they will appear**; ↑ ↓ move one,
     ✕ takes one out, and the number of pages is written on every row;
   * press «معاينة» / Preview: the editor reads each book out of the search index and
     says what you will get — «3 كتب → 5 صفحات و8 عناوين» — and warns about books that
     have no text at all;
   * set the **name**, **author** (the 4.4 picker works here too), **category** and
     **year** of the new book;
   * «كل كتاب مصدر جزءًا» makes each source a volume, so the reader's «الجزء» navigation
     walks the sources; leave it off for a plain continuous book;
   * «الكتب الأصلية بعد الدمج»: leave them, hide them, or delete them.
4. Press «دمج» / Merge. The editor confirms what it is about to do, writes the book,
   then reads it back out of the index and tells you whether the page count matches.

What you get is an ordinary library book — same catalogue row, same structure file, same
kind of index documents — so the book card renames it, re-authors it, moves it to another
category, changes its year, or deletes it exactly like any other book. The book card text
(«بطاقة الكتاب») is filled with «دُمج من: …» listing the sources; rewrite it if you prefer.

What the merge does *not* do: it does not rewrite the text (every page's body, footnotes
and comments are copied out of the index base64-for-base64 and put back), it does not
touch the sources unless you ask it to, and it does not re-analyse anything — the search
behaviour of the merged book is the search behaviour its sources already had.

If the button says java 21 or the tool folder is missing, the merge cannot run: the text
of a book lives in the search index, and reading it back needs `ShamelaIndex.class` and
the Lucene jars, exactly like the book card. Nothing is written in that case.

### The dialog and the dark theme (4.9)

The dialog follows the theme you chose in the top bar. Up to 4.8 it did not: it asked the
stylesheet for a colour named `--pane`, a name that was never defined anywhere, so the
browser fell back to white — while the words inside kept the dark theme's near-white text.
The result was a white box full of white text, which is how it was reported.

4.9 draws the box, its rows, its labels and its buttons with the theme's own colours. If you
ever see a pale or washed-out box again, run `./run.sh --diagnose` (or `--selftest`): both
now print *«interface colours are consistent (every colour the stylesheet uses is defined in
both themes)»*, and if a colour is missing they name it.

The same pass removed the JVM's own chatter from the dialog: lines such as
`Picked up JAVA_TOOL_OPTIONS: …` or `WARNING: A restricted method in java.lang.foreign.Linker
has been called …` used to be pasted under the page counts and inside error messages. Java is
now started with `--enable-native-access=ALL-UNNAMED` so the warning is not printed, and any
such line is filtered out before a message reaches the screen.

## Importing text files as books (4.6)

The «استيراد» tab is the editor's version of the old Shamela's import screen, but it reads
the documents itself — it never opens Word, it works with python alone, and it has a
preview step the old programme did not have.

1. **Add the files.** «أضف ملفات من هذا الجهاز…» picks files from your computer; or type a
   folder in the path box and press «أضف من المسار» — a folder brings every supported file
   under it. A `.zip` is unpacked into a temporary folder and only the readable documents
   inside it are used.
2. **Take out what you do not want.** ✕ on a row removes it from the list. Your files on
   disk are only ever *read*: nothing is renamed, moved or deleted.
3. **Inspect.** «فحص الملفات» reads every file (read-only) and fills the pages and titles
   columns, so nothing is written before you have seen the shape of the result.
4. **Set the shared values** — they are stamped on **every** book this import creates:
   * **بطاقة الكتاب** (the book card text, written into the index like the book card does);
   * **المؤلف** — type a name, or use «قائمة» (the 4.4 picker); a name that does not exist
     yet is created, exactly like the book card;
   * **القسم** and **السنة**.
5. **Choose the shape of the book:**
   * «حجم الصفحة» — characters per page (400–20000, default 1800);
   * «العناوين» — `تلقائي` uses the file's own headings (Word's Heading 1/2/3, HTML
     `<h1>`…) *and* short unpunctuated lines, which is how most Arabic text files mark a
     chapter; `عناوين الملف فقط` keeps only real heading styles; `بلا عناوين` puts the whole
     document in flat pages;
   * «فاصل صفحات في النص» — if the text already carries a page break, type its marker
     (`***`, `[صفحة]`, …) and pages are cut there instead of by counting characters. With
     a marker, pages are exactly the ones in the file — the editor no longer glues a short
     last page to the one before it;
   * «الأصغر أولًا» — import the small files first, so a folder with one huge book in it
     starts producing books immediately (and if the big one fails you still have the rest);
   * «كتاب واحد يجمع كل الملفات» — off: **one book per file**; on: **one book** in which
     each file is a first-level heading with its own titles hanging underneath.
6. **Import.** The editor confirms the count («استيراد 12 ملفًا في 12 كتابًا؟»), writes the
   books, and lists them: name, pages, titles and the new book id. Files it could not read
   are named with the reason — they are never dropped in silence.

Each book it writes is an ordinary library book: a catalogue row, a structure file for the
chapters, the text in the search index (so the Shamela finds it by searching) and a book
card document. Everything can be changed afterwards with the book card, the same way as for
any other book.

`استيراد` needs java 21 and the tools folder — writing a book means writing into the search
index. Reading and inspecting files does not: you can add files, inspect them and see the
pages and titles on a machine without java, and only the last press complains.

What it will *not* do: `.doc` (Word 97-2003) and `.rar`. A `.doc` needs LibreOffice or
`antiword` installed (this build has neither, so `.doc` files are reported and skipped —
save them as `.docx` in Word; that is one click); `.rar` needs `unrar`. Everything else —
`.txt .md .rtf .docx .html` and `.zip` — works with nothing installed.

## .bok files in the import screen, and what a scan leaves out (4.7)

**A folder scan never hides a file again.** «أضف من المسار» on a folder of mixed files used
to keep the text documents and say nothing about the rest. Under the file list there is now
a report:

```
تُرك هذا الملف:
scan.pdf  — a .pdf holds an image of the page, not its text — this screen imports text files
pack.rar  — a .rar archive needs unrar, which is not on this machine — unpack it yourself
book.mdb  — an Access database (.mdb) belongs to the old Shamela — use the importer
```

Images (`.jpg .png`), `.7z`, `.zed`, `.db`, unknown extensions and paths that do not exist
are named the same way. The list stops at 40 rows and tells you how many more there are.

**`.bok` files go through the importer.** A `.bok` is an Access database, not a text
document, so the editor does not read it — it drives `bok2shamela.py`, the importer you
already use:

1. Add or scan a `.bok`. The row is marked «ملف bok» with the note «يُستورد ببرنامج
   الاستيراد (bok2shamela.py) — يحتاج access_parser».
2. «فحص الملفات» runs `bok2shamela.py list` and shows how many books the file holds, with
   the pages and titles of each one.
3. «استيراد» runs `bok2shamela.py install` for that file. Every book it writes is listed
   with its new id; a book the library already has is refused **on purpose** and named:
   `SKIPPED «…» — already in the library as id 900001 …`. Tick «اقبل نسخة ثانية من كتاب
   موجود» to keep the second copy as well.
4. The author, category and year fields are passed to the importer (`--author`,
   `--category`, `--date`). The **book card of a .bok is its own** — the importer writes it
   from the file — so the shared «بطاقة» text applies to the text documents only, and the
   screen says so.

**What must be installed for that path:** `pip install access_parser` (the importer opens
`.bok` with it) and `bok2shamela.py` in the tool folder beside `ShamelaIndex.class`. If
either is missing the screen names the missing piece and imports nothing. The text
documents still need nothing at all beyond python3 — no `access_parser`, no `lxml`, no
`python-docx`: the editor reads txt, rtf, docx, html and zip itself.

**Why a .bok is different:** a text file is turned into pages by this screen, so its page
size, titles and card are yours to choose. A `.bok` arrives already divided into pages and
titles with its own metadata; the editor's job there is to hand it to the importer that
knows the format, and to report faithfully what came back.

## Where the venv goes, and Windows (4.8)

**The one thing to know:** a `.bok` file is opened by `bok2shamela.py`, which needs the
`access_parser` wheel — and the wheel has to be inside **the python that opens the file**.
Not "some python on the machine": that interpreter.

**Do it once, with the venv beside the library** (beside `database/`, i.e. in the app home
you pass to `--app-home`). That way it survives every new version folder — 4.9, 5.0 … all
find it:

```bash
python3 -m venv <app-home>/.venv
<app-home>/.venv/bin/pip install --upgrade pip access_parser
<app-home>/.venv/bin/python -c "import access_parser; print('ok')"
```

Then start the editor the way you always do — `./run.sh --app-home …` — and nothing else.
The launcher looks for a python in this order, and a candidate only wins if it can really
`import access_parser`:

1. `$SHAMELA_PYTHON` (an explicit choice always wins)
2. `<editor folder>/.venv/bin/python`
3. `<app-home>/.venv/bin/python`
4. `python3`

A venv **without** the wheel is simply passed over, so a half-made venv never breaks an
import. `./run.sh --diagnose` prints the winner:

```
[ ok ] importing .bok files is ready (access_parser found)  (/home/you/shamela/.venv/bin/python)
```

and, when nothing has it, prints the list it tried plus the exact venv commands to run.

**Windows.** `run.bat` sits beside `run.sh` and does the same thing with Windows paths:

* python: `%SHAMELA_PYTHON%` → `.venv\Scripts\python.exe` beside the file →
  `<app-home>\.venv\Scripts\python.exe` → `py -3` → `python`;
* java: `%SHAMELA_JAVA%` → `%JAVA_HOME%\bin\java.exe` → `<app-home>\jre\bin\java.exe`
  (a JDK 21 installed normally is found this way, so the search index tool works without
  more setup);
* arguments pass straight through: `run.bat --app-home C:\shamela --tools C:\shamela-v2.9.6\tools`;
* it prints which python it used, keeps the window open when the editor stops with an error,
  and points at `run.bat --diagnose`.

Double-clicking `run.bat` works too: the editor prints its address and opens your browser.
Paths with spaces are fine — keep the quotes: `run.bat --app-home "C:\My Books\shamela"`.

**Nothing else needs the venv.** Text documents (txt · rtf · docx · html · zip) are read with
the standard library, so they import with a bare python3; java is still optional and only
matters for the operations that write into the search index (refresh, book card, merge,
import). Only the `.bok` path asks for the wheel.

## Importing on Windows — java, the venv and the tool folder (4.9.1)

A `.bok` import writes into the search index, so it needs three things on a Windows machine,
and 4.9.1 names whichever one is missing instead of blaming all three.

1. **java 21 or newer.** `java -version` must answer 21. Where the editor looks, best first:
   `SHAMELA_JAVA` · `JAVA_HOME\bin\java.exe` · `<library>\jre\bin\java.exe` ·
   the usual install folders (`Program Files\Java`, Eclipse Adoptium, Microsoft, Zulu,
   Amazon Corretto, BellSoft, IBM Semeru, `LocalAppData\Programs\…`, Oracle's
   `Common Files\Oracle\Java\javapath`) · `java` on PATH.
2. **The importer's tool folder** — the one holding `ShamelaIndex.class` and
   `lucene-core-10.4.0.jar`, i.e. the `tools` folder inside the importer's zip
   (`shamela-v2.9.6\tools`). The editor looks beside itself, beside the library, in the
   current folder, in your home, `Downloads`, `Desktop` and `Documents`, including any
   unpacked `shamela*/tools`, and as a last resort a few folders deep under those same
   places (so `Downloads\anything\shamela-v2.9.6\tools` is found too). If yours lives
   somewhere else:
   ```bat
   run.bat --app-home C:\shamela --tools "C:\Users\HP\Downloads\shamela-v2.9.6\tools"
   ```
   or, once per window, `set SHAMELA_TOOLS=C:\Users\HP\Downloads\shamela-v2.9.6\tools`
   before `run.bat`. The same folder also gives the editor `bok2shamela.py` (removing books,
   and the `.bok` path itself).
3. **The venv with `access_parser`** beside `database\\` — `<library>\.venv\Scripts\python.exe`.
   Both launchers find it without activation; `run.bat --diagnose` prints which python won.

Check it in one command:

```bat
run.bat --diagnose --app-home C:\shamela
```

```
1) the editor itself
  [ ok ] interface colours are consistent (…)
6) search index and tools
  [ ok ] java 21+ found  (C:\Program Files\Java\jdk-21\bin\java.exe)
  [ ok ] tool folder complete  (C:\Users\HP\Downloads\shamela-v2.9.6\tools)
  [ ok ] importer present (needed to remove books)  (…\tools\bok2shamela.py)
  [ ok ] importing .bok files is ready (access_parser found)  (C:\shamela\.venv\Scripts\python.exe)
```

If one line is `[warn]`, it now says where it looked; pass the missing path and press
«استيراد» again. Nothing is written to your library before all three are satisfied.

Text files (`txt`/`rtf`/`docx`/`html`/`zip`) are different: those are read by the editor
itself and need no java and no tool folder.

## macOS (4.9.2)

Everything the editor does works on macOS — it is one Python file plus a bash launcher — and the
platform-specific parts are worked out for you.

**Launching.** Double-click **run.command**. It is `run.sh` plus two macOS details: it moves
into its own folder first (a double-click starts in `$HOME`, so the relative paths would not be
found) and it keeps the Terminal window open when the editor stops with an error, printing the
`--diagnose` line to send. In Terminal, `./run.sh` and `./run.command` are the same program:

```bash
./run.command --app-home ~/shamela                 # start
./run.command --app-home ~/shamela --diagnose      # check everything
```

**First launch after a download.** macOS may answer “cannot be opened because it is from an
unidentified developer”. Right-click the file → **Open** (once is enough), or:

```bash
xattr -d com.apple.quarantine run.command
xattr -d com.apple.quarantine run.sh
```

**Python.** macOS ships `python3` with the Xcode Command Line Tools (`xcode-select --install`),
or `brew install python`. For `.bok` files the venv rule is unchanged:

```bash
python3 -m venv ~/shamela/.venv
~/shamela/.venv/bin/pip install access_parser
```

**Java.** Merging, the book card, and importing a `.bok`/text file all write into the search
index, which needs a real JDK 21 (Lucene 10.4):

```bash
brew install --cask temurin@21        # or: brew install openjdk@21
/usr/libexec/java_home -V             # what macOS can see
```

The editor now asks `/usr/libexec/java_home` first, then looks in
`/opt/homebrew/opt/openjdk@21/bin` and `/usr/local/opt/openjdk@21/bin` (Apple Silicon and Intel
Homebrew), then `/Library/Java/JavaVirtualMachines/*/Contents/Home/bin`. From 4.9.2 it also
*tests* each candidate instead of taking the first file it meets, so java 11 on `PATH` no longer
hides a working 21 — and macOS's `/usr/bin/java`, which is a stub until a JDK is installed, is
reported as “does not run” with the install command instead of “java was not found”.

`SHAMELA_JAVA` still overrules everything, even when the java you name is too old — that is a
choice, not a guess:

```bash
SHAMELA_JAVA="$HOME/Library/Java/JavaVirtualMachines/temurin-21.jdk/Contents/Home/bin/java" ./run.command
```

**Where the library and the importer are.** Same as every other system: `--app-home` points at
the folder holding `database/master.db`, and the tool folder (`ShamelaIndex.class` + the Lucene
jars, inside the importer's zip) is found automatically or named with `--tools`. Paths with
spaces are fine — quote them: `--app-home "$HOME/My Library"`.

## Importing the old Shamela library (4.10)

The left rail has a fifth working tab, «القديمة» / **Old library**. It is the same job
`bok2shamela.py oldimport` does from a terminal, with the two things a terminal cannot give you:
you see what will happen before anything is written, and you see it happening.

**The folder.** Point it at the old Shamela installation — the folder containing `Books/` and
`Files/main.mdb`. `…/Files` or `…/Books` are accepted too, so you can paste whichever folder you
have open. The path is remembered between sessions.

**The scan is read-only.** The catalogue (`Files/main.mdb`) is an Access database, opened by the
same python that reads `.bok` files, using the importer's own `OldLibrary`. Nothing is written to
the old library, and nothing to yours. Above the lists you get five counts — in the catalogue,
with text here, new, duplicate, no text — and the old categories with how many books each holds.
A large library takes minutes because every old title is compared with every book you own
(≈ 40 ms each); the bar says «قرأ 300 من 7000 بطاقة» while it works.

**Three lists.**

| tab | what it holds |
| --- | --- |
| «سيُضاف» / to add | not in your library — ticked for you already |
| «مكرر» / duplicates | would be **ignored**, and each row says why: the book you already have (`#3102 «…»`), same printing / another printing / taken by an earlier run |
| «بلا نص» / no text | in the old catalogue but its text file is not on this machine |

**Choosing.** Every row has a checkbox; the search box narrows the list; «الكل» / All ticks what
the current list shows and «لا شيء» / None clears it. Three switches pull whole groups in at once
— duplicates already in your library, other printings, and books an earlier run took (that last one
makes the importer ignore `old-import-state.json`). The switches only tick rows: **what is ticked
is what is imported**, and you can untick any single book afterwards.

To take the whole old library, switch all three on and press «الكل» on each list. To take only what
is genuinely new, touch nothing and press «ابدأ الاستيراد».

**While it runs.** `bok2shamela.py oldimport` runs as a child process in the background, so the
editor stays usable — you can browse the library in another tab. The first bar is the importer's
own `[n/N]` book count (not an estimate), the second splits it into added / skipped / failed, and
below them are the current title, a live log of the importer's output, and «إيقاف» / Stop.

Two details worth knowing, because they are what makes the bar honest:

* python buffers stdout when it is a pipe, so the editor runs the importer unbuffered
  (`-u` + `PYTHONUNBUFFERED=1`). Without that the bar would sit at zero and jump to full at the end.
* the counters take the importer's closing summary line («12 imported, 3 already in the library
  (skipped), 1 failed») as the truth, so a book that fails half-way is not counted as written.

**Afterwards.** The screen says «انتهى: أُضيف 12، تُجوهل 3، فشل 0» and the log keeps the failures.
Scan the same folder again and the imported books come back as duplicates — that is the check that
it worked, and the reason the state file exists.

**Safety.** Close the Shamela before the import: it writes the books' text into the Lucene index,
which the Shamela must not hold open. The importer backs `master.db` up itself to
`database/master.db.bak-<timestamp>`; the editor deliberately does not take a second copy, so a
3 000-book import does not leave two 300 MB databases behind.

**What it needs** is exactly what a `.bok` import needs: `access_parser` in the venv beside the
library, `bok2shamela.py` in the tool folder, and java 21 for the index. The screen names whichever
piece is missing (and `./run.sh --selftest` checks the scan, the command it builds, the progress
parser and the translations without touching your data).

**From the terminal** (same work, one book list at a time):

```bash
python3 tools/olddb.py scan --old ~/old-shamela --app-home ~/shamela \
        --importer ~/shamela-v2.9.6/tools          # the preview, as JSON, writes nothing
python3 ~/shamela-v2.9.6/tools/bok2shamela.py oldimport --old ~/old-shamela \
        --app-home ~/shamela --bkid 1,5,100-120 --on-duplicate import --keep-editions
```

## What 4.10.1 changed, and why (three faults you found)

**The language button did nothing.** «English» / «العربية» wrote `shamela-editor-lang` and
stopped; the labels were only repainted by `boot()` at load time. The click now calls `relang()`,
which repaints in place: `document.documentElement.dir` (RTL ↔ LTR), the body class, every
`[data-i18n]` label, the three placeholders, the window title, the counters, the categories, the
books table when one is loaded, the old-library table when one is scanned, and the buyers of
whichever tab you are on (authors / order / health / backups). No reload, so nothing on the
screen is lost; if a repaint ever throws, it falls back to a reload rather than leaving a
half-translated window.

**Nothing scrolled in a maximised window.** The shell is `height: calc(100vh - topbar)` and
`main { overflow: hidden }` — the three library panes scroll themselves, which is right for the
library, but every other tab (import, authors, order, old library, health, backups) was a plain
`<section>` inside that clipped box with `overflow: visible`. Anything taller than the window was
unreachable; making the window smaller only moved the clip, so which is why it looked like
scrolling worked only when un-maximised. Fix: `.tabpane:not(.paneview)` is now `flex: 1`, a
scrollable column, with the same 14 px gutter as the library view, and the `h2.page` is pinned
(`position: sticky`) so the tab's title stays visible while the contents scroll under it.

**The duplicates were decided by the catalogue.** `bok2shamela.load_catalogue_names(master)` is
one row per book in `master.db` — a *name*, and nothing about whether that book is really in the
library. So 4.10 could say «you already have it» for a book whose only trace was a catalogue row,
and — worse — it compared the old title against those names alone, so a different author or a
different printing could be swallowed as a duplicate.

4.10.1 changes three things in `tools/olddb.py`:

1. **The reference is the library's books.** The editor sends the ids that really have text —
   the structure files `database/book/NNN/<id>.db`, united with the catalogue's own
   `major_ondisk>0` rows (union, because a book is only «not here» when both signals agree). The
   count is printed on the screen: «المقارنة بكتب مكتبتك التي لها نص (22 كتابًا، ملفات البنية
   وإشارة الفهرس)».
2. **The evidence is the book's own record.** The author is the catalogue row's `auth` (falling
   back to `special.mdb`), and the printing is `edition_from_title(name) |
   edition_from_betaka(betaka)` — exactly the two fields `cmd_oldimport` compares with. A match
   now carries its author and printing to the screen.
3. **A bare catalogue row is its own group.** `dup_notext` — «في فهرسك بلا نص — سيُتجاهل», in
   red — instead of «مكرر — في مكتبتك». Ticking such a row (or the switch «المسجّل في الفهرس بلا
   نص: أضفه للتحديد») makes the editor pass `--on-duplicate import`, because the importer decides
   by name alone and would otherwise skip it. That flag also applies to the other ticked books, so
   it is only ever sent for what you deliberately ticked.

Each duplicate row now reads, for example:

```
النبأ العظيم      عندك: #5722 النبأ العظيم — عبد الله بن مسلم · النسخة نفسها عندك بنصها
تفسير ابن كثير   عندك: #6387 تفسير ابن كثير — ابن كثير · طبعة أخرى عندك بنصها
الرسالة للشافعي   عندك: #999999 الرسالة للشافعي — الشافعي · عندك سطره في الفهرس فقط، بلا نص
```

and the same information is what the importer will act on, so the screen and the run agree.

The selftest grew two checks for this: the importer command now has to carry
`--on-duplicate import` when a «row without text» is ticked, and a stand-in run proves a bare
catalogue row lands in its own group rather than in «you already have it».

## «مكرر» = in the library (4.10.2)

4.10.1 introduced a third group for books whose name a catalogue row carried but whose text the
library does not have — and left them inside the «مكرر» tab, because the name matched. That was
still the wrong answer: a row is not a book.

The rule is now one sentence: **a book is a duplicate only when you have its text.**

| what the library holds | where the old book appears |
| --- | --- |
| the book, with its text (same printing, same author) | «مكرر» — skipped by default |
| the book, with its text, another printing | «مكرر» — skipped unless you switch «الطبعات الأخرى» on |
| a book an earlier import already took (`old-import-state.json`) | «مكرر» |
| **only a catalogue row with that name — no text** | **«سيُضاف»**, ticked, with the note «جديد — وعندك سطره في الفهرس بلا نص» |
| nothing | «سيُضاف» |

So the duplicate count is now an honest answer to «what do I already have?», and the books that
matter most — the ones the library lists but cannot show — are in the list that gets imported.

Two supporting details:

* the chip «جديد رغم سطر في الفهرس» counts the new books in that state, so you can see how many
  empty rows your catalogue is carrying (in the sample library it was 3 of 20);
* the editor sends `--on-duplicate import` whenever one of those ticked books is in the run,
  because `oldimport` decides by name alone and would otherwise skip it. Nothing you tick is
  dropped silently; the switch that used to ask the question («المسجّل في الفهرس بلا نص: أضفه
  للتحديد») is gone with the question.

## Moving books from another library (4.11)

The rail has a sixth working tab: «النقل» / **Transfer**. It moves chosen books from another
**new** (v4) Shamela library into this one. It is the one direction the importer never covered:
`.bok` and the old 3.64 library come *in*, `merge` works *inside* one library, and nothing moved
books between two v4 libraries until now.

**How to use it.** Give the folder of the other library (the one holding `database/master.db`),
press «افحص المكتبة» / Scan, tick the books in «سيُنقل», press «انقل المحدد إلى هذه المكتبة».
The source is only read — it can stay open, and nothing in it changes. **This** library must be
closed while the books are written, because their text goes into its search index.

**Why it is a real copy, not a file copy.** A book is three things in the v4 layout:

| piece | where | what happens |
| --- | --- | --- |
| catalogue row | `database/master.db` → `book` (+ `author_book`) | a new row under a free id ≥ 900001 |
| structure file | `database/book/NNN/<id>.db` | written for the new id (pages + title tree) |
| the text | `database/store/` Lucene docs: `book`, `page`, `title`, `s_book` | exported from the source index and added to this one |

`s_book` is the document the reader looks up before opening a tab — without it a book is listed
and never opens, which is what a naive `master.db` copy produces. Every piece is written through
the importer's own functions (`export_book`, `write_structure`, `ShamelaIndex add`,
`index_book_meta`, `insert_catalogue`), so a moved book behaves exactly like an installed one: the
title tree, footnotes and comments pass through byte-for-byte because the payload keeps the text
in base64.

**What it asks you.** Two things only: whether to keep the source's hidden flag, and whether to put
every moved book in one category of this library — by default each book keeps its own category
name, matched **by name** here and created only if this library does not have it. Authors are
matched the same way: the same name is the same author, a new name creates one.

**The duplicate rule is 4.10.2's, unchanged.** «مكرر» means «this library has the book — with its
text». A catalogue row that carries the name is not a book, so those books appear in «سيُنقل» and
are written. Title, author and printing are compared the way the importer compares them, so a
different author or a different printing is never swallowed as a duplicate. Ticking a duplicate
moves it anyway, as a second copy.

**Progress.** The Move button starts `tools/transfer.py` in the background; the bar is driven by
its own `[n/N]` lines, one per book, and the log shows the same lines the command line would:

```
[3/7] book 14 -> 900034  تحفة الطالب في المسائل الغريبة
    19 pages, 12 titles, author «ابن كثير» (108), category «الحديث» (5)
7 transferred, 0 failed
```

One `master.db` backup is taken before the first book, not one per book.

**Limits, stated plainly.**

* the book card (بطاقة الكتاب) is **not** carried over — it is left empty and you write it in the
  card panel; the text, the titles, the footnotes and the comments do come across;
* a book whose text is not in the source index cannot be moved — it is listed as «بلا نص في
  المصدر» rather than failing at the last moment;
* a moved book gets a new id, so anything that remembered the old one does not follow;
* allow 1–3 seconds per book.

**From the terminal** (same code, useful for a whole shelf):

```bash
python3 tools/transfer.py scan --from /media/other-shamela --app-home ~/shamela \
        --importer ~/shamela-v2.9.6/tools            # what would be moved, as JSON
python3 tools/transfer.py run  --from /media/other-shamela --app-home ~/shamela \
        --importer ~/shamela-v2.9.6/tools --ids 14,15,21-25 [--category 39] [--keep-hidden]
```

The selftest now moves a real book: it exports a book out of this library's index and writes it
into the throw-away copy, then reads the text back out of the copy's own index — so the whole
chain is verified on every `--selftest`, without making a second copy of a big library.

## When the old catalogue will not be read (4.11.1)

The scan used to be able to stop on this, and this alone:

```
ERROR old scan failed: 'NoneType' object is not subscriptable
```

That sentence comes from `access_parser`, the wheel that reads Access files, and it does not
say which table or column caused it. The editor now does four things about it.

1. **Retry with a clean reader.** `OldLibrary.catalogue()` reads `0bok`; if that throws, the
   scan builds a fresh `OldLibrary` and tries once more. `access_parser` keeps state between
   calls, and the second attempt on a clean object frequently succeeds where the first did not.
2. **Find the id column by another name.** Catalogues in the wild call it `bkid`, `bokid`,
   `BookID`, `book_id` or plain `id`. The first one present is used, instead of the scan
   falling over on `t["bkid"]`.
3. **Never die on one row.** A row whose title cannot be decoded, or whose comparison with
   the library throws, is skipped and counted — the screen shows «تُخطّي N صفًّا تعذّرت
   قراءته» with the first few reasons, and the other 7 000 rows still get classified.
4. **Say where 0bok actually is.** If the table truly cannot be read, the message names the
   file, lists every table inside it with its row count and whether it parsed, and then
   checks the other `.mdb` files in that `Files/` folder for a `0bok` table — very often the
   catalogue is in `shamela.mdb`, or a copy left behind, and main.mdb is the wrong file:

```
the catalogue table 0bok could not be read: TypeError: 'NoneType' object is not subscriptable.
main.mdb holds 3 table(s): 0bok: UNREADABLE (…); 0cat: UNREADABLE (…); MSysObjects: …
— but these file(s) beside it DO hold a 0bok table: shamela-backup.mdb; point the editor at
the folder that has the catalogue it should read, or rename that file to main.mdb
```

The full traceback is written to `editor.log` (the editor runs the scan with `--debug`), and
the reason stays on the screen in red with the traceback beneath it, so it can be copied
rather than lost when a toast fades.

If it still fails, the line in `editor.log` beginning `old scan failed:` is now the thing to
send: it carries the table list and the traceback of the failing call.

## The real cause of «NoneType is not subscriptable» (4.11.2)

A log from a real library settled it:

```
main.mdb holds 3 table(s): MSysObjects (22 rows): …; 0bok: UNREADABLE (TypeError: 'NoneType'
object is not subscriptable); 0cat (115 rows): id, catord, Lvl, name
```

`0cat` and `MSysObjects` parse; `0bok` does not — and `0bok` is the **only one of the three
that declares an index**. That is the signature of a bug in `access_parser`, not in the editor.
In `AccessTable._get_table_columns` the wheel builds the primary keys like this:

```python
primary_keys = [
    column_dict[col.col_id].col_name_str
    for idx in table_header.all_indexes
    for col in table_header.real_index_2[idx.idx_col_num].unk_struct
    if idx.idx_type == 1 and col.col_id ^ 0xFFFF
]
```

and `parse_table_data()` returns `real_index_2 = None` whenever it read no index entries at
all. Subscripting that `None` is precisely `TypeError: 'NoneType' object is not subscriptable`.
Tables without an index never reach that line, which is why only the catalogue failed.

**The repair.** A catalogue does not need primary keys, so when there is no index data the two
index lists are emptied and the table parses normally. Nothing else is touched: the column
definitions, the record decoding and the memo/ole handling remain the wheel's own code.

It is applied on **both** paths:

* the scan (`tools/olddb.py`) — `patch_access_parser()` runs before any `AccessParser` is built;
* the import — the editor now starts `tools/import_boot.py <tools-folder> oldimport …`, which
  applies the same repair and then runs `bok2shamela.py` with the arguments untouched. Without
  that, a scan could succeed and «add» still die on 0bok.

The repair is one function, ~20 lines, and it changes no byte of the library: the reader is
read-only, and the writing half of the import is unchanged.

**Verified here** against the real wheel: a reader made to return `real_index_2 = None` with a
declared index reproduces `'NoneType' object is not subscriptable` exactly, and with the repair
the primary-key walk returns `[]` instead of raising, while an untouched `.mdb` still parses
table-for-table. The launcher was checked to pass a Windows path like
`--old "D:\old shamela"` through unchanged and to report the repair as applied.

If your catalogue still refuses after 4.11.2, send the `old scan failed:` line — but the
message will now be about a *different* failing piece, because this one is closed.

## The memo page: what really broke 0bok (4.11.3)

4.11.2 blamed the index (`real_index_2`). That was a real bug in the wheel, but **not this one** —
the second log from the same machine was byte-identical, so the guess was wrong and the repair
never touched the failing line. The failing line is in the memo fields.

Long text in an Access file (`bk`, `betaka` — the title and the book card) does not live in the
row. The row holds a pointer to a *memo page*, and `access_parser` follows it like this:

```python
rec_data = self._get_overflow_record(parsed_memo.record_pointer)
next_page = struct.unpack("I", rec_data[:4])[0]      # ← rec_data is None
```

`_get_overflow_record` returns `None` when that page is not in the file — it even logs «Could not
find overflow record data page» — and then `rec_data[:4]` raises exactly
`TypeError: 'NoneType' object is not subscriptable`. It happens at the **first** row whose long
text sits on a page that is gone, and it takes the whole table with it. That explains the shape of
your log precisely:

| table | long text cells? | reads? |
| --- | --- | --- |
| `0cat` (115 rows: id, catord, Lvl, name) | no | yes |
| `MSysObjects` (22 rows: Id, ParentId, Type …) | no | yes |
| `0bok` (bkid, bk, cat, authno, auth, betaka …) | **yes — bk and betaka** | **no** |

**The repair (4.11.3).** A memo cell whose page is missing now reads as an empty value: the row
keeps its bkid, its title falls back to what the row can still give, and the remaining 7 362 rows
parse normally. Under it sits a per-row guard, so no single bad row can take the table down. Both
counters are reported (`access_swallowed`) so you can see how many cells had to be given up on.

The 4.11.2 index repair stays — it is a genuine bug in the same function, just not the one that
stopped you.

**And if anything still fails**, the editor now writes the child's **entire** output to
`old-scan-traceback.txt` beside `editor.log`, names that file in the log, and the message itself
says which stage failed — the table **HEADER** (column definitions) or the **ROWS** — so the next
report is decisive rather than a guess.

**Verified here:** the memo path reproduces your message exactly (`_parse_memo` with an LVAL‑2
cell whose page is missing raises `'NoneType' object is not subscriptable`), and with the repair
the same call returns an empty value while a real `.mdb` still parses table-for-table
(`MSysObjects` 106 rows, `Customers` 91, `Order Details` 2155 …). Not verified: your own
`main.mdb`, which I do not have.

## The import: rows with no book id (4.11.4)

4.11.3 got the scan through; the import then died one step later, on this line of the importer:

```python
rows = [r for r in lib.catalogue() if int(r["bkid"]) in files]
TypeError: int() argument must be a string ... not 'NoneType'
```

`0bok` genuinely contains rows whose `bkid` cell is empty — the row's null bitmap says «no value».
A row with no `bkid` can never be matched to a `Book` file, so the repair drops exactly those rows,
once, and prints how many:

```
note: N row(s) of 0bok have no book id and cannot be imported — skipped
note: N empty row(s) of 0bok skipped
```

Everything else is imported as before. Nothing is guessed and no id is invented.

**The row-alignment fix, which matters more than it sounds.** `_parse_row` appends value by value,
and it can stop halfway without raising — `_parse_fixed_length_data` simply `return`s when a column
offset runs past the end of the record. When that happens the earlier columns keep the value and
the later ones do not, so every following row is read one value out of step: `bkid` row *i* would
pair with `bk` row *i−1*, and a book would be imported under another book's title. 4.11.4 pads each
row to the width of the table immediately after reading it, so that cannot happen.

**Quieter logs.** The wheel prints one line per bad record — on a 7 000-book file that is hundreds
of lines of «Error while parsing MSysObjects table chunk» and «Could not find overflow record data
page», burying whatever actually failed. Those messages are now counted instead of printed; real
errors still reach the log. The counts are in the scan JSON under `access_swallowed`.

**Verified here:** a half-written row now pads to `None` and later rows stay in step
(`bkid [1,2,3,4]` ↔ `bk ['title 1', None, 'title 3', 'title 4']`); a table holding a null `bkid`,
a non-numeric `bkid` and a blank row keeps only the usable rows and reports the counts; the noise
filter keeps real errors and drops the four chatter messages; a real `.mdb` still parses unchanged
(106 / 91 / 830 rows). Your own `main.mdb` is not available here, so the first real test is yours.

## «no 'book' table» — the book file itself (4.11.5)

The old import reads `Books\<n>\<bkid>.mdb` and expects three tables: `book` (the pages),
`page`, and `title`. Your log said the file has no `book` table, for both books:

```
[1/2] bkid 3: SKIPPED — no 'book' table (not an old Shamela book file)
```

That verdict can be wrong for a harmless reason and right for a bad one, so 4.11.5 covers both.

**Names are now case-insensitive.** `book` finds `Book`, `BOOK`, `bOoK` — in the catalogue and
in `parse_table`. Shamela 1440 was not written by the same tool as Shamela 3.x, and Access does
not care about the case of a table name; the reader did. If that was the whole trouble, the books
now import and nothing else changed.

**If the table is genuinely absent, the log now shows the file.** When a `.mdb` in the old library
holds none of the tables an old Shamela file should (`0bok`, `0cat`, `Auth`, `book`, `page`,
`title`), the run prints one block about it:

```
note: 2.mdb: 148480 bytes, Jet 4 (Access 2000+)
      tables inside: MSysObjects, Sheet1, …
```

or, when the file opens but its table list cannot be read at all — which is what a half-written or
damaged file looks like:

```
note: 2.mdb: 148480 bytes, Jet 3 (Access 95/97)
      tables inside: none — the file opens, but its list of tables cannot be read
```

The signature check distinguishes Jet 3, Jet 4, SQLite, a zip and an unknown header, so a file that
is not an Access database at all is named as such instead of being called "not an old Shamela book".

**One file, asked directly.** Without importing anything:

```
python tools\olddb.py probe-book --file "D:\---- mpya\محرر الشاملة\Shamela_1440\Books\1\2.mdb"
```

It prints size, signature, every table with its row and column counts, and whether `book`, `page`
and `title` are present. That output — or the file itself — settles the question in one step.

**Verified here:** a `.mdb` whose catalogue says `Book`/`Page` is read by a request for `book`/`page`
(the name resolves to the stored spelling); a catalogue spelled `customers` answers `CUSTOMERS` and
parses 91 rows; a real Jet 3 file still reads unchanged; a new-format `.bok` (tables `Main`, `b…`)
is **not** flagged as suspicious, because it is not an old book file by design. Your
`Shamela_1440\Books` files are not available here, so the first real test remains yours.

## What your book files actually look like (4.11.6)

Two book files from your own `Books` folder were opened here:

| file | size | kind | tables | result |
| --- | --- | --- | --- | --- |
| `40630.mdb` | 69 632 B | Jet 3 | `MSysObjects`, `book`, `title` | `book` holds **0 pages** — the shell of a book with no text |
| `40230.mdb` | 876 544 B | Jet 3 | `MSysObjects`, `book` (316 rows), `title` (239 rows) | reads perfectly |

So the file format is the ordinary old one and `access_parser` reads it — `no 'book' table` is
therefore not about the format in general. In 4.11.6 the log names the reason for **your** files:

- a `.mdb` inside a `Books` folder with **no** `book` table is described: size, Jet 3 or Jet 4,
  and every table it does contain;
- a book whose `book` table exists but is **empty** is named as such —
  `its 'book' table is EMPTY (0 pages) — this file holds no text, only the shell of a book`.

The Jet version is now read from the engine byte at offset `0x14`, so Jet 3 and Jet 4 are no
longer both reported as Jet 3.

**Verified here:** 40230.mdb parses silently (316 pages); 40630.mdb produces the EMPTY note;
a file with no `book` table placed in a `Books` folder is described with its table list; the same
file outside a `Books` folder stays silent.

## 4.11.7 — my mistake, and two repairs for the 636 MB book

**The mistake.** Adding `probe-book` in 4.11.5 dropped the `--old` option from `olddb.py`, while the
editor kept passing it. Every scan since then died before reading anything:
`error: unrecognized arguments: --old …`. It is back, and the release was checked by running the
editor's own command line (scan → reaches the old library, fails only with a clear message about a
missing `0bok`), not merely by compiling the file.

**Repair 1 — a hidden table is not a missing table.** The wheel's catalogue drops any table whose
`Flags` match a system-table mask. A file written by another tool can mark an ordinary table that
way; `book` then never reaches the catalogue, and the importer reports «no 'book' table» about a
file that holds it. Names the file itself lists are now added back when they point at a real table
page (system tables stay out).

**Repair 2 — probe-book says much more.** For one file it now prints Jet version, page size, page
count, the tables it can parse, and the **raw catalogue**: every name with its type and flags, with
`<-- what the importer wants` beside `book` if it exists:

```
python tools\olddb.py probe-book --file "D:\---- mpya\محرر الشاملة\Shamela_1440\Books\2\2.mdb"
```

**Verified here:** the scan command line parses and runs; `2.mdb` (755 KB) probes as a normal book —
`book` 340 rows, `title` 24; Jet 4 files are read (version 4, page 4096); a system-only file stays
silent; nothing new is reported for healthy files.

## 4.11.8 — the 636 MB files: `b<bkid>` is the book

Your log named it:

```
note: 2.mdb: 635998208 bytes, Jet 3 (Access 95/97)
      tables inside: MSysObjects, b1009, b10184, b1044, b1046, b10463, …
```

Those are not old Shamela book files, and they are not damaged. They use the **newer layout**: one
table per book, `b<bkid>` for the pages and `t<bkid>` for the headings — the same idea as the
`.bok` files of the new Shamela (`Main`, `b2632`, `t2632`, …), only without a `Main` table because
the catalogue lives in `main.mdb`.

So when a file is named `<bkid>.mdb` (`2.mdb`, `3.mdb`) and holds no `book` table, the reader now
serves `b<bkid>` under the name `book` and `t<bkid>` under `title` — the exact shape the importer
asks for:

| importer wants | served from | columns |
| --- | --- | --- |
| `book` (the pages) | `b<bkid>` | `id`, `part`, `page`, `nass` |
| `title` (headings) | `t<bkid>` | `id`, `lvl`, `sub`, `tit` |

Nothing is invented: if there is no `b<bkid>` in the file, no alias is made, and the log says what
the file does hold — `it holds the pages of N book(s), ids a–b; 'b2' is NOT there`.

Ask one file directly, without importing:

```
python tools\olddb.py probe-book --file "D:\---- mpya\محرر الشاملة\Shamela_1440\Books\2\2.mdb" --bkid 2
```

**Verified here:** a real new-layout file renamed to `2632.mdb` is read as a book — `book` 5 pages
(`id`, `part`, `page`, `nass`), `title` 1 row — with `b2632`/`t2632` untouched in the file; ordinary
old books (`book` 316 / 340 rows) are unaffected; a file with neither `book` nor `b<bkid>` is
described and not guessed at.


IMPORTANT BEFORE WIPING: close Shamela and copy the entire connected library to a separate location.
The master.db backup contains catalogue data only: it cannot restore deleted book files or search indexes.
The wipe targets the connected library; a source is not protected if it is the same folder.
The author index store/author is not cleared in this release and may still show old names.
The wipe is refused if backups are disabled; failures to clear files are reported as warnings.

## 4.11.13 — the author's card, in the app's own index

The last piece of «his name is added and he is not there». Two files decide whether an author
appears in the Shamela's author browser, and the importer only ever wrote the first:

| where | what | who writes it |
|---|---|---|
| `database/master.db`, table `author` | the row: `author_id`, `author_name`, `death_number`, `death_text`, `alpha` | `bok2shamela.py` (row, `alpha` NULL) and the editor's repair (`alpha`) |
| `database/store/author/` | a Lucene 10.4 index, one document per author — **this is what the browser reads** | the app itself; nobody else, until 4.11.13 |

### The document, field by field

Read out of a real library with `ShamelaIndex fields <store/author>` (3 190 docs, 1 segment):

```
id           DOCS, stored                    the author id, as a single term
body_store   index=NONE, stored              the card: name, dates, biography
body         DOCS_AND_FREQS_AND_POSITIONS    the same card, analysed (searchable)
m_body       DOCS_AND_FREQS_AND_POSITIONS    morphological mirror (ArabicAnalyzer)
n_body       DOCS_AND_FREQS_AND_POSITIONS    whitespace mirror
author_id    numeric DocValues
date         numeric DocValues               the death year
```

and the card text, exactly as the app writes it:

```
الواحدي (٠٠٠ - ٤٦٨ هـ) ( ٠٠٠ - ١٠٧٦ م)\r\rعليّ بن أحمد بن محمد بن عليّ … \rأصله من ساوه…
ابن حَزْم (٣٨٤ - ٤٥٦ هـ = ٩٩٤ - ١٠٦٤ م)\r\rعلي بن أحمد بن سعيد بن حزم الظاهري…
```

Digits are Arabic-Indic (`٠١٢٣٤٥٦٧٨٩`), an unknown birth year is `٠٠٠`, the Gregorian year is the
app's own approximation `G = H + 622 − H/33`, and the biography follows `\r\r`. A death of
`99999` (the importer's "unknown" sentinel) is written as no date at all rather than a card
dated year 106 000.

### The tool and the code

`tools/AuthorDoc.java` (shipped as a compiled `AuthorDoc.class` beside it, so nothing has to be
built on the user's machine) has three modes:

```
AuthorDoc add     <store/author> <payload.tsv>   # id \t base64(card) \t author_id \t death
AuthorDoc missing <store/author> <ids.txt>       # DOCS n / MISSING n id,id,…
AuthorDoc find    <store/author> <words.txt>     # read-back proof: HITS n + the cards found
```

`add` uses `IndexWriter.updateDocument(new Term("id", id), doc)`, so it is idempotent: a second
run rewrites the same card instead of adding a second one. Everything Arabic travels in a
**UTF-8 file**, never on the command line — a Windows console turned «الواحدي» into `?` and the
search found nothing at all, which is the kind of bug that looks like a broken index.

In `shamela_editor.py`:

```
authors_index_sync(dry=False)   → {ok, docs, authors, missing, added, docs_after,
                                   missing_after, backup, index, sample, detail}
author_cards(rows)              → the card text (digits + \r\r layout + Gregorian year)
authors_repair(...)             → fills alpha, then calls authors_index_sync() and returns its
                                  answer under "index"
POST /api/authors/index-sync    {dry: true|false}
```

`authors_index_sync` refuses, with a sentence rather than a stack trace, when the app holds the
lock (`reason: "index_locked"`: `LockObtainFailedException: Lock held by another program …
write.lock`), when java 21 is missing (`index_ready()`), and when `AuthorDoc.class` was left
behind by a partial unzip. It copies the index folder to
`<library>/cache/author-index-YYYY-MM-DD-HHMM/` first (keeping the last three), and it never
deletes a Lucene document. The classpath is the editor's own `tools/` first, then the importer's
(every `*.jar`), because `AuthorDoc` reuses `ShamelaIndex.analyzer()` — the app's own
`CustomAnalyzer(letter)` + `ArabicAnalyzer(m_*)` + whitespace `n_*` — so a name added here is
tokenized exactly like the library's own names.

One trap worth writing down, because it silently lost a card: java's stdout and stderr were
concatenated before parsing, the Lucene startup warning (stderr) landed on the end of
`MISSING 2 3193,3194`, and the parse kept only `3193` — one author written, one dropped, no
error anywhere. Parsing now reads `stdout` alone, with a regex (`_parse_index_report`).

### What it does not do

* it does not delete an author from the index when the row is deleted from master.db;
* it does not rebuild or merge segments — if the index is ever damaged the Shamela rebuilds it;
* it does not touch master.db at all (the alpha repair does that, and takes its own backup).

## 4.11.12 — the seven requests

### 1. A new author, and the number the app sorts authors by

`author.alpha` is not decoration: the Shamela orders its author browser by it, and in a real
library the numbers climb with the name (س ≈ 358, ق ≈ 744, ي ≈ 1067, and the library's most
famous authors share the first number). `bok2shamela.pick_author()` writes a new author with
`alpha` NULL — the row exists (so the editor lists the name) but it has no position in that
order.

«القديمة» → «صيانة ما بعد الاستيراد»:

| control | what it does |
|---|---|
| «تجربة بلا كتابة» | `authors_repair(dry=True)` — the plan, no writes |
| «أصلح المؤلفين الجدد» (`neighbor`) | each NULL author takes the number of the plain-alphabetical author before it; nothing else is touched |
| «أرقام في الآخر فقط» (`append`) | NULLs get `max(alpha)+1…` |
| «ترقيم أبجدي لكل المؤلفين» (`alpha`) | every author renumbered 1..N by name — clean, but it reshuffles the «famous first» group |

`POST /api/authors/repair {dry, mode}` → `{total, missing, top_alpha, no_link, sample, …}`;
`no_link` counts authors with no `author_book` row, the other way a name can be invisible.

The remaining caveat, stated in the README too: the app keeps its own author index and the
shipped importer does not write it. If a repaired author is still absent after closing and
reopening the app, that index is the next place to look.

### 2. The source library's order

`olddb.scan()` now returns `cat_order`: every category of the source in *its* order — `catord`
when `0cat` has it, the row order of the table otherwise — with `{old_id, name, order, books}`.
The screen sorts by it (selector: source / most books / alphabetical, remembered in
`localStorage`), and `import_boot.py` creates the missing categories in that order *before* the
importer runs, so `category_order` matches the library he is importing from. `--no-new-categories`
and `--category <id>` are respected (nothing is pre-created then). Books inside a category were
already emitted in catalogue order and stay that way.

Note for the record: inside the app, a category's books are ordered by
`book_date, author.alpha, book.alpha, book_id`, so book order in the app is the app's own; the
«الترتيب» tab is the only lever there, with its documented `book_date` side effect.

### 3. The report of every run

`<library>/logs/<kind>-YYYY-MM-DD-HHMM.log`, one file per run, streamed while the importer runs
(not built from the 400-line screen buffer) and closed with a summary plus the failed and
skipped lines. `GET /api/olddb/reports`, `GET /api/olddb/report?name=…` (basename only, `.log`
only), and the button «تقرير هذه العملية» in the import box.

### 4. The wipe

`POST /api/library/nuke {confirm:"حذف"|"delete", keep_category}` — backup first, then
`DELETE` from `coauthor_book`, `author_book`, `book`, `author`, `category`, `VACUUM`, then the
structure folder `database/book` and the four Lucene folders under `database/store` are emptied
and recreated (the app needs them to exist). One optional empty category is created. A report
goes to `logs/nuke-*.log`. The old Shamela folder is never touched. 4.11.14: the same action
is also reachable from the library tab («مكتبة جديدة من الصفر…» under the category tools),
through a dialog that shares the one implementation (`libraryNuke(prefix)` in `ui/app.js`).

### 5. Named profiles

`<library>/cache/profiles/<name>.json` = `{name, path, at, signature, result}`.
`GET /api/olddb/profiles`, `GET /api/olddb/profile?name=…`,
`POST /api/olddb/profile {action: save|load|delete, …}`. Loading also writes the answer into the
per-folder cache, and reports `stale: true` when the signature no longer matches (loading is
still allowed — he decides).

### 6. Parallel volumes

`olddb.volume_index()` reads the volumes through a `ThreadPoolExecutor`, default
`min(4, cpu_count)`, `SHAMELA_VOLUME_WORKERS` overrides it, order of the merged index unchanged.
Measured on four simulated 640 MB volumes: 1.40 s → 0.35 s, identical index. The import *loop*
stays inside `bok2shamela.py`, which is shipped as-is.

### 7. The reorder crash

`ui/app.js` filtered the payload to finite ids (the «كل الكتب» row has `data-id="all"`, and
`Number('all')` is NaN → `null` in JSON); `category_save` skips anything that is not an existing
category id and refuses an empty list with a sentence instead of writing nothing. Verified with
the old payload `[null,2,1,3]` → saved `[2,1,3]`, and with `[null,"all"]` → a clear error.

## 4.11.11 — the scan is kept, and both import screens work by category

### The saved scan

The scan of an old library is expensive (it compares every old title with every book you own, and
now reads the headers of every 640 MB volume once). It is no longer repeated on every visit.

- open «القديمة» with a library already in the box and the saved answer is drawn immediately, with
  the line «من الفهرس المحفوظ — آخر فحص: …» under the path;
- the button «افحص المجلد» uses the saved answer while it is valid, and scans when it is not;
- «إعادة الفحص» is the manual override: it always reads the library again;
- validity is decided by a fingerprint, not by a date on one file:

  | part of the fingerprint | why |
  |---|---|
  | `Files/main.mdb`, `Files/special.mdb`, `بيانات الكتب في هذا الإصدار` (size + mtime) | the catalogue itself |
  | number of `.mdb` files under `Books/`, their total bytes, the folder count | a book added, removed or replaced |
  | `database/master.db` of *this* library (size + mtime) | you imported, renamed or deleted a book — «already have it» has changed |
  | a format number | a new editor version answers a different shape of question |

- the answer is written to `<app-home>/cache/old-scan-<key>.json` (key = the library path). Deleting
  the folder costs one scan and nothing else. A run with `--limit` is never cached (different answer).
- the same code serves the GUI and the CLI: the cache lives in the editor, not in `olddb.py`, so a
  `python tools/olddb.py scan …` run stays a real scan.

**Verified here:** a first scan of the test library writes the file and reports `cached_at`; the next
visit returns the same answer through `/api/olddb/scan` with `cached: true` and the screen shows
«من الفهرس المحفوظ»; touching `Files/main.mdb` (or `database/master.db`) makes the very next visit a
miss, i.e. it scans again; the two buttons send `{"path": …}` and `{"path": …, "force": true}`.

### Categories on both import screens («القديمة» and «النقل»)

The two screens now have the same shape as the library screen: a column of categories on the right,
the books of the chosen category on the left.

- clicking a category filters the books; the three tabs (سيُضاف / مكرر / بلا نص) then count that
  category only, and the header of the column says which category you are looking at;
- the checkbox beside a category ticks every book of it that can be imported — the same selection
  «ابدأ الاستيراد» / «انقل المحدد» sends, so one category is: click it, tick it, press the button;
- «كل الأقسام» carries the same checkbox for everything, and shows `pickable / all`;
- a category whose books all lack text is shown with `0` and a disabled box (nothing to import);
- books with no category get their own «بلا قسم» row instead of hiding among the rest;
- a search box filters the category list itself (useful at 700 categories);
- the layout folds to one column under 900 px, categories first.

**Verified here** (DOM test against the real `app.js`): categories render as
`كل الأقسام [3 / 5] · تفسير [2] · عقيدة [1] · فقه [0] (no text)`; picking تفسير leaves only its
books and the tabs read `سيُضاف (1) | مكرر (1) | بلا نص (1)`; ticking its box selects exactly its
importable books; «بلا قسم» shows only the uncategorised book; the same checks pass on the transfer
screen (`كل الأقسام [3 / 3] · أدب [2] · تاريخ [1]`).

## 4.11.10 — the scan that «stuck»: volumes read page by page

Your listing answered the question. `Books/1/1.mdb` is 632 416 256 bytes, `2.mdb` 635 998 208,
`3.mdb` 660 527 104 — one 640 MB file per folder, and 26 of them. Those are **volumes**: hundreds of
books inside one `.mdb`, with each book's pages in `b<bkid>`.

Until 4.11.9 the reader opened such a file **whole**:

```
access_parser.read_db_file(path):   with open(path, "rb") as f: return f.read()   # 640 MB
categorize_pages(db_data, page_size): pages = {i: db_data[i:i+2048] for i in …}   # a copy of every page
```

640 MB of file became several GB of memory, the machine started swapping, and the scan looked frozen.
Reproduced here on a 640 MB file: the process was killed by the system (exit 137) within two seconds —
no error, just death.

**4.11.10 never reads a volume whole.** The new `tools/oldvol.py`:

- memory-maps nothing and copies nothing: it reads the **two header bytes of every page** in 1 MB
  blocks — 0.17 s and 26 MB of memory for 640 MB (measured);
- from the page headers it learns which pages are table definitions and which table each data page
  belongs to — `_tables_with_data` in effect, built without touching page bodies;
- the catalogue (`MSysObjects`) is parsed from its own few pages, so `b<bkid>` names are known;
- a book's pages are read when that book is asked for, through a 256-page cache, then dropped;
- the two maps are pickled in the temp folder (`shamela-editor-volpage-*.pickle`), so the next book
  from the same volume opens in 0.05 s instead of re-reading 640 MB — importing 300 books does not
  mean 300 full reads;
- `olddb.volume_index()` builds `{bkid: volume}` and caches it (`shamela-editor-volumes-*.json`).

**The books inside volumes are now real books in the scan:** their ids are added to the list, a book
counts as *having text* only when `b<bkid>` really exists, and at import time each one is served from
its volume as `<bkid>.mdb` — the importer's own `read_old_book()` path, unchanged, reading `book` and
`title` as always.

**Verified here:** a 640 MB volume indexes in 0.17 s at 26 MB; `AccessParser("<volume>")` now returns
its catalogue (16 tables) instead of dying; the book inside it reads 5 pages `id/part/page/nass` and
1 heading; the importer's `read_old_book()` on the virtual `2632.mdb` returns the Arabic text
(`النزال النزال يا أبطال الصومال …`); a scan over that library lists both the volume book and an
ordinary book, 0.37 s, 28 MB; and the fast reader's output is **identical** to `access_parser`'s on
both real old books (`40230.mdb` 316 rows, `2.mdb` 340 rows), column for column.

**What to do:** rescan with 4.11.10. It names each volume as it indexes it (so a slow disk reads as
work, not as a freeze):

```
note: reading 3.mdb (660 MB) …
```

and then prints

```
note: N volume file(s) hold M book(s) — indexed in a moment and imported book by book, one at a time
```

If it still stalls, send the first 30 lines — they now name the volume being indexed.

## 4.11.9 — containers, and the two books that are not in them

Your log settled it:

```
2.mdb: 589 table(s) … it holds the pages of 294 book(s), ids 12–38636; 'b2' is NOT there
3.mdb: 441 table(s) … it holds the pages of 220 book(s), ids 42–37302; 'b3' is NOT there
```

`2.mdb` and `3.mdb` are **containers**: they hold the pages of hundreds of *other* books. The books
named 2 and 3 have no pages anywhere in the library — their catalogue rows exist, the text does not.
That is now said plainly:

```
so book 2 has no pages in the old library — this file is a container of other books,
nothing to import from it
```

**And the 514 books that do live inside those containers can now be imported:**

- the scan finds container files **by size** (no single old book reaches 100 MB), reads them once,
  and caches the result in `old-containers.json` beside the app — a second scan costs nothing;
- a book counts as *having text* only when a page table for it really exists — a `b<bkid>` table
  inside a container, or an old file with a `book` table — so the list stops offering books that
  cannot be imported;
- at import time such a book is served from its container page by page, under the same duplicate
  rule as everything else («مكرر» = text already in the library).

**Verified here:** a container holding `b2632` is found and indexed; the importer's file listing
gains `2632.mdb`; opening that (non-existent) file yields the book — 5 pages `id/part/page/nass` and
1 heading `id/lvl/sub/tit`; a container opened under its own name reports «'b9' is NOT there — this
file is a container of other books»; an ordinary old book still reads 340 pages.

**What to do:** rescan once with 4.11.9 (the first scan reads the two 636 MB containers, so give it a
minute), then choose books again — the ones that have text will be marked as such.
