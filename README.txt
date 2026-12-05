shamela editor — version 4.11.14
================================

A small program that edits the catalogue of the new Shamela: the categories and
their order, the books and their place in the categories, and the authors.
It is a separate program from the importer (shamela-v1): the importer puts books
into the library, the editor rearranges and corrects them afterwards.

WHAT IT CAN DO
--------------
  categories   rename, create, delete, merge two into one, and put them in any
               order you like (that order is what the Shamela shows).
  books        change the title, the category, the author, the publish year, the
               hidden flag; move many books at once; rename in bulk (prefix,
               suffix, find/replace); hide/unhide; refresh the search index;
               merge several books into one whose chapters are the books;
               remove books from the library.
  windows      run.bat starts everything on Windows (python + java 21 found for you).
  macOS        run.command is the double-clickable launcher (run.sh works in Terminal too).
  import       turn text files into library books: txt, rtf, docx, html and .zip,
               one book per file or one book holding them all, with one card, one
               author and one category stamped on every book it writes; and install
               .bok files from the same screen (through the importer), while every
               file a folder scan leaves out is named with the reason.
  transfer     move chosen books from ANOTHER new (v4) Shamela library into this one:
               ids are renumbered into the 900001+ band, authors and categories are
               matched by name, and only books you do not already have are offered.
  old library  point the editor at an old Shamela installation and import it —
               the whole catalogue or only the books you tick, with the duplicates
               shown before anything is written and progress bars while it runs.
  authors      rename, correct the death year, merge duplicates, delete authors
               nothing uses any more, and see every book of an author.
  book order   force your own order of the books inside one category, and undo it
               again with one click.
  health check lists the defects that make books invisible (no author record, no
               category, missing structure file) and the duplicates.
  backups      a full copy of master.db before every change, with one-click
               restore of the catalogue; it does not back up book files or indexes.

NEW IN 4.11.14 — THE WIPE FROM THE LIBRARY TAB, AND THE CATEGORIES FOLLOW THE FILTER
  Two things you asked for, both on the first tab («المكتبة»).

  1) «مكتبة جديدة من الصفر» is now reachable from the library tab too.
     Under the category tools there is a red button «مكتبة جديدة من الصفر…». It opens the
     same dialog as the card at the end of «القديمة»: one category can stay («عام» by
     default), you type «حذف» to confirm, and the same endpoint runs — backup of master.db
     first, then books, authors, categories, links, page files and search documents deleted,
     folders kept, report in logs/nuke-*.log. One implementation, two doors: neither door can
     do anything the other cannot. Close the Shamela first.

  2) «في المكتبة فقط» now narrows the categories column as well as the books column.
     Before, the filter reached only the book list: the categories kept their full counts, so
     a category with no text at all still read «37» and opened on an empty list. Now the same
     filter travels to /api/categories, the counts are recomputed from the same set of books,
     and a category with nothing left in it is not drawn. The header chip shows «4/41» and its
     tooltip names the filter and how many categories it hid. The dropdowns (bulk move,
     order, import) still offer every category — a category with no text today is still a
     legal destination. If the category you had open vanishes under the filter, the screen
     steps back to «كل الكتب» instead of leaving an empty pane with its name on it.
     Verified on a real library: 8 618 books, 24 with text, in 4 categories; «في المكتبة فقط»
     shows exactly those 4 (counts 1, 2, 1, 20 = 24), and the book list total is 24.


IMPORTANT BEFORE WIPING: close Shamela and copy the entire connected library to a separate location.
The master.db backup contains catalogue data only: it cannot restore deleted book files or search indexes.
The wipe targets the connected library; a source is not protected if it is the same folder.
The author index store/author is not cleared in this release and may still show old names.
The wipe is refused if backups are disabled; failures to clear files are reported as warnings.

NEW IN 4.11.13 — THE AUTHOR NOW APPEARS IN THE SHAMELA
  This closes the one item of 4.11.12 I had to leave finished-but-not-visible.
  You said it exactly: «you can see his name being added but when you open the Shamela app
  … he is not there.» You were right, and here is the reason and the repair.

  What was wrong.
  The Shamela does not draw its author browser from master.db. It draws it from an index of its
  own, database/store/author — a Lucene index holding one document per author: the id, the
  card you see (name, death year, biography) and the same card analysed so a name can be
  searched. Yours has 3 190 documents in it. The importer (bok2shamela.py) writes the author
  ROW and never this index, so an author it created was in the database, in the editor, in
  every book of his — and absent from the only list you were looking at.

  What the editor does now.
  «صيانة ما بعد الاستيراد» (end of «القديمة») has a second row of buttons:
    * «تجربة بلا كتابة (الفهرس)» — opens the index, counts the authors that have no card, and
      stops. Nothing is written;
    * «أضف المؤلفين إلى فهرس البرنامج» — writes exactly those cards, then reads the index back
      and tells you how many are still missing (normally 0);
    * «أصلح المؤلفين الجدد» now does both by itself: it fills alpha, then writes the cards.
  The card is written the way the app writes its own:
      الواحدي (٠٠٠ - ٤٦٨ هـ) ( ٠٠٠ - ١٠٧٦ م)\r\rعليّ بن أحمد بن محمد …
  — Arabic-Indic digits, the death year in Hijri and the same year in Gregorian
  (G = H + 622 − H/33, the app's own approximation), and the biography after two carriage
  returns. The author's name is indexed as words («واحدي», «للواحدي»), so searching for him in
  the app finds him.

  Three rules, and they matter.
    1. CLOSE THE SHAMELA FIRST. The app holds the index locked while it is open; the editor
       then refuses and says so in one sentence instead of writing nothing quietly.
    2. A COPY IS TAKEN FIRST. The index folder is 7 MB; it is copied to
       <library>/cache/author-index-YYYY-MM-DD-HHMM/ before the first card is written (the last
       three copies are kept, older ones deleted). Nothing else in that folder is touched.
    3. IT ONLY ADDS. An author who already has a card is left exactly as he is — including the
       cards the library came with. Running it a second time writes nothing (it says so).
       No author document is ever deleted, and master.db is untouched by this step.

  What it does NOT do (so you know the edge of it): it does not delete an author from the index
  when you delete him from the database, and it does not rebuild the index from zero — if it is
  ever damaged, the Shamela rebuilds it itself. If an author is still missing after this, then
  the fault is in the row (no author_book link, or alpha still empty) and the same screen names
  both cases.

NEW IN 4.11.12 — THE SEVEN THINGS YOU SENT
  All seven, in the order you wrote them.

  1) A new author gets a place in the app's author list.
     The importer writes a new author into the database but leaves its «alpha» column empty,
     and alpha is the number the Shamela orders its author browser by (in a real library it
     climbs with the name: س ≈ 358, ق ≈ 744, ي ≈ 1067). A row with no number cannot be placed
     in that list — the name is there in the editor, and missing where you looked for it.
     The old screen «القديمة» now ends with «صيانة ما بعد الاستيراد»:
       * «تجربة بلا كتابة» shows what it would do, and writes nothing;
       * «أصلح المؤلفين الجدد» gives every such author the number of the author just before it
         in the alphabet, so it is listed next to its neighbours and no existing number is
         touched. Two other modes are there for the day you want them («أرقام في الآخر فقط»,
         «ترقيم أبجدي لكل المؤلفين»);
       * it also names authors that have no link to any book, which is the other reason a name
         can be invisible.
     Try it on one library first: the repair writes into master.db (a backup is taken, and
     the backups screen brings the old file back in one click).
     One honest caveat, which 4.11.13 answered: the app also keeps an author index of its own
     (database/store/author), and the importer (bok2shamela.py, shipped as-is) does not write
     it. That was the place the name was hiding, and 4.11.13 writes it — see the section above.

  2) The scan keeps the order of the library you are importing from.
     `0cat` in the old library carries the order of its categories (`catord`, and where the
     table has none, the order of its rows). The scan now sends that order to the screen and
     the import creates the categories in exactly that order, so «تاريخ» comes before «تراجم»
     because the old library had it so — not because it happened to have more books, and not
     by category number.
       * the category list has a small selector: «ترتيب المكتبة القديمة» (default),
         «الأكثر كتبًا», «أبجدي»; your choice is remembered;
       * the books inside a category were already listed in catalogue order, and still are.
     Note: the Shamela itself sorts a category's books by `book_date` then author, so the
     order of books inside the app is its own; the «الترتيب» tab is the tool for forcing an
     order there, and it warns about the side effect.

  3) Every import writes its own report file.
     «2 failed» used to be a sentence on the screen and a line in editor.log. Now each run
     writes <library>/logs/import-YYYY-MM-DD-HHMM.log with every line the importer printed,
     then a closing summary:
         imported 12   skipped 3   failed 2
         what failed (every line about it, one per book)
         what was already in the library
     The end of the import box shows the path of that file, and «تقرير هذه العملية» opens it.

  4) «مكتبة جديدة من الصفر» — wipe the library and its catalogue.
     A red card at the bottom of «القديمة»: type the word حذف in the box, press the button.
     It takes a backup of master.db first, then deletes the books, the authors, the categories
     and their links, the page files (database/book) and the search documents
     (database/store/{page,title,book,s_book}), keeps the folders so the app still finds them,
     and can leave you one empty category (the box next to it — «عام» by default). A report of
     what was deleted is written to <library>/logs/nuke-*.log. The old Shamela folder is never
     touched: it is only ever read.

  5) Named profiles for scanned libraries.
     Under the path box: pick a name, «حفظ باسم…». The whole scanned answer is written to
     <library>/cache/profiles/<name>.json, so «تحميل» brings it back in one click without
     reading a single .mdb. Answering your question directly: yes, saving the catalogue is
     possible — a profile is exactly that, and it is independent of the automatic cache.
       * loading a profile whose library (or whose master.db) has changed since is allowed;
         the screen tells you it is an old answer and you decide;
       * loading a profile also writes that answer into the per-folder cache, so selecting
         that folder afterwards needs no profile at all;
       * «حذف» removes the file. Nothing about a profile touches master.db.

  6) Faster scanning: the volumes are read in parallel.
     A 1440 library keeps its books in ~650 MB volumes; reading one is waiting on the disk, not
     working the CPU, so four of them are read at once now (or as many as the machine has
     cores, whichever is smaller). On test files that is 1.40 s → 0.35 s for four volumes; on
     your library expect the first scan to take roughly a quarter of the time it took.
         SHAMELA_VOLUME_WORKERS=1   → the old one-at-a-time behaviour
         SHAMELA_VOLUME_WORKERS=8   → more, if your disk is fast (each costs ~30 MB of RAM)
     About the import itself, honestly: the per-book work lives inside bok2shamela.py, which
     you asked me not to change, and it already runs its Java index step per book. What this
     release speeds up is the reading side (scan, volumes, and the millions of comparisons the
     scan makes). If you want the import loop itself parallel, say so and I will do it the only
     careful way — a queue of books whose database writes stay in one thread — but it cannot be
     done safely inside the shipped importer.

  7) Category reorder no longer throws `TypeError: int() argument must be … not 'NoneType'`.
     Cause: the list on the screen starts with the «كل الكتب» row, whose id is the word "all";
     `Number('all')` is NaN, JSON writes that as null, and the server did int(null). Both sides
     are fixed: the screen sends only real category ids (and keeps their order), and the server
     ignores anything that is not a category — including null, "all", empty — instead of
     failing the whole save. Saving an empty list now says so instead of writing nothing.

NEW IN 4.11.11 — THE SCAN IS KEPT, AND BOTH IMPORT SCREENS WORK BY CATEGORY
  Two things you asked for.

  1) The answer of a scan is kept, so the same library is not read twice.
     Selecting an old library that was scanned before now opens AT ONCE, with the answer
     from last time; nothing is read until you press «إعادة الفحص» / «Scan again».
     The saved answer is used only while it still describes the library:
       * main.mdb / special.mdb / بيانات الكتب في هذا الإصدار — size and date;
       * how many .mdb files Books/ holds and how many bytes they are;
       * database/master.db of THIS library (size and date) — import a book or rename one
         and the saved answer is rightly out of date.
     Change any of that and the next visit scans again by itself. The file lives in
         <library>/cache/old-scan-<key>.json
     and can be deleted at any time (it is a convenience, not data). The screen says which
     scan you are looking at:  «من الفهرس المحفوظ — آخر فحص: 2026-11-04 14:20».
     The scan button is unchanged: it takes the saved answer when it is valid. «إعادة
     الفحص» is the manual override you asked for.

  2) Both import screens are organised by category: categories on the right, their books
     on the left (4.11.11 adds this to «القديمة» and «النقل»).
     * click a category to see only its books — the three tabs (سيُضاف / مكرر / بلا نص)
       count what is inside that category, not the whole library;
     * the box beside a category ticks every book in it that can be imported, and the box
       beside «كل الأقسام» ticks everything; unticking removes them again;
     * a category whose books all have no text says so and its box is disabled;
     * a search box inside the category list; books with no category get their own row
       «بلا قسم» so they can be picked without picking everything;
     * the selection is the same set that «ابدأ الاستيراد» / «انقل المحدد» sends, so
       importing one category is: click it, tick its box, press the green button.

NEW IN 4.11.10 — THE SCAN THAT «STUCK»: 650 MB VOLUMES ARE READ PAGE BY PAGE
  Your listing says why. Under Books/1, Books/2, Books/3 … there is ONE file per
  folder and it is 632–660 MB:

      Books\1\1.mdb   632,416,256
      Books\2\2.mdb   635,998,208
      Books\3\3.mdb   660,527,104

  Those are the library's volumes: hundreds of books inside one .mdb. Until 4.11.9
  the reader opened such a file WHOLE — it read all 640 MB into memory and then kept
  a copy of every single page — so the program needed gigabytes, the machine started
  swapping, and the scan stood still. It was never a loop; it was memory.
  4.11.10 never reads a volume whole:
  * it maps the file and reads the two header bytes of each page: 0.2 s for 640 MB,
    about 30 MB of memory (measured);
  * from that it knows which pages belong to which book, and reads a book's pages
    only when that book is asked for, then lets them go;
  * the map is kept in the temp folder, so the second book out of the same volume
    opens at once (importing 300 books does not read 640 MB 300 times);
  * the books inside a volume now APPEAR in the scan, as ordinary books, with the
    volume working behind them: they can be listed, ticked and imported;
  * a book is only counted as «has text» when its own pages really exist inside the
    volume (b<bkid>) — no invented presence.
  What you should see now: the scan names each volume while it indexes it
      note: reading 3.mdb (660 MB) …
  so a slow disk looks like work, not like a freeze; then it prints
      note: N volume file(s) hold M book(s) — indexed in a moment and imported book
            by book, one at a time
  Then tick what you want; each book is read out of its volume on its own.
  If it still stalls, send the first 30 lines: they now say which volume is being
  indexed.

NEW IN 4.11 — MOVE BOOKS FROM ANOTHER v4 LIBRARY INTO THIS ONE
  A new tab: «النقل» / «Transfer». Point it at the folder of another new Shamela
  (the one holding database/master.db), scan it, tick what you want, and the books are
  written into this library. The source is only READ — nothing is written to it, and it
  does not have to be closed. THIS library must be closed, because its search index is
  written, exactly as with any import.

  WHAT A BOOK IS HERE (and why a folder copy is not enough)
    database/master.db                 the catalogue row: title, author, category, date
    database/book/NNN/<id>.db          the structure file: pages and the title tree
    database/store/                    the text, as Lucene documents (book, page, title,
                                       s_book — the last one is what makes it open)
  The transfer copies all three, in that order, and gets each piece from the importer's
  own write chain — so a moved book is indistinguishable from an installed one. Two
  Shamela libraries number their books in the same id space, so a moved book always gets a
  NEW id in the 900001+ band (the band the importer uses); the source keeps its own.

  THE SCREEN
    1. the source folder — remembered between sessions;
    2. «افحص المكتبة» / «Scan that library» — reads that library's catalogue (sqlite, no
       Access) and its structure files, and asks its index nothing at this stage, so the
       scan is fast even on a big library (it walks 25 rows at a time and shows progress);
    3. three lists: what will be MOVED (not in your library), what is already yours
       («مكرر — عندك بنصه», with the book it matched, its author and printing), and what
       has NO TEXT in the source (a catalogue row there with nothing behind it — it cannot
       be moved, and it says so instead of failing at the last moment);
    4. options: keep the source's hidden flag, and force one category for all of them
       (default: the category each book has in the source, matched BY NAME here — created
       only if this library does not have it);
    5. «انقل المحدد إلى هذه المكتبة» / «Move the ticked books»: runs in the background with
       a real progress bar and the importer's own log lines, one line per book:
         [3/7] book 14 -> 900034  تحفة الطالب في المسائل الغريبة
             19 pages, 12 titles, author «ابن كثير» (108), category «الحديث» (5)
       A backup of master.db is taken once, before the first book.

  THE DUPLICATE RULE IS THE ONE WE JUST FIXED (4.10.2)
    «مكرر» means «in this library»: the book must be here WITH its text. A catalogue row
    that merely carries the name is not a book — those stay in «سيُنقل» and are written.
    Authors and titles are compared the same way the importer compares them (folded title,
    author compatibility, printing from the title's «- ط …» tail), so a different author or
    a different printing is not swallowed as a duplicate. Ticking a duplicate moves it
    anyway — a second copy — because the list never decides for you.

  HONEST LIMITS
    * the book CARD (بطاقة الكتاب, the bibliography text) is not carried over — it is left
      empty; write it in the book card panel afterwards. Everything else (title, author,
      category, date, pages, title tree, footnotes and comments) comes across, the text
      byte-for-byte out of the source index;
    * a book whose text is not in the source index cannot be moved — it is reported;
    * moving is roughly 1–3 seconds per book (export, structure file, index write);
    * a moved book gets a new id: anything that remembers the old id (a link, a bookmark)
      does not follow. The editor's own «دمج» and the health check work on the new id.
  It needs java 21 and the tool folder (bok2shamela.py next to ShamelaIndex.class) —
  the same requirement as importing, and for the same reason: the text lives in the index.
  No access_parser is needed: nothing here is an Access database.

NEW IN 4.10.2 — «مكرر» MEANS «IN THE LIBRARY». FULL STOP.
  You were right, and 4.10.1 was still wrong in the same direction: it invented a third
  group («في فهرسك بلا نص») but still showed those books under the «مكرر» tab, because a
  catalogue ROW carried their name. A row is not a book. If the text is not in your
  library, the book is not in your library, and it must not be counted as a duplicate.
  Now:
    * «مكرر» holds only books that are really in your library — you have their text.
      Nothing else is ever listed there.
    * A book whose name a catalogue row carries, but whose text you do not have, is a
      NEW book: it appears in «سيُضاف», ticked, with the note
      «جديد — وعندك سطره في الفهرس بلا نص», so you know a second book will sit beside
      that empty row.
    * The counters follow the same rule: the chip «جديد رغم سطر في الفهرس» says how many
      of the new books are in that state, and the duplicate chip no longer counts them.
    * The switch «المسجّل في الفهرس بلا نص» is gone — it answered a question that should
      never have been asked. Those books are simply new, and the editor sends
      --on-duplicate import whenever one of them is ticked, so the importer's own
      name-based decision cannot silently drop the text you are missing.
  The reference is still the books with text (structure file + major_ondisk), and every
  duplicate row still names the book it matched, its author, and the printing.

NEW IN 4.10.1 — THREE THINGS YOU FOUND
  1. THE LANGUAGE BUTTON DID NOTHING. The «English» / «العربية» button wrote the setting
     and stopped there: nothing repainted until the next reload. It now repaints the whole
     window in the other language at once — every label, the placeholders, the direction
     (RTL/LTR), the window title, the counters and the table of the tab you are on — without
     reloading and without losing what is on the screen.
  2. THE WINDOW DID NOT SCROLL WHEN IT WAS MAXIMISED. The shell is exactly one window tall
     and the three library panes scroll themselves, so `main` clips everything else — and
     every other tab (import, authors, book order, the old library, health check, backups)
     had no scroll of its own. With a maximised window anything taller than the screen was
     simply unreachable; shrinking the window only made the clip smaller, which is why it
     looked like «scroll works when I un-maximise». Every tab is now one scrollable column
     with the same 14 px gutter as the library, and the page title stays pinned to the top
     while its contents scroll under it.
  3. THE DUPLICATES BELIEVED THE CATALOGUE. The «مكرر» list compared the old books with the
     *rows* of master.db — names only — so a book counted as «you already have it» even when
     the library held nothing but a line in the catalogue for it, and a same title with a
     different author or a different printing could be called a duplicate too. Now:
       * the reference is the books that are really in your database — the ids whose
         structure file (database/book/NNN/<id>.db) exists, plus the ones the catalogue's
         own major_ondisk flag marks as on-disk. The screen says how many it used:
         «المقارنة بكتب مكتبتك التي لها نص (22 كتابًا …)».
       * a title is only a duplicate when the author matches as well, and the comparison
         uses the printing stated in the old book itself (title and betaka: الناشر /
         المحقق / الطبعة) — the same two fields the importer compares with.
       * a book whose only trace in your library is a catalogue row is now its own group,
         «في فهرسك بلا نص — سيُتجاهل» (red), never «you already have it». Its text is NOT
         in your library, so tick it (or switch «المسجّل في الفهرس بلا نص: أضفه للتحديد»)
         and the import is forced for exactly the books you ticked.
     Every duplicate row now shows the evidence it was matched on: the book, its author,
     and «النسخة نفسها عندك بنصها» / «طبعة أخرى عندك بنصها» / «أخذه استيراد سابق» /
     «عندك سطره في الفهرس فقط، بلا نص».
     Honest limit: `bok2shamela.py oldimport` itself decides by name, so a «row without
     text» is still skipped unless the editor adds --on-duplicate import — which it does
     whenever such a book is ticked. Nothing you tick is silently dropped.

NEW IN 4.10 — IMPORT THE OLD SHAMELA LIBRARY FROM INSIDE THE EDITOR
  Importing a whole old Shamela was only possible from the command line
  (bok2shamela.py oldimport). It is a tab in the editor now: the new «القديمة» /
  «Old library» button in the left rail.

  1. Give it the folder. The folder of the old Shamela — the one that holds Books/ and
     Files/main.mdb. Its Files/ or Books/ folder is accepted too. The path is remembered.
  2. «افحص المجلد» / «Scan the folder». The editor reads the old catalogue (main.mdb,
     an Access file) and compares every old title with the books you own. It writes
     NOTHING, neither in the old library nor in yours. Above the lists it shows how many
     books the catalogue holds, how many have text on this machine, how many are new,
     how many would be skipped, and how many have no text here.
  3. Three lists, one tab each:
       «سيُضاف» / to add          books your library does not have — ticked already
       «مكرر» / duplicates        books the import would IGNORE, and why: each row
                                  names the book you already have (#3102 «…»), whether
                                  it is the same printing, another printing, or a book
                                  an earlier run of the importer already took
       «بلا نص» / no text         in the old catalogue, but the text file is not on
                                  this machine (the old Shamela never downloaded it)
     Every row shows the author, the old category and the bkid.
  4. Choose. Each row has a checkbox, the search box narrows the list, «الكل» / «All»
     ticks everything the current list shows and «لا شيء» / «None» clears it. Three
     switches pull whole groups into the selection in one click:
       - duplicates already in your library  (imports a second copy)
       - other printings                      (--keep-editions)
       - books an earlier run already took    (--force, ignores old-import-state.json)
     What is TICKED is what is imported: the switches merely tick rows, so you can still
     untick any single book afterwards. Following the old Shamela completely is
     «استورد المكرر» + «الطبعات الأخرى» + «ما استُورد سابقًا» and then «الكل» on each list.
  5. «ابدأ الاستيراد» / «Start the import». It runs bok2shamela.py oldimport in the
     background — the editor stays usable, you can browse the library meanwhile. Two
     progress bars: the first is the importer's own [n/N] count of books done (it is the
     importer's number, not an estimate), the second splits the same bar into added /
     skipped / failed, with the current title, a live log of the importer's output and a
     «إيقاف» / Stop button. A real progress bar needs one thing: the importer's output is
     read unbuffered, so a line arrives as each book finishes, not at the very end.
  6. When it finishes the screen says «انتهى: أُضيف 12، تُجوهل 3، فشل 0» — or names the
     books it failed on in the log. Scanning again after an import shows the same books
     as duplicates, which is how you check it worked.

  HOW DUPLICATES ARE DECIDED (unchanged from the importer — the editor uses its code)
      same printing already in your library   → skipped        (tick it to import anyway)
      another printing of a work you have     → skipped        (tick it to import it too)
      taken by an earlier oldimport run       → skipped        (switch to ignore the record)
      official Shamela books are never overwritten, and the editor double-checks the
      importer's own decisions: the lists are built with bok2shamela.py's OldLibrary and
      find_existing_books, so what the screen promises is what the importer does.

  WHAT IT NEEDS (the same as importing .bok)
      * `pip install access_parser` in a venv beside the library (<library>/.venv): the old
        catalogue IS an Access database. Both launchers find that venv without activation.
      * bok2shamela.py in the tool folder (shamela-v2.9.6/tools) — the editor runs it.
      * Java 21 for the search index the imported books are written into.
      Missing pieces are named on the screen (and by ./run.sh --selftest), never just
      refused.
  CLOSE THE SHAMELA PROGRAM BEFORE THE IMPORT. The importer writes the books' text into
  the Lucene index as well as master.db, and the Shamela must not hold the index open
  while that happens. The importer takes its own backup (database/master.db.bak-<time>);
  the editor does not take a second one, so a full import does not leave two copies of a
  300 MB database behind.
  On a large old library the SCAN is not instant either — it compares every title with
  every book you own (about 40 ms each, so ≈ 4 minutes for 7 000 books). The bar above
  the lists shows «قرأ 300 من 7000 بطاقة» while it works, so it never looks hung.

NEW IN 4.9.2 — macOS: RUN.COMMAND, AND THE JAVA THAT ACTUALLY WORKS
  The editor was never Windows-only — run.sh is bash and the program is one standard-library
  file — but macOS had two rough edges, and both are gone.
  1. run.command. A double-clickable launcher for macOS, next to run.sh. A Terminal command
     starts in your home folder, so a bare ./run.sh could not find its own files; run.command
     moves into its own folder first. It also keeps the Terminal window open when the editor
     stops with an error, and prints the --diagnose line to send. Everything run.sh accepts
     works the same way:  ./run.command --app-home ~/shamela --diagnose
     First launch after a download: if macOS says "cannot be opened because it is from an
     unidentified developer", right-click it and choose Open once — or run
     xattr -d com.apple.quarantine run.command (and run.sh).
  2. The java that actually works. The editor took the first java it could find, so with
     java 11 early on PATH — or with macOS's /usr/bin/java, which is a dead stub until a JDK
     is installed — it announced "the index tool needs java 21" while a perfectly good JDK 21
     sat two lines further down the list. It now probes the candidates in order and takes the
     first that RUNS and is 21+, and on macOS it asks /usr/libexec/java_home itself, then
     looks in Homebrew (/opt/homebrew/opt/openjdk@21/…, /usr/local/opt/…) and in
     /Library/Java/JavaVirtualMachines. SHAMELA_JAVA still wins over everything, even when
     the java you name is too old — that is a choice, not a guess.
     If a java exists but cannot run, the message says so and names the fix:
       the java at /usr/bin/java does not run (on macOS /usr/bin/java is a stub until a JDK is
       installed — install Temurin 21 (brew install --cask temurin@21) and check with
       /usr/libexec/java_home -V)
  Linux got the same treatment: /usr/lib/jvm/*/bin/java is searched, newest last-modified
  first. Also fixed: two --diagnose hints told you to "start with --java", a flag that does
  not exist; they now give the SHAMELA_JAVA command that does.
  NOTHING ELSE CHANGES: the same venv discovery (<library>/.venv or <editor>/.venv), the same
  access_parser rule for .bok files, the same tool folder search, the same interface.

NEW IN 4.9.1 — «IMPORTING NEEDS JAVA 21 AND THE TOOL FOLDER» ON WINDOWS
  Reported from a Windows machine where java 21 was installed, javac 21 was installed and the
  venv sat beside database/ — and the editor still refused to import. Three real faults were
  behind it:
  1. java.exe. The editor built the path "...\\bin\\java"; on Windows the file is java.exe, so
     JAVA_HOME and <app-home>\\jre could never match. It now uses the right name per system
     and also looks where Windows installers actually put java — Program Files\\Java,
     Eclipse Adoptium, Microsoft, Zulu, Amazon Corretto, BellSoft, IBM Semeru,
     LocalAppData\\Programs\\…, and Oracle's Common Files\\Oracle\\Java\\javapath —
     newest version first.
  2. The tool folder. It searched six fixed places and gave up. It now also looks beside the
     editor, beside the library, in the current folder, in your home, Downloads, Desktop and
     Documents, including any unpacked shamela*/tools; and if that finds nothing it walks a
     few folders deep under Downloads, Desktop, Documents, your home and the library — so a
     Downloads\\somefolder\\shamela-v2.9.6\\tools is found without being told. --tools and
     SHAMELA_TOOLS still win over everything.
  3. The message. One sentence named java and the tool folder together, so it was wrong half
     the time. It now lists exactly what is missing:
        · no java at all, or "the java that was found is java 17 at C:\\…\\java.exe — the index
          tool needs java 21 or newer";
        · "the tool folder … was not found — pass --tools \"C:\\path\\shamela-v2.9.6\\tools\" or
          set SHAMELA_TOOLS", followed by the places it looked in;
        · "this library has no …\\database\\store\\page folder — open the Shamela once".
     --diagnose prints the same two lists, so a report now says where to look.
  Also fixed on the same trip: every child process the editor starts now speaks UTF-8. On
  Windows the default is cp1252, so the importer's Arabic book titles came back as mojibake or
  killed the decode and the screen said "the importer failed" for a file that was fine. The
  importer is also handed SHAMELA_JAVA and SHAMELA_TOOLS, so it does not have to find java a
  second time.

NEW IN 4.9 — THE MERGE DIALOG IS READABLE IN THE DARK THEME
  The merge dialog (دمج الكتب المحددة في كتاب واحد) was drawn on a white box while every word
  inside it kept the dark theme's near-white colour — so the book rows, the page counts and the
  ✕/↑/↓ buttons were white on white, and the labels were barely there. Fixed:
    · the box itself is now the same panel colour as the rest of the window, with the theme's
      line colour for its header and footer borders and the theme's text colour for its words;
    · each book row is a card on the darker surface with a real border and a hover edge, the
      title in full-strength text, and «٥ الصفحات» in muted grey instead of 70% opacity;
    · the number badges are teal on the accent tint, the field labels are muted grey instead of
      75% opacity, and the ✕/↑/↓ buttons are 26×26 with a visible border on hover — before they
      were unpadded 32-pixel boxes with no visible glyph.
  THE CAUSE, so that it cannot come back: the dialog asked for a colour called --pane, which no
  stylesheet ever defined, so the browser fell back to white. Two checks now catch that whole
  class of mistake — ./run.sh --diagnose and ./run.sh --selftest both report
  "interface colours are consistent (every colour the stylesheet uses is defined in both themes)".
  Also in this pass:
    · the import screen had the same defect (the «!» warning column, the green «ok» line and the
      red «bad» line were fixed light-theme colours) — they follow the theme now;
    · the JVM's own chatter — "Picked up JAVA_TOOL_OPTIONS: …", "WARNING: A restricted method in
      java.lang.foreign.Linker has been called …" — was being pasted into the merge dialog and
      into error toasts where it buried the real message. Java is now started with
      --enable-native-access=ALL-UNNAMED (so the warning is not printed at all) and any such line
      is dropped before a message reaches you.
  How merging works is unchanged: same preview, same order arrows, same options, same result.
  Pictures: screenshots/6-merge-dialog-dark.png and 7-merge-dialog-light.png, and
  8-merge-dialog-before-after.png — the same dialog in 4.8 and 4.9, side by side.

NEW IN 4.8 — WINDOWS LAUNCHER, AND THE PYTHON FOR .bok FILES FOUND FOR YOU
  Two launchers, and one rule that makes them worth having.
  THE RULE: a .bok file is opened by bok2shamela.py, which needs the access_parser wheel —
  and the wheel must sit in the python that opens the file, not in "whatever python". So the
  editor now looks for that python itself, in this order:
      1. $SHAMELA_PYTHON                        (or %SHAMELA_PYTHON% on Windows)
      2. <editor folder>/.venv/bin/python       (.venv beside run.sh)
      3. <app-home>/.venv/bin/python            (.venv beside database/ — the usual place)
      4. python3 / py -3                        (whatever the machine has)
  A candidate only wins if it can really `import access_parser`; a venv without the wheel is
  passed over instead of breaking the import. `./run.sh --diagnose` prints the winner under
  «importing .bok files is ready (access_parser found)» — and prints what it tried when
  nothing has it.
  ONE TIME SETUP, with the venv beside the library (recommended — it outlives every version
  folder, so 4.9 and 5.0 find it too):
      python3 -m venv <app-home>/.venv
      <app-home>/.venv/bin/pip install --upgrade pip access_parser
      <app-home>/.venv/bin/python -c "import access_parser; print('ok')"
  Then just start normally — ./run.sh (or run.bat) picks it up, no activation needed. A
  venv beside the editor folder works the same, and SHAMELA_PYTHON overrules both.
  ON WINDOWS: run.bat does the same three-step search with .venv\Scripts\python.exe, falls
  back to `py -3` then `python`, sets SHAMELA_JAVA from %JAVA_HOME%\bin\java.exe (or
  <app-home>\jre) when java 21 is what you installed, passes every argument through
  (run.bat --app-home C:\shamela), and pauses with the --diagnose hint if the editor stops
  with an error. Double-clicking it works: the editor opens its own browser tab.
  Nothing else changed: text files still need nothing but python3, java is still optional
  (search-index refresh, book card, merge, import writes), and 4.7's import screen is
  untouched.

NEW IN 4.7 — .bok IN THE SAME SCREEN, AND NOTHING LEFT OUT IN SILENCE
  Two things the 4.6 screen got wrong, both fixed here.
  1. A folder scan is now honest. Before, pointing «أضف من المسار» at a folder of mixed
     files quietly dropped everything that was not a text document. Now the screen shows a
     short list under the file list — «تُرك هذا الملف:» — naming every file it did not take
     and why:
        scan.pdf   a .pdf holds an image of the page, not its text — this screen imports text files
        pack.rar   a .rar archive needs unrar, which is not on this machine — unpack it yourself
        book.mdb   an Access database (.mdb) belongs to the old Shamela — use the importer
     Images, .7z, .zed and unknown extensions are named the same way. A path that does not
     exist is named too. Long lists stop at 40 rows and say how many more there are.
  2. .bok files are accepted. The old Shamela's import page took .bok, and this one now
     does as well — but it does not read them itself. A .bok is an Access database, and the
     importer (bok2shamela.py) is what opens it, so the editor drives the importer:
        * add or scan a .bok like any other file; «فحص الملفات» asks the importer what is
          inside and shows «N كتابًا داخل الملف» with the pages and titles of each book;
        * «استيراد» installs every book in the file, and reports each new book with its id;
        * a book the library already has is refused on purpose and named — «already in the
          library as id 900001 …» — instead of a second copy appearing; tick «اقبل نسخة
          ثانية من كتاب موجود» when you really want the second copy;
        * the author, category and year you set on the screen are passed to the importer;
          the book card of a .bok is its own (it is written by the importer from the file),
          so the shared «بطاقة» applies to the text documents only — the screen says so.
     What this adds up to: .bok files need `access_parser` (pip install access_parser)
     because they are Access databases, and bok2shamela.py must sit in the tool folder next
     to ShamelaIndex.class. Without either, the screen says exactly which one is missing
     and imports nothing — it never writes half a book. The text documents (txt · rtf ·
     docx · html · zip) still need nothing but python3.

NEW IN 4.6 — IMPORT TEXT FILES AS BOOKS («استيراد»)
  A new screen in the rail, the editor's answer to the old Shamela's «استيراد ملفات نصية».
  Pick files with the button, or type a folder path and press «أضف من المسار» — a folder
  brings every supported file inside it. The list shows each file with its kind and size,
  and ✕ takes one out (your own files on disk are only ever read, never deleted or moved).
  Supported: .txt .text .md · .rtf · .docx .dotx · .html .htm .xhtml .shtml .php .asp .mht
  · .zip (unpacked to a temp folder, only the readable documents inside are used).
  .doc (Word 97-2003) needs LibreOffice or antiword on the machine; without one the file is
  reported in the list of problems instead of being dropped in silence.
  Then:
    * «فحص الملفات» reads everything (read-only) and fills the pages/titles columns, so you
      see what will come out before anything is written;
    * «حجم الصفحة» says how many characters make a page (default 1800, like a printed page
      of Shamela), and «العناوين» says where the titles come from: the file's own heading
      styles (Word's headings), short unpunctuated lines too (the default), or none;
    * «فاصل صفحات في النص» splits pages on a marker you type (*** or anything else) instead
      of counting characters — an old text file already broken into pages keeps its pages;
    * «الأصغر أولًا» imports the small files first, so a folder of mixed sizes gets going
      immediately instead of waiting on a huge document;
    * one book per file, or «كتاب واحد يجمع كل الملفات»: then every file becomes a heading
      inside one book and its own titles hang underneath it.
  The card (بطاقة), the author (with the 4.4 picker), the category and the year are written
  on every book the import creates — the same card text on all of them, exactly like the
  old programme's shared «بطاقة» and shared author.
  Every book it writes is an ordinary library book: its text is in the search index, so the
  Shamela finds it by searching, its structure file makes its chapters work, and the book
  card can change anything afterwards. It needs java 21 and the tools folder (like the
  merge, because the text of a book lives in the index); reading and inspecting files does
  not.

NEW IN 4.5 — MERGE SEVERAL BOOKS INTO ONE BOOK, EACH SOURCE A HEADING
  New button in the bulk bar: «دمج المحدد…» / "Merge selected…". Tick two or more books
  (they are usually the small books of one category), press it, and the editor builds a
  single new book in which every source book is a heading (عنوان) with its own
  sub-titles hanging underneath:
    * the dialog lists the chosen books in the order they will appear; ↑ ↓ move a book,
      ✕ takes it out, and each row shows how many pages it has;
    * «معاينة» reads the books out of the search index (read-only) and says how big the
      result will be: «3 كتب → 5 صفحات و8 عناوين»;
    * the new book's name, author (with the 4.4 picker), category and year are set in the
      dialog — and can be changed again afterwards with the book card, because the merged
      book is an ordinary library book, not a special case;
    * two options: «كل كتاب مصدر جزءًا» makes each source a volume (جزء 1، 2، 3) so the
      reader's volume navigation walks them; and «الكتب الأصلية بعد الدمج» leaves them,
      hides them, or deletes them.
  The text is not rewritten: each page's body, footnotes and comments are copied out of
  the index exactly as they are, pages are renumbered 1..N, and the title anchors are
  moved with them. The editor then reads the new book back out of the index and tells you
  whether the page count matches.
  It needs java 21 and the tools folder (ShamelaIndex.class + the Lucene jars), the same
  thing the book card needs — the text lives in the search index. Without them the button
  explains what is missing instead of writing half a book.

NEW IN 4.4 — PICK THE AUTHOR FROM A LIST INSTEAD OF TYPING THE NAME
  In the bulk bar, next to the author box, there is now a «قائمة» / "list" button, and the
  box itself suggests names as you type:
    * «قائمة» opens the authors of the library, the ones with the most books first
      (131, 108, 108 ...) — the names you usually want are at the top, not buried
      alphabetically; typing in the box filters the list;
    * typing in the box also shows the browser's own suggestions, matched anywhere in
      the name, not just at the beginning;
    * clicking a name fills the box and remembers its id — the chip next to it says
      «مختار: … (رقم 513)».
  Why this matters: before, the name was matched character by character. One alif with a
  hamza, or one different space, and you silently created a second author next to the
  real one. When a name is picked from the list the editor sends the author's ID, so the
  book is attached to that exact author and no duplicate can appear. Typing a name that
  does not exist still creates one, as before, and the death box still applies.
  The list reads /api/authors?order=books; one cheap query, nothing is written.

NEW IN 4.3 — SHOW ONLY THE BOOKS THAT ARE REALLY IN THE LIBRARY
  The list showed every row of the catalogue, downloaded or not. There is now a third
  filter next to the hidden/order dropdowns:
      كل الكتب · في المكتبة فقط · غير الموجودة فقط
      all books · in the library only · missing only
  "In the library" is decided by the book's own file, database/book/NNN/<id>.db — the
  file the program opens to show the pages — not by a catalogue flag. Books without it
  also carry a small «بلا نص / no text» badge in the list, so you can see them at a
  glance; "missing only" gives you a list of books the catalogue promises and the
  library does not have.
  The header shows «N في المكتبة»: how many books really have text. Counts add up:
  in + missing = all (the selftest checks exactly that).
  Speed: the folder is read once and kept for 30 s, so changing the filter on 8 000+
  books answers in about 10–20 ms. If the folder is not there at all, the filter falls
  back to the catalogue's own major_ondisk flag and the chip says so in its tooltip.
  Editor 4.2 reported itself as 4.1 in the corner (the version constant was not bumped);
  4.3 says 4.3. If your corner says 4.3, you are running this build.

NEW IN 4.2 — THE INDEX CALLS ACTUALLY RUN
  4.0 and 4.1 called java through an undefined name, so every one of these quietly
  failed with "name 'java' is not defined":
    * reading the book card (the betaka text) — GET failed, the panel stayed empty;
    * refreshing the search index after you changed a title, an author or a year;
    * the "تحديث الفهرسة / Refresh search index" button.
  Your edits themselves were always written to master.db and were never at risk —
  only the search index's copy of the book's title/author stayed as it was, so a
  book could search by its old author name.
  After installing 4.2, select the books you edited and press «تحديث الفهرسة» once.
  ./run.sh --selftest now ends with "rewrite the book card + index documents".
  (v4.1's selftest caught this: it printed [FAIL] ... name 'java' is not defined.)

NEW IN 4.1 — THE THIRD PANEL ONLY WHEN YOU NEED IT
--------------------------------------------------
The book card no longer owns a fixed column. With no book open the window is just
two panels — categories and books — and the books get the whole width. Click a book
and the card panel slides in on the left; press ✕, Cancel or Escape (or save) and it
is gone again, returning the space to the list. Nothing else changed.

NEW IN 4.0 — A NEW FACE, THE SAME POWER
---------------------------------------
The window is now arranged like the old Shamela غرفة التحكم, but modernised:
one screen with three panels, right to left —
    categories  ·  the books of the chosen category  ·  the card of the chosen book
Everything you could do in 3.0 is still there, one click away:

  * pick a category on the right and its books appear at once, with the number of
    books beside every category, and "كل الكتب" on top to see the whole library;
  * the middle panel carries the search box, the hidden filter, the sort order and
    the pages; tick books there and the bulk tray slides up with the same actions
    as before (move, author + death, hide, append to the end of the category,
    refresh the index, delete);
  * the left panel is the book card — it appears only when a book is open, and
    vanishes again on ✕ / Cancel / Escape / Save — grouped into sections — main data,
    author, publication and display, extra data, بطاقة الكتاب — with the real
    published year shown next to the forced order number;
  * the side rail switches to the authors, the book order, the health check and
    the backups;
  * dark and light themes (the choice is remembered), the whole interface in
    Arabic (right to left) or English (left to right), a global search box on the
    top bar ("/" focuses it), and a phone-friendly layout where the card slides in
    as a sheet.

NEW IN 3.0 — THE DEATH FIELD AND INDEX VISIBILITY
-------------------------------------------------
* The death of an author is now a TEXT field, exactly as the Shamela treats it:
  a number for sorting plus the words the reader sees. These all work:
      1443 · ١٤٤٣ · بعد 272 · نحو 543 · ق 4 · ق 12 هـ · 2011 م · معاصر
  The editor shows what it understood before saving, and an existing author keeps
  his exact sorting number when you do not touch the text.
* Setting an author together with a death now also updates an author who already
  existed (before, the death was silently dropped).
* Before a new author is created, look-alike names are shown (أسامة / اسامة), so
  duplicates are not made by accident.
* When the search index cannot be refreshed, the message now says why (java too
  old, store/book missing, the java error itself) and the reason is written to
  editor.log. Nothing about the index failure is silent any more.

NEW IN 2.0 — DIAGNOSIS
----------------------
Something went wrong and the interface only said "error"? The terminal now has the
whole story:

    ./run.sh --diagnose              check the program, the library and the tools;
                                     every line is [ ok ], [warn] or [FAIL] with a ↳ fix
    ./run.sh --selftest              make every kind of edit on a COPY of your library,
                                     so you know whether the fault is in the editor or
                                     in the data
    ./run.sh --list-errors           the errors recorded so far
    ./run.sh --verbose               run as usual, printing every request
    ./run.sh --fix-dates --dry-run   dates the Shamela cannot render (it needs
                                     DDMMYYYY, month 01..12) — and --fix-dates repairs them

Every error message in the interface now carries an id like [error id E-1113-174147-1];
the traceback with that id is written to editor.log next to run.sh, and shown in the
Health-check tab.

STARTING IT
-----------
    ./run.sh                                  (find the library by itself)
    ./run.sh --app-home ~/shamela             (the folder that holds database/master.db)
    ./run.sh --help                           (all options)

then open  http://127.0.0.1:8765/  in the browser (it usually opens by itself).

Requirements: python3 (3.8 or newer) — and no pip package for anything the editor itself
does: it reads txt / rtf / docx / html itself (no lxml, no python-docx). Java 21 is
optional and only needed for three things: refreshing the search index after renaming,
editing the book card (بطاقة الكتاب), and writing a merged or imported book (their text
lives in the index). Reading and inspecting text files before an import works without it.
Importing .bok files is the one exception, because a .bok IS an Access database: that path
needs `pip install access_parser` (in a venv beside the library — both launchers find it
without activation) plus bok2shamela.py in the tool folder. Without Java everything else still works, the editor
just says so.

CLOSE THE SHAMELA PROGRAM WHILE EDITING, and start it again afterwards so it reads
the new data. The editor takes a backup before every change, but only one program
should write to master.db at a time.

FILES
-----
    screenshots/            (1–5 were taken on 4.1 — the filter added in 4.3 is the extra
                            dropdown next to «المخفية» and is not in those pictures; 6–8
                            are the merge dialog as it looks from 4.9)
                            1-two-panels-light.png · 2-book-card-open.png · 3-book-card-dark.png
                            4-english-two-panels.png · 5-narrow-window.png
                            6-merge-dialog-dark.png · 7-merge-dialog-light.png
                            8-merge-dialog-before-after.png  (4.8 white box / 4.9 themed box)
                            9-old-library-scan.png · 10-old-library-duplicates.png
                            11-old-library-progress.png · 12-old-library-arabic.png  (4.10,
                            with the 4.10.1 duplicate groups)
                            16-author-index-dry-ar.png · 17-author-index-written-ar.png
                            18-author-index-en.png  (4.11.13, the author-index step)
                            19-categories-follow-the-filter-ar.png · 20-nuke-from-library-tab-ar.png
                            (4.11.14, the filtered category column and the wipe dialog)
    VERSION                4.11.14
    run.sh                 launcher (linux/macOS) — finds the right python
    run.command            macOS launcher — double-click it (run.sh + a window that stays open)
    run.bat                launcher (Windows) — finds python 3 and java 21
    tools/shamela_editor.py  the whole program (one file, standard library only)
    tools/textimport.py      reads txt / rtf / docx / html / zip into pages and titles
    tools/oldvol.py          reads a 600 MB volume file page by page (4.11.10) — 0.2 s and
                             ~30 MB per file, one book at a time
    tools/AuthorDoc.java     writes an author's card into the app's own index (4.11.13);
                             shipped with AuthorDoc.class, so nothing is built on your machine
    tools/olddb.py           reads an old Shamela catalogue (read-only) and reports what an
                             import would add, skip and fail — run with the venv python that
                             has access_parser
    ui/                    the interface (HTML/CSS/JS, no internet needed)
    EDITOR-GUIDE.md        full guide — read this one
    EDITOR-GUIDE.ar.md     الدليل الكامل بالعربية
    DIAGNOSE.md            the diagnosis commands, one page
    DIAGNOSE.ar.md         أوامر التشخيص في صفحة واحدة
    README.ar.txt          هذا الملف بالعربية
    editor.log             every error the editor saw, with tracebacks

WHERE THE DATA GOES
-------------------
    <library>/database/master.db                  the catalogue (edited in place)
    <library>/database/backups/                   one master-*.db per change
    <library>/database/shamela-editor.json        forced orders + settings
    ~/.shamela-editor.json                        remembers the last library

The Shamela program reads exactly these tables, which is all the editor touches:
    category(category_id, category_name, category_order)
    book(book_id, book_name, book_category, main_author, authors, book_date, hidden, printed, meta_data, ...)
    author(author_id, author_name, death_number, death_text, alpha)
    author_book(author_id, book_id)        coauthor_book(author_id, book_id)

frozen-version policy, same as the importer: this folder is v1 and is not edited
in place. Later work goes into shamela-editor-v2/ and Drive folder editor/v2/.
