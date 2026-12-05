/*
 * ShamelaFastIndex — persistent, multi-threaded Apache Lucene 10.4.0 indexer
 * for the new Shamela (shamela.ws) desktop app.
 *
 * Replaces per-book JVM spawning (`ShamelaIndex add` + `ShamelaIndex bookdoc`)
 * with one long-lived JVM daemon that:
 *   1. Loads the Lucene / AlKhalil JARs and builds Shamela's CustomAnalyzer ONCE.
 *   2. Keeps IndexWriters open across the entire import (page, title, book, s_book,
 *      and optionally author) with generous RAM buffers and background merges.
 *   3. Runs document construction + Arabic analysis in parallel across all CPU cores
 *      using Lucene's thread-safe DocumentsWriterPerThread (DWPT).
 *   4. Reads length-prefixed binary UTF-8 payloads over stdin (zero temp files,
 *      zero Base64 encoding/decoding overhead).
 *
 * Produces byte-for-byte identical Lucene field types, analyzers, and documents
 * to ShamelaIndex.java / AuthorDoc.java.
 *
 * Build:  javac --release 21 -cp ".:lucene-core-10.4.0.jar" ShamelaFastIndex.java
 * Usage:
 *   java ... ShamelaFastIndex daemon <storeDir> [threads] [ramBufferMB]
 */
import org.apache.lucene.analysis.Analyzer;
import org.apache.lucene.document.Document;
import org.apache.lucene.index.DirectoryReader;
import org.apache.lucene.index.IndexWriter;
import org.apache.lucene.index.IndexWriterConfig;
import org.apache.lucene.index.LeafReaderContext;
import org.apache.lucene.index.MultiTerms;
import org.apache.lucene.index.NumericDocValues;
import org.apache.lucene.index.ReaderUtil;
import org.apache.lucene.index.StoredFields;
import org.apache.lucene.index.Term;
import org.apache.lucene.index.Terms;
import org.apache.lucene.index.TermsEnum;
import org.apache.lucene.search.IndexSearcher;
import org.apache.lucene.search.ScoreDoc;
import org.apache.lucene.search.TermQuery;
import org.apache.lucene.search.TopDocs;
import org.apache.lucene.store.FSDirectory;
import org.apache.lucene.util.BytesRef;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.BufferedReader;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;

public class ShamelaFastIndex {

    static final byte OP_SHUTDOWN = 0;
    static final byte OP_BOOK_ALL = 1;
    static final byte OP_AUTHOR   = 4;
    static final byte OP_DELETE   = 5;
    static final byte OP_COMMIT   = 6;

    static final int PAGE_CHUNK = 128;
    static final int TITLE_CHUNK = 256;

    static final Object OUT_LOCK = new Object();

    static void emit(String line) {
        synchronized (OUT_LOCK) {
            System.out.println(line);
            System.out.flush();
        }
    }

    static String readStr(DataInputStream in) throws IOException {
        int len = in.readInt();
        if (len < 0) return null;
        if (len == 0) return "";
        byte[] b = new byte[len];
        in.readFully(b);
        return new String(b, StandardCharsets.UTF_8);
    }

    static IndexWriter openWriter(Path dir, Analyzer analyzer, double ramMB) throws IOException {
        Files.createDirectories(dir);
        FSDirectory fsDir = FSDirectory.open(dir);
        IndexWriterConfig cfg = new IndexWriterConfig(analyzer);
        cfg.setOpenMode(IndexWriterConfig.OpenMode.CREATE_OR_APPEND);
        cfg.setUseCompoundFile(true);
        cfg.setRAMBufferSizeMB(Math.max(8.0, ramMB));
        cfg.setCommitOnClose(true);
        return new IndexWriter(fsDir, cfg);
    }

    static Document buildPageDoc(int bookId, String bookKey, long date, long author,
                                 long bookUp, long group, long groupOrder,
                                 int pageId, String body, String foot, String comment) {
        Document d = new Document();
        ShamelaIndex.addStr(d, "id", ShamelaIndex.ID, bookId + "-" + pageId);
        ShamelaIndex.addStr(d, "book_key", ShamelaIndex.KEY, bookKey);
        ShamelaIndex.addOrd(d, "date", date);
        ShamelaIndex.addOrd(d, "author", author);
        if (bookUp != 0) ShamelaIndex.addOrd(d, "book_up", bookUp);
        if (group != 0) ShamelaIndex.addOrd(d, "group", group);
        if (groupOrder != 0) ShamelaIndex.addOrd(d, "group_order", groupOrder);
        ShamelaIndex.addOrd(d, "book", bookId);
        ShamelaIndex.addOrd(d, "page", pageId);
        ShamelaIndex.addTextFields(d, "body", body);
        ShamelaIndex.addTextFields(d, "foot", foot);
        ShamelaIndex.addTextFields(d, "comment", comment);
        return d;
    }

    static Document buildTitleDoc(int bookId, String bookKey, long date, long author,
                                  long bookUp, long group, long groupOrder,
                                  int titleId, long pageOrd, String parent, String body) {
        Document d = new Document();
        ShamelaIndex.addStr(d, "id", ShamelaIndex.ID, bookId + "-" + titleId);
        ShamelaIndex.addStr(d, "book_key", ShamelaIndex.KEY, bookKey);
        ShamelaIndex.addOrd(d, "date", date);
        ShamelaIndex.addOrd(d, "author", author);
        if (bookUp != 0) ShamelaIndex.addOrd(d, "book_up", bookUp);
        if (group != 0) ShamelaIndex.addOrd(d, "group", group);
        if (groupOrder != 0) ShamelaIndex.addOrd(d, "group_order", groupOrder);
        ShamelaIndex.addOrd(d, "book", bookId);
        ShamelaIndex.addOrd(d, "page", pageOrd);
        ShamelaIndex.addTextFields(d, "body", body);
        String p = (parent == null || parent.isEmpty() || parent.equals("-")) ? "0" : parent;
        ShamelaIndex.addStr(d, "parent", ShamelaIndex.KEY, p);
        return d;
    }

    static Document buildShortBookDoc(String id, String name, String authorNames) {
        Document d = new Document();
        ShamelaIndex.addStr(d, "id", ShamelaIndex.ID, id);
        ShamelaIndex.addStr(d, "single", ShamelaIndex.ANALYSE, name);
        ShamelaIndex.addWordForms(d, "single", name);
        String dbl = name + " " + authorNames;
        ShamelaIndex.addStr(d, "double", ShamelaIndex.ANALYSE, dbl);
        ShamelaIndex.addWordForms(d, "double", dbl);
        return d;
    }

    static Document buildBookMetaDoc(String id, long bookId, long date, long author,
                                     String name, String authorNames, String biblio, String hint) {
        Document d = new Document();
        ShamelaIndex.addStr(d, "id", ShamelaIndex.ID, id);
        ShamelaIndex.addOrd(d, "date", date);
        ShamelaIndex.addOrd(d, "author", author);
        ShamelaIndex.addOrd(d, "book", bookId);
        String analyzed = name + " " + authorNames + " " + biblio;
        ShamelaIndex.addStr(d, "body", ShamelaIndex.ANALYSE, analyzed);
        ShamelaIndex.addWordForms(d, "body", analyzed);
        ShamelaIndex.addStr(d, "m_body", ShamelaIndex.ANALYSE, analyzed);
        ShamelaIndex.addStr(d, "body_store", ShamelaIndex.STORE, biblio);
        String nField = biblio.replaceAll("\\D+", " ").trim();
        if (!nField.isEmpty()) ShamelaIndex.addStr(d, "n_body", ShamelaIndex.ANALYSE, biblio);
        if (hint != null && !hint.isEmpty()) {
            ShamelaIndex.addStr(d, "hint", ShamelaIndex.TEXT, hint);
            ShamelaIndex.addStr(d, "m_hint", ShamelaIndex.ANALYSE, hint);
            String nHint = hint.replaceAll("\\D+", " ").trim();
            if (!nHint.isEmpty()) ShamelaIndex.addStr(d, "n_hint", ShamelaIndex.ANALYSE, nHint);
        }
        return d;
    }

    static Document buildAuthorDoc(String id, long authorId, String card, long death) {
        Document d = new Document();
        ShamelaIndex.addStr(d, "id", ShamelaIndex.ID, id);
        ShamelaIndex.addStr(d, "body_store", ShamelaIndex.STORE, card);
        ShamelaIndex.addStr(d, "body", ShamelaIndex.ANALYSE, card);
        ShamelaIndex.addWordForms(d, "body", card);
        ShamelaIndex.addStr(d, "m_body", ShamelaIndex.ANALYSE, card);
        ShamelaIndex.addStr(d, "n_body", ShamelaIndex.ANALYSE, card);
        ShamelaIndex.addOrd(d, "author_id", authorId);
        ShamelaIndex.addOrd(d, "date", death);
        return d;
    }

    static final class PageRec {
        final int pageId;
        final String body, foot, comment;
        PageRec(int pageId, String body, String foot, String comment) {
            this.pageId = pageId;
            this.body = body;
            this.foot = foot;
            this.comment = comment;
        }
    }

    static final class TitleRec {
        final int titleId;
        final long pageOrd;
        final String parent, body;
        TitleRec(int titleId, long pageOrd, String parent, String body) {
            this.titleId = titleId;
            this.pageOrd = pageOrd;
            this.parent = parent;
            this.body = body;
        }
    }

    static void runDaemon(String storePath, int threads, double ramMB) throws Exception {
        Path storeDir = Paths.get(storePath);
        Analyzer analyzer = ShamelaIndex.analyzer();

        double pageRam = Math.max(32.0, ramMB * 0.70);
        double titleRam = Math.max(12.0, ramMB * 0.15);
        double bookRam = Math.max(8.0, ramMB * 0.08);
        double sbookRam = Math.max(8.0, ramMB * 0.05);

        IndexWriter pageW = openWriter(storeDir.resolve("page"), analyzer, pageRam);
        IndexWriter titleW = openWriter(storeDir.resolve("title"), analyzer, titleRam);
        IndexWriter bookW = openWriter(storeDir.resolve("book"), analyzer, bookRam);
        IndexWriter sbookW = openWriter(storeDir.resolve("s_book"), analyzer, sbookRam);
        Path authorDir = storeDir.resolve("author");
        IndexWriter authorW = Files.isDirectory(authorDir)
                ? openWriter(authorDir, analyzer, 8.0) : null;

        ExecutorService pool = Executors.newFixedThreadPool(threads);
        int maxInFlightDocs = Math.max(2048, threads * 1536);
        Semaphore docPermits = new Semaphore(maxInFlightDocs);
        AtomicInteger activeTasks = new AtomicInteger(0);
        Object idleLock = new Object();

        AtomicLong totalPages = new AtomicLong(0);
        AtomicLong totalTitles = new AtomicLong(0);
        AtomicLong totalBooks = new AtomicLong(0);
        AtomicLong totalAuthors = new AtomicLong(0);

        System.err.println("[ShamelaFastIndex] daemon ready: threads=" + threads
                + " ramMB=" + (int) ramMB + " authorIndex=" + (authorW != null));
        emit("READY");

        DataInputStream in = new DataInputStream(new BufferedInputStream(System.in, 1 << 20));
        boolean cleanExit = false;

        try {
            while (true) {
                byte op;
                try {
                    op = in.readByte();
                } catch (EOFException eof) {
                    cleanExit = true;
                    break;
                }

                if (op == OP_SHUTDOWN) {
                    cleanExit = true;
                    break;
                }

                if (op == OP_DELETE) {
                    int bookId = in.readInt();
                    waitForIdle(activeTasks, idleLock);
                    String idStr = Integer.toString(bookId);
                    bookW.deleteDocuments(new Term("id", idStr));
                    sbookW.deleteDocuments(new Term("id", idStr));
                    pageW.deleteDocuments(new Term("book_key", idStr));
                    titleW.deleteDocuments(new Term("book_key", idStr));
                    emit("DELETED " + bookId);
                    continue;
                }

                if (op == OP_COMMIT) {
                    waitForIdle(activeTasks, idleLock);
                    pageW.commit();
                    titleW.commit();
                    bookW.commit();
                    sbookW.commit();
                    if (authorW != null) authorW.commit();
                    emit("COMMITTED");
                    continue;
                }

                if (op == OP_AUTHOR) {
                    int authorId = in.readInt();
                    String card = readStr(in);
                    long death = in.readLong();
                    if (authorW != null && card != null && !card.isEmpty()) {
                        String idStr = Integer.toString(authorId);
                        activeTasks.incrementAndGet();
                        pool.execute(() -> {
                            try {
                                Document ad = buildAuthorDoc(idStr, authorId, card, death);
                                authorW.updateDocument(new Term("id", idStr), ad);
                                totalAuthors.incrementAndGet();
                            } catch (Throwable t) {
                                System.err.println("[ShamelaFastIndex] author error " + idStr + ": " + t);
                            } finally {
                                if (activeTasks.decrementAndGet() == 0) {
                                    synchronized (idleLock) { idleLock.notifyAll(); }
                                }
                            }
                        });
                    }
                    continue;
                }

                if (op == OP_BOOK_ALL) {
                    final int bookId = in.readInt();
                    final long date = in.readLong();
                    final long authorId = in.readLong();
                    final long bookUp = in.readLong();
                    final long group = in.readLong();
                    final long groupOrder = in.readLong();
                    final boolean replace = in.readByte() != 0;

                    final String name = nonNull(readStr(in));
                    final String authorNames = nonNull(readStr(in));
                    final String biblio = nonNull(readStr(in));
                    final String hint = nonNull(readStr(in));

                    final int pageCount = in.readInt();
                    final List<PageRec> pages = new ArrayList<>(pageCount);
                    for (int i = 0; i < pageCount; i++) {
                        int pid = in.readInt();
                        String body = readStr(in);
                        String foot = readStr(in);
                        String comment = readStr(in);
                        pages.add(new PageRec(pid, body, foot, comment));
                    }

                    final int titleCount = in.readInt();
                    final List<TitleRec> titles = new ArrayList<>(titleCount);
                    for (int i = 0; i < titleCount; i++) {
                        int tid = in.readInt();
                        long pord = in.readLong();
                        String parent = readStr(in);
                        String tbody = readStr(in);
                        titles.add(new TitleRec(tid, pord, parent, tbody));
                    }

                    final String bookKey = Integer.toString(bookId);
                    if (replace) {
                        waitForIdle(activeTasks, idleLock);
                        pageW.deleteDocuments(new Term("book_key", bookKey));
                        titleW.deleteDocuments(new Term("book_key", bookKey));
                        bookW.deleteDocuments(new Term("id", bookKey));
                        sbookW.deleteDocuments(new Term("id", bookKey));
                    }

                    int pChunks = (pageCount + PAGE_CHUNK - 1) / PAGE_CHUNK;
                    int tChunks = (titleCount + TITLE_CHUNK - 1) / TITLE_CHUNK;
                    int totalTasks = pChunks + tChunks + 1; // +1 for book/s_book meta

                    final AtomicInteger remaining = new AtomicInteger(totalTasks);
                    final AtomicReference<Throwable> firstErr = new AtomicReference<>(null);

                    Runnable onTaskDone = () -> {
                        if (activeTasks.decrementAndGet() == 0) {
                            synchronized (idleLock) { idleLock.notifyAll(); }
                        }
                        if (remaining.decrementAndGet() == 0) {
                            Throwable err = firstErr.get();
                            if (err != null) {
                                emit("ERR " + bookId + " " + err.toString().replace('\n', ' '));
                            } else {
                                totalBooks.incrementAndGet();
                                totalPages.addAndGet(pageCount);
                                totalTitles.addAndGet(titleCount);
                                emit("OK " + bookId + " " + pageCount + " " + titleCount);
                            }
                        }
                    };

                    // Book & s_book metadata task
                    activeTasks.incrementAndGet();
                    pool.execute(() -> {
                        try {
                            Document sd = buildShortBookDoc(bookKey, name, authorNames);
                            Document bd = buildBookMetaDoc(bookKey, bookId, date, authorId,
                                    name, authorNames, biblio, hint);
                            if (replace) {
                                sbookW.updateDocument(new Term("id", bookKey), sd);
                                bookW.updateDocument(new Term("id", bookKey), bd);
                            } else {
                                sbookW.addDocument(sd);
                                bookW.addDocument(bd);
                            }
                        } catch (Throwable t) {
                            firstErr.compareAndSet(null, t);
                        } finally {
                            onTaskDone.run();
                        }
                    });

                    // Page chunks
                    for (int s = 0; s < pageCount; s += PAGE_CHUNK) {
                        final int start = s;
                        final int end = Math.min(pageCount, s + PAGE_CHUNK);
                        final int permits = Math.min(maxInFlightDocs, end - start);
                        docPermits.acquire(permits);
                        activeTasks.incrementAndGet();
                        pool.execute(() -> {
                            try {
                                for (int i = start; i < end; i++) {
                                    PageRec pr = pages.get(i);
                                    Document pd = buildPageDoc(bookId, bookKey, date, authorId,
                                            bookUp, group, groupOrder, pr.pageId,
                                            pr.body, pr.foot, pr.comment);
                                    pageW.addDocument(pd);
                                }
                            } catch (Throwable t) {
                                firstErr.compareAndSet(null, t);
                            } finally {
                                docPermits.release(permits);
                                onTaskDone.run();
                            }
                        });
                    }

                    // Title chunks
                    for (int s = 0; s < titleCount; s += TITLE_CHUNK) {
                        final int start = s;
                        final int end = Math.min(titleCount, s + TITLE_CHUNK);
                        final int permits = Math.min(maxInFlightDocs, end - start);
                        docPermits.acquire(permits);
                        activeTasks.incrementAndGet();
                        pool.execute(() -> {
                            try {
                                for (int i = start; i < end; i++) {
                                    TitleRec tr = titles.get(i);
                                    Document td = buildTitleDoc(bookId, bookKey, date, authorId,
                                            bookUp, group, groupOrder, tr.titleId,
                                            tr.pageOrd, tr.parent, tr.body);
                                    titleW.addDocument(td);
                                }
                            } catch (Throwable t) {
                                firstErr.compareAndSet(null, t);
                            } finally {
                                docPermits.release(permits);
                                onTaskDone.run();
                            }
                        });
                    }
                } else {
                    throw new IllegalArgumentException("Unknown opcode: " + op);
                }
            }
        } finally {
            pool.shutdown();
            pool.awaitTermination(1, TimeUnit.HOURS);
            if (cleanExit) {
                pageW.commit();
                titleW.commit();
                bookW.commit();
                sbookW.commit();
                if (authorW != null) authorW.commit();
            }
            pageW.close();
            titleW.close();
            bookW.close();
            sbookW.close();
            if (authorW != null) authorW.close();
        }
        emit("DONE " + totalBooks.get() + " " + totalPages.get()
                + " " + totalTitles.get() + " " + totalAuthors.get());
    }

    static void waitForIdle(AtomicInteger activeTasks, Object idleLock) throws InterruptedException {
        synchronized (idleLock) {
            while (activeTasks.get() > 0) {
                idleLock.wait();
            }
        }
    }

    static String nonNull(String s) {
        return s == null ? "" : s;
    }

    static void syncSBook(String storePath, String tsvPath, int threads) throws Exception {
        Path sbookDir = Paths.get(storePath).resolve("s_book");
        Set<String> existingIds = new HashSet<>();
        int docsBefore = 0;
        if (Files.isDirectory(sbookDir)) {
            try (FSDirectory dir = FSDirectory.open(sbookDir)) {
                if (DirectoryReader.indexExists(dir)) {
                    try (DirectoryReader r = DirectoryReader.open(dir)) {
                        docsBefore = r.numDocs();
                        Terms t = MultiTerms.getTerms(r, "id");
                        if (t != null) {
                            TermsEnum te = t.iterator();
                            BytesRef br;
                            while ((br = te.next()) != null) {
                                existingIds.add(br.utf8ToString());
                            }
                        }
                    }
                }
            }
        }

        List<String[]> items = new ArrayList<>();
        Base64.Decoder dec = Base64.getDecoder();
        for (String line : Files.readAllLines(Paths.get(tsvPath), StandardCharsets.UTF_8)) {
            if (line.isEmpty() || line.startsWith("#")) continue;
            String[] p = line.split("\t", -1);
            if (p.length < 3) continue;
            String id = p[0].trim();
            if (id.isEmpty()) continue;
            boolean ondisk = p.length >= 4 && "1".equals(p[3].trim());
            if (ondisk || existingIds.contains(id)) {
                String name = p[1].isEmpty() ? "" : new String(dec.decode(p[1]), StandardCharsets.UTF_8);
                String auth = p[2].isEmpty() ? "" : new String(dec.decode(p[2]), StandardCharsets.UTF_8);
                items.add(new String[]{id, name, auth});
            }
        }

        Analyzer analyzer = ShamelaIndex.analyzer();
        AtomicInteger updated = new AtomicInteger(0);
        AtomicReference<Throwable> firstErr = new AtomicReference<>(null);
        ExecutorService pool = Executors.newFixedThreadPool(Math.max(1, threads));
        int chunkSize = 128;

        try (IndexWriter w = openWriter(sbookDir, analyzer, 64.0)) {
            for (int start = 0; start < items.size(); start += chunkSize) {
                final int s = start;
                final int e = Math.min(items.size(), start + chunkSize);
                pool.execute(() -> {
                    try {
                        for (int i = s; i < e; i++) {
                            String[] rec = items.get(i);
                            Document sd = buildShortBookDoc(rec[0], rec[1], rec[2]);
                            w.updateDocument(new Term("id", rec[0]), sd);
                            updated.incrementAndGet();
                        }
                    } catch (Throwable t) {
                        firstErr.compareAndSet(null, t);
                    }
                });
            }
            pool.shutdown();
            pool.awaitTermination(1, TimeUnit.HOURS);
            if (firstErr.get() != null) {
                throw new RuntimeException("sync-sbook failed", firstErr.get());
            }
            w.commit();
        }

        int docsAfter = 0;
        try (FSDirectory dir = FSDirectory.open(sbookDir)) {
            if (DirectoryReader.indexExists(dir)) {
                try (DirectoryReader r = DirectoryReader.open(dir)) {
                    docsAfter = r.numDocs();
                }
            }
        }
        System.out.println("DOCS_BEFORE=" + docsBefore + "\tUPDATED=" + updated.get()
                + "\tDOCS_AFTER=" + docsAfter);
    }

    static void writeStr(DataOutputStream out, String s) throws IOException {
        if (s == null) {
            out.writeInt(-1);
            return;
        }
        byte[] b = s.getBytes(StandardCharsets.UTF_8);
        out.writeInt(b.length);
        if (b.length > 0) out.write(b);
    }

    static DirectoryReader openReaderIfExists(Path dir) throws IOException {
        if (!Files.isDirectory(dir)) return null;
        FSDirectory fs = FSDirectory.open(dir);
        if (!DirectoryReader.indexExists(fs)) {
            fs.close();
            return null;
        }
        return DirectoryReader.open(fs);
    }

    static int parseOrd(String docId) {
        if (docId == null) return 0;
        int dash = docId.indexOf('-');
        String tail = dash >= 0 ? docId.substring(dash + 1) : docId;
        try {
            return Integer.parseInt(tail);
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    static void runExportDaemon(String storePath) throws Exception {
        Path base = Paths.get(storePath);
        try (DirectoryReader pageR = openReaderIfExists(base.resolve("page"));
             DirectoryReader titleR = openReaderIfExists(base.resolve("title"));
             DirectoryReader bookR = openReaderIfExists(base.resolve("book"))) {
            IndexSearcher pageS = pageR != null ? new IndexSearcher(pageR) : null;
            IndexSearcher titleS = titleR != null ? new IndexSearcher(titleR) : null;
            IndexSearcher bookS = bookR != null ? new IndexSearcher(bookR) : null;
            StoredFields pageSF = pageR != null ? pageR.storedFields() : null;
            StoredFields titleSF = titleR != null ? titleR.storedFields() : null;
            StoredFields bookSF = bookR != null ? bookR.storedFields() : null;
            List<LeafReaderContext> titleLeaves = titleR != null ? titleR.leaves() : null;

            DataOutputStream out = new DataOutputStream(new BufferedOutputStream(System.out, 65536));
            out.writeBytes("EXPD");
            out.flush();

            BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
            String line;
            while ((line = in.readLine()) != null) {
                String bid = line.trim();
                if (bid.isEmpty()) continue;
                if ("QUIT".equals(bid) || "0".equals(bid)) break;

                String betaka = "";
                String hint = "";
                if (bookS != null && bookSF != null) {
                    TopDocs btd = bookS.search(new TermQuery(new Term("id", bid)), 1);
                    if (btd.scoreDocs.length > 0) {
                        Document bd = bookSF.document(btd.scoreDocs[0].doc);
                        betaka = nonNull(bd.get("body_store"));
                        hint = nonNull(bd.get("hint"));
                    }
                }

                TopDocs ptd = pageS != null
                        ? pageS.search(new TermQuery(new Term("book_key", bid)), Integer.MAX_VALUE)
                        : null;
                int nPages = ptd != null ? ptd.scoreDocs.length : 0;

                TopDocs ttd = titleS != null
                        ? titleS.search(new TermQuery(new Term("book_key", bid)), Integer.MAX_VALUE)
                        : null;
                int nTitles = ttd != null ? ttd.scoreDocs.length : 0;

                out.writeByte(1);
                writeStr(out, betaka);
                writeStr(out, hint);
                out.writeInt(nPages);
                if (nPages > 0 && pageSF != null) {
                    for (ScoreDoc sd : ptd.scoreDocs) {
                        Document d = pageSF.document(sd.doc);
                        out.writeInt(parseOrd(d.get("id")));
                        writeStr(out, nonNull(d.get("body")));
                        writeStr(out, nonNull(d.get("foot")));
                        writeStr(out, nonNull(d.get("comment")));
                    }
                }
                out.writeInt(nTitles);
                if (nTitles > 0 && titleSF != null && titleLeaves != null) {
                    for (ScoreDoc sd : ttd.scoreDocs) {
                        Document d = titleSF.document(sd.doc);
                        int ord = parseOrd(d.get("id"));
                        long pageOrd = 0;
                        int li = ReaderUtil.subIndex(sd.doc, titleLeaves);
                        LeafReaderContext ctx = titleLeaves.get(li);
                        NumericDocValues dv = ctx.reader().getNumericDocValues("page");
                        if (dv != null && dv.advanceExact(sd.doc - ctx.docBase)) {
                            pageOrd = dv.longValue();
                        }
                        out.writeInt(ord);
                        out.writeLong(pageOrd);
                        writeStr(out, nonNull(d.get("body")));
                    }
                }
                out.flush();
            }
            out.writeByte(0);
            out.flush();
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("usage: ShamelaFastIndex daemon <storeDir> [threads] [ramBufferMB]"
                    + " | sync-sbook <storeDir> <tsvPath> [threads]"
                    + " | export-daemon <storeDir>");
            System.exit(2);
        }
        if ("daemon".equals(args[0])) {
            String storeDir = args[1];
            int threads = args.length > 2 ? Integer.parseInt(args[2])
                    : Math.max(1, Runtime.getRuntime().availableProcessors());
            double ramMB = args.length > 3 ? Double.parseDouble(args[3]) : 256.0;
            runDaemon(storeDir, threads, ramMB);
        } else if ("sync-sbook".equals(args[0])) {
            if (args.length < 3) {
                System.err.println("usage: ShamelaFastIndex sync-sbook <storeDir> <tsvPath> [threads]");
                System.exit(2);
            }
            int threads = args.length > 3 ? Integer.parseInt(args[3])
                    : Math.max(1, Runtime.getRuntime().availableProcessors());
            syncSBook(args[1], args[2], threads);
        } else if ("export-daemon".equals(args[0])) {
            runExportDaemon(args[1]);
        } else {
            System.err.println("unknown command " + args[0]);
            System.exit(2);
        }
    }
}
