"""What an answer can be checked against without a model: its own sources.

None of this proves an answer right.  It finds the cheap, common signs that it
is not: a citation of something the model was never given, and a number that
appears in no source.  Findings are reported next to the answer; they never
change the exit code.
"""

from __future__ import annotations

import re

from .retrieve import Source, number_to_words
from .textnorm import fold, mentions

_BRACKET_REF = re.compile(r"[\[【]\s*(?:sources?\s*)?(\d{1,3}(?:\s*[,;\u2013-]\s*\d{1,3})*)\s*[\]】]",
                          re.I)
_SOURCE_REF = re.compile(r"\bsources?\s+(\d{1,3})\b", re.I)
_URL = re.compile(r"https?://[^\s<>\"')\]}]+")
_ACCORDING = re.compile(
    r"\b(?:according\s+to|as\s+stated\s+in|as\s+per|source:)\s+(?:the\s+)?"
    r"(?:(?:wikipedia\s+)?(?:article|page|entry)s?\s+(?:on\s+|about\s+|titled\s+)?)?"
    r"([\"“”'‘’«*_]*)([^\n,.;:()\[\]]{2,80})", re.I)
_GENERIC_CITATION = re.compile(
    r"^(?:these|this|those|both|all|each|any|my|our|its|their|his|her|one|provided|given|"
    r"retrieved|above|sources?|articles?|texts?|archives?|excerpts?|passages?|information|"
    r"wikipedia|wiktionary)\b", re.I)


def _base_title(title: str) -> str:
    """``Mercury (planet)`` -> ``Mercury``."""
    return re.sub(r"\s*\([^()]*\)\s*$", "", title)


def cited_numbers(answer_text: str) -> list[int]:
    """Source numbers the answer refers to: ``[1]``, ``[1, 2]``, ``[1-3]``, ``Source 3``.

    ``[0, 1]`` is an interval, not a citation: sources are numbered from 1.
    """
    out: list[int] = []
    for match in _BRACKET_REF.finditer(answer_text):
        numbers: list[int] = []
        for low, high in re.findall(r"(\d+)(?:\s*[-\u2013]\s*(\d+))?", match.group(1)):
            first, last = int(low), int(high or low)
            numbers += range(first, last + 1) if first <= last < first + 20 else [first, last]
        if 0 not in numbers:
            out += numbers
    out += [int(m.group(1)) for m in _SOURCE_REF.finditer(answer_text)]
    return list(dict.fromkeys(out))


def citation_problems(answer_text: str, sources: list[Source]) -> list[str]:
    """References in the answer to something the model was not given."""
    problems = [f"cites [{n}], but only {len(sources)} source(s) were given"
                for n in cited_numbers(answer_text) if not 1 <= n <= len(sources)]

    known = {s.url.rstrip("/") for s in sources}
    everything = " ".join([fold(" ".join(s.title for s in sources)),
                           *(fold(s.text) for s in sources)])
    for match in _URL.finditer(answer_text):
        url = match.group(0).rstrip(".,;:").rstrip("/")
        if url not in known and not any(url in s.text for s in sources):
            problems.append(f"links to {url}, which is not one of the sources")

    for match in _ACCORDING.finditer(answer_text):
        name = match.group(2).strip(" \"“”'‘’«»*_")
        if not name or _GENERIC_CITATION.match(name):
            continue
        if not match.group(1) and not name[0].isupper():
            continue
        # The name ends somewhere in the captured words; its first two are
        # enough to tell whether it appears in anything the model was given.
        # A name that begins with a source's title ("Tokyo the population is",
        # "Tokyo's article") is that source.
        if any(fold(t) and f"{fold(name)} ".startswith(f"{fold(t)} ")
               for src in sources for t in (src.title, _base_title(src.title))):
            continue
        words = fold(name).split()
        lead = " ".join(words[:2])
        if lead and not mentions(everything, lead):
            problems.append(f"cites {name!r}, which is not one of the sources")
    return list(dict.fromkeys(problems))


# ------------------------------------------------------------------- numbers

# Thousands groups follow one to three digits: "In 2019 350 people" is two numbers.
_NUMBER = re.compile(r"(?<!\d)\d{1,3}(?:[.,\u00a0\u202f' ]\d{3})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)?")
_SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
_SCALE_AFTER = re.compile(r"\s*(thousand|million|billion|trillion)\b", re.I)
_MONTHS = ("january february march april may june july august september october november "
           "december").split()
_RANGE = re.compile(r"\b(\d{2})(\d{2})\s*[-–/]\s*(\d{2})\b")


def _value(token: str) -> float:
    """What a written number means.

    Groups of three are thousands ("12,000", "13.960.000"), so "12,000" is
    never taken for the 12 of a source; any other last group is a fraction.
    """
    digits = re.sub(r"\D", "", token)
    if len(digits) > 300:
        return float("inf")             # past what a float holds; not a real figure
    groups = re.split(r"\D", token)
    if len(groups) == 1 or (groups[0] != "0" and all(len(g) == 3 for g in groups[1:])):
        return float(digits)
    return float("".join(groups[:-1]) + "." + groups[-1])


def _numbers(text: str) -> list[tuple[str, float]]:
    out = []
    for match in _NUMBER.finditer(text):
        value = _value(match.group(0))
        scale = _SCALE_AFTER.match(text, match.end())
        if scale:
            if re.fullmatch(r"\d+\.\d+", match.group(0)):       # "1.412 billion"
                value = float(match.group(0))
            value = round(value * _SCALE[scale.group(1).lower()], 6)
        out.append((match.group(0), value))
    return out


_UNITS = {number_to_words(n): n for n in range(20)} | \
         {number_to_words(n): n for n in range(20, 100, 10)}
_ORDINALS = {word: n for n, word in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
    "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth "
    "twentieth".split(), 1)}


def _word_numbers(folded: str) -> set[float]:
    """Numbers written as words: "two million", "one hundred and five", "third"."""
    out: set[float] = set()
    total = current = 0.0
    open_run = False
    previous = ""
    for word in [*folded.split(), ""]:
        # "5 million" is five million, not a million of its own.
        counts = open_run or previous in ("a", "an")
        previous = word
        if word in _UNITS:
            current += _UNITS[word]
            out.add(float(_UNITS[word]))
            open_run = True
        elif word == "hundred" and counts:
            current = (current or 1) * 100
            open_run = True
        elif word in _SCALE and counts:
            total += (current or 1) * _SCALE[word]
            current, open_run = 0.0, True
        elif word == "and" and open_run:
            continue
        else:
            if open_run:
                out.add(total + current)
            if word in _ORDINALS:
                out.add(float(_ORDINALS[word]))
            total, current, open_run = 0.0, 0.0, False
    return out


def _drop_list_numbers(text: str) -> str:
    """Remove "1. ... 2. ..." numbering; a lone "45." is a number, not a list."""
    pattern = r"(?m)^\s*(\d{1,2})[.)]\s"
    listed = {int(n) for n in re.findall(pattern, text)}
    if not {1, 2} <= listed:
        return text
    return re.sub(pattern, " ", text)


def unsupported_numbers(answer_text: str, question: str, sources: list[Source]) -> list[str]:
    """Numbers in the answer that no source (nor the question) contains.

    A converted, rounded or computed number is listed too: it is not in the
    sources, and the reader should know that.
    """
    text = _URL.sub(" ", answer_text)
    text = _SOURCE_REF.sub(" ", _BRACKET_REF.sub(
        lambda m: " " if cited_numbers(m.group(0)) else m.group(0), text))
    text = _drop_list_numbers(text)
    given = " \n ".join([question, *(f"{s.title} \n {s.text} \n {s.archive_date or ''}"
                                     for s in sources)])
    known = {value for _, value in _numbers(given)}
    for match in _RANGE.finditer(given):                          # "1914–18"
        known.add(float(match.group(1) + match.group(3)))
    for match in re.finditer(r"\b\d{1,4}(?:[./]\d{1,4}){2,}\b", given):   # 31.12.1999, 3.11.2
        known |= {float(n) for n in re.findall(r"\d+", match.group(0))}
    folded = fold(given)
    known |= _word_numbers(folded)
    known |= {float(i) for i, name in enumerate(_MONTHS, 1) if mentions(folded, name)}
    # A single digit is usually a count of what was listed, not a copied figure.
    return list(dict.fromkeys(token for token, value in _numbers(text)
                              if value not in known and len(token) > 1))
