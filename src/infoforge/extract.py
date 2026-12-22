"""HTML → plain text, and keyword-aware truncation of an article.

Ported from localwiki.py, where both behaviours were proven against real
Wikipedia ZIM articles.  The interesting one is :func:`smart_truncate`: plain
head-truncation regularly cut off the sentence that actually answers the
question, because the answer often lives deep inside a long article.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from html.parser import HTMLParser

# Tags whose start implies a line break in the extracted text, so sentences
# from different blocks do not fuse into one run-on string.
_BLOCK_TAGS = frozenset(
    ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6")
)

# Content of these elements is machine noise, never article prose.
_DROP_TAGS = frozenset(("script", "style", "title"))


class _TextExtractor(HTMLParser):
    """Collect text, inserting breaks at block boundaries, skipping script/style."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in _DROP_TAGS:
            # Break here too: dropping a <script> between two words must not
            # fuse them into one token.
            self.parts.append("\n")
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _DROP_TAGS and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data):
        if not self._skip_depth:
            self.parts.append(data)


_SPACE = re.compile(r"\s+")
#: Where an encyclopedia article stops being an article.
_BACK_MATTER = frozenset(("references", "external_links"))
#: Notices, captions and edit links: on the page, but not the article's words.
_NOT_PROSE_CLASSES = frozenset(("hatnote", "shortdescription", "mw-editsection", "thumb",
                                "thumbcaption"))


class _ArticleReader(HTMLParser):
    """One pass over a page: its title, the text for the model, the prose for a person.

    * ``text`` leaves out scripts, footnote markers ("[12]" would look like a
      citation of source 12) and everything from the reference list on, which
      repeats the topic's words and attracts any passage search.
    * ``prose`` also leaves out the heading, tables, captions and notices.  The
      model keeps those: the figure it needs often stands only in the info box.

    A parser and not a set of patterns, so a broken page costs no more time than
    a whole one.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.text: list[str] = []
        self.prose: list[str] = []
        self._seen = 0
        self._ended = False
        self._drop: list | None = None        # [tag, depth]: skipped in both
        self._hide: list | None = None        # [tag, depth]: skipped in the prose

    def _break(self) -> None:
        self.text.append("\n")
        self.prose.append("\n")

    def handle_starttag(self, tag, attrs):
        if tag in _BLOCK_TAGS and self._drop and self._drop[0] == "sup":
            self._drop = None                 # an unclosed marker ends with its block
        for region in (self._drop, self._hide):
            if region and region[0] == tag:
                region[1] += 1
        if self._drop:
            return
        named = dict(attrs) if attrs else {}
        classes = set((named.get("class") or "").split())
        if tag in _DROP_TAGS or (tag == "sup" and "reference" in classes):
            self._drop = [tag, 1]
            if tag != "sup":
                self._break()
            return
        if tag == "h2" and self._seen > 1000 \
                and (named.get("id") or "").lower() in _BACK_MATTER:
            self._ended = True
        if not self._hide and (tag in ("h1", "h2", "h3", "h4", "h5", "h6", "table", "figcaption")
                               or (tag in ("div", "span", "figure")
                                   and classes & _NOT_PROSE_CLASSES)):
            self._hide = [tag, 1]
            self.prose.append(" ")
        if tag in _BLOCK_TAGS:
            self._break()

    def handle_endtag(self, tag):
        for name in ("_drop", "_hide"):
            region = getattr(self, name)
            if region and region[0] == tag:
                region[1] -= 1
                if region[1] <= 0:
                    setattr(self, name, None)

    def handle_data(self, data):
        if self._drop:
            if self._drop[0] == "title" and not self.title:
                self.title = data
            return
        if self._ended:
            return
        self._seen += len(data)
        self.text.append(data)
        if not self._hide:
            self.prose.append(data)


@dataclass
class Article:
    title: str
    text: str      # for the model
    prose: str     # for a person


def read_article(html_text: str) -> Article:
    """Title, text and prose of a page.  Falls back to the plain text of a broken one."""
    reader = _ArticleReader()
    try:
        reader.feed(html_text)
        reader.close()
    except Exception:
        plain = strip_html(html_text)
        return Article("", plain, plain)
    text = _SPACE.sub(" ", "".join(reader.text)).replace("\ufeff", "").strip()
    prose = _SPACE.sub(" ", "".join(reader.prose)).replace("\ufeff", "").strip()
    return Article(_SPACE.sub(" ", reader.title).strip(), text,
                   prose if len(prose) >= 200 else text)


def strip_html(html_text: str) -> str:
    """Strip tags and collapse whitespace.

    Falls back to a regex strip when HTMLParser chokes: ZIM articles are
    machine-generated and occasionally malformed, and half a source beats no
    source at all.
    """
    if not html_text:
        return ""
    if "<" not in html_text:
        text = html_text
    else:
        parser = _TextExtractor()
        try:
            parser.feed(html_text)
            parser.close()
            text = "".join(parser.parts)
        except Exception:
            text = re.sub(r"<[^>]+>", " ", html_text)
    return re.sub(r"\s+", " ", text).strip()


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
        piece = piece.rsplit(" ", 1)[0].rstrip(" ,;:") + " …"
    return ("… " if start else "") + piece


def smart_truncate(text: str, max_chars: int, keywords: str) -> str:
    """Fit an article into ``max_chars`` while keeping the answer passage.

    Keeps a short lede (a quarter of the budget: enough for "X is a ...") plus
    a window around the passage that holds the question's content words
    together.  Plain head-truncation regularly cut off the sentence that
    actually answers the question.
    """
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text

    words = [w for w in keywords.split() if len(w) > 2]
    pos, share = best_window(text, words, min(400, max_chars // 2))
    if share == 0.0 or pos < max_chars * 3 // 4:
        # Nothing to aim at, or the passage already lives inside the prefix.
        return text[:max_chars].rstrip() + " …"

    head = text[:max_chars // 4]
    win = max_chars - len(head) - 3
    start = _sentence_start(text, pos, win // 5)
    return head + "\n[…] " + text[start:start + win].rstrip() + " …"
