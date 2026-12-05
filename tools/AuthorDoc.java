/*
 * AuthorDoc — writes an AUTHOR document into the Shamela app's own author index
 *             (<app home>/database/store/author), and reads it back.
 *
 * Why this file exists (4.11.13)
 * ------------------------------
 * The Shamela's author browser is not fed by master.db: it is fed by a Lucene index at
 * database/store/author — 3 190 documents in one real library, one per author, each
 * carrying that author's card (name + death date + biography). `bok2shamela.py` writes the
 * `author` TABLE row and never this index, so an author it creates is in the database and
 * absent from the browser. That is exactly the report this fixes.
 *
 * The schema, read from a real index with `ShamelaIndex fields`:
 *      id          index=DOCS, stored              the author id, as one term
 *      body_store  index=NONE, stored              the card: name, dates, biography
 *      body        DOCS_AND_FREQS_AND_POSITIONS    the card again, analysed
 *      m_body      DOCS_AND_FREQS_AND_POSITIONS    morphological mirror
 *      n_body      DOCS_AND_FREQS_AND_POSITIONS    whitespace mirror
 *      author_id   numeric DocValues
 *      date        numeric DocValues               the death year
 *
 * One author document as the app writes it (Arabic-Indic digits, \r\r before the biography):
 *
 *   الواحدي (٠٠٠ - ٤٦٨ هـ) ( ٠٠٠ - ١٠٧٦ م)\r\rعلي بن أحمد بن محمد … \rأصله من ساوه…
 *   ابن حَزْم (٣٨٤ - ٤٥٦ هـ = ٩٩٤ - ١٠٦٤ م)\r\rعلي بن أحمد بن سعيد بن حزم الظاهري…
 *
 * This tool only APPENDS (updateDocument on `id`, so a second run changes nothing) and never
 * deletes a document: the library's own author cards stay exactly as they are.
 *
 * Build:  javac --release 17 -cp ".:lucene-core-10.4.0.jar" AuthorDoc.java
 * Usage:
 *   java … AuthorDoc add     <store/author> <payload.tsv>
 *   java … AuthorDoc missing <store/author> <ids.txt>
 *   java … AuthorDoc find    <store/author> <words.txt>       (diagnostic)
 *
 * Anything carrying Arabic goes through a FILE, never through the command line: on Windows
 * the argument encoding turned «الواحدي» into question marks and the search then found
 * nothing at all. Ids go through a file too, so three thousand of them fit.
 *
 * Payload (tab separated, UTF-8, one author per line):
 *   <author id> <body_store as base64> <author_id> <death number or 0>
 */
import org.apache.lucene.document.Document;
import org.apache.lucene.index.DirectoryReader;
import org.apache.lucene.index.IndexWriter;
import org.apache.lucene.index.IndexWriterConfig;
import org.apache.lucene.index.MultiTerms;
import org.apache.lucene.index.StoredFields;
import org.apache.lucene.index.Term;
import org.apache.lucene.index.Terms;
import org.apache.lucene.index.TermsEnum;
import org.apache.lucene.search.IndexSearcher;
import org.apache.lucene.search.Query;
import org.apache.lucene.search.ScoreDoc;
import org.apache.lucene.search.TermQuery;
import org.apache.lucene.store.FSDirectory;
import org.apache.lucene.util.BytesRef;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;

public class AuthorDoc {

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("usage: AuthorDoc add|missing|find <store/author> <file>");
            System.exit(2);
        }
        String mode = args[0];
        Path dir = Paths.get(args[1]);
        if (!Files.isDirectory(dir)) {
            System.out.println("NO-INDEX " + dir);
            System.exit(3);
        }
        Path file = Paths.get(args[2]);
        switch (mode) {
            case "add":     add(dir, file); break;
            case "missing": missing(dir, file); break;
            case "find":    find(dir, new String(Files.readAllBytes(file),
                                                 StandardCharsets.UTF_8)); break;
            default:
                System.err.println("unknown mode " + mode);
                System.exit(2);
        }
    }

    /* ------------------------------------------------------------------ */
    /* add                                                                */
    /* ------------------------------------------------------------------ */
    static void add(Path dir, Path payload) throws IOException {
        List<String> lines = Files.readAllLines(payload, StandardCharsets.UTF_8);
        IndexWriterConfig cfg = new IndexWriterConfig(ShamelaIndex.analyzer());
        cfg.setOpenMode(IndexWriterConfig.OpenMode.CREATE_OR_APPEND);
        cfg.setUseCompoundFile(true);
        int added = 0, skipped = 0;
        try (IndexWriter w = new IndexWriter(FSDirectory.open(dir), cfg)) {
            for (String line : lines) {
                if (line.trim().isEmpty() || line.startsWith("#")) continue;
                String[] p = line.split("\t", -1);
                if (p.length < 4) { skipped++; continue; }
                String id = p[0].trim();
                String card = new String(Base64.getDecoder().decode(p[1].trim()),
                                         StandardCharsets.UTF_8);
                long authorId, date;
                try {
                    authorId = Long.parseLong(p[2].trim());
                    date = Long.parseLong(p[3].trim());
                } catch (NumberFormatException exc) {
                    skipped++;
                    continue;
                }
                Document d = new Document();
                /* the id is stored AND indexed as one term — the app looks an author up by it */
                ShamelaIndex.addStr(d, "id", ShamelaIndex.ID, id);
                ShamelaIndex.addStr(d, "body_store", ShamelaIndex.STORE, card);
                /* the card again, tokenized, so a name search finds it (the app's three
                   analysers: its own, the morphological mirror, the whitespace mirror) */
                ShamelaIndex.addStr(d, "body", ShamelaIndex.ANALYSE, card);
                ShamelaIndex.addWordForms(d, "body", card);
                ShamelaIndex.addStr(d, "m_body", ShamelaIndex.ANALYSE, card);
                ShamelaIndex.addStr(d, "n_body", ShamelaIndex.ANALYSE, card);
                ShamelaIndex.addOrd(d, "author_id", authorId);
                ShamelaIndex.addOrd(d, "date", date);
                /* updateDocument on `id`: re-running the repair never makes a second card */
                w.updateDocument(new Term("id", id), d);
                added++;
            }
            w.commit();
        }
        System.out.println("ADDED " + added + " SKIPPED " + skipped);
    }

    /* ------------------------------------------------------------------ */
    /* missing — which of these ids have no document yet                  */
    /* ------------------------------------------------------------------ */
    static void missing(Path dir, Path idsFile) throws IOException {
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(dir))) {
            IndexSearcher s = new IndexSearcher(r);
            List<String> missing = new ArrayList<>();
            for (String line : Files.readAllLines(idsFile, StandardCharsets.UTF_8)) {
                String id = line.trim();
                if (id.isEmpty()) continue;
                if (s.search(new TermQuery(new Term("id", id)), 1).scoreDocs.length == 0) {
                    missing.add(id);
                }
            }
            System.out.println("DOCS " + r.numDocs());
            System.out.println("MISSING " + missing.size()
                    + (missing.isEmpty() ? "" : " " + String.join(",", missing)));
        }
    }

    /* ------------------------------------------------------------------ */
    /* find — read-back proof that a name is really searchable            */
    /* ------------------------------------------------------------------ */
    static void find(Path dir, String text) throws Exception {
        try (DirectoryReader r = DirectoryReader.open(FSDirectory.open(dir))) {
            IndexSearcher s = new IndexSearcher(r);
            StoredFields sf = r.storedFields();
            String analysed = ShamelaIndex.cleanPhrase(ShamelaIndex.analyzer(), text.trim());
            Query q = ShamelaIndex.phraseQuery(analysed, "body");
            ScoreDoc[] hits = s.search(q, 10).scoreDocs;
            System.out.println("HITS " + hits.length + " OF " + r.numDocs());
            for (ScoreDoc h : hits) {
                Document d = sf.document(h.doc);
                String card = d.get("body_store");
                if (card != null && card.length() > 90) card = card.substring(0, 90) + "…";
                System.out.println("  id=" + d.get("id") + "  " + card);
            }
        }
    }
}
