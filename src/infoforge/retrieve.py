"""Retrieval: question → ranked, fetched, truncated source articles.

Three proven ideas ported from localwiki.py, plus one new one.

Ported:
  * **keyword reduction** — kiwix's Xapian search ANDs every term in
    ``pattern``, so a natural-language question returns nothing.  Strip
    stopwords and weak verbs and a lone distinctive word does the work.
  * **title phrases + /suggest** — /suggest is a title prefix index, so the
    most title-like phrase in the question resolves straight to the article
    ("Flappy Bird", "Emu War", "Nineteen Eighty-Four") when full-text AND
    matching fails.
  * **progressive fallback** — retry with the 2-3 most distinctive keywords
    when the full pattern is too narrow.

New in v2:
  * **lexical rerank with junk demotion**.  v1 trusted kiwix's own ordering
    and took the first N, which let noise like a company page that happens to
    share one keyword outrank the article whose *title* matches the question.
    Now every candidate is scored on title overlap (weighted 3x), snippet
    overlap, exact-phrase and suggest bonuses, minus penalties for
    disambiguation pages, "List of ...", "Category:" and bare-year titles.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain, combinations

import requests

from .config import Config
from .extract import (
    article_prose,
    article_text,
    best_window,
    excerpt,
    page_title,
    smart_truncate,
    stem,
)
from .kiwix import (
    Hit,
    SearchFailedError,
    books,
    content_url,
    fetch_page,
    lookup_titles,
    search,
    split_content_path,
    suggest,
    url_root,
)
from .logging_ import warn
from .textnorm import unspaced

# Stopwords + question words.  kiwix ANDs every term, so "What is the capital
# of X and when was it founded?" matches almost nothing until these go.
_STOPWORDS = frozenset("""
a about again all almost also am an and any are as at be been being both but
by can could did didi do does doing done each for from had has have having he
her hers him his how i if in into is it its just may me might more most much
must my no nor not of off on once only or other our ours out over own same she
should so some such than that the their theirs them then there these they this
those through to too under until up upon very was we were what when where
which while who whom why will with would you your yours
""".split())

# Weak / question verbs.  They add nothing to a title lookup but AND with the
# real content words: "Who created Flappy Bird and why did he remove it?" must
# reduce to "Flappy Bird", not to five terms that co-occur nowhere.
_WEAK_VERBS = frozenset("""
became become being called came cause caused causes create created creates
did happen happened happening happens known made make makes named novel
released remove removed removes removing say says said tell tells told went
won win wins wrote write writes written
""".split())

# Letters and digits of any script ("Galápagos", "Zürich", "東京"), not
# underscores; an ASCII-only class split "Galápagos" into "Gal" + "pagos".
# "&", "++" and "#" belong to the word: "AT&T", "C++" and "C#" are not "T" and "C".
_TOKEN_RE = re.compile(r"[^\W_]+(?:['&-][^\W_]+)*(?:\+\+|#(?!\w))?")
#: "What's", "they're", "doesn't": the stopword a contraction starts with.
_CONTRACTION_RE = re.compile(r"(?:n't|'(?:s|re|ll|ve|d|m))$", re.I)
_TITLE_WORD_RE = re.compile(r"(?:[^\W_]|')+")

# Number-to-words, read year-style, because Wikipedia titles novels and events
# in words: "1984" has to become "Nineteen Eighty Four" for /suggest to find
# "Nineteen Eighty-Four".
_NUM_WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_NUM_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
             "eighty", "ninety")

MAX_TITLE_PHRASES = 16
MAX_SUGGEST_HITS = 5

# Verbs that questions are asked with.  They stay in the full-text query and in
# the passage search (they locate the answer) but they are not what the question
# is *about*: "Who invented the telephone?" is about the telephone, and an
# article titled "Invented" is not a source for it.
_QUESTION_VERBS = frozenset("""
born build built buried come compose composed composes develop developed develops
did die died dies differ directed discover discovered discovers does eat eats end
ended ends explain explained fall falls fell fight find fly flies form formed forms
found founded founder get give grow happen have invent invented invents kill killed
lead leave live lived lives look mean meaning means move need paint painted paints
play played plays run runs signed sink sinks sank speak spoken start started starts
use used uses work worked works
""".split())

# Verbs so general that a passage holding one says nothing ("how do vaccines
# work" is not answered by "Work Groups").
_EMPTY_VERBS = frozenset("do does get have look mean means use used uses work works".split())

# "how many moons", "how tall is": the measure asked for, not the subject.
_HOW_MEASURE = frozenset("""
big cold deep far fast heavy high hot large long many much often old small strong
tall wide
""".split())

# Words that sit inside titles: "Speed of light", "Pride and Prejudice".
_TITLE_LINKS = frozenset("a an and at by for in of on the to".split())
MAX_SPAN_WORDS = 6

# Bounds on work, whatever the length of the question.  A pasted text of 1,500
# words used to be cut into every sub-phrase it has (a million strings, gigabytes
# of memory) before the list was shortened to MAX_TITLE_PHRASES.
MAX_PHRASE_WORDS = 8     # longest sub-phrase tried as a title
MAX_QUERY_WORDS = 32     # words sent to the full-text search and looked for in a text


@dataclass
class Source:
    """One grounded source handed to the LLM."""

    title: str
    url: str
    text: str
    score: float = 0.0
    excerpt: str = ""      # the passage closest to the question
    archive: str = ""                  # display name of the archive it came from
    archive_date: str | None = None    # the day that archive is a snapshot of
    truncated: bool = False            # ``text`` is only part of the article


class Sources(list):
    """The sources found, plus ``errors``: the lookups that failed on the way.

    With errors, better articles may exist, so "the articles do not say" is not
    something the library has established.
    """

    def __init__(self, items=(), errors=()):
        super().__init__(items)
        self.errors = list(errors)


# ------------------------------------------------------------------ keywords

def keyword_query(question: str) -> str:
    """Reduce a question to bare content words (original order preserved).

    Falls back to the raw question when stripping would leave nothing — a
    question made entirely of stopwords still deserves an attempt.
    """
    keywords = [_CONTRACTION_RE.sub("", t) for t in _tokens(question) if not _is_filler(t)]
    # The first of many words: a pasted text says what it is about at the start,
    # and the search joins every word with AND.
    if keywords:
        return " ".join(keywords[:MAX_QUERY_WORDS])
    raw = question.strip().rstrip("?!. ") or question.strip()     # not the word "novel?"
    words = raw[:200].split()
    if len(raw) > 200:
        words = words[:-1] or words          # the last one was cut
    # "to be or not to be" is a title; "of the of the of the ..." is only work.
    return raw[:200] if len(words) <= MAX_PHRASE_WORDS else \
        " ".join(list(dict.fromkeys(w.lower() for w in words))[:MAX_PHRASE_WORDS])


def _only_stopwords(phrase: str) -> bool:
    """"of the", "to be or not to be"; not "novel" or "C", which are also subjects."""
    return all({low, _CONTRACTION_RE.sub("", low)} & _STOPWORDS or low.endswith("n't")
               for low in map(str.lower, _tokens(phrase)))


def _tokens(question: str) -> list[str]:
    return _TOKEN_RE.findall(question.replace("\u2019", "'"))


def _is_filler(token: str) -> bool:
    """A word that would only narrow the search: a stopword, also when contracted.

    "What's the tallest tower?" used to require the word "What's" and so found
    nothing, where "What is" found the article.
    """
    low = token.lower()
    return low.endswith("n't") or any(w in _STOPWORDS or w in _WEAK_VERBS
                                      for w in (low, _CONTRACTION_RE.sub("", low)))


def _is_subject(tokens: list[str], i: int) -> bool:
    """Is token ``i`` what the question is about (not a question verb or measure)?"""
    low = tokens[i].lower()
    if _is_filler(tokens[i]):
        return False
    if i > 0 and tokens[i][:1].isupper():
        return True   # capitalised inside the question: part of a name
    if i > 0 and low in _HOW_MEASURE and tokens[i - 1].lower() == "how":
        return False
    if i > 0 and low == "year" and tokens[i - 1].lower() in ("what", "which"):
        return False
    return low not in _QUESTION_VERBS


def subject_words(question: str) -> list[str]:
    """The words a question is about, or all its keywords when none stand out."""
    tokens = _tokens(question)
    words = [_CONTRACTION_RE.sub("", t) for i, t in enumerate(tokens) if _is_subject(tokens, i)]
    return words or keyword_query(question).split()


def number_to_words(n: int) -> str:
    """Integer to words, reading 4-digit numbers as years.

    1984 -> "nineteen eighty four" (how Wikipedia titles it), not
    "one thousand nine hundred eighty four".
    """
    if n < 0 or n > 9999:
        return ""
    if 1000 <= n <= 9999:
        hi, lo = divmod(n, 100)
        hi_words = number_to_words(hi)
        lo_words = number_to_words(lo) if lo else ""
        return hi_words + (" " + lo_words if lo_words else "")
    if n < 20:
        return _NUM_WORDS[n]
    if n < 100:
        tens, ones = divmod(n, 10)
        return _NUM_TENS[tens] + (" " + _NUM_WORDS[ones] if ones else "")
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        out = _NUM_WORDS[hundreds] + " hundred"
        return out + (" " + number_to_words(rest) if rest else "")
    return ""


def title_phrases(question: str, keywords: str) -> list[str]:
    """Ordered candidate *title* phrases for /suggest, most specific first.

    1. capitalized runs of >=2 words from the question ("the Solar System" ->
       "Solar System"); single-word runs are too noisy to be worth an HTTP call
       and full-text handles lone distinctive words well.
    2. spelled-out numbers ("1984" -> "Nineteen Eighty Four").
    3. spans of the question as written, small words included ("speed of light",
       "Great Wall of China"): that is how titles are spelled.
    4. contiguous sub-phrases of the keyword query, longest first; a question
       verb is never a title on its own.
    """
    tokens = _tokens(question)
    lows = [t.lower() for t in tokens]
    phrases: list[str] = []

    run: list[str] = []
    for tok, low in zip(tokens, lows):
        if not _is_filler(tok) and tok[:1].isupper():
            run.append(tok)
        else:
            if len(run) >= 2:
                phrases.append(" ".join(run))
            run = []
    if len(run) >= 2:
        phrases.append(" ".join(run))

    # Each group is a generator and the loop at the end stops at
    # MAX_TITLE_PHRASES, so nothing is built that is not looked at.
    for tok in tokens:
        if tok.endswith("'s") and tok[:1].isupper() and not _is_filler(tok):
            phrases.append(tok)          # "McDonald's" is a title
        # 2001 to 2009 are not read "twenty one": that is another article.
        if tok.isascii() and tok.isdigit() and not 2000 <= int(tok) <= 2009:
            words = number_to_words(int(tok))
            if " " in words:
                phrases.append(" ".join(w.capitalize() for w in words.split()))

    subject = [_is_subject(tokens, i) for i in range(len(tokens))]

    def spans() -> Iterator[str]:
        for length in range(min(MAX_SPAN_WORDS, len(tokens)) - 1, 1, -1):
            for i in range(len(tokens) - length):
                j = i + length
                inner = lows[i + 1:j]
                if (subject[i] and subject[j] and any(w in _TITLE_LINKS for w in inner)
                        and all(subject[k] or lows[k] in _TITLE_LINKS
                                for k in range(i + 1, j))):
                    yield " ".join(tokens[i:j + 1])

    kw = _tokens(keywords)
    bare = _only_stopwords(keywords)     # else "What is" only takes the place of "novel"
    lone_verbs = {t.lower() for t, ok in zip(tokens, subject) if not ok}
    if all(w.lower() in lone_verbs for w in kw):
        lone_verbs = set()   # nothing but verbs: better a guess than no lookup
    # Without the question mark of a question that was kept as it is ("novel?").
    whole = keywords.strip(" ?!.,;:\"'")

    def sub_phrases() -> Iterator[str]:
        if len(kw) <= MAX_PHRASE_WORDS and whole != " ".join(kw):
            yield whole                    # "To be, or not to be"
        for size in range(min(len(kw), MAX_PHRASE_WORDS), 0, -1):
            for i in range(len(kw) - size + 1):
                phrase = " ".join(kw[i:i + size])
                if (size > 1 or kw[i].lower() not in lone_verbs) and (
                        bare or not _only_stopwords(phrase)):
                    yield phrase

    seen: set[str] = set()
    out: list[str] = []
    for phrase in chain(phrases, spans(), sub_phrases()):
        key = phrase.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(phrase)
        if len(out) >= MAX_TITLE_PHRASES:
            break
    return out


# ------------------------------------------------------------------- ranking

# Titles that are almost never the answer to a factual question.  Each costs
# the hit points rather than dropping it, so a penalised page can still win
# when nothing better exists.
_PENALTIES: tuple[tuple[re.Pattern[str], float, str], ...] = (
    (re.compile(r"\(disambiguation\)\s*$", re.I), 9.0, "disambiguation"),
    (re.compile(r"^\s*list of\b", re.I), 5.0, "list"),
    (re.compile(r"^\s*(category|template|portal|help|wikipedia|module|draft):", re.I),
     8.0, "namespace"),
    (re.compile(r"^\s*\d{3,4}(\s*(BC|AD|BCE|CE))?\s*$", re.I), 6.0, "year-only"),
    (re.compile(r"^\s*index of\b", re.I), 5.0, "index"),
    (re.compile(r"^\s*outline of\b", re.I), 3.0, "outline"),
)

# Body marker for a disambiguation page that is not titled as one.
_DISAMBIG_BODY = re.compile(r"\bmay (?:also )?refer to\b", re.I)

_SCORE_TITLE_TERM = 3.0     # a question keyword present in the title
_SCORE_SNIPPET_TERM = 1.0   # ... present in the search snippet
_SCORE_EXACT_PHRASE = 6.0   # the title *is* a title-phrase from the question
_SCORE_PHRASE_IN_TITLE = 2.5  # a title-phrase appears inside the title
_SCORE_SUGGEST = 7.0        # /suggest resolved this title exactly
_SCORE_PASSAGE = 8.0        # the question's words stand together in the text
_COST_EXTRA_WORD = 0.7      # a title word the question does not mention
_MAX_EXTRA_WORDS = 5


def _terms(keywords: str) -> list[str]:
    """Scoring terms: content words of length > 2, deduped, lowercased."""
    seen: set[str] = set()
    out: list[str] = []
    for word in keywords.split():
        low = word.lower()
        if (len(low) > 2 or unspaced(low) or not low.isalpha()) and low not in seen:
            seen.add(low)
            out.append(low)
    return out


def _coverage(phrase: str, terms: list[str]) -> float:
    """The share of the question's subject that ``phrase`` names, 0.0 to 1.0."""
    if not terms:
        return 1.0
    stems = {stem(w) for w in _TITLE_WORD_RE.findall(phrase.lower())}
    return sum(1 for t in terms if stem(t) in stems) / len(terms)


def score_hit(hit: Hit, keywords: str, phrases: list[str],
              subject: list[str] | None = None) -> float:
    """Lexical relevance score for one candidate (higher is better).

    A title is worth as much as the part of the question it names: for "What is
    the speed of light?" the article "Speed of light" earns the whole exact-title
    bonus and "Light" half of it.
    """
    subject = _terms(" ".join(subject)) if subject is not None else _terms(keywords)
    title_low = hit.title.lower()
    snippet_low = hit.snippet.lower()
    title_words = set(_TITLE_WORD_RE.findall(title_low))
    title_stems = {stem(w) for w in title_words}

    score = 0.0
    for term in _terms(keywords):
        weight = 1.0 if term in subject else 0.4
        if term in title_words or stem(term) in title_stems:
            score += _SCORE_TITLE_TERM * weight
        elif term in title_low:
            # substring-only match (compounds) is worth less
            score += _SCORE_TITLE_TERM / 2 * weight
        if snippet_low and term in snippet_low:
            score += _SCORE_SNIPPET_TERM * weight

    for phrase in phrases:
        low = phrase.lower()
        if not low:
            continue
        if title_low == low:
            score += _SCORE_EXACT_PHRASE * (0.3 + 0.7 * _coverage(phrase, subject))
            break
        if f" {low} " in f" {title_low} ":
            score += _SCORE_PHRASE_IN_TITLE
            break

    if hit.from_suggest:
        matched = hit.phrase or hit.title
        numeric = any(ch.isdigit() for ch in " ".join(subject))
        coverage = 1.0 if numeric and not _coverage(matched, subject) \
            else _coverage(matched, subject)
        score += _SCORE_SUGGEST * (0.2 + 0.8 * coverage)
    else:
        known = {stem(w) for w in _TITLE_WORD_RE.findall(keywords.lower())}
        extra = [w for w in title_words
                 if w not in _STOPWORDS and stem(w) not in known]
        score -= _COST_EXTRA_WORD * min(len(extra), _MAX_EXTRA_WORDS)

    for pattern, cost, _label in _PENALTIES:
        if pattern.search(hit.title):
            score -= cost

    return score


def rank_hits(hits: list[Hit], keywords: str, phrases: list[str],
              limit: int, subject: list[str] | None = None) -> list[Hit]:
    """Score, dedupe by content path and take the best ``limit`` hits.

    The sort is stable on the incoming order, so kiwix's own relevance
    ordering survives as the tiebreaker between equally-scoring hits.
    """
    # The title is part of the identity: "Iron Maiden" and "Iron maiden" are two
    # articles whose addresses differ only in capitals.
    deduped: dict[tuple[str, str], Hit] = {}
    for hit in hits:
        identity = (hit.key.lower(), hit.title)
        existing = deduped.get(identity)
        if existing is None:
            deduped[identity] = hit
        elif hit.from_suggest and not existing.from_suggest:
            # Same article reached two ways: keep the suggest provenance (it
            # is the stronger signal) but keep any snippet we already have.
            existing.from_suggest = True
            existing.phrase = hit.phrase
            if not existing.snippet:
                existing.snippet = hit.snippet

    ordered = list(deduped.values())
    for hit in ordered:
        hit.score = score_hit(hit, keywords, phrases, subject)
    ordered.sort(key=lambda h: -h.score)
    return ordered[:limit]


# ----------------------------------------------------------------- the search

def gather_hits(cfg: Config, question: str,
                session: requests.Session | None = None,
                errors: list[str] | None = None) -> list[Hit]:
    """Every candidate from every enabled ZIM, unranked.

    Lookups that *failed* add their reason to ``errors``; an empty result with
    no errors means the library was searched and has nothing.
    """
    errors = errors if errors is not None else []
    keywords = keyword_query(question)
    phrases = title_phrases(question, keywords)
    hits: list[Hit] = []

    for zim in cfg.enabled_zims:
        book = zim.books_name

        # 1. exact-title lookups first.  The title index is asked for what those
        #    miss, but not for fillers ("of the"), which match a good part of all
        #    titles, and not beyond its share of the time: a question made of
        #    such words used to keep kiwix-serve busy until the limit.
        found = 0
        late = False
        suggest_until = time.monotonic() + cfg.kiwix_timeout_s / 3
        for phrase in phrases:
            named = lookup_titles(cfg, book, phrase, session=session, errors=errors)
            if not named and not _only_stopwords(phrase):
                if time.monotonic() > suggest_until:
                    if not late:
                        errors.append("title lookup: out of time")
                    late = True
                    continue         # an exact title still costs next to nothing
                guess = suggest(cfg, book, phrase, session=session, errors=errors)
                named = [guess] if guess else []
            for hit in named:
                hit.phrase = phrase
                hits.append(hit)
            if named:
                found += 1
                if found >= MAX_SUGGEST_HITS:
                    break

        if found and _only_stopwords(keywords):
            continue        # "The Who": the title is the answer, the words are everywhere

        # 2. full-text over the reduced keyword query.
        failed = len(errors)
        pool = search(cfg, book, keywords, cfg.search_pool, session=session, errors=errors)
        if len(errors) > failed:
            hits.extend(pool)
            continue        # it failed or took too long: more of the same would too

        # 3. progressive fallback: too few hits usually means the AND was too
        #    narrow, so retry with the 2-3 most distinctive keywords
        #    (capitalized and long beats short and generic).
        if len(pool) < 2:
            ranked_words = sorted(
                subject_words(question), key=lambda w: (w[:1].isupper(), len(w)),
                reverse=True
            )
            tight = " ".join(ranked_words[:3])
            if {w.lower() for w in tight.split()} != {w.lower() for w in keywords.split()}:
                pool = search(cfg, book, tight, cfg.search_pool, session=session,
                              errors=errors) or pool

            # 4. still nothing: any two of the three.  "company bankrupt 2001"
            #    misses "In 2001 Enron went bankrupt".
            words = ranked_words[:3]
            for pair in combinations(words, 2) if not pool and len(words) == 3 else ():
                pool += search(cfg, book, " ".join(pair), cfg.search_pool, session=session,
                               errors=errors)

        hits.extend(pool)

    return hits


def _explain_nothing(cfg: Config, hits: list[Hit], errors: list[str],
                     session: requests.Session | None) -> None:
    """Raise unless "nothing found" is a fact about the library.

    Every one of these used to come back as "no sources found", which callers
    are told to report as a real answer.
    """
    if errors:
        raise SearchFailedError(
            "the offline library could not be searched properly: "
            + "; ".join(dict.fromkeys(errors))
            + "\n  This says nothing about whether it covers the topic. "
              "Run `infoforge doctor`.")
    if hits:
        raise SearchFailedError(
            f"{len(hits)} article(s) matched but none could be opened, so there is "
            "nothing to read from.\n  Run `infoforge doctor`.")
    if not cfg.enabled_zims:
        raise SearchFailedError("no archive is enabled in the config's zims: list",
                                code="kiwix_no_zims")
    served = {b.name: b for b in books(cfg, session=session) or []}
    if not served:
        return   # an older or proxied kiwix-serve without a catalog: cannot tell
    for zim in cfg.enabled_zims:
        book = served.get(zim.books_name)
        if book is None:
            raise SearchFailedError(
                f"kiwix-serve is not serving {zim.file}\n"
                "  Run `infoforge serve recreate`, then `infoforge doctor`.")
        if book.articles == 0:
            raise SearchFailedError(f"the archive {zim.file} holds no articles")
        if book.fulltext is False:
            raise SearchFailedError(
                f"the archive {zim.file} has no full-text index, so only exact "
                "article titles can be found in it")


def retrieve(cfg: Config, question: str, max_articles: int | None = None,
             session: requests.Session | None = None) -> list[Source]:
    """Full retrieval: search, rank, fetch, rerank on the text, truncate.

    The best titles are opened, not just listed: an article in which the
    question's words stand together in one passage beats one that only shares a
    title word.  Redirects are resolved, so one article never fills two places
    and every source carries its real title.

    An empty list means the library was searched and has nothing; a library
    that could not be searched raises :class:`~infoforge.kiwix.SearchFailedError`.
    """
    want = max_articles or cfg.max_articles
    keywords = keyword_query(question)
    phrases = title_phrases(question, keywords)
    subject = subject_words(question)
    errors: list[str] = []

    hits = gather_hits(cfg, question, session=session, errors=errors)
    ranked = rank_hits(hits, keywords, phrases, max(want * 2, want + 4), subject)
    aim = " ".join(w for w in keywords.split() if w.lower() not in _EMPTY_VERBS) or keywords

    opened: list[tuple[float, int, Hit, str, str]] = []
    stubs: list[tuple[float, int, Hit, str, str]] = []
    seen: dict[str, int] = {}
    for index, hit in enumerate(ranked):
        page = fetch_page(cfg, hit.url, session=session, errors=errors)
        if page is None:
            continue
        text = article_text(page.html)
        if not text:
            continue
        real = Hit(url=page.url.removeprefix(url_root(cfg)), title=hit.title)
        if real.key != hit.key or hit.from_suggest:
            real.title = page_title(page.html) or hit.title
        if real.key in seen:
            continue
        seen[real.key] = index
        _, share = best_window(text, aim.split(), 400)
        row = (hit.score + _SCORE_PASSAGE * share, index, real, text, page.html)
        # A disambiguation page ("X may refer to ...") grounds nothing: used
        # only when there is no real article at all.
        (stubs if _DISAMBIG_BODY.search(text[:400]) else opened).append(row)

    if not opened and not stubs:
        _explain_nothing(cfg, hits, errors, session)
        return []
    if errors:
        warn("part of the search failed, so better articles may be missing: "
             + "; ".join(dict.fromkeys(errors)))
    served = {b.name: b.date for b in books(cfg, session=session) or []}
    names = {z.books_name: z.name for z in cfg.enabled_zims}

    def origin(hit: Hit) -> dict:
        book = split_content_path(hit.url, url_root(cfg))[0] or ""
        return {"archive": names.get(book, book), "archive_date": served.get(book) or None}
    best = sorted(opened, key=lambda r: (-r[0], r[1])) or stubs[:1]
    return Sources((
        Source(
            title=hit.title,
            url=content_url(cfg, hit.url),
            text=smart_truncate(text, cfg.max_chars, aim),
            score=round(score, 2),
            excerpt=excerpt(article_prose(markup), aim),
            truncated=len(text) > cfg.max_chars,
            **origin(hit),
        )
        for score, _, hit, text, markup in best[:want]
    ), dict.fromkeys(errors))
