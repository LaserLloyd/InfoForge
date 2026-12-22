"""HTML → plain text, and keyword-aware truncation of an article.

Ported from localwiki.py, where both behaviours were proven against real
Wikipedia ZIM articles.  The interesting one is :func:`smart_truncate`: plain
head-truncation regularly cut off the sentence that actually answers the
question, because the answer often lives deep inside a long article.
"""

from __future__ import annotations

import math
import re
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


#: Footnote markers ("[12]") are not prose, and a model that copies one would
#: look as if it were citing source 12.
_FOOTNOTE_MARK = re.compile(
    r"""<sup\b[^>]*class=["'][^"']*\breference\b[^"']*["'][^>]*>.*?</sup>""", re.S | re.I)
#: Where an encyclopedia article stops being an article.
_BACK_MATTER = re.compile(
    r"""<h2\b[^>]*\bid=["'](?:References|External_links)["']""", re.I)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)


def article_html(html_text: str) -> str:
    """The article part of a page: no footnote markers, no reference list.

    A long reference list repeats the topic's words many times over, so it
    attracts any "best passage" search while answering nothing.
    """
    text = _FOOTNOTE_MARK.sub("", html_text)
    cut = _BACK_MATTER.search(text)
    if cut and cut.start() > 1000:
        text = text[:cut.start()]
    return text


_INNER_TABLE = re.compile(r"<table\b(?:(?!<table\b).)*?</table>", re.S | re.I)
_NOT_PROSE = re.compile(
    r"""<h1\b.*?</h1>|<(div|span|figure)\b[^>]*class=["'][^"']*\b(?:hatnote|shortdescription|"""
    r"""mw-editsection|thumb|thumbcaption)\b[^"']*["'][^>]*>.*?</\1>|<figcaption\b.*?</figcaption>""",
    re.S | re.I)


def prose(html_text: str) -> str:
    """The running text of an article: no info box, tables, captions or notices.

    This is what a person is shown.  The model is given the tables too, because
    the figure it needs often stands only in the info box.
    """
    text = article_html(html_text)
    for _ in range(8):   # tables nest: take the innermost ones away first
        text, n = _INNER_TABLE.subn(" ", text)
        if not n:
            break
    plain = strip_html(_NOT_PROSE.sub(" ", text)).replace("\ufeff", "")
    return plain if len(plain) >= 200 else strip_html(html_text)


def page_title(html_text: str) -> str:
    """The page's own ``<title>`` (the article's real name after a redirect)."""
    match = _TITLE.search(html_text[:20000])
    return strip_html(match.group(1)) if match else ""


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


def best_window(text: str, words: list[str], width: int) -> tuple[int, float]:
    """``(start, share)`` of the ``width``-character window that says most about ``words``.

    A window scores the distinct words it holds, a word counting for more the
    rarer it is in this article (the article's own subject is everywhere, so it
    pinpoints nothing).  ``share`` is the part of the total weight found
    together, 0.0 to 1.0.  The earliest of equally good windows wins.
    """
    words = list(dict.fromkeys(w.lower() for w in words if w))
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
