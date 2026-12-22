"""Small text helpers shared by retrieval, citation checks and input validation."""

from __future__ import annotations

import re
import unicodedata

# C0/C1 controls, lone surrogates (an undecodable byte in argv, a broken JSON
# escape) and invisible formatting characters.  ZWNJ/ZWJ (200C/200D) stay: they
# are part of the spelling in Persian and the Indic scripts.
_UNPRINTABLE = re.compile(
    "[\x00-\x1f\x7f-\x9f\ud800-\udfff\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\ufeff"
    "\U000e0000-\U000e007f]")

_WORD = re.compile(r"[^\W_]+")
_LATIN_MARKS = re.compile("[\u0300-\u036f]")
# Scripts written without spaces: a word-boundary match means nothing there.
_UNSPACED = re.compile("[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff"
                       "\uf900-\ufaff\U00020000-\U0003ffff]")


def clean_line(text: str) -> str:
    """One printable line: control characters become spaces, whitespace collapses."""
    return " ".join(_UNPRINTABLE.sub(" ", text).split())


def fold(text: str) -> str:
    """Words of ``text`` for loose comparison: case, accents and punctuation ignored.

    Works for every script.  Only the Latin/Greek/Cyrillic combining marks are
    dropped ("Galapagos" matches "Galápagos"); Japanese voicing marks are not,
    because they change the word.
    """
    text = unicodedata.normalize("NFKD", text.casefold())
    text = unicodedata.normalize("NFKC", _LATIN_MARKS.sub("", text))
    return " ".join(_WORD.findall(text))


def mentions(folded_text: str, folded_phrase: str) -> bool:
    """Whether the phrase occurs as whole words ("iron" is not in "environment")."""
    if not folded_phrase:
        return False
    if _UNSPACED.search(folded_phrase):
        return folded_phrase.replace(" ", "") in folded_text.replace(" ", "")
    return f" {folded_phrase} " in f" {folded_text} "


def unspaced(text: str) -> bool:
    """Whether ``text`` contains a script that is written without spaces."""
    return bool(_UNSPACED.search(text))
