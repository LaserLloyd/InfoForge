"""HTML → plain text, and keyword-aware truncation of an article.

Whatever this module drops or garbles, the model answers from, so the rules
here are about not changing facts:

* table cells stay apart (``Height | 330 m``, not ``Height330 m``);
* an exponent stays an exponent (``10^24``, not ``1024``);
* text a reader cannot see (``display:none`` sort keys, reference markers) does
  not reach the model as if it were article prose;
* a cut never lands inside a number or a sentence.

:func:`smart_truncate` exists because plain head-truncation regularly cut off
the sentence that answers the question, which often sits deep in the article.
"""

from __future__ import annotations

import html
import math
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .textnorm import unspaced

#: Markup read per article.  A real article is far below this; the limit keeps
#: one hostile or broken entry from stalling a lookup.
MAX_HTML_CHARS = 5_000_000

# Tags whose start implies a line break in the extracted text, so sentences
# from different blocks do not fuse into one run-on string.
_BLOCK_TAGS = frozenset((
    "p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
    "header", "footer", "main", "aside", "nav", "blockquote", "pre", "hr", "ul", "ol", "dl",
    "dt", "dd", "caption", "figure", "figcaption", "details", "summary", "option",
    "address", "form",
))

# Content of these elements is machine noise, never article prose.
_DROP_TAGS = frozenset(("title", "script", "style", "noscript", "template", "svg", "annotation",
                        "annotation-xml"))
_VOID_TAGS = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input", "link",
                        "meta", "param", "source", "track", "wbr"))
# A new one of these closes an open one (HTML's optional end tags).
_SELF_CLOSING = frozenset(("p", "li", "td", "th", "tr", "dt", "dd", "option"))
_NOISE_CLASSES = frozenset(("mw-editsection", "reference", "mw-cite-backlink", "mw-jump-link"))

_HIDDEN_STYLE = re.compile(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", re.I)
_NUMERIC = re.compile(r"[-+\u2212\u2013]?\d+(?:[.,/]\d+)*")
_REF_MARK = re.compile(r"(?:\[\s*[\w ]{1,8}\s*\]\s*)+")
_INVISIBLE = re.compile("[\u00ad\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\ufeff"
                        "\U000e0000-\U000e007f]")


#: Superscripts that are letters of the word before them, not exponents.
_SUFFIXES = frozenset("st nd rd th tm sm ® ™ © ° er ère re e ème".split())
#: Most characters added for cells that a rowspan or colspan covers, per article.
_MAX_REPEATED = 200_000
# Marks for what only the following text can decide; removed again by _settle.
_SUP, _SUB, _AFTER_TEN = "\ue000", "\ue001", "\ue002"


@dataclass
class _Table:
    """Where the parser is in one table, so that every value keeps its column."""

    col: int = 0
    first: bool = True              # nothing emitted in this row yet
    blanks: int = 0                 # columns a colspan covered, if another cell follows
    cell: tuple[int, int, int] | None = None                 # (parts index, column, rowspan)
    below: dict[int, tuple[int, str]] = field(default_factory=dict)   # col -> (rows left, text)


def _span(value: str | None, limit: int) -> int:
    digits = (value or "").strip()
    return max(1, min(int(digits), limit)) if digits.isdecimal() and len(digits) < 9 else 1


class _TextExtractor(HTMLParser):
    """Collect the visible text, keeping table cells, lists and exponents readable."""

    def __init__(self, honour_hidden: bool = True) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.honour_hidden = honour_hidden
        self.hid_something = False
        self._skip: tuple[str, bool] | None = None     # (tag, was it a hidden element)
        self._skip_depth = 0
        self._scripts: list[tuple[str, int]] = []      # open <sup>/<sub>: (tag, parts index)
        self._tables: list[_Table] = []
        self._repeated = 0                             # characters repeated for rowspans

    # -- tables
    def _emit_cell(self, table: _Table, text: str = "") -> None:
        self.parts.append(f" {text}" if table.first else f" | {text}")
        table.first = False

    def _emit_from_above(self, table: _Table) -> None:
        """Cells that a rowspan carries into this row, at the current column."""
        while table.col in table.below:
            if self._repeated > _MAX_REPEATED:
                table.below.clear()
                return
            left, text = table.below.pop(table.col)
            if left > 1:
                table.below[table.col] = (left - 1, text)
            self._emit_cell(table, text)
            self._repeated += len(text) + 3
            table.col += 1

    def _open_cell(self, attrs: dict) -> None:
        if not self._tables:
            self._tables.append(_Table())
        table = self._tables[-1]
        self._close_cell()
        for _ in range(table.blanks if self._repeated < _MAX_REPEATED else 0):
            self._emit_cell(table)
            self._repeated += 3
        table.blanks = 0
        self._emit_from_above(table)
        self._emit_cell(table)
        across = _span(attrs.get("colspan"), 50)
        table.cell = (len(self.parts), table.col, _span(attrs.get("rowspan"), 500))
        table.col += across
        table.blanks = across - 1

    def _close_cell(self) -> None:
        table = self._tables[-1]
        if table.cell is None:
            return
        start, col, down = table.cell
        table.cell = None
        if down > 1 and self._repeated < _MAX_REPEATED:
            # Only the start: a table nested in a table is inside every outer cell.
            text = "".join(p[:1000] for p in self.parts[start:start + 200])
            text = " ".join(text.split())[:200]
            for offset in range(table.blanks + 1):
                table.below[col + offset] = (down - 1, "" if offset else text)

    def _close_row(self) -> None:
        table = self._tables[-1]
        self._close_cell()
        if not table.first:
            for col in sorted(c for c in table.below if c >= table.col):
                if col >= table.col:
                    table.col = col
                    self._emit_from_above(table)
        table.col, table.first, table.blanks = 0, True, 0

    # -- what to leave out
    def _hidden(self, tag: str, attrs: dict) -> bool:
        if tag in _DROP_TAGS:
            return True
        if set((attrs.get("class") or "").split()) & _NOISE_CLASSES:
            return True
        if tag == "math" and attrs.get("alttext"):
            return True         # its alttext was emitted instead
        return self.honour_hidden and (
            "hidden" in attrs or bool(_HIDDEN_STYLE.search(attrs.get("style") or "")))

    def handle_starttag(self, tag, attrs):
        if self._skip and self._skip[0] in ("sup", "span") and tag in _BLOCK_TAGS:
            self._skip = None           # an unclosed marker ends with its paragraph
        if self._skip:
            if tag == self._skip[0]:
                if tag in _SELF_CLOSING:
                    self._skip = None          # implicitly closed: look at it afresh
                else:
                    self._skip_depth += 1
                    return
            else:
                return
        if tag in _BLOCK_TAGS or tag in ("tr", "td", "th", "li", "table"):
            self._scripts.clear()       # an unclosed <sup> ends with its paragraph
        attr = dict(attrs)
        if tag == "math" and attr.get("alttext"):
            self.parts.append(f" {attr['alttext']} ")
        elif tag == "img" and "mwe-math" in (attr.get("class") or "") and attr.get("alt"):
            self.parts.append(f" {attr['alt']} ")
        if tag not in _VOID_TAGS and self._hidden(tag, attr):
            # Break here too: dropping a <script> between two words must not
            # fuse them into one token.
            if tag in _DROP_TAGS or tag in _BLOCK_TAGS:
                self.parts.append("\n")
            self._skip, self._skip_depth = (tag, tag not in _DROP_TAGS), 1
            self.hid_something = True
        elif tag == "table":
            self._tables.append(_Table())
            self.parts.append("\n")
        elif tag == "tr":
            if self._tables:
                self._close_row()
            self.parts.append("\n; ")
        elif tag in ("td", "th"):
            self._open_cell(attr)
        elif tag == "li":
            self.parts.append("\n• ")
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
        elif tag in ("sup", "sub") and len(self._scripts) < _MAX_SCRIPT_DEPTH:
            self._scripts.append((tag, len(self.parts)))
        elif tag in ("del", "s", "strike"):
            self.parts.append(" [struck out: ")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self._skip:
            if tag == self._skip[0]:
                self._skip_depth -= 1
                if self._skip_depth <= 0:
                    self._skip = None
            return
        if tag in ("sup", "sub"):
            self._close_script(tag)
        elif tag in ("del", "s", "strike"):
            self.parts.append("] ")
        elif tag in ("td", "th") and self._tables:
            self._close_cell()
        elif tag == "tr" and self._tables:
            self._close_row()
        elif tag == "table":
            if self._tables:
                self._close_row()
                self._tables.pop()
            self.parts.append("\n; ")       # the text after a table is not its last cell

    def _close_script(self, tag: str) -> None:
        """``10<sup>24</sup>`` -> ``10^24``, ``2<sup>n+1</sup>`` -> ``2^(n+1)``.

        ``[3]`` reference marks are dropped; "1st" and "TM" stay plain.
        """
        while self._scripts:
            opened, start = self._scripts.pop()
            if opened == tag:
                break
        else:
            return
        inner = "".join(self.parts[start:]).strip()
        before = "".join(p[-40:] for p in self.parts[max(0, start - 3):start])
        del self.parts[start:]
        if not inner or (tag == "sup" and _REF_MARK.fullmatch(inner)):
            return
        numeric = bool(_NUMERIC.fullmatch(inner))
        if tag == "sup" and re.search(r"(?:^|[^\d.,])10\s+$", before) and numeric:
            inner = _AFTER_TEN + inner                              # "10 <sup>24</sup>"
        elif tag == "sup" and re.search(r"[\w)\]]$", before) and inner.lower() not in _SUFFIXES:
            inner = f"^{inner}" if numeric or len(inner) == 1 else f"^({inner})"
        elif tag == "sub" and before[-1:].isdigit() and inner[0].isdigit():
            inner = "_" + inner
        if numeric and not inner.startswith(_AFTER_TEN):
            inner = (_SUP if tag == "sup" else _SUB) + inner
        self.parts.append(inner)

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)

    @property
    def swallowed(self) -> bool:
        """An unclosed hidden element is still open: it may have eaten the article."""
        return bool(self._skip and self._skip[1])


#: Exponents of exponents deeper than this are plain text.
_MAX_SCRIPT_DEPTH = 8
#: More ``<`` than this before the closing ``>`` means it never was a tag.
_MAX_NESTED_LT = 50


def _escape_stray_lt(html_text: str) -> str:
    """Turn ``<`` that opens no tag into text.

    The standard parser takes cubic time on a run of unclosed tags: 24 kB of
    ``<a <a <a`` took over 20 seconds, which one broken or hostile entry could use
    to stall every lookup that finds it.
    """
    end = html_text.rfind("-->") + 1            # a comment opened after this never closes
    html_text = html_text[:end] + html_text[end:].replace("<!--", "&lt;!--")
    opens = [m.start() for m in re.finditer("<", html_text)]
    out, last = [], 0
    ahead = 0                                   # index in ``opens`` past the next ">"
    close = -1
    for i, pos in enumerate(opens):
        if close < pos and close != len(html_text):
            found = html_text.find(">", pos)
            close = found if found >= 0 else len(html_text)
            ahead = i
            while ahead < len(opens) and opens[ahead] < close:
                ahead += 1
        if close == len(html_text) or ahead - i - 1 > _MAX_NESTED_LT:
            out.append(html_text[last:pos])
            out.append("&lt;")
            last = pos + 1
    out.append(html_text[last:])
    return "".join(out)


def _extract(html_text: str, kind: type[_TextExtractor] | None = None) -> str:
    kind = kind or _TextExtractor
    html_text = _escape_stray_lt(html_text)
    parser = kind()
    parser.feed(html_text)
    parser.close()
    if parser.swallowed:
        parser = kind(honour_hidden=False)
        parser.feed(html_text)
        parser.close()
    # Collapsed first: the patterns in _settle crawl over a long run of spaces.
    return _settle(re.sub(r"\s+", " ", "".join(parser.parts)))


def _settle(text: str) -> str:
    """Resolve the marks: fractions, and "10 24 kg" against "10 14C"."""
    text = re.sub(rf"(\d?){_SUP}\^?(\d+)\s*[/\u2044]\s*{_SUB}_?(\d+)",
                  lambda m: f"{m[1]}{' ' if m[1] else ''}{m[2]}/{m[3]}", text)      # 5 1/2
    text = re.sub(rf"\s*{_AFTER_TEN}([^\s{_AFTER_TEN}A-Za-z]+)([A-Za-z]?)",
                  lambda m: f" {m[1]}{m[2]}" if m[2] else f"^{m[1]}", text)
    return re.sub(f"[{_SUP}{_SUB}{_AFTER_TEN}]", "", text)


#: Where an encyclopedia article stops being an article.
_BACK_MATTER = re.compile(
    r"""<h2\b[^<>]{0,300}\bid=["'](?:References|External_links)["']""", re.I)
_TITLE = re.compile(r"<title[^<>]{0,200}>([^<]{0,500})", re.I)
#: On the page, but not the article's running words.
_NOT_PROSE_TAGS = frozenset(("h1", "h2", "h3", "h4", "h5", "h6", "table", "figcaption"))
_NOT_PROSE_CLASSES = frozenset(("hatnote", "shortdescription", "thumb", "thumbcaption"))


def _article_part(html_text: str) -> str:
    """The page up to its reference list.

    That list repeats the topic's words many times over, so it attracts any
    passage search while answering nothing.
    """
    cut = _BACK_MATTER.search(html_text, 1000)
    return html_text[:cut.start()] if cut else html_text


def page_title(html_text: str) -> str:
    """The page's own ``<title>``: the article's real name after a redirect."""
    match = _TITLE.search(html_text[:20000])
    return " ".join(html.unescape(match.group(1)).split()) if match else ""


def article_text(html_text: str) -> str:
    """What the model is given: tables included, reference list left out."""
    return strip_html(_article_part(html_text[:MAX_HTML_CHARS]))


class _ProseExtractor(_TextExtractor):
    """Also without headings, tables, captions and notices: what a person is shown."""

    def _hidden(self, tag: str, attrs: dict) -> bool:
        return (tag in _NOT_PROSE_TAGS
                or bool(set((attrs.get("class") or "").split()) & _NOT_PROSE_CLASSES)
                or super()._hidden(tag, attrs))


def article_prose(html_text: str) -> str:
    """The running text of an article, for the passage a person reads."""
    part = _article_part(html_text[:MAX_HTML_CHARS])
    try:
        text = _clean(_extract(part, _ProseExtractor))
    except Exception:
        text = ""
    return text if len(text) >= 200 else strip_html(part)


def strip_html(html_text: str) -> str:
    """Strip tags and collapse whitespace.

    Falls back to a regex strip when HTMLParser chokes: ZIM articles are
    machine-generated and occasionally malformed, and half a source beats no
    source at all.
    """
    if not html_text:
        return ""
    html_text = html_text[:MAX_HTML_CHARS]
    if "<" not in html_text:
        text = html_text
    else:
        try:
            text = _extract(html_text)
        except Exception:
            text = re.sub(r"<[^<>]+>", " ", html_text)
    return _clean(text)


def squeeze(text: str) -> str:
    """Runs of 100 and more of one symbol as three: they say nothing, and make
    patterns that look for the end of a sentence crawl."""
    return re.sub(r"([^\w\s])\1{99,}", r"\1\1\1", text)


def _clean(text: str) -> str:
    text = squeeze(re.sub(r"\s+", " ", _INVISIBLE.sub("", text)))
    text = re.sub(r"(?:; )+(?=;)", "", text)      # layout rows without any text
    return text.strip(" ;")


# ----------------------------------------------------------------- truncation

#: Longest passage treated as one unit when choosing what to keep.
_PASSAGE_CHARS = 400
_GAP = " […] "
_ABBREVIATION = re.compile(r"(?:\b\w|\b(?:Mr|Mrs|Ms|Dr|St|Prof|Jr|Sr|No|vs|approx|ca|cf|etc"
                           r"|Inc|Ltd|Co|Gen|Col|Lt|Capt|Rev|Mt|Ft))\.$", re.I)
_BREAK = re.compile(r"(?<![.!?])[.!?]+[\"'”’)\]]*(?=\s|$)|[。！？]|(?= [;•] )")


def sentence_ends(text: str) -> list[int]:
    """Offsets just past each sentence, list item or table row in ``text``."""
    ends = []
    for match in _BREAK.finditer(text):
        end = match.end()
        if text[end - 1:end] == "." and _ABBREVIATION.search(text[max(0, end - 8):end]):
            continue
        if end:
            ends.append(end)
    return ends


def _passages(text: str) -> list[tuple[int, int]]:
    """``text`` as consecutive (start, end) passages that never split a number."""
    out: list[tuple[int, int]] = []
    start = 0
    for end in [*sentence_ends(text), len(text)]:
        while end - start > _PASSAGE_CHARS:
            cut = text.rfind(" ", start + 1, start + _PASSAGE_CHARS)
            if cut < 0:                 # no spaces (CJK, or one endless token)
                cut = start + _PASSAGE_CHARS
                floor = cut - 40        # a longer digit run is not a number
                while cut > floor and text[cut - 1].isdigit() and text[cut].isdigit():
                    cut -= 1
            out.append((start, cut))
            start = cut
        if end > start:
            out.append((start, end))
            start = end
    return out


def clip(text: str, limit: int) -> str:
    """The start of ``text`` within ``limit``, never ending inside a word or number."""
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit + 1)
    if cut < limit // 2:
        cut = limit
    if text[cut - 1:cut].isdigit() and text[cut:cut + 1] not in ("", " "):
        shorter = text[:cut].rstrip("0123456789.,")
        return shorter or text[:cut]
    return text[:cut].rstrip() or text[:limit]


def stem(word: str) -> str:
    """A crude common prefix for word forms ("tides"/"tide", "invented"/"invention")."""
    low = word.lower()
    for suffix in ("ations", "ation", "ings", "ing", "ions", "ion", "ied", "ies", "ed",
                   "es", "er", "or", "s", "e", "y"):
        if low.endswith(suffix) and len(low) - len(suffix) >= 4:
            return low[:-len(suffix)]
    return low


def _word_hits(text: str, words: list[str], limit: int = 400) -> list[tuple[int, int]]:
    """``(position, word index)`` of every word-start match, sorted by position."""
    hits: list[tuple[int, int]] = []
    for i, word in enumerate(words):
        pattern = re.compile(r"(?<!\w)" + re.escape(stem(word)), re.I)
        for n, match in enumerate(pattern.finditer(text)):
            if n >= limit:
                break
            hits.append((match.start(), i))
    hits.sort()
    return hits


MAX_WORDS = 32


def best_window(text: str, words: list[str], width: int) -> tuple[int, float]:
    """``(start, share)`` of the ``width``-character window that says most about ``words``.

    A window scores the distinct words it holds, a word counting for more the
    rarer it is in this article (the article's own subject is everywhere, so it
    pinpoints nothing).  ``share`` is the part of the total weight found
    together, 0.0 to 1.0.  The earliest of equally good windows wins.
    """
    # Each word costs a pass over the text, so only the first MAX_WORDS count.
    words = list(dict.fromkeys(w.lower() for w in words if w))[:MAX_WORDS]
    hits = _word_hits(text, words)
    if not hits:
        return 0, 0.0
    counts = [0] * len(words)
    for _, i in hits:
        counts[i] += 1
    weight = [1 / (1 + math.log(c)) if c else 1.0 for c in counts]
    inside = [0] * len(words)
    best_start, best_score, score, left = 0, 0.0, 0.0, 0
    for pos, i in hits:
        inside[i] += 1
        if inside[i] == 1:
            score += weight[i]
        while pos - hits[left][0] > width:
            j = hits[left][1]
            inside[j] -= 1
            if inside[j] == 0:
                score -= weight[j]
            left += 1
        if score > best_score + 1e-9:
            # Start at the first word that is needed, not at an earlier repeat
            # of a common one, or a short display window would miss the passage.
            spare, first = inside[:], left
            while spare[hits[first][1]] > 1:
                spare[hits[first][1]] -= 1
                first += 1
            best_start, best_score = hits[first][0], score
    return best_start, best_score / sum(weight)


def _sentence_start(text: str, pos: int, back: int) -> int:
    """The start of the sentence holding ``pos``, looking at most ``back`` chars back."""
    lo = max(0, pos - back)
    if lo == 0:
        return 0
    ends = [m.end() for m in re.finditer(r"[.!?]\s+(?=[A-Z0-9\"'(])", text[lo:pos])]
    if ends:
        return lo + ends[-1]
    space = text.find(" ", lo)
    return space + 1 if 0 <= space < pos else lo


def excerpt(text: str, keywords: str, width: int = 360) -> str:
    """The passage of ``text`` closest to the question, cut at word boundaries."""
    if len(text) <= width:
        return text
    pos, _ = best_window(text, keywords.split(), int(width * 0.7))
    start = _sentence_start(text, pos, width // 4)
    piece = text[start:start + width]
    if start + width < len(text):
        piece = clip(text[start:], width).rstrip(" ,;:") + " …"
    return ("… " if start else "") + piece


def smart_truncate(text: str, max_chars: int, keywords: str) -> str:
    """Fit an article into ``max_chars`` while keeping the passages that answer.

    Keeps a short lede (a quarter of the budget — enough for "X is a ...") plus
    the passages that best match the question's content words, each with its
    neighbours, in article order.  A word counts for more the *rarer* it is in
    this article, so "largest planet" wins over the ubiquitous "Solar System".
    ``[…]`` marks every gap and ``…`` an end that is not the article's end.
    """
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text

    low = text.lower()
    if len(low) != len(text):       # "İ" lowercases to two characters: keep offsets valid
        low = "".join(c.lower() if len(c.lower()) == 1 else c for c in text)
    words = list(dict.fromkeys(
        w.lower() for w in keywords.split()
        if len(w) > 2 or unspaced(w) or any(c.isdigit() for c in w)))[:40]
    spans = _passages(text)
    openings = {0, *sentence_ends(text)}
    bodies = [low[a:b] for a, b in spans]
    pairs = [f"{a} {b}" for a, b in zip(words, words[1:])]

    weight = {}
    for term in words + pairs:
        count = sum(term in body for body in bodies)
        if count:
            weight[term] = math.log(1 + len(bodies) / count)
    scores = [sum(w for term, w in weight.items() if term in body) for body in bodies]

    room = max_chars - 2            # the closing " …"
    chosen: set[int] = set()
    used = 0

    def take(index: int, budget: int) -> bool:
        nonlocal used
        if not 0 <= index < len(spans) or index in chosen:
            return False
        size = spans[index][1] - spans[index][0]
        if index - 1 not in chosen:
            size += len(_GAP)
        if used + size > budget:
            return False
        chosen.add(index)
        used += size
        return True

    lede = 0
    while take(lede, max(max_chars // 4, 1)):
        lede += 1
    for index in sorted(range(len(spans)), key=lambda i: -scores[i]):
        if scores[index] <= 0:
            break
        if index in chosen or take(index, room):
            take(index - 1, room)
            take(index + 1, room)
            # A sentence longer than one passage: its opening may be "It is a myth".
            back = index
            while spans[back][0] not in openings and index - back < 6:
                back -= 1
                take(back, room)
    # Spend what is left on more of the opening, where articles put the basics.
    while lede in chosen or take(lede, room):
        lede += 1

    if not chosen:
        return clip(text, max(1, room)) + " …"
    out, previous = [], -1
    for index in sorted(chosen):
        if index != previous + 1:
            out.append(_GAP)
        out.append(text[slice(*spans[index])])
        previous = index
    joined = re.sub(r"\s+", " ", "".join(out)).strip()
    return joined if previous == len(spans) - 1 else joined + " …"
