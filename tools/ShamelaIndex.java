/*
 * ShamelaIndex — writes/reads the Apache Lucene indexes used by the new
 * Shamela (shamela.ws) desktop app for book *content*.
 *
 * The app keeps book text nowhere else: the per-book SQLite file only holds
 * page numbers and the title tree; the actual page text lives in the Lucene
 * index at  <app home>/database/store/page   (and title text in .../store/title).
 *
 * This tool reproduces, byte-for-byte in schema terms, the documents that the
 * app's own engine.Book.updatePage() / updateTitle() produce:
 *
 *   page doc : id(ID) book_key(KEY) date(ORD) author(ORD) book(ORD)
 *              [book_up(ORD) group(ORD) group_order(ORD)] page(ORD)
 *              body(TEXT) [foot(TEXT) comment(TEXT)]
 *              m_body/m_foot/m_comment (ANALYSE)
 *              n_body/n_foot/n_comment (ANALYSE)
 *   title doc: same base fields + page(ORD) body(TEXT) m_body n_body parent(KEY)
 *
 * FieldType meanings (copied from engine.FieldType):
 *   ORD     = numeric DocValues, not stored, not indexed
 *   ID      = stored, indexed as one term
 *   TEXT    = stored, tokenized, positions   (this is what the reader displays)
 *   ANALYSE = tokenized, positions, not stored
 *   STORE   = stored only
 *   KEY     = indexed as one term, not stored
 *
 * Build:  javac -cp lucene-core-10.4.0.jar ShamelaIndex.java
 * Usage:
 *   java -cp .:lucene-core-10.4.0.jar ShamelaIndex fields  <indexDir>
 *   java -cp .:lucene-core-10.4.0.jar ShamelaIndex dump    <indexDir> [limit]
 *   java -cp .:lucene-core-10.4.0.jar ShamelaIndex count   <indexDir>
 *   java -cp .:lucene-core-10.4.0.jar ShamelaIndex add     <storeDir> <payloadFile>
 *   java -cp .:lucene-core-10.4.0.jar ShamelaIndex delete  <storeDir> <bookId>
 *
 * Payload format (tab separated, base64 for any text, one record per line):
 *   BOOK   <bookId> <date> <author> <bookUp|0> <group|0> <groupOrder|0>
 *   PAGE   <pageId> <b64 body> <b64 foot> <b64 comment>
 *   TITLE  <titleId> <pageOrd> <parentKey> <b64 body>
 *   END
 */
import org.apache.lucene.analysis.Analyzer;
import org.apache.lucene.analysis.Tokenizer;
import org.apache.lucene.analysis.TokenStream;
import org.apache.lucene.analysis.tokenattributes.CharTermAttribute;
import org.apache.lucene.analysis.tokenattributes.PositionIncrementAttribute;
import org.apache.lucene.analysis.tokenattributes.OffsetAttribute;
import org.apache.lucene.document.*;
import org.apache.lucene.index.*;
import org.apache.lucene.search.*;
import org.apache.lucene.store.*;
import org.apache.lucene.util.BytesRef;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public class ShamelaIndex {

    static final int ORD = 1, ID = 2, TEXT = 3, ANALYSE = 4, STORE = 5, KEY = 6;

    /* ------------------------------------------------------------------ */
    /* field types, mirroring engine.Field                                 */
    /* ------------------------------------------------------------------ */
    static FieldType ft(int t) {
        FieldType f = new FieldType();
        f.setStoreTermVectorOffsets(false);
        f.setStoreTermVectorPayloads(false);
        f.setStoreTermVectorPositions(false);
        f.setStoreTermVectors(false);
        f.setOmitNorms(true);
        f.setStored(t == ID || t == TEXT || t == STORE);
        f.setDocValuesType(t == ORD ? DocValuesType.NUMERIC : DocValuesType.NONE);
        if (t == TEXT || t == ANALYSE) {
            f.setTokenized(true);
            f.setIndexOptions(IndexOptions.DOCS_AND_FREQS_AND_POSITIONS);
        } else {
            f.setTokenized(false);
            f.setIndexOptions((t == STORE || t == ORD) ? IndexOptions.NONE : IndexOptions.DOCS);
        }
        f.freeze();
        return f;
    }

    static final FieldType ORD_T = ft(ORD), ID_T = ft(ID), TEXT_T = ft(TEXT),
            ANALYSE_T = ft(ANALYSE), STORE_T = ft(STORE), KEY_T = ft(KEY);

    /* ORD == numeric DocValues only (engine.FieldType.ORD): a plain Field
       cannot carry a numeric value, NumericDocValuesField is the exact
       equivalent of what the app's wrapper produces. */
    static void addOrd(Document d, String name, long value) {
        d.add(new NumericDocValuesField(name, value));
    }

    static void addStr(Document d, String name, int type, String value) {
        if (value == null) return;
        d.add(new Field(name, value, type == ID ? ID_T : type == KEY ? KEY_T
                : type == TEXT ? TEXT_T : type == ANALYSE ? ANALYSE_T : STORE_T));
    }

    /* ------------------------------------------------------------------ */
    /* Arabic-ish analyzer for the tokenized fields                        */
    /* ------------------------------------------------------------------ */
    static class ArabicAnalyzer extends Analyzer {
        @Override
        protected TokenStreamComponents createComponents(String fieldName) {
            return new TokenStreamComponents(new ArabicTokenizer());
        }
    }

    static class ArabicTokenizer extends Tokenizer {
        private final CharTermAttribute term = addAttribute(CharTermAttribute.class);
        private final PositionIncrementAttribute posInc = addAttribute(PositionIncrementAttribute.class);
        private final StringBuilder sb = new StringBuilder();
        private int cp;
        private boolean pending = false;

        @Override
        public boolean incrementToken() throws IOException {
            while (true) {
                if (!pending) { cp = input.read(); }
                pending = false;
                while (cp != -1 && !isWordChar(cp)) { cp = input.read(); }
                if (cp == -1) return false;
                sb.setLength(0);
                boolean hasLetterOrDigit = false;
                while (cp != -1 && isWordChar(cp)) {
                    int n = normalise(cp);
                    if (n >= 0) {
                        sb.appendCodePoint(n);
                        if (Character.isLetter(n) || Character.isDigit(n)) hasLetterOrDigit = true;
                    }
                    cp = input.read();
                }
                pending = (cp == -1);   /* nothing left to skip */
                if (hasLetterOrDigit) {
                    term.setEmpty().append(sb);
                    posInc.setPositionIncrement(1);
                    return true;
                }
            }
        }

        private boolean isWordChar(int c) {
            return Character.isLetterOrDigit(c) || isDiacritic(c);
        }

        private boolean isDiacritic(int c) {
            return (c >= 0x0610 && c <= 0x061A) || (c >= 0x064B && c <= 0x065F)
                    || c == 0x0670 || c == 0x06D6 || (c >= 0x06DF && c <= 0x06E8)
                    || (c >= 0x06EA && c <= 0x06ED) || c == 0x0640;
        }

        /* unify alef / hamza / ya / ta-marbuta and drop tashkeel */
        private int normalise(int c) {
            if (isDiacritic(c)) return -1;
            switch (c) {
                case 0x0622: case 0x0623: case 0x0625: case 0x0671: return 0x0627; /* آأإٱ -> ا */
                case 0x0649: return 0x064A;                                       /* ى -> ي */
                case 0x0629: return 0x0647;                                       /* ة -> ه */
                case 0x0624: return 0x0648;                                       /* ؤ -> و */
                case 0x0626: return 0x064A;                                       /* ئ -> ي */
                default: return Character.toLowerCase(c);
            }
        }
    }

    /* ------------------------------------------------------------------ */
    /* helpers                                                             */
    /* ------------------------------------------------------------------ */
    /*
     * Analyzers.
     *
     * This is where 2.4 differs from every earlier version.  Until 2.3 the
     * visible fields (body/foot/comment/hint, single/double/author) were indexed
     * with Lucene's WhitespaceAnalyzer, i.e. every Arabic word went into the
     * index *raw*: «أسامة» was the single term  0623 0633 0627 0645 0629.
     *
     * The app does not do that.  engine.Analyzer.wrapper() gives those fields
     * Analyzer.shamela() = ws.shamela.CustomAnalyzer("letter", charFilters(...),
     * {ابن -> بن}).  That analyzer's char filters do not simply fold hamza:
     * every map value is a *quoted* string ("ا", "ه", …), and NormalizeCharMap
     * inserts those quote characters verbatim.  The letter tokenizer then splits
     * on them, so the app stores «أسامة» as three terms  [ا][سام][ه]  and
     * «مؤسسة» as [م][و][سس][ه].  A search for «أسامة» is analysed the same way
     * and runs as a phrase over those fragments — which is why the reader finds
     * the word in the app's own books, and why a raw, whole-word index answers
     * 0 hits for exactly the words that contain أ/إ/آ/ؤ/ئ/ة/ى.
     *
     * So: index the way the app indexes, or the app cannot read it.
     *
     *   -Dshamela.analyzer=app      (default) the app's own analyzers:
     *                               CustomAnalyzer("letter", …) for the visible
     *                               fields, MorphologyAnalyzer for m_*, plain
     *                               whitespace for n_*.
     *   -Dshamela.analyzer=white    old behaviour (whitespace body).  Kept only
     *                               to reproduce old indexes; NOT readable for
     *                               hamza words.
     *   -Dshamela.analyzer=builtin  nothing but the built-in normalizer.
     *
     * Everything is loaded reflectively so this file compiles with lucene-core
     * alone; the char maps themselves come from ShamelaMaps.java, generated from
     * the app's engine.py by tools/gen_maps.py.  Any failure falls back to the
     * built-in normalizer (which at least folds hamza for exact single-word
     * queries, so the tool still runs on a machine without the app jars).
     */
    static Analyzer cachedAnalyzer = null;
    static boolean analyzerBuilt = false;

    static Analyzer tryConstruct(String cls, Object... ignored) {
        try {
            return (Analyzer) Class.forName(cls).getConstructor().newInstance();
        } catch (Throwable t) {
            return null;
        }
    }

    /** ws.shamela.CustomAnalyzer("letter", charFilters, synonyms) — engine.Analyzer.shamela() */
    static Analyzer appAnalyzer() {
        try {
            Analyzer a = (Analyzer) Class.forName("ws.shamela.CustomAnalyzer")
                    .getConstructor(String.class, java.util.LinkedHashSet.class,
                            java.util.LinkedHashSet.class)
                    .newInstance("letter", ShamelaMaps.shamela(), ShamelaMaps.synonyms());
            return probe(a, "body") ? a : null;
        } catch (Throwable t) {
            return null;
        }
    }

    /** ws.shamela.MorphologyAnalyzer() — engine.Analyzer.stem() without a stem store */
    static Analyzer appMorphAnalyzer() {
        try {
            Analyzer a = (Analyzer) Class.forName("ws.shamela.MorphologyAnalyzer")
                    .getConstructor().newInstance();
            return probe(a, "m_body") ? a : null;
        } catch (Throwable t) {
            return null;
        }
    }

    static boolean probe(Analyzer a, String field) {
        try {
            TokenStream ts = a.tokenStream(field, "بسم الله الرحمن الرحيم");
            ts.reset();
            int n = 0;
            while (ts.incrementToken()) n++;
            ts.end();
            ts.close();
            return n > 0;
        } catch (Throwable t) {
            return false;
        }
    }

    static Analyzer analyzer() {
        if (analyzerBuilt) return cachedAnalyzer;
        analyzerBuilt = true;
        String mode = System.getProperty("shamela.analyzer", "app");
        if (mode.equals("builtin")) {
            cachedAnalyzer = new ArabicAnalyzer();
            System.err.println("[ShamelaIndex] analyzer: built-in normalizer"
                    + " (NOT the app's - hamza words will not be searchable)");
            return cachedAnalyzer;
        }
        try {
            Analyzer white = tryConstruct("org.apache.lucene.analysis.core.WhitespaceAnalyzer");
            if (white == null) throw new ClassNotFoundException("WhitespaceAnalyzer");
            Map<String, Analyzer> perField = new HashMap<>();
            Analyzer text;                      /* body/foot/comment/hint/single/double/author */
            Analyzer morph;                     /* m_* mirrors                                  */
            String note;
            if (mode.equals("white")) {
                text = white;
                morph = new ArabicAnalyzer();
                note = "whitespace(body) + " + morph.getClass().getSimpleName() + "(m_*)"
                        + "  [old 2.3 behaviour: hamza words are NOT searchable]";
            } else {
                Analyzer appText = appAnalyzer();
                if (appText == null) throw new ClassNotFoundException("ws.shamela.CustomAnalyzer");
                text = appText;
                /* m_* mirrors: the app fills these with MorphologyAnalyzer, i.e.
                   Arabic *roots* from AlKhalil, reached through a stem-store cache.
                   Without that cache it costs ~5 s per page (measured), so the
                   default is the cheap built-in normalizer, which keeps the
                   mirrors consistent with the words and never stalls an import.
                   Root search ("بحث بالجذور") therefore stays approximate; ask
                   for the real thing with -Dshamela.analyzer.morph=native and
                   expect a long import. */
                morph = null;
                if ("native".equals(System.getProperty("shamela.analyzer.morph"))) {
                    morph = appMorphAnalyzer();
                    if (morph != null)
                        System.err.println("[ShamelaIndex] m_* mirrors: app MorphologyAnalyzer"
                                + " (roots; slow, roughly 5 s per page)");
                }
                if (morph == null) morph = new ArabicAnalyzer();
                note = "app CustomAnalyzer(letter) (body/foot/comment/hint/single/double)"
                        + " + " + morph.getClass().getSimpleName() + "(m_*)"
                        + " + whitespace(n_*)";
            }
            for (String f : new String[]{"body", "foot", "comment", "hint",
                    "single", "double", "author"})
                perField.put(f, text);
            for (String f : new String[]{"m_body", "m_foot", "m_comment", "m_hint"})
                perField.put(f, morph);
            Analyzer wrapper = (Analyzer) Class
                    .forName("org.apache.lucene.analysis.miscellaneous.PerFieldAnalyzerWrapper")
                    .getConstructor(Analyzer.class, Map.class)
                    .newInstance(white, perField);
            if (!probe(wrapper, "body") || !probe(wrapper, "m_body"))
                throw new IllegalStateException("analyzer probe failed");
            System.err.println("[ShamelaIndex] analyzer: " + note);
            cachedAnalyzer = wrapper;
            return cachedAnalyzer;
        } catch (Throwable t) {
            System.err.println("[ShamelaIndex] falling back to the built-in normalizer (" + t + ")");
            cachedAnalyzer = new ArabicAnalyzer();
            return cachedAnalyzer;
        }
    }

    static IndexWriter writer(String dirPath) throws IOException {
        FSDirectory dir = FSDirectory.open(Paths.get(dirPath));
        IndexWriterConfig cfg = new IndexWriterConfig(analyzer());
        cfg.setOpenMode(IndexWriterConfig.OpenMode.CREATE_OR_APPEND);
        cfg.setUseCompoundFile(true);
        return new IndexWriter(dir, cfg);
    }

    static String b64(String s) {
        if (s == null) return "-";
        return Base64.getEncoder().encodeToString(s.getBytes(StandardCharsets.UTF_8));
    }

    static String unb64(String s) {
        if (s == null || s.equals("-")) return null;
        return new String(Base64.getDecoder().decode(s), StandardCharsets.UTF_8);
    }

    /* ------------------------------------------------------------------ */
    /* base document (engine.Book._getDoc)                                 */
    /* ------------------------------------------------------------------ */
    static Document baseDoc(int bookId, long date, long author, long bookUp,
                            long group, long groupOrder) {
        Document d = new Document();
        addStr(d, "id", ID, "");                    /* replaced per record   */
        addStr(d, "book_key", KEY, Integer.toString(bookId));
        addOrd(d, "date", date);
        addOrd(d, "author", author);
        if (bookUp != 0) addOrd(d, "book_up", bookUp);
        if (group != 0) addOrd(d, "group", group);
        if (groupOrder != 0) addOrd(d, "group_order", groupOrder);
        addOrd(d, "book", bookId);
        addOrd(d, "page", 0);                       /* replaced per record   */
        return d;
    }

    /* the id/page fields are added first in the app; order inside a Lucene
       document is irrelevant for correctness, but keep one field per name    */
    static void setId(Document d, String id) {
        d.removeFields("id");
        d.add(new Field("id", id, ID_T));
    }

    static void setPage(Document d, String name, long value) {
        d.removeFields(name);
        addOrd(d, name, value);
    }

    static String digitsAsSpaces(String s) {
        if (s == null) return null;
        String r = s.replaceAll("\\D+", " ").trim();
        return r.isEmpty() ? null : r;
    }

    /* ---------------------------------------------------------------- */
    /* whole-word forms                                                   */
    /* ---------------------------------------------------------------- */
    /* The reader's query analyser need not split a word the way this index
       does (our `body` holds the app analyzer's fragments: «أسامة» is stored
       as the three consecutive tokens [ا][سام][ه]).  A query that keeps the
       word whole — or that folds the hamza but does not split — then matches
       nothing at all, which is exactly "the page is there, the window is
       empty".  Indexing the same text a second and third time as whole words
       (as typed, and with the letters folded the way the app folds them)
       makes the field answer either style of query.

       The extra forms live in the SAME field, in their own position blocks,
       so a phrase never spans two forms. */

    static boolean isArabicTashkeel(char c) {
        return (c >= 0x0610 && c <= 0x061A) || (c >= 0x064B && c <= 0x065F)
                || c == 0x0670 || c == 0x06D6 || (c >= 0x06DF && c <= 0x06E8)
                || (c >= 0x06EA && c <= 0x06ED) || c == 0x0640;
    }

    static String fold(String s) {
        StringBuilder b = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (isArabicTashkeel(c)) continue;
            switch (c) {
                /* (char): StringBuilder.append(int) writes the DECIMAL NUMBER, which is
                   how «أسامة» once became «1575سام1607» — the folded shape was garbage
                   and no reader could ever match it. */
                case 0x0623: case 0x0625: case 0x0622: case 0x0671: b.append((char) 0x0627); break; // أإآٱ -> ا
                case 0x0649: b.append((char) 0x064A); break;                                       // ى -> ي
                case 0x0624: b.append((char) 0x0648); break;                                       // ؤ -> و
                case 0x0626: b.append((char) 0x064A); break;                                       // ئ -> ي
                case 0x0629: b.append((char) 0x0647); break;                                       // ة -> ه
                default: b.append(Character.toLowerCase(c));
            }
        }
        return b.toString();
    }

    static List<String> words(String text) {
        List<String> out = new ArrayList<>();
        if (text == null) return out;
        StringBuilder cur = new StringBuilder();
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if (isArabicTashkeel(c)) continue;
            if (Character.isLetterOrDigit(c)) {
                cur.append(c);
            } else if (cur.length() > 0) {
                out.add(cur.toString());
                cur.setLength(0);
            }
        }
        if (cur.length() > 0) out.add(cur.toString());
        return out;
    }

    /* a TokenStream that emits the given words, one position each */
    static final class WordStream extends TokenStream {
        private final CharTermAttribute term = addAttribute(CharTermAttribute.class);
        private final org.apache.lucene.analysis.tokenattributes.PositionIncrementAttribute pos =
                addAttribute(org.apache.lucene.analysis.tokenattributes.PositionIncrementAttribute.class);
        private final List<String> tokens;
        private final int first;
        private int i = 0;

        WordStream(List<String> tokens, int firstPosition) {
            this.tokens = tokens;
            this.first = firstPosition;
        }

        @Override
        public boolean incrementToken() {
            if (i >= tokens.size()) return false;
            clearAttributes();
            term.setEmpty().append(tokens.get(i));
            pos.setPositionIncrement(i == 0 ? first : 1);
            i++;
            return true;
        }
    }

    static final FieldType WORDS_T;

    static {
        FieldType w = new FieldType();
        w.setStored(false);
        w.setTokenized(true);
        w.setOmitNorms(true);
        w.setIndexOptions(IndexOptions.DOCS_AND_FREQS_AND_POSITIONS);
        w.setStoreTermVectors(false);
        w.freeze();
        WORDS_T = w;
    }

    static final int RAW_BLOCK = 1 << 22, FOLD_BLOCK = 2 << 22;

    static void addWordForms(Document d, String name, String value) {
        List<String> raw = words(value);
        if (raw.isEmpty()) return;
        d.add(new Field(name, new WordStream(raw, RAW_BLOCK), WORDS_T));
        List<String> folded = new ArrayList<>(raw.size());
        for (String w : raw) folded.add(fold(w));
        d.add(new Field(name, new WordStream(folded, FOLD_BLOCK), WORDS_T));
    }

    static void addTextFields(Document d, String name, String value) {
        if (value == null || value.isEmpty()) return;
        addStr(d, name, TEXT, value);
        addWordForms(d, name, value);
        addStr(d, "m_" + name, ANALYSE, value);
        String n = digitsAsSpaces(value);
        if (n != null) addStr(d, "n_" + name, ANALYSE, n);
    }

    /* ------------------------------------------------------------------ */
    /* commands                                                            */
    /* ------------------------------------------------------------------ */
    static void cmdAdd(String storeDir, String payload) throws Exception {
        Map<String, String> head = null;
        List<String[]> pages = new ArrayList<>();
        List<String[]> titles = new ArrayList<>();
        try (BufferedReader r = new BufferedReader(new InputStreamReader(
                new FileInputStream(payload), StandardCharsets.UTF_8))) {
            String line;
            while ((line = r.readLine()) != null) {
                if (line.isEmpty() || line.startsWith("#")) continue;
                String[] p = line.split("\t", -1);
                switch (p[0]) {
                    case "BOOK":
                        head = new HashMap<>();
                        head.put("id", p[1]); head.put("date", p[2]);
                        head.put("author", p[3]); head.put("book_up", p[4]);
                        head.put("group", p[5]); head.put("group_order", p[6]);
                        break;
                    case "PAGE":  pages.add(p);  break;
                    case "TITLE": titles.add(p); break;
                    default: break;
                }
            }
        }
        if (head == null) throw new IllegalArgumentException("payload has no BOOK line");
        int bookId = Integer.parseInt(head.get("id"));
        long date = Long.parseLong(head.get("date"));
        long author = Long.parseLong(head.get("author"));
        long bookUp = Long.parseLong(head.get("book_up"));
        long group = Long.parseLong(head.get("group"));
        long gorder = Long.parseLong(head.get("group_order"));

        IndexWriter pw = writer(storeDir + "/page");
        IndexWriter tw = writer(storeDir + "/title");
        int np = 0, nt = 0;
        try {
            for (String[] p : pages) {
                int pageId = Integer.parseInt(p[1]);
                String body = unb64(p[2]), foot = unb64(p[3]), comment = unb64(p[4]);
                Document d = baseDoc(bookId, date, author, bookUp, group, gorder);
                setId(d, bookId + "-" + pageId);
                setPage(d, "page", pageId);
                addTextFields(d, "body", body);
                addTextFields(d, "foot", foot);
                addTextFields(d, "comment", comment);
                pw.updateDocument(new Term("id", bookId + "-" + pageId), d);
                np++;
            }
            for (String[] t : titles) {
                int titleId = Integer.parseInt(t[1]);
                long pageOrd = Long.parseLong(t[2]);
                String parent = t[3];
                String body = unb64(t[4]);
                Document d = baseDoc(bookId, date, author, bookUp, group, gorder);
                setId(d, bookId + "-" + titleId);
                setPage(d, "page", pageOrd);
                addTextFields(d, "body", body);
                if (parent == null || parent.equals("-") || parent.isEmpty()) parent = "0";
                addStr(d, "parent", KEY, parent);
                tw.updateDocument(new Term("id", bookId + "-" + titleId), d);
                nt++;
            }
            pw.commit();
            tw.commit();
        } finally {
            pw.close();
            tw.close();
        }
        System.out.println("added pages=" + np + " titles=" + nt + " for book " + bookId);
    }

    static void cmdDelete(String storeDir, String bookId) throws Exception {
        for (String leaf : new String[]{"book", "s_book"}) {
            java.nio.file.Path p = Paths.get(storeDir, leaf);
            if (!java.nio.file.Files.isDirectory(p)) continue;
            try (IndexWriter w = writer(p.toString())) {
                w.deleteDocuments(new Term("id", bookId));
                w.commit();
            }
        }
        for (String idx : new String[]{"page", "title"}) {
            Path p = Paths.get(storeDir, idx);
            if (!Files.isDirectory(p)) continue;
            IndexWriter w = writer(p.toString());
            long n = w.deleteDocuments(new Term("book_key", bookId));
            w.commit();
            w.close();
            System.out.println("deleted " + n + " docs from " + idx);
        }
    }

    static void cmdFields(String dirPath) throws Exception {
        try (DirectoryReader r = DirectoryReader.open(
                FSDirectory.open(Paths.get(dirPath)))) {
            LeafReader lr = r.leaves().get(0).reader();
            FieldInfos fis = lr.getFieldInfos();
            System.out.println("maxDoc=" + r.maxDoc() + "  numDocs=" + r.numDocs()
                    + "  segments=" + r.leaves().size());
            List<String> names = new ArrayList<>();
            for (FieldInfo fi : fis) names.add(fi.name);
            Collections.sort(names);
            for (String n : names) {
                FieldInfo fi = fis.fieldInfo(n);
                System.out.printf("%-14s index=%-28s dv=%-8s%n",
                        fi.name, fi.getIndexOptions(), fi.getDocValuesType());
            }
        }
    }

    static void cmdCount(String dirPath) throws Exception {
        try (DirectoryReader r = DirectoryReader.open(
                FSDirectory.open(Paths.get(dirPath)))) {
            System.out.println("numDocs=" + r.numDocs() + " maxDoc=" + r.maxDoc()
                    + " segments=" + r.leaves().size());
        }
    }

    static void cmdDump(String dirPath, int limit) throws Exception {
        try (DirectoryReader r = DirectoryReader.open(
                FSDirectory.open(Paths.get(dirPath)))) {
            StoredFields sf = r.storedFields();
            int n = Math.min(limit, r.maxDoc());
            for (int i = 0; i < n; i++) {
                Document d = sf.document(i);
                StringBuilder sb = new StringBuilder("doc#").append(i).append("  ");
                for (IndexableField f : d.getFields()) {
                    String v = f.stringValue();
                    if (v == null) continue;
                    if (v.length() > 160) v = v.substring(0, 160) + "…";
                    sb.append(f.name()).append('=').append(v.replace("\r", "\\r")
                            .replace("\n", "\\n")).append("  ");
                }
                System.out.println(sb);
            }
        }
    }

    static void cmdDumpBook(String dirPath, String bookId, int limit) throws Exception {
        try (DirectoryReader r = DirectoryReader.open(
                FSDirectory.open(Paths.get(dirPath)))) {
            IndexSearcher searcher = new IndexSearcher(r);
            TopDocs td = searcher.search(new TermQuery(new Term("book_key", bookId)), limit);
            System.out.println("docs for book " + bookId + ": "
                    + searcher.count(new TermQuery(new Term("book_key", bookId))));
            StoredFields sf = r.storedFields();
            for (ScoreDoc sd : td.scoreDocs) {
                Document d = sf.document(sd.doc);
                StringBuilder sb = new StringBuilder("  ");
                for (IndexableField f : d.getFields()) {
                    String v = f.stringValue();
                    if (v == null) continue;
                    if (v.length() > 120) v = v.substring(0, 120) + "…";
                    sb.append(f.name()).append('=').append(v.replace("\r", "\\r")).append("  ");
                }
                System.out.println(sb);
            }
        }
    }


    /* ------------------------------------------------------------------ */
    /* book / s_book documents -- engine.Importer.addBook                   */
    /*                                                                     */
    /* The reader calls CoreDb().bookBetaka() *before* it creates the tab, */
    /* and that reads getElement('bibliography', id) ->                      */
    /* getField("book", "body_store", id).  When the book index has no      */
    /* document the lookup answers None and bookBetaka dies on len(None),   */
    /* so the tab never appears: the book is listed but cannot be opened.   */
    /* ------------------------------------------------------------------ */
    /* bookdump <storeDir> <indexName> <bookId> — what one book's metadata document holds. */
    static void cmdBookDump(String storeDir, String indexName, String bookId) throws Exception {
        Path dir = Paths.get(storeDir, indexName);
        if (!Files.exists(dir)) {
            System.out.println("MISSING\tno index " + indexName);
            return;
        }
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(dir))) {
            IndexSearcher searcher = new IndexSearcher(r);
            TopDocs td = searcher.search(new TermQuery(new Term("id", bookId)), 1);
            if (td.scoreDocs.length == 0) {
                System.out.println("MISSING\t" + indexName + ": no document id=" + bookId);
                return;
            }
            Document d = r.storedFields().document(td.scoreDocs[0].doc);
            java.util.TreeMap<String, IndexableField> m = new java.util.TreeMap<>();
            for (IndexableField f : d.getFields()) m.put(f.name(), f);
            for (IndexableField f : m.values()) {
                String v = f.stringValue();
                String flags = f.fieldType().stored() ? "stored" : "not-stored";
                if (f.fieldType().indexOptions() != IndexOptions.NONE)
                    flags += "," + f.fieldType().indexOptions();
                System.out.println("meta\t" + f.name() + "\t" + flags
                        + "\tlen=" + (v == null ? 0 : v.length()));
            }
            System.out.println("meta_docs=" + r.numDocs() + "\tsegments=" + r.leaves().size());
        }
    }

    static void cmdBookDoc(String storeDir, String metaFile) throws Exception {
        java.util.Map<String, String> m = new java.util.LinkedHashMap<>();
        for (String line : java.nio.file.Files.readAllLines(
                Paths.get(metaFile), java.nio.charset.StandardCharsets.UTF_8)) {
            if (line.isEmpty()) continue;
            int tab = line.indexOf('\t');
            if (tab < 0) continue;
            String v = line.substring(tab + 1);
            v = new String(java.util.Base64.getDecoder().decode(v),
                    java.nio.charset.StandardCharsets.UTF_8);
            m.put(line.substring(0, tab), v);
        }
        String id = m.get("id");
        String name = m.getOrDefault("name", "");
        String authorNames = m.getOrDefault("author_names", "");
        String biblio = m.getOrDefault("bibliography", "");
        String hint = m.getOrDefault("hint", "");
        long date = Long.parseLong(m.getOrDefault("date", "99999"));
        long author = Long.parseLong(m.getOrDefault("author", "0"));

        // --- s_book : id + single/double name forms (app fragments + whole raw/folded words) ---
        Document shortDoc = new Document();
        addStr(shortDoc, "id", ID, id);
        addStr(shortDoc, "single", ANALYSE, name);
        addWordForms(shortDoc, "single", name);
        String dbl = name + " " + authorNames;
        addStr(shortDoc, "double", ANALYSE, dbl);
        addWordForms(shortDoc, "double", dbl);
        try (IndexWriter w = writer(Paths.get(storeDir, "s_book").toString())) {
            w.updateDocument(new Term("id", id), shortDoc);
            w.commit();
        }

        // --- book : metadata + the bibliography text the betaka panel reads ---
        Document d = new Document();
        addStr(d, "id", ID, id);
        addOrd(d, "date", date);
        addOrd(d, "author", author);
        addOrd(d, "book", Long.parseLong(id));
        String analyzed = name + " " + authorNames + " " + biblio;
        addStr(d, "body", ANALYSE, analyzed);
        addWordForms(d, "body", analyzed);
        addStr(d, "m_body", ANALYSE, analyzed);
        addStr(d, "body_store", STORE, biblio);
        String nField = biblio.replaceAll("\\D+", " ").trim();
        if (!nField.isEmpty()) addStr(d, "n_body", ANALYSE, biblio);
        if (!hint.isEmpty()) {
            addStr(d, "hint", TEXT, hint);
            addStr(d, "m_hint", ANALYSE, hint);
            String nHint = hint.replaceAll("\\D+", " ").trim();
            if (!nHint.isEmpty()) addStr(d, "n_hint", ANALYSE, nHint);
        }
        try (IndexWriter w = writer(Paths.get(storeDir, "book").toString())) {
            w.updateDocument(new Term("id", id), d);
            w.commit();
        }
        System.out.println("book metadata written for " + id);
    }

    /* get <indexDir> <id> [field ...] -- exactly what engine.getField/getDoc do */
    static void cmdGet(String dirPath, String id, String[] fields) throws Exception {
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(dirPath)))) {
            IndexSearcher searcher = new IndexSearcher(r);
            TopDocs td = searcher.search(new TermQuery(new Term("id", id)), 1);
            if (td.scoreDocs.length == 0) {
                System.out.println("MISSING");
                return;
            }
            Document d = r.storedFields().document(td.scoreDocs[0].doc);
            if (fields.length == 0) {
                for (IndexableField f : d.getFields())
                    System.out.println(f.name() + "=" + f.stringValue());
                return;
            }
            for (String f : fields) {
                String v = d.get(f);
                System.out.println(f + "=" + (v == null ? "<null>" : v));
            }
        }
    }

    /* export <storeDir> <bookId> <outFile>
     *
     * Dump one book's documents straight out of the indexes as a payload the
     * `add` command can take back: the page text (body/foot/comment are stored,
     * so nothing is lost) and the title text.  Used by `reindex` to rebuild an
     * already-installed book with the app's analyzers — no .bok needed.        */
    static void cmdExport(String storeDir, String bookId, String outFile) throws Exception {
        StringBuilder out = new StringBuilder();
        long date = -1, author = -1, bookUp = 0, group = 0, gorder = 0;
        int pages = 0, titles = 0;
        for (String which : new String[]{"page", "title"}) {
            String dirPath = Paths.get(storeDir, which).toString();
            if (!Files.isDirectory(Paths.get(dirPath))) continue;
            try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(dirPath)))) {
                IndexSearcher searcher = new IndexSearcher(r);
                TopDocs td = searcher.search(new TermQuery(new Term("book_key", bookId)),
                        Integer.MAX_VALUE);
                StoredFields sf = r.storedFields();
                for (ScoreDoc sd : td.scoreDocs) {
                    Document d = sf.document(sd.doc);
                    LeafReaderContext ctx = null;
                    for (LeafReaderContext c : r.leaves())
                        if (c.docBase <= sd.doc && sd.doc < c.docBase + c.reader().maxDoc()) ctx = c;
                    int localDoc = sd.doc - ctx.docBase;
                    NumericDocValues dv = ctx.reader().getNumericDocValues("page");
                    long pageOrd = dv == null ? 0 : (dv.advanceExact(localDoc) ? dv.longValue() : 0);
                    NumericDocValues dvDate = ctx.reader().getNumericDocValues("date");
                    NumericDocValues dvAuthor = ctx.reader().getNumericDocValues("author");
                    NumericDocValues dvUp = ctx.reader().getNumericDocValues("book_up");
                    NumericDocValues dvGroup = ctx.reader().getNumericDocValues("group");
                    NumericDocValues dvGorder = ctx.reader().getNumericDocValues("group_order");
                    if (dvDate != null && dvDate.advanceExact(localDoc)) date = dvDate.longValue();
                    if (dvAuthor != null && dvAuthor.advanceExact(localDoc)) author = dvAuthor.longValue();
                    if (dvUp != null && dvUp.advanceExact(localDoc)) bookUp = dvUp.longValue();
                    if (dvGroup != null && dvGroup.advanceExact(localDoc)) group = dvGroup.longValue();
                    if (dvGorder != null && dvGorder.advanceExact(localDoc)) gorder = dvGorder.longValue();
                    String id = d.get("id");
                    String ord = id == null ? "0" : id.replaceFirst("^\\d+-", "");
                    if (which.equals("page")) {
                        out.append("PAGE\t").append(ord).append('\t')
                           .append(b64(d.get("body"))).append('\t')
                           .append(b64(d.get("foot"))).append('\t')
                           .append(b64(d.get("comment"))).append('\n');
                        pages++;
                    } else {
                        out.append("TITLE\t").append(ord).append('\t').append(pageOrd)
                           .append("\t-\t").append(b64(d.get("body"))).append('\n');
                        titles++;
                    }
                }
            }
        }
        if (date < 0) {
            System.err.println("[ShamelaIndex] no documents found for book " + bookId);
            System.exit(3);
        }
        String head = "META\t" + date + "\t" + author + "\t" + bookUp + "\t"
                + group + "\t" + gorder + "\n";
        try (Writer w = new OutputStreamWriter(new FileOutputStream(outFile),
                StandardCharsets.UTF_8)) {
            w.write(head);
            w.write(out.toString());
        }
        System.out.println("exported pages=" + pages + " titles=" + titles
                + " -> " + outFile);
    }

    /* check <storeDir> <bookId>
     *
     * Is this book indexed the way the app searches?  Take a word out of the
     * book that contains a hamza (or a ta-marbuta / alef-maqsura: the letters the
     * app's char filters chop on), analyse it exactly as the reader analyses a
     * query, and see whether it finds itself.  A raw, whitespace-tokenised index
     * answers 0 for precisely those words, which is the "some words are not
     * searchable after import" report.
     */
    static void cmdCheck(String storeDir, String bookId) throws Exception {
        Analyzer qa = appAnalyzer();
        if (qa == null) {
            System.out.println("ANALYZER-MISSING");
            return;
        }
        String dirPath = Paths.get(storeDir, "page").toString();
        String word = null, pageId = null;
        long total = 0;
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(dirPath)))) {
            IndexSearcher searcher = new IndexSearcher(r);
            TopDocs td = searcher.search(new TermQuery(new Term("book_key", bookId)), 40);
            total = searcher.count(new TermQuery(new Term("book_key", bookId)));
            StoredFields sf = r.storedFields();
            for (ScoreDoc sd : td.scoreDocs) {
                String body = sf.document(sd.doc).get("body");
                if (body == null) continue;
                for (String w : body.split("[^\\p{L}\\p{M}]+")) {
                    if (w.length() < 4) continue;
                    boolean interesting = false;
                    for (int i = 0; i < w.length(); i++) {
                        char c = w.charAt(i);
                        if (c == 0x0623 || c == 0x0624 || c == 0x0625 || c == 0x0622
                                || c == 0x0626 || c == 0x0629 || c == 0x0649) {
                            interesting = true;
                            break;
                        }
                    }
                    if (!interesting) continue;
                    List<String> tk = analyzeTokens(qa, w);
                    if (tk.size() >= 3) { word = w; pageId = sf.document(sd.doc).get("id"); break; }
                }
                if (word != null) break;
            }
            if (word == null) {
                System.out.println("NOSAMPLE\tpagestotal=" + total);
                return;
            }
            List<String> tk = analyzeTokens(qa, word);
            BooleanQuery q = new BooleanQuery.Builder()
                    .add(new PhraseQuery("body", tk.toArray(new String[0])), BooleanClause.Occur.MUST)
                    .add(new TermQuery(new Term("book_key", bookId)), BooleanClause.Occur.MUST)
                    .build();
            int hits = searcher.count(q);
            System.out.println("word=" + word + "\ttokens=" + tk.size()
                    + "\thits=" + hits + "\tpagestotal=" + total + "\tpage=" + pageId);
        }
    }

    static List<String> analyzeTokens(Analyzer a, String text) throws Exception {
        return analyzeTokens(a, "body", text);
    }

    static List<String> analyzeTokens(Analyzer a, String field, String text) throws Exception {
        List<String> out = new ArrayList<>();
        try (TokenStream ts = a.tokenStream(field, text)) {
            CharTermAttribute t = ts.addAttribute(CharTermAttribute.class);
            ts.reset();
            while (ts.incrementToken()) out.add(t.toString());
            ts.end();
        }
        return out;
    }

    /* sample <storeDir> <bookId> <pageCount>
     *
     * The stored body text of the first N pages of one book, base64, one page per
     * line.  Used to test a word list against something (the app's stem store)
     * without needing the structure file, whose text is not kept there.
     */
    static void cmdSample(String storeDir, String bookId, String count) throws Exception {
        String dirPath = Paths.get(storeDir, "page").toString();
        int want = Integer.parseInt(count);
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(dirPath)))) {
            IndexSearcher searcher = new IndexSearcher(r);
            StoredFields sf = r.storedFields();
            TopDocs td = searcher.search(new TermQuery(new Term("book_key", bookId)), want);
            for (ScoreDoc sd : td.scoreDocs) {
                Document d = sf.document(sd.doc);
                String body = d.get("body");
                System.out.println(b64(body == null ? "" : body));
            }
        }
    }

    /* pages <storeDir> [bookId]
     *
     * Which books really have documents in the page index, how many, and one page
     * id from each — the id to hand to `doccompare --other`, and the fastest way
     * to see that a book is only a catalogue row and was never written.
     */
    static void cmdPages(String storeDir) throws Exception {
        String dirPath = Paths.get(storeDir, "page").toString();
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(dirPath)))) {
            IndexSearcher searcher = new IndexSearcher(r);
            StoredFields sf = r.storedFields();
            Terms bk = MultiTerms.getTerms(r, "book_key");
            if (bk == null) {
                System.out.println("NONE\ttotal=" + r.maxDoc());
                return;
            }
            TermsEnum te = bk.iterator();
            StringBuilder out = new StringBuilder();
            int books = 0;
            long total = 0;
            while (true) {
                BytesRef term = te.next();
                if (term == null) break;
                String b = term.utf8ToString();
                TermQuery tq = new TermQuery(new Term("book_key", b));
                int n = searcher.count(tq);
                if (n == 0) continue;
                TopDocs td = searcher.search(tq, 1);
                String sample = td.scoreDocs.length > 0 ? sf.document(td.scoreDocs[0].doc).get("id") : "-";
                if (out.length() > 0) out.append(' ');
                out.append(b).append(':').append(n).append(':').append(sample);
                books++;
                total += n;
            }
            System.out.println("books=" + books + "\tdocs=" + total + "\tlist=" + out);
        }
    }

    /* query <storeDir> <base64 text> [bookId]
     *
     * Answer a search the way the reader answers it, and say where the word is:
     *   hits      = page documents the app's own query would return
     *   stored    = page documents whose stored text contains the word as typed
     *   books     = per-book hits, so one book can be compared with the rest
     * With no bookId it covers the whole index.  Use it when a search "returns
     * nothing": 0 stored pages means the word is not in those books at all;
     * stored > 0 with hits = 0 means the index is not written the way the app
     * searches (see `reindex`).
     */
    /* sig <storeDir> <base64 word>
     *
     * The fingerprint of one word in one page index, so two indexes can be
     * compared without moving any text around:
     *   doc     = a page document that holds the word (or MISSING)
     *   per field: the analyser's tokens and how many documents hold each of
     *   them (df), whether the page holds them, and their positions there
     *   stored  = pages whose stored text contains the word as typed
     * Everything Arabic is base64.  Compare an index the app wrote with one this
     * tool wrote: `refdiff` does exactly that.
     */
    static void cmdSig(String storeDir, String text) throws Exception {
        Analyzer qa = appAnalyzer();
        if (qa == null) {
            System.out.println("ANALYZER-MISSING");
            return;
        }
        List<String> toks = analyzeTokens(qa, "body", text);
        StringBuilder tb = new StringBuilder();
        for (String t : toks) {
            if (tb.length() > 0) tb.append(' ');
            tb.append(b64(t));
        }
        String dirPath = Paths.get(storeDir, "page").toString();
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(dirPath)))) {
            IndexSearcher searcher = new IndexSearcher(r);
            System.out.println("docs=" + r.numDocs() + "\tsegments=" + r.leaves().size()
                    + "\ttokens=" + toks.size() + "\ttokens_b64=" + tb);
            String[] fields = {"body", "foot", "comment", "hint", "single", "double", "m_body", "n_body"};
            Terms bk = MultiTerms.getTerms(r, "book_key");
            System.out.println("books=" + (bk == null ? 0 : r.getDocCount("book_key")));
            /* where the phrase (or the single term) lands */
            int hits = -1;
            String hitId = "-";
            for (String f : fields) {
                FieldInfos fis = r.leaves().get(0).reader().getFieldInfos();
                if (fis.fieldInfo(f) == null) {
                    System.out.println("field\t" + f + "\tABSENT");
                    continue;
                }
                StringBuilder dfl = new StringBuilder();
                for (String t : toks) {
                    int df = r.docFreq(new Term(f, t));
                    dfl.append(b64(t)).append(':').append(df).append(' ');
                }
                int ph = toks.isEmpty() ? -1 : searcher.count(phraseQuery(String.join(" ", toks), f));
                System.out.println("field\t" + f + "\t" + fis.fieldInfo(f).getIndexOptions()
                        + "\tphrase=" + ph + "\tdf=" + dfl.toString().trim());
                if (f.equals("body") && ph > 0) {
                    hits = ph;
                    TopDocs td = searcher.search(phraseQuery(String.join(" ", toks), f), 1);
                    if (td.scoreDocs.length > 0)
                        hitId = r.storedFields().document(td.scoreDocs[0].doc).get("id");
                }
            }
            if (hitId.equals("-")) {
                for (String candidate : new String[]{text, fold(text)}) {
                    for (String f : new String[]{"body", "m_body"}) {
                        if (hitId.equals("-")) {
                            TopDocs td = searcher.search(new TermQuery(new Term(f, candidate)), 1);
                            if (td.scoreDocs.length > 0)
                                hitId = r.storedFields().document(td.scoreDocs[0].doc).get("id");
                        }
                    }
                }
            }
            long rawHits = 0, foldHits = 0;
            for (String f : new String[]{"body", "m_body"}) {
                rawHits += searcher.count(new TermQuery(new Term(f, text)));
                foldHits += searcher.count(new TermQuery(new Term(f, fold(text))));
            }
            System.out.println("shapes\tsplit=" + (hits < 0 ? 0 : hits)
                    + "\tas_typed=" + rawHits + "\tfolded=" + foldHits);
            System.out.println("phrase_hits=" + hits + "\tsample_id=" + hitId);
            /* the tokens of that very page, per field: what is really in the index */
            if (!hitId.equals("-")) {
                TopDocs one = searcher.search(new TermQuery(new Term("id", hitId)), 1);
                if (one.scoreDocs.length > 0) {
                    int docId = one.scoreDocs[0].doc;
                    LeafReaderContext ctx = null;
                    for (LeafReaderContext c : r.leaves())
                        if (c.docBase <= docId && docId < c.docBase + c.reader().maxDoc()) ctx = c;
                    LeafReader leaf = ctx.reader();
                    int local = docId - ctx.docBase;
                    for (String f : fields) {
                        Terms tv = leaf.terms(f);
                        if (tv == null) continue;
                        TermsEnum te = tv.iterator();
                        StringBuilder out = new StringBuilder();
                        int shown = 0;
                        while (te.next() != null && shown < 60) {
                            try {
                                PostingsEnum pe = te.postings(null, PostingsEnum.FREQS);
                                if (pe != null && pe.advance(local) == local) {
                                    out.append(te.term().utf8ToString())
                                       .append(':').append(pe.freq()).append(' ');
                                    shown++;
                                }
                            } catch (Throwable ignored) {
                            }
                        }
                        if (out.length() > 0)
                            System.out.println("page\t" + f + "\t" + out.toString().trim());
                    }
                }
            }
            long stored = 0;
            if (!text.contains("*") && !text.contains("?")) {
                TopDocs all = searcher.search(new MatchAllDocsQuery(), Integer.MAX_VALUE);
                for (ScoreDoc sd : all.scoreDocs) {
                    Document d = r.storedFields().document(sd.doc);
                    for (String f : new String[]{"body", "foot", "comment", "hint"}) {
                        String v = d.get(f);
                        if (v != null && v.contains(text)) {
                            stored++;
                            break;
                        }
                    }
                }
            }
            /* the terms that start like the folded word, with their exact bytes: an
               invisible character makes a term that looks right on screen and never
               matches a query. */
            String pref = fold(text);
            if (pref.codePointCount(0, pref.length()) > 3) pref = pref.substring(0, 3);
            for (String f : new String[]{"body", "m_body"}) {
                Terms tt = MultiTerms.getTerms(r, f);
                if (tt == null) continue;
                TermsEnum te2 = tt.iterator();
                TermsEnum.SeekStatus st = te2.seekCeil(new BytesRef(pref));
                int n = 0;
                while (st != TermsEnum.SeekStatus.END && n < 12) {
                    BytesRef cur = te2.term();
                    if (!cur.utf8ToString().startsWith(pref)) break;
                    StringBuilder hex = new StringBuilder();
                    for (int i = cur.offset; i < cur.offset + cur.length; i++)
                        hex.append(String.format("%02x", cur.bytes[i] & 0xff));
                    System.out.println("prefix\t" + f + "\t" + cur.utf8ToString()
                            + "\thex=" + hex + "\tdf=" + te2.docFreq());
                    BytesRef nxt = te2.next();
                    n++;
                    if (nxt == null) break;
                }
            }
            System.out.println("stored=" + stored);
        }
    }

    static void cmdQuery(String storeDir, String text, String onlyBook) throws Exception {
        Analyzer qa = appAnalyzer();
        if (qa == null) {
            System.out.println("ANALYZER-MISSING");
            return;
        }
        String analysed = cleanPhrase(qa, text);
        String dirPath = Paths.get(storeDir, "page").toString();
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(dirPath)))) {
            IndexSearcher searcher = new IndexSearcher(r);
            StoredFields sf = r.storedFields();
            List<String> books = new ArrayList<>();
            Terms bk = MultiTerms.getTerms(r, "book_key");
            if (bk != null) {
                TermsEnum te = bk.iterator();
                if (te.seekCeil(new BytesRef("")) != TermsEnum.SeekStatus.END)
                    while (true) {
                        books.add(te.term().utf8ToString());
                        if (te.next() == null) break;
                    }
            }
            /* the reader searches the printed body, the footnotes and the comments */
            String[] fields = {"body", "foot", "comment"};
            Query orFields = new BooleanQuery.Builder()
                    .add(phraseQuery(analysed, "body"), BooleanClause.Occur.SHOULD)
                    .add(phraseQuery(analysed, "foot"), BooleanClause.Occur.SHOULD)
                    .add(phraseQuery(analysed, "comment"), BooleanClause.Occur.SHOULD)
                    .setMinimumNumberShouldMatch(1)
                    .build();
            long hits = 0, storedPages = 0;
            StringBuilder perBook = new StringBuilder(), perField = new StringBuilder(),
                    ids = new StringBuilder();
            for (String f : fields) {
                int h = searcher.count(new BooleanQuery.Builder()
                        .add(phraseQuery(analysed, f), BooleanClause.Occur.MUST)
                        .build());
                if (perField.length() > 0) perField.append(' ');
                perField.append(f).append(':').append(h);
            }
            for (String b : books) {
                if (onlyBook != null && !onlyBook.equals(b)) continue;
                Query filtered = new BooleanQuery.Builder()
                        .add(orFields, BooleanClause.Occur.MUST)
                        .add(new TermQuery(new Term("book_key", b)), BooleanClause.Occur.MUST)
                        .build();
                int h = searcher.count(filtered);
                hits += h;
                if (perBook.length() > 0) perBook.append(',');
                perBook.append(b).append(':').append(h);
                if (h > 0) {
                    TopDocs td = searcher.search(filtered, 25);
                    for (ScoreDoc sd : td.scoreDocs) {
                        if (ids.length() > 0) ids.append(',');
                        ids.append(sf.document(sd.doc).get("id"));
                    }
                }
                if (!text.contains("*") && !text.contains("?")) {
                    TopDocs td = searcher.search(new TermQuery(new Term("book_key", b)),
                            Integer.MAX_VALUE);
                    for (ScoreDoc sd : td.scoreDocs) {
                        Document d = sf.document(sd.doc);
                        for (String f : fields) {
                            String v = d.get(f);
                            if (v != null && v.contains(text)) { storedPages++; break; }
                        }
                    }
                }
            }
            /* root search («بحث صرفي»): the reader then searches the m_* mirrors with
               the app's own MorphologyAnalyzer.  Same word, different analyser, so a
               word can be found by the body query and missed by the root one. */
            StringBuilder roots = new StringBuilder();
            String morphHits = "-1", morphFields = "";
            Analyzer morphAn = null;
            try {
                morphAn = appMorphAnalyzer();
            } catch (Throwable ignored) {
            }
            if (morphAn != null) {
                List<String> rl = analyzeTokens(morphAn, "m_body", text);
                roots.append(b64(String.join(" ", rl)));
                String[] mfields = {"m_body", "m_foot", "m_comment"};
                BooleanQuery.Builder mq = new BooleanQuery.Builder();
                for (String f : mfields) mq.add(phraseQuery(String.join(" ", rl), f),
                        BooleanClause.Occur.SHOULD);
                mq.setMinimumNumberShouldMatch(1);
                BooleanQuery mqAll = mq.build();
                long mh = 0;
                StringBuilder mf = new StringBuilder();
                for (String f : mfields) {
                    int h = searcher.count(phraseQuery(String.join(" ", rl), f));
                    if (mf.length() > 0) mf.append(' ');
                    mf.append(f).append(':').append(h);
                }
                for (String b : books) {
                    if (onlyBook != null && !onlyBook.equals(b)) continue;
                    mh += searcher.count(new BooleanQuery.Builder()
                            .add(mqAll, BooleanClause.Occur.MUST)
                            .add(new TermQuery(new Term("book_key", b)), BooleanClause.Occur.MUST)
                            .build());
                }
                morphHits = Long.toString(mh);
                morphFields = mf.toString();
            }
            /* the other two query styles, so a caller can see which one the reader
               uses: whole words as typed, and whole words with the hamza folded */
            List<String> rawWords = words(text);
            List<String> foldWords = new ArrayList<>(rawWords.size());
            for (String w : rawWords) foldWords.add(fold(w));
            long rawHits = 0, foldHits = 0;
            for (String b : books) {
                if (onlyBook != null && !onlyBook.equals(b)) continue;
                for (String f : fields) {
                    Query qr = phraseQuery(String.join(" ", rawWords), f);
                    Query qf = phraseQuery(String.join(" ", foldWords), f);
                    if (qr != null)
                        rawHits += searcher.count(new BooleanQuery.Builder()
                                .add(qr, BooleanClause.Occur.MUST)
                                .add(new TermQuery(new Term("book_key", b)), BooleanClause.Occur.MUST)
                                .build());
                    if (qf != null)
                        foldHits += searcher.count(new BooleanQuery.Builder()
                                .add(qf, BooleanClause.Occur.MUST)
                                .add(new TermQuery(new Term("book_key", b)), BooleanClause.Occur.MUST)
                                .build());
                }
            }
            System.out.println("hits=" + hits + "\tstored=" + storedPages
                    + "\tterms_b64=" + b64(analysed)
                    + "\tfields=" + perField
                    + "\tbooks=" + perBook
                    + "\tids=" + ids
                    + "\troots_b64=" + (roots.length() == 0 ? "-" : roots)
                    + "\tmorph_hits=" + morphHits
                    + "\tmorph_fields=" + (morphFields.isEmpty() ? "-" : morphFields)
                    + "\traw_hits=" + rawHits + "\tfold_hits=" + foldHits);
        }
    }

    /* engine.clean_phrase(): keep the wildcards, analyse the rest */
    static String cleanPhrase(Analyzer a, String text) throws Exception {
        String s = text.replace("؟", "\u02c0").replace("?", "\u02c0").replace("*", "\u02d1");
        List<String> toks = analyzeTokens(a, s);
        String joined = String.join(" ", toks).replace("\u02c0", "?").replace("\u02d1", "*");
        return joined.trim();
    }

    /* engine.phrase_query() for the one-phrase case */
    static Query phraseQuery(String analysed, String field) {
        if (analysed.isEmpty()) return new MatchNoDocsQuery();
        boolean wild = analysed.contains("*") || analysed.contains("?");
        if (analysed.contains(" ")) {
            String[] parts = analysed.split(" ");
            if (wild) {
                BooleanQuery.Builder b = new BooleanQuery.Builder();
                for (String w : parts) b.add(new WildcardQuery(new Term(field, w)),
                        BooleanClause.Occur.MUST);
                return b.build();
            }
            return new PhraseQuery(field, parts);
        }
        return wild ? new WildcardQuery(new Term(field, analysed))
                    : new TermQuery(new Term(field, analysed));
    }

    /* getb64 <indexDir> <id> [field ...]
     *
     * Same values as `get`, base64-encoded.  The JVM writes stdout in the
     * platform encoding, so on a POSIX/C locale Arabic printed by `get` arrives
     * as "?" — fine on a terminal, silent corruption when the caller feeds the
     * value back into the index.  Anything read back by a script uses this.
     */
    static void cmdGetB64(String dirPath, String id, String[] fields) throws Exception {
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(dirPath)))) {
            IndexSearcher searcher = new IndexSearcher(r);
            TopDocs td = searcher.search(new TermQuery(new Term("id", id)), 1);
            if (td.scoreDocs.length == 0) {
                System.out.println("MISSING");
                return;
            }
            Document d = r.storedFields().document(td.scoreDocs[0].doc);
            for (String f : fields) {
                String v = d.get(f);
                System.out.println(f + "=" + (v == null ? "-" : b64(v)));
            }
        }
    }

    /* control <storeDir>
     *
     * Pick a common word from the index that contains none of the letters the
     * app's char filters split on (أ إ آ ؤ ئ ة ى).  A search for that word must
     * hit if the index is readable at all, so it separates "this word is not
     * indexed the app's way" from "the reader is not reading this index".
     */
    static void cmdControl(String storeDir) throws Exception {
        String dirPath = Paths.get(storeDir, "page").toString();
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(dirPath)))) {
            Terms t = MultiTerms.getTerms(r, "body");
            if (t == null) { System.out.println("NONE"); return; }
            TermsEnum te = t.iterator();
            if (te.seekCeil(new BytesRef("")) == TermsEnum.SeekStatus.END) {
                System.out.println("NONE");
                return;
            }
            String best = null;
            int bestFreq = 0;
            while (true) {
                String w = te.term().utf8ToString();
                int f = te.docFreq();
                boolean ok = w.length() >= 5 && w.length() <= 9;
                for (int i = 0; ok && i < w.length(); i++) {
                    char c = w.charAt(i);
                    if (c <= 0x0600 || c > 0x06FF || c == 0x0623 || c == 0x0624
                            || c == 0x0625 || c == 0x0622 || c == 0x0626
                            || c == 0x0629 || c == 0x0649)
                        ok = false;
                }
                if (ok && f > bestFreq) { best = w; bestFreq = f; }
                if (te.next() == null) break;
            }
            if (best == null) System.out.println("NONE");
            else System.out.println(b64(best) + "\tfreq=" + bestFreq);
        }
    }

    /* docdump <indexDir> <id>
     *
     * One document, field by field, with the facts that decide whether a reader
     * can use it: indexed / tokenized / stored / doc-values kind AND the actual
     * doc-values value, plus whether the scope term (book_key) really points at
     * this document.  Non-stored fields are read from doc-values / postings,
     * not from the stored document, so a "missing" here is a real absence.
     *
     * Meant for putting a book this tool wrote next to one the app wrote itself:
     * same index, same reader, different origin.
     */
    static void cmdDocDump(String dirPath, String id) throws Exception {
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(Paths.get(dirPath)))) {
            IndexSearcher searcher = new IndexSearcher(r);
            TopDocs td = searcher.search(new TermQuery(new Term("id", id)), 1);
            if (td.scoreDocs.length == 0) {
                System.out.println("MISSING\tno document with id=" + id);
                return;
            }
            int docId = td.scoreDocs[0].doc;
            LeafReaderContext ctx = null;
            for (LeafReaderContext c : r.leaves())
                if (c.docBase <= docId && docId < c.docBase + c.reader().maxDoc()) ctx = c;
            LeafReader leaf = ctx.reader();
            int local = docId - ctx.docBase;
            FieldInfos infos = leaf.getFieldInfos();
            Document d = leaf.storedFields().document(local);

            java.util.TreeMap<String, String> rows = new java.util.TreeMap<>();
            for (IndexableField f : d.getFields()) {
                String flags = "";
                if (f.fieldType().indexOptions() != IndexOptions.NONE)
                    flags += "indexed," + f.fieldType().indexOptions() + ",";
                if (f.fieldType().tokenized()) flags += "tokenized,";
                if (f.fieldType().stored()) flags += "stored,";
                String v = f.stringValue();
                rows.put(f.name(), flags + "len=" + (v == null ? 0 : v.length()));
            }
            long bookVal = -1;
            for (FieldInfo fi : infos) {
                String name = fi.name;
                String flags = "";
                if (fi.getIndexOptions() != IndexOptions.NONE) {
                    flags += "indexed," + fi.getIndexOptions() + ",";
                    if (fi.getIndexOptions().compareTo(IndexOptions.DOCS_AND_FREQS_AND_POSITIONS) >= 0) flags += "positions,";
                }
                if (fi.getIndexOptions() != IndexOptions.NONE) flags += "norms,";
                if (fi.getDocValuesType() == DocValuesType.NUMERIC) {
                    NumericDocValues dv = leaf.getNumericDocValues(name);
                    if (dv != null && dv.advanceExact(local)) {
                        long val = dv.longValue();
                        flags += "dv=NUMERIC value=" + val;
                        if (name.equals("book")) bookVal = val;
                    } else {
                        flags += "dv=NUMERIC MISSING-VALUE";
                    }
                } else if (fi.getDocValuesType() != DocValuesType.NONE) {
                    flags += "dv=" + fi.getDocValuesType();
                }
                if (rows.containsKey(name)) {
                    if (!rows.get(name).contains("not in this doc") && flags.length() > 0)
                        rows.put(name, rows.get(name) + " | " + flags);
                } else {
                    rows.put(name, (flags.length() == 0 ? "not indexed" : flags) + " (not stored)");
                }
            }
            if (bookVal >= 0) {
                boolean hit = false;
                org.apache.lucene.index.PostingsEnum pe =
                        leaf.postings(new Term("book_key", Long.toString(bookVal)));
                if (pe != null) {
                    int dd = pe.nextDoc();
                    while (dd != PostingsEnum.NO_MORE_DOCS) {
                        if (dd == local) { hit = true; break; }
                        dd = pe.nextDoc();
                    }
                }
                rows.put("book_key", (hit ? "SCOPE-OK term book_key=" + bookVal
                                           : "SCOPE-BROKEN no book_key term " + bookVal));
            }
            for (java.util.Map.Entry<String, String> e : rows.entrySet())
                System.out.println(e.getKey() + "\t" + e.getValue());
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("usage: ShamelaIndex fields|dump|count <indexDir>"
                    + " | add|delete <storeDir> <payload|bookId>"
                    + " | export <storeDir> <bookId> <outFile>");
            System.exit(2);
        }
        switch (args[0]) {
            case "fields": cmdFields(args[1]); break;
            case "count":  cmdCount(args[1]);  break;
            case "dump":   cmdDump(args[1], args.length > 2 ? Integer.parseInt(args[2]) : 3); break;
            case "add":    cmdAdd(args[1], args[2]); break;
            case "delete": cmdDelete(args[1], args[2]); break;
            case "export": cmdExport(args[1], args[2], args[3]); break;
            case "check":  cmdCheck(args[1], args[2]); break;
            case "control": cmdControl(args[1]); break;
            case "docdump": cmdDocDump(args[1], args[2]); break;
            case "pages": cmdPages(args[1]); break;
            case "sig":   cmdSig(args[1], unb64(args[2])); break;
            case "sample": cmdSample(args[1], args[2], args[3]); break;
            case "query":  cmdQuery(args[1], unb64(args[2]), args.length > 3 ? args[3] : null); break;
            case "getb64": {
                String[] rest = java.util.Arrays.copyOfRange(args, 3, args.length);
                cmdGetB64(args[1], args[2], rest);
                break;
            }
            case "bookdoc": cmdBookDoc(args[1], args[2]); break;
            case "bookdump": cmdBookDump(args[1], args[2], args[3]); break;
            case "get": {
                String[] rest = java.util.Arrays.copyOfRange(args, 3, args.length);
                cmdGet(args[1], args[2], rest);
                break;
            }
            case "dumpbook":
                cmdDumpBook(args[1], args[2], args.length > 3 ? Integer.parseInt(args[3]) : 2);
                break;
            default: System.err.println("unknown command " + args[0]); System.exit(2);
        }
    }
}
