# Importing a whole old Shamela library into the new app

The old desktop Shamela (3.64 / 3.65, the one you have as `shamela3.64` in Drive)
kept its library in Microsoft Access databases. `oldimport` reads them and builds
a full library inside the new app: **books, their text, their titles, their
authors and their categories** — the same three pieces `install` writes for a
`.bok`, just taken from the old database instead of a single book file.

Quit the new Shamela before you start: it holds the Lucene write lock.

---

## Where the old data actually lives

| path | what it holds |
|---|---|
| `Files/main.mdb` | table `0bok` — one row per book: `bkid`, `cat`, `bk` (title), `betaka` (bibliography), `auth`, `authno` (author id), `bkord` (order)<br>table `0cat` — the categories: `id`, `name`, `catord` |
| `Files/special.mdb` | table `Auth` — the authors: `authid`, `auth` (short name), `AD` (death year), `Lng` (full name), `inf` (biography)<br>plus Quran text, matn/sharh links, rijal, diacritic tables |
| `Books/<bkid % 10>/<bkid>.mdb` | the text of **one** book: table `book` (`id`, `page`, `Hno`, `nass`, `Part`) and table `title` (`id`, `lvl`, `sub`, `tit`) |
| `Files/user.mdb` | your bookmarks, saved searches, reading history — **not** imported |

So a book's identity is `bkid`: `/Files/main.mdb` holds its description, and
`Books/<bkid % 10>/<bkid>.mdb` holds its pages. The folder name is just the last
digit of the id (`20` → `Books/0/20.mdb`, as `20 % 10 = 0`); the tool derives the
file from the id, it does not trust the folder name.

## The author ids are the same numbers

This is the part that makes the import clean: the new app grew out of the old
one, so `0bok.authno` and `master.db`'s `author.author_id` are **the same id
space**. In the sample library, `authno` 215 is البخاري in both, `26` is أبو عبيد
القاسم بن سلام, `67` is ابن باز. The importer therefore reuses the author row
that is already there instead of creating a duplicate «البخاري (2)», and only
creates a row when the id is unknown (`authno = 0`) — taking the name from
`special.mdb`, or from the «المؤلف:» line inside `betaka` as a last resort.

If a name *contradicts* the id, the tool says so and uses the name:

```
note: author id 512 is «يوسف بن عبد الرحمن» but the book says «حسن عز الدين» — using the name
```

`--by-name` skips the id shortcut and matches on names only.

---

## Four steps

```bash
cd ~/Documents/shamela          # the new app's folder

# 1. look at what the old folder holds and how it will map
python3 tools/bok2shamela.py oldscan --old ~/Downloads/shamela3.64

# 2. rehearse: full run, nothing written
python3 tools/bok2shamela.py oldimport --old ~/Downloads/shamela3.64 --limit 5 --dry-run

# 3. import for real  (resumable — rerun it as often as you like)
python3 tools/bok2shamela.py oldimport --old ~/Downloads/shamela3.64

# 4. start Shamela; check one book the way the reader does
python3 tools/bok2shamela.py installed
python3 tools/bok2shamela.py doctor --id 900001
```

`--old` accepts the install root, or its `Files/` folder, or its `Books/` folder —
the tool walks up until it finds a folder that has both.

### `oldscan` output

```
old install : /home/user/oldsrc/install
catalogue   : …/Files/main.mdb  (20 book rows)
authors     : …/Files/special.mdb  (1093 rows)
text files  : …/Books  (4 books present)

4 of 20 catalogued books have their text here
  (16 are listed in the catalogue but not downloaded)

categories in use (2):
      3 books  old 40 كلمات العلماء                     -> create
      1 books  old  4 متون الحديث                       -> 6 كتب السنة

authors: 1 books already have their author in master.db, 3 need a new author row
```

A fresh `shamela3.64` install has only the ~20 sample books — the rest of the
catalogue is downloaded by the old program from the website. `oldimport` only
imports books whose text file is actually on disk; `--missing` in `oldscan`
lists the ones that are not.

---

## `oldimport` flags

| flag | meaning |
|---|---|
| `--old PATH` | the old install (root, `Files/`, or `Books/`) — required |
| `--bkid 20` / `1,5,100-120` | import only these old book ids |
| `--limit N` | stop after N books — good for a first real test |
| `--category N` | dump everything into one category instead of mapping the old ones |
| `--no-new-categories` | never create a category; unmapped books fall back to `39 كتب عامة` |
| `--keep-auto-categories` | keep the old «- مرقم آليا» twins as separate categories (default: merge them into the plain one) |
| `--keep-page-numbers` | do not invent page numbers for books that have none |
| `--by-name` | match authors by name instead of reusing the old author id |
| `--on-duplicate skip\|import` | library already has this book: skip it (default) or add a second copy |
| `--keep-editions` | also import when the library has only *other printings* of the work |
| `--overwrite` | replace a copy this tool installed earlier (never an official book) |
| `--include-orphans` | also import `Books/*.mdb` files that have no row in `main.mdb` (titled «كتاب <bkid>») |
| `--force` | re-import books already recorded in the state file |
| `--stop-on-error` | abort on the first failure instead of skipping it |
| `--dry-run` | print the plan, write nothing |

---

## Duplicates: the copy in the new library wins

Before touching anything, `oldimport` asks the new app's catalogue whether it
already has that book — and by default **keeps what is already there and skips the
old file**, saying so:

```
[12/6353] bkid 20: SKIPPED — looks like a book already in the library as
          id 735 «صحيح البخاري - ت البغا» — البخاري (official)
```

That comparison is not just string equality, because the old file and the library
rarely spell a title the same way. It folds the title (no diacritics, no hamza
variants, no punctuation) and then accepts:

* the same folded title, and
* an **edition** of the same work — «صحيح البخاري» against the library's
  «صحيح البخاري - ت البغا», «صحيح مسلم» against «صحيح مسلم - ط التركية»,
  «تفسير ابن كثير» against «تفسير ابن كثير - ط ابن الجوزي» —
  which only counts when the author agrees or one side has no author on record.

A book that merely *mentions* another title («شرح كتاب التوحيد من صحيح البخاري»)
is not treated as a duplicate of «كتاب التوحيد»; the author test and a minimum
title length rule that out.

### Editions are a different question

The same work in another printing is **not** a duplicate — different tahqiq,
different pagination, sometimes different text. So each match is checked for
whether the library holds *this printing*:

* the old file's printing is read from its own bibliography (`betaka`) —
  the **الناشر** and **المحقق** lines — plus any «- ط …» / «- ت …» suffix in its
  title. «مع الكتاب: تعليق البغا» is deliberately ignored: that is a companion
  commentary bound with the book, not the book's own printing.
* the library entry's printing comes from its title suffix («- ط السلطانية»,
  «- ت البغا», «- ن عطاءات العلم»).
* a match counts as **the same printing** only if those word sets overlap.

For the Bukhari in your sample library that gives the right answer:

```
your file : طوق النجاة / مصورة عن السلطانية / ترقيم عبد الباقي / محقق زهير
library   : 1681 «صحيح البخاري - ط السلطانية»   <- same printing
            735 «صحيح البخاري - ت البغا»        <- another edition
            1284 «صحيح البخاري - ط التأصيل»      <- another edition
            1376 «صحيح البخاري - ن عطاءات العلم»  <- another edition
```

so the import skips it, naming 1681 — not 735. When the library holds **only
other printings**, you get a different message, with both sides spelled out:

```
[1/1] bkid 20: SKIPPED — the library has other editions of this work, not this printing
    your file : 1422ه الاولي، الباقي السلطانيه الناصر النجاه زهير طوق فواد ناصر
    library   : id 735 «صحيح البخاري - ت البغا» — البخاري (official); … (+1 more)
    (--keep-editions imports it as an extra edition)
```

The default is still to keep the library as it is; `--keep-editions` adds your
printing alongside. Two things follow from that:

* nothing is omitted **silently** — every skipped book is reported and recorded
  in `tools/old-import-state.json` with the editions that collided;
* if a file states no printing at all, the check falls back to "same work" and
  skips, which is the safe direction.

The summary line counts them separately, and every skipped book is written to
`tools/old-import-state.json` under `"skipped"` with the id it collided with:

```json
"skipped": { "20": { "reason": "similar", "existing_id": 735,
                     "existing_name": "صحيح البخاري - ت البغا" } }
```

| what you want | flag |
|---|---|
| keep the library's copy, skip the old file (**default**) | *(nothing)* |
| import other publishers' editions, but never a repeat of the same printing | `--keep-editions` |
| import a second copy anyway (e.g. a better text) | `--on-duplicate import` |
| replace a copy *this tool* installed earlier, then re-import | `--overwrite` |

`--overwrite` never touches an **official** book: rewriting one of those would
mean throwing away a row and an index the app shipped with. If the library's copy
is official and you still want yours, two sane routes:

```bash
# add yours alongside it
python3 tools/bok2shamela.py oldimport --old … --bkid 20 --on-duplicate import

# or replace the official book outright (id 735), deliberately
python3 tools/bok2shamela.py remove   --id 735
python3 tools/bok2shamela.py oldimport --old … --bkid 20 --on-duplicate import
```

The same check runs on the `.bok` route: `install` refuses a title the library
already has and prints the collision, unless you add `--allow-duplicate`.

---

## How each thing maps

**Titles and text.** `book.nass` becomes the page body, `book.page` the page
number, `book.Part` the volume, and each `title` row becomes a title document.
The old program stored the title tree as a *level* per title (`lvl` 1 or 2) and
keyed every title by the page it sits on, which is not what the new schema
wants — it wants a unique `title.id` and a `parent` pointing at the parent's id.
The importer renumbers the titles and rebuilds the tree from the levels, so a
book that had 98 chapter headings and 3 886 sub-headings in the old program keeps
98 roots and 3 886 children in the new one.

**Pages without numbers** (`مرقم آليا`). Many old books stored `page = NULL` and
the old program numbered them on the fly. The new reader shows what the structure
file says, so the importer numbers those pages 1..N (`--keep-page-numbers` leaves
them blank instead).

**Categories.** Matched by name against the new app's 40 official categories,
after folding spelling differences, then by a synonym table for the ones that were
renamed:

| old `0cat` | new category |
|---|---|
| التفاسير | 3 التفسير |
| علوم القرآن | 4 علوم القرآن وأصول التفسير |
| متون الحديث, الأجزاء الحديثية | 6 كتب السنة |
| كتب التخريج والزوائد | 8 التخريج والأطراف |
| العلل والسؤالات | 9 العلل والسؤلات الحديثية |
| مصطلح الحديث | 10 علوم الحديث |
| أصول الفقه والقواعد الفقهية | 11 أصول الفقه |
| فقه حنفي / مالكي / شافعي / حنبلي / عام | 14 / 15 / 16 / 17 / 18 |
| الأخلاق والرقاق والأذكار | 23 الرقائق والآداب والأذكار |
| السيرة والشمائل | 24 السيرة النبوية |
| البلدان والجغرافيا | 28 البلدان والرحلات |
| الغريب والمعاجم ولغة الفقه | 30 الغريب والمعاجم |
| الأدب والبلاغة | 32 الأدب |
| الدواوين الشعرية | 34 الشعر ودواوينه |
| الجوامع والمجلات ونحوها | 36 الجوامع |
| كتب إسلامية عامة | 39 كتب عامة |

Everything else that already exists by name (العقيدة, التاريخ, التراجم والطبقات,
الأنساب, النحو والصرف, كتب اللغة, فهارس الكتب والأدلة, علوم أخرى, …) is used
directly. Names with no counterpart — كلمات العلماء, محاضرات مفرغة, الدعوة وأحوال
المسلمين, كتب الألباني, كتب ابن تيمية, كتب ابن القيم, كتب ابن أبي الدنيا — are
created as new categories at the end of the list, so nothing is silently lumped
together. `--no-new-categories` changes that: unmapped books go to `39 كتب عامة`.

**Book ids.** Imported books get ids from **900001** upward, exactly like `.bok`
imports, so the official catalogue is never touched and `remove --all` can undo
the whole import.

---

## Resuming, and what the state file is

Every imported book is recorded in `tools/old-import-state.json`:

```json
{ "books": { "20": { "app_id": 900001, "name": "صحيح البخاري", "at": "2026-11-05 07:42:24" } },
  "failed": {} }
```

Rerunning `oldimport` skips what is already in there, which makes a long import
safe to interrupt with Ctrl-C and restart. `--force` re-imports everything
selected (that *duplicates* books — use `remove --id N` first if you mean it).
Failures are recorded under `failed`; delete an entry to retry it.

**Speed.** Measured here: صحيح البخاري (12 530 pages) took about 4 seconds
end-to-end, and a 1 400-page book about 2 seconds — most of it is Access parsing.
A full 6 300-book library is therefore roughly one to two hours, depending on
disk. Run it in two passes if you prefer: `--limit 200` twice, checking
`installed` in between.

---

## What this import does **not** carry over

The old library holds more than page text. These are *not* imported (yet):

| old data | where it lives | status |
|---|---|---|
| bookmarks, saved searches, last-read position | `Files/user.mdb` | not imported |
| matn ↔ sharh links (متون وشروح) | `special.mdb` → `oShr`, `oShrooh` | not imported |
| PDF links | `special.mdb` → `oPdf`, `avPdf`, `nmPdf`; `0bok.Pdf` | not imported |
| rijal / narrator data | `special.mdb` → `men_b`, `men_u`, `men_h`; `S1.db` in the new app | not imported |
| Quran text used for matching | `special.mdb` → `Qr`, `Othmany` | not imported |
| the «مرقم آليا» category twins | `0cat` | merged into the plain category by default |

Say the word and any of these can become the next tool — the link tables are the
interesting ones, because they are what makes a book feel integrated
(«هذا الحديث شرحه في …»).

---

## Troubleshooting

| symptom | fix |
|---|---|
| `no old Shamela install found at …` | point `--old` at the folder that contains `Books/` and `Files/main.mdb` |
| `0 of 6353 catalogued books have their text here` | the old program never downloaded the books — open it once and let it finish downloading, then rerun |
| a book imports but shows 0 pages | check the old file with `oldscan --missing`; the `<bkid>.mdb` may be a stub |
| books land in the wrong category | edit the synonym table near the top of `bok2shamela.py`, or use `--category N` |
| wrong author on a book | `relabel --id N --author "…" --date NNN` (no reinstall needed) |
| import stops halfway | just run the same command again — it resumes from the state file |

## Undo

```bash
python3 tools/bok2shamela.py remove --all       # every book this tool added (ids ≥ 900001)
rm tools/old-import-state.json                  # forget the resume bookkeeping
```

The master.db backup taken at the start of the import is in the app folder as
`database/master.db.bak-<timestamp>`.
