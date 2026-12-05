"""textimport — turn text documents into Shamela books (editor 4.6).

The old Shamela had a screen called «استيراد ملفات»: you dropped a pile of
text/Word/HTML files on it, told it what to write on every book card, and it made
books out of them.  This module is the reading half of that screen for the new
app: a document goes in, a list of pages and titles comes out.

Only the standard library is used, so it runs on a machine that has nothing but
python3:

    .txt .text        plain text, utf-8 / utf-16 / cp1256 (Windows-Arabic)
    .docx             Word 2007+ — read straight out of the .docx zip
    .htm .html        web pages, <h1>…<h6> become titles
    .rtf              Rich Text, control words stripped
    .doc              Word 97-2003 — needs LibreOffice or antiword on the machine
    .zip .rar         unpacked, then every supported file inside is imported

What it does *not* do: OCR, PDF text extraction, and it never deletes or alters
the user's documents.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from html.parser import HTMLParser

TEXT_KINDS = {".txt": "text", ".text": "text", ".md": "text"}
RTF_KINDS = {".rtf": "rtf"}
DOCX_KINDS = {".docx": "docx", ".dotx": "docx"}
DOC_KINDS = {".doc": "doc", ".dot": "doc"}
HTML_KINDS = {".htm": "html", ".html": "html", ".xhtml": "html", ".shtml": "html",
              ".php": "html", ".asp": "html", ".mht": "html"}
ARCHIVE_KINDS = {".zip": "zip"}
# a .bok is not read here at all — the importer (bok2shamela.py) opens it.  It is listed
# so that a folder scan never hides it, and so the screen can say where it goes.
BOK_KINDS = {".bok": "bok"}

ALL_KINDS = {}
for group in (TEXT_KINDS, RTF_KINDS, DOCX_KINDS, DOC_KINDS, HTML_KINDS, ARCHIVE_KINDS):
    ALL_KINDS.update(group)

TEXT_ALL_KINDS = dict(ALL_KINDS)

ALL_KINDS.update(BOK_KINDS)

# what the browser may send us, and what the file dialog offers
SUPPORTED = sorted(TEXT_ALL_KINDS)
LISTABLE = sorted(ALL_KINDS)

# the kinds this module can read a document out of
READABLE = {"text", "rtf", "docx", "doc", "html"}

# Arabic + latin heading words, and the numbered-heading shape
HEAD_WORDS = ("باب", "فصل", "مبحث", "مطلب", "مقدمة", "خاتمة", "تمهيد", "تنبيه",
              "مسألة", "فائدة", "قاعدة", "فرع", "تنبيهات", "مقدمة الكتاب")
HEAD_RE = re.compile(r"^\s*(?:ال)?" + "|".join(HEAD_WORDS) + r"\b")
NUM_RE = re.compile(r"^\s*[\(\[]?(?:\d{1,3}|[٠-٩]{1,3})[\)\].\-–:]?[\s\u00a0]+\S")


def kind_of(path):
    return ALL_KINDS.get(os.path.splitext(path)[1].lower())


def supported(path):
    return kind_of(path) is not None


def is_archive(path):
    return kind_of(path) == "zip"


def is_bok(path):
    return kind_of(path) == "bok"


def expand(paths):
    """A list of files and folders -> a flat list of supported files."""
    return scan(paths)[0]


WHY = {
    ".rar": "a .rar archive needs unrar, which is not on this machine — unpack it yourself",
    ".7z": "a .7z archive is not read here — unpack it yourself",
    ".pdf": "a .pdf holds an image of the page, not its text — this screen imports text files",
    ".mdb": "an Access database (.mdb) belongs to the old Shamela — use the importer",
    ".sqlite": "a database, not a document",
    ".db": "a database, not a document",
    ".jpg": "an image — a scanned book needs OCR before it can be imported as text",
    ".jpeg": "an image — a scanned book needs OCR before it can be imported as text",
    ".png": "an image — a scanned book needs OCR before it can be imported as text",
    ".zed": "Shamela's own compressed text — this screen does not read it",
}


def why_skipped(path):
    """Why this file is not going to be imported — for the report, never for silence."""
    ext = os.path.splitext(path)[1].lower()
    if ext in WHY:
        return WHY[ext]
    if not ext:
        return "no file extension, so it cannot be recognised"
    return f"«{ext}» is not a text document this screen reads"


def scan(paths):
    """[(files to import now, files left out with a reason)] for folders and files.

    Nothing disappears quietly: whatever is found and cannot be imported comes back in
    the second list, with a sentence the user can act on.
    """
    found, skipped, seen = [], [], set()
    for path in paths or []:
        path = os.path.abspath(os.path.expanduser(str(path)))
        candidates = []
        if os.path.isdir(path):
            for root, dirs, files in os.walk(path):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                for name in sorted(files):
                    if name.startswith("~$") or name.startswith("."):
                        continue
                    candidates.append(os.path.join(root, name))
        elif os.path.isfile(path):
            candidates.append(path)
        else:
            skipped.append({"path": path, "name": os.path.basename(path) or path,
                            "reason": "the path does not exist"})
            continue
        for full in candidates:
            if full in seen:
                continue
            seen.add(full)
            if supported(full) or is_bok(full):
                found.append(full)
            else:
                skipped.append({"path": full, "name": os.path.basename(full),
                                "reason": why_skipped(full)})
    return found, skipped


# --------------------------------------------------------------------------- #
# decoding
# --------------------------------------------------------------------------- #
def decode_bytes(raw):
    """Arabic text files in the wild are utf-8, cp1256 or utf-16.  Try, then say."""
    if raw[:3] == b"\xef\xbb\xbf":
        return raw[3:].decode("utf-8", "replace"), "utf-8"
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace"), "utf-16"
    for enc in ("utf-8", "cp1256"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("cp1256", "replace"), "cp1256 (with replacements)"


# --------------------------------------------------------------------------- #
# title heuristics for plain text
# --------------------------------------------------------------------------- #
def looks_like_title(line, max_len=70):
    text = (line or "").strip()
    if not text or len(text) > max_len:
        return False
    if text.endswith((".", "،", "؛", "؟", "!", ":", "ـ", "…")):
        return False
    if HEAD_RE.match(text) or NUM_RE.match(text):
        return True
    # a short, unpunctuated line — «فضل العلم», «أخلاق المؤمن»; a wall of letters with
    # no space in it is a run of dots or a stretched word, not a heading
    if len(text) <= 45 and len(text.split()) <= 6 and not re.search(r"[،؛.:؟!]", text) \
            and (len(text.split()) > 1 or len(text) <= 25):
        return True
    return False


def text_blocks(text, split_paragraphs=True):
    """Plain text -> [(level, paragraph)]; level 0 means 'body'."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    raw_lines = text.split("\n")
    blocks = []
    for line in raw_lines:
        bare = line.strip()
        if not bare:
            continue
        blocks.append((0, bare))
    return blocks


# --------------------------------------------------------------------------- #
# readers — each returns [(level, text)]
# --------------------------------------------------------------------------- #
def read_text_file(path):
    with open(path, "rb") as fh:
        text, enc = decode_bytes(fh.read())
    return text_blocks(text), {"encoding": enc}


class _HTMLBlocks(HTMLParser):
    BLOCK = {"p", "div", "li", "blockquote", "pre", "td", "th", "br", "tr",
             "section", "article", "h1", "h2", "h3", "h4", "h5", "h6"}
    LEVEL = {"h1": 1, "h2": 2, "h3": 3, "h4": 3, "h5": 3, "h6": 3}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self.buf = []
        self.level = 0
        self.skip = 0

    def _flush(self):
        text = " ".join("".join(self.buf).split())
        self.buf = []
        if text:
            self.blocks.append((self.level, text))
        self.level = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("script", "style", "head"):
            self.skip += 1
            return
        if tag in self.LEVEL:
            self._flush()
            self.level = self.LEVEL[tag]
        elif tag in self.BLOCK:
            self._flush()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
            return
        if tag in self.BLOCK:
            self._flush()

    def handle_data(self, data):
        if self.skip:
            return
        if data:
            self.buf.append(data)


def read_html_file(path):
    with open(path, "rb") as fh:
        text, enc = decode_bytes(fh.read())
    parser = _HTMLBlocks()
    parser.feed(text)
    parser._flush()
    blocks = [(lvl, txt) for lvl, txt in parser.blocks if txt.strip()]
    return blocks, {"encoding": enc}


def read_docx_file(path):
    """Word 2007+ : word/document.xml inside the .docx zip.  No dependencies."""
    from xml.etree import ElementTree as ET

    NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as zf:
        try:
            xml = zf.read("word/document.xml")
        except KeyError:
            raise ValueError("this .docx has no word/document.xml — it is not a Word file")
    root = ET.fromstring(xml)
    blocks = []
    for para in root.iter(NS + "p"):
        text = "".join(node.text or "" for node in para.iter(NS + "t")).strip()
        if not text:
            continue
        level = 0
        style = ""
        ppr = para.find(NS + "pPr")
        if ppr is not None:
            pstyle = ppr.find(NS + "pStyle")
            if pstyle is not None:
                style = (pstyle.get(NS + "val") or "")
        name = style.lower().replace(" ", "")
        if name.startswith(("heading", "عنوان", "title")) or name in ("1", "2", "3"):
            digits = re.findall(r"\d", style)
            level = min(int(digits[0]), 3) if digits else 1
        blocks.append((level, text))
    return blocks, {"style": "docx"}


RTF_DROP = ("fonttbl", "colortbl", "stylesheet", "info", "pict", "header", "footer",
            "object", "themedata", "colorschememapping", "datastore", "*")


def _rtf_strip_groups(text):
    """Remove {\\fonttbl …}, {\\*\\…} and friends — by balanced braces, because
    they nest ({\\fonttbl{\\f0 Times New Roman;}} is one group, not two)."""
    out, i = [], 0
    while i < len(text):
        if text[i] != "{":
            out.append(text[i])
            i += 1
            continue
        depth, j = 0, i
        while j < len(text):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        group = text[i:j + 1]
        head = group[1:80].lstrip("\\* \t\r\n")
        if any(head.startswith(name) for name in RTF_DROP):
            i = j + 1
            continue
        out.append("{" + _rtf_strip_groups(group[1:-1]) + "}")
        i = j + 1
    return "".join(out)


def read_rtf_file(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        text = raw.decode("cp1256")
    except UnicodeDecodeError:
        text = raw.decode("latin-1", "replace")
    text = text.replace("\\{", "\x01").replace("\\}", "\x02")
    text = _rtf_strip_groups(text)
    text = text.replace("\x01", "{").replace("\x02", "}")
    text = re.sub(r"\\u(-?\d+)\s?\??", lambda m: chr(int(m.group(1)) % 65536), text)
    text = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes([int(m.group(1), 16)])
                  .decode("cp1256", "replace"), text)
    text = re.sub(r"\\par[d]?\b|\\line\b", "\n", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d*\s?", "", text)
    text = text.replace("{", "").replace("}", "")
    return text_blocks(text), {"style": "rtf"}


def _office_binary():
    for name in ("soffice", "libreoffice", "antiword"):
        found = shutil.which(name)
        if found:
            return found
    return None


def read_doc_file(path):
    """Word 97-2003.  Only possible with LibreOffice (soffice) or antiword."""
    tool = _office_binary()
    if not tool:
        raise ValueError("a .doc (Word 97-2003) file needs LibreOffice or antiword on this "
                         "machine — save it as .docx, or install one of them")
    with tempfile.TemporaryDirectory() as tmp:
        if os.path.basename(tool).startswith(("soffice", "libreoffice")):
            res = subprocess.run([tool, "--headless", "--norestore", "--convert-to",
                                  "txt:Text (encoded):UTF8", "--outdir", tmp, path],
                                 capture_output=True, text=True, timeout=300)
            target = os.path.join(tmp, os.path.splitext(os.path.basename(path))[0] + ".txt")
            if res.returncode != 0 or not os.path.isfile(target):
                raise ValueError("LibreOffice could not convert this .doc: "
                                 + ((res.stderr or res.stdout or "").strip()[:200]))
            with open(target, "rb") as fh:
                text, enc = decode_bytes(fh.read())
        else:                                        # antiword
            res = subprocess.run([tool, "-m", "UTF-8.txt", path],
                                 capture_output=True, text=True, timeout=300)
            if res.returncode != 0 or not res.stdout.strip():
                raise ValueError("antiword could not read this .doc: "
                                 + ((res.stderr or "").strip()[:200]))
            text, enc = res.stdout, "antiword"
    return text_blocks(text), {"style": "doc via " + os.path.basename(tool), "encoding": enc}


READERS = {"text": read_text_file, "html": read_html_file, "docx": read_docx_file,
           "rtf": read_rtf_file, "doc": read_doc_file}


def read_blocks(path):
    kind = kind_of(path)
    if kind not in READERS:
        raise ValueError(f"{os.path.basename(path)}: this kind of file is not supported")
    blocks, info = READERS[kind](path)
    if not blocks:
        raise ValueError(f"{os.path.basename(path)}: no text was found inside")
    info["kind"] = kind
    return blocks, info


# --------------------------------------------------------------------------- #
# blocks -> pages + titles
# --------------------------------------------------------------------------- #
def build_book(blocks, page_chars=1800, title_mode="auto", title_max=70,
               page_marker=None, min_page_chars=200):
    """Return (pages, titles).

    pages  : list of page texts, in reading order
    titles : list of {"text", "level", "page"} — page is 1-based, hierarchy is
             worked out later by the caller (level 1 = top).
    """
    items = []
    for level, text in blocks:
        if page_marker and page_marker in (text or ""):
            items.append(("body", text, 0))            # a marker is a break, never a title
        elif title_mode == "none":
            items.append(("body", text, 0))
        elif level > 0:
            items.append(("title", text, min(int(level), 3)))
        elif title_mode == "auto" and looks_like_title(text, title_max):
            items.append(("title", text, 1))
        else:
            items.append(("body", text, 0))

    pages, titles = [], []
    buf, size = [], 0

    def flush():
        nonlocal buf, size
        if buf:
            pages.append("\n".join(buf).strip())
            buf, size = [], 0

    for kind, text, level in items:
        if kind == "title":
            # keep a heading with the text it introduces when the page is already full
            if buf and size > page_chars * 0.75:
                flush()
            titles.append({"text": text, "level": level, "page": len(pages) + 1})
            buf.append(text)
            size += len(text)
            continue
        # a marker on a line of its own is a block of nothing but the marker: the
        # break happens there, so the block before it must be closed first
        pieces = text.split(page_marker) if page_marker else [text]
        for index, piece in enumerate(pieces):
            if index:
                flush()                                  # an explicit page break
            piece = piece.strip()
            if not piece:
                continue
            if buf and size + len(piece) > page_chars:
                flush()
            buf.append(piece)
            size += len(piece)
    flush()

    # a last page made of two lines is a smudge, not a page: glue it to the previous —
    # unless the user gave page markers, in which case the pages are exactly theirs
    while not page_marker and len(pages) > 1 and len(pages[-1]) < min_page_chars:
        tail = pages.pop()
        pages[-1] = pages[-1] + "\n" + tail
    return pages, titles


def parent_map(titles):
    """Level-based hierarchy: title id (1..N) -> parent id (0 = top level)."""
    out, stack = [], []
    for index, title in enumerate(titles, 1):
        level = title.get("level") or 1
        while stack and stack[-1][1] >= level:
            stack.pop()
        out.append(stack[-1][0] if stack else 0)
        stack.append((index, level))
    return out


def describe(blocks, options=None):
    """Read-only summary of one document: counts + the first titles."""
    options = options or {}
    pages, titles = build_book(blocks, page_chars=int(options.get("page_chars") or 1800),
                               title_mode=options.get("title_mode") or "auto",
                               title_max=int(options.get("title_max") or 70),
                               page_marker=options.get("page_marker") or None)
    return {"pages": len(pages), "titles": len(titles),
            "titles_sample": [t["text"][:90] for t in titles[:8]],
            "chars": sum(len(p) for p in pages),
            "first_lines": (pages[0].split("\n")[:3] if pages else [])}
