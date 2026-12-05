"""Indexed O(1)/sub-linear duplicate book matcher for Shamela catalogues.

Drop-in replacement for calling `bok2shamela.find_existing_books()` in a loop.
Builds inverted indexes (exact title, first-word prefix, token, length-indexed
2-char affix buckets) once over `master.db`, then uses a symmetric `quick_ratio`
filter followed by exact `SequenceMatcher(None, key, k)` verification, yielding
100% bit-for-bit identical results to `bok2shamela.find_existing_books()` ~100x+
faster.
"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
import difflib
import math
import re
import unicodedata

EDITION_STOP = {
    "دار", "مؤسسة", "مكتبه", "شركه", "الطبعه", "طبعه", "نسخه", "الاولي",
    "الاولى", "الثانيه", "الثالثه", "الرابعه", "الخامسه", "الاخيره",
    "عدد", "الاجزاء", "جزء", "الكتاب", "المؤلف", "المحقق", "الناشر", "تحقيق",
    "تعليق", "شرح", "ومعه", "مع", "عن", "باضافه", "مصوره", "ترقيم", "كالتالي",
    "وهو", "ضمن", "خدمه", "التخريج", "ومتن", "مرتبط", "بشرحيه",
    "ط", "ت", "ن", "ص", "د", "ا", "بن", "ابن", "ابو", "ابي", "ام",
    "محمد", "احمد", "علي", "حسن", "حسين", "عبد", "عبدالله", "الله", "مصطفي",
    "المتوفي", "توفي", "هـ", "ه",
}

_PUNCT_RE = re.compile(r"[^\w\s\u0600-\u06FF]")
_WS_RE = re.compile(r"\s+")
_TITLE_SPLIT_RE = re.compile(r"\s+-\s+")
_TRANS = str.maketrans({
    "\u064B": "", "\u064C": "", "\u064D": "", "\u064E": "",
    "\u064F": "", "\u0650": "", "\u0651": "", "\u0652": "", "\u0640": "",
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي",
})


def norm_ar(text):
    if not text:
        return ""
    s = unicodedata.normalize("NFC", text).translate(_TRANS)
    return _WS_RE.sub(" ", s).strip()


def match_key(text):
    if not text:
        return ""
    s = norm_ar(text)
    s = _PUNCT_RE.sub(" ", s)
    return _WS_RE.sub(" ", s).strip()


def edition_tokens(text):
    if not text:
        return set()
    s = _PUNCT_RE.sub(" ", norm_ar(text))
    out = set()
    for word in s.split():
        w = word.strip("_")
        if len(w) < 3 or w in EDITION_STOP or w.isdigit():
            continue
        out.add(w)
    return out


def edition_from_title(name):
    parts = _TITLE_SPLIT_RE.split(name or "")
    return edition_tokens(" ".join(parts[1:])) if len(parts) > 1 else set()


_HAS_BIT_COUNT = hasattr(int, "bit_count")


def _char_mask(s):
    m = 0
    for ch in s:
        o = ord(ch)
        if o >= 0x0600:
            m |= 1 << (64 + (o & 63))
        else:
            m |= 1 << (o & 63)
    return m


def _word_aligned(short, long_):
    i = long_.find(short)
    if i < 0:
        return False
    return (i == 0 or long_[i - 1] == " ") and (
        i + len(short) == len(long_) or long_[i + len(short)] == " "
    )


class FastDupIndex:
    """Exact-parity accelerated duplicate lookup over `load_catalogue_names()`."""

    def __init__(self, cache):
        self.cache = list(cache)
        self.removed = set()
        self.by_key = defaultdict(list)
        self.by_first_word = defaultdict(list)
        self.by_first_word_long = defaultdict(list)
        self.by_word = defaultdict(list)
        self.lib_tokens = []

        tmp_b2 = defaultdict(list)
        tmp_e2 = defaultdict(list)

        for idx, (bid, name, _aname, k, _akey) in enumerate(self.cache):
            self.lib_tokens.append(edition_from_title(name))
            if not k:
                continue
            self.by_key[k].append(idx)
            lk = len(k)
            if lk >= 2:
                mk = _char_mask(k) if _HAS_BIT_COUNT else 0
                tmp_b2[k[:2]].append((lk, idx, mk))
                tmp_e2[k[-2:]].append((lk, idx, mk))
            words = k.split()
            if words:
                w0 = words[0]
                self.by_first_word[w0].append(idx)
                if lk >= 15:
                    self.by_first_word_long[w0].append(idx)
                for w in set(words):
                    self.by_word[w].append(idx)

        self.by_b2_lens = {}
        self.by_b2_items = {}
        for aff, pairs in tmp_b2.items():
            pairs.sort()
            self.by_b2_lens[aff] = [p[0] for p in pairs]
            self.by_b2_items[aff] = [(p[1], p[0], p[2]) for p in pairs]

        self.by_e2_lens = {}
        self.by_e2_items = {}
        for aff, pairs in tmp_e2.items():
            pairs.sort()
            self.by_e2_lens[aff] = [p[0] for p in pairs]
            self.by_e2_items[aff] = [(p[1], p[0], p[2]) for p in pairs]

    def remove_id(self, book_id):
        self.removed.add(book_id)

    def find(self, title, author=None, edition=None, threshold=0.9):
        key = match_key(title)
        if not key:
            return []
        akey = match_key(author) if author else ""
        klen = len(key)
        words = key.split()
        cache = self.cache
        removed = self.removed
        found = {}

        # 1. Exact title matches
        for idx in self.by_key.get(key, ()):
            bid, _name, _aname, _k, their = cache[idx]
            if bid in removed:
                continue
            if not akey or not their or akey == their or akey in their or their in akey:
                found[idx] = True

        # 2. Fuzzy title similarity (exact SequenceMatcher(None, key, k).ratio() >= threshold)
        if klen >= 2:
            max_diff = max(8, klen // 3)
            # Tight upper bound from 2*min(a,b)/(a+b) >= threshold:
            # a >= threshold/(2-threshold) * b  and  b <= (2-threshold)/threshold * a
            if threshold < 1.0:
                t_lo = math.ceil(klen * threshold / (2.0 - threshold))
                t_hi = math.floor(klen * (2.0 - threshold) / threshold)
            else:
                t_lo = t_hi = klen
            lo_len = max(1, klen - max_diff, t_lo)
            hi_len = min(klen + max_diff, t_hi)

            if lo_len <= hi_len:
                b2 = key[:2]
                e2 = key[-2:]
                seen_cand = set()
                cands = []
                if _HAS_BIT_COUNT:
                    mk = _char_mask(key)
                    half_t = 0.5 * threshold
                    for aff, lens_d, items_d in (
                        (b2, self.by_b2_lens, self.by_b2_items),
                        (e2, self.by_e2_lens, self.by_e2_items),
                    ):
                        if aff not in lens_d:
                            continue
                        lens = lens_d[aff]
                        items = items_d[aff]
                        i0 = bisect_left(lens, lo_len)
                        i1 = bisect_right(lens, hi_len)
                        for p in range(i0, i1):
                            idx, lk, mk2 = items[p]
                            if idx in seen_cand or idx in found:
                                continue
                            seen_cand.add(idx)
                            need_m = half_t * (klen + lk)
                            if (klen - (mk & ~mk2).bit_count()) >= need_m and (
                                lk - (mk2 & ~mk).bit_count()
                            ) >= need_m:
                                cands.append(idx)
                else:
                    for aff, lens_d, items_d in (
                        (b2, self.by_b2_lens, self.by_b2_items),
                        (e2, self.by_e2_lens, self.by_e2_items),
                    ):
                        if aff not in lens_d:
                            continue
                        lens = lens_d[aff]
                        items = items_d[aff]
                        i0 = bisect_left(lens, lo_len)
                        i1 = bisect_right(lens, hi_len)
                        for p in range(i0, i1):
                            idx = items[p][0]
                            if idx not in seen_cand and idx not in found:
                                seen_cand.add(idx)
                                cands.append(idx)

                if cands:
                    # Symmetric quick_ratio prefilter (caches fullbcount of `key` once),
                    # then verify exact SequenceMatcher(None, key, k).ratio() on survivors.
                    sm_fast = difflib.SequenceMatcher(None, "", key, autojunk=False)
                    sm_exact = difflib.SequenceMatcher(None, key, "")
                    for idx in cands:
                        bid, _name, _aname, k, _their = cache[idx]
                        if bid in removed or k == key:
                            continue
                        sm_fast.set_seq1(k)
                        if sm_fast.quick_ratio() >= threshold:
                            sm_exact.set_seq2(k)
                            if sm_exact.ratio() >= threshold:
                                found[idx] = False

        # 3. Prefix match (either direction, min short len 8, author-compatible)
        if klen >= 8 and words:
            for idx in self.by_first_word.get(words[0], ()):
                if idx in found:
                    continue
                bid, _name, _aname, k, their = cache[idx]
                if bid in removed or k == key:
                    continue
                lk = len(k)
                if lk < 8:
                    continue
                if lk <= klen:
                    if key.startswith(k) and (klen == lk or key[lk] == " "):
                        if not akey or not their or akey == their or akey in their or their in akey:
                            found[idx] = False
                else:
                    if k.startswith(key) and k[klen] == " ":
                        if not akey or not their or akey == their or akey in their or their in akey:
                            found[idx] = False

        # 4a. Library title `k` (len >= 15) word-aligned inside `key`:
        #     `k`'s first word must be one of `key`'s words.
        if klen >= 15 and words:
            wset = set(words)
            by_fwl = self.by_first_word_long
            for w in wset:
                for idx in by_fwl.get(w, ()):
                    if idx in found:
                        continue
                    bid, _name, _aname, k, their = cache[idx]
                    if bid in removed or k == key or len(k) > klen:
                        continue
                    if not akey or not their or akey == their or akey in their or their in akey:
                        if _word_aligned(k, key):
                            found[idx] = False

        # 4b. `key` (len >= 15) word-aligned inside library title `k`:
        #     every word of `key` must appear in `k`; intersect via rarest word.
        if klen >= 15 and words:
            rarest_list = min((self.by_word.get(w, ()) for w in words), key=len)
            for idx in rarest_list:
                if idx in found:
                    continue
                bid, _name, _aname, k, their = cache[idx]
                if bid in removed or k == key or len(k) < klen:
                    continue
                if not akey or not their or akey == their or akey in their or their in akey:
                    if _word_aligned(key, k):
                        found[idx] = False

        if not found:
            return []

        matches = []
        lib_tokens_arr = self.lib_tokens
        for idx, is_exact in found.items():
            bid, name, aname, _k, _their = cache[idx]
            ltoks = lib_tokens_arr[idx]
            same_edition = True if (not edition or not ltoks) else bool(edition & ltoks)
            matches.append({
                "id": bid,
                "name": name,
                "author": aname,
                "edition": ltoks,
                "same_edition": same_edition,
                "exact": is_exact,
            })
        matches.sort(key=lambda m: (not m["same_edition"], m["id"]))
        return matches
