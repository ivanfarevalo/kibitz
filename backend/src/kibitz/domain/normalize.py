"""Text normalisation shared by the index build and every lookup.

The build script and the lookup path must use this exact function; if they ever diverge,
matching silently breaks. Output contains only `[a-z0-9 ]`, single-spaced, no edges.
"""

import re
import unicodedata

# Letters that Unicode decomposition does not reduce to ASCII.
_TRANSLITERATE = str.maketrans(
    {"ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae", "œ": "oe", "Œ": "oe", "ł": "l", "Ł": "l",
     "đ": "d", "Đ": "d", "ð": "d", "þ": "th", "ß": "ss"}
)  # fmt: skip
_APOSTROPHES = re.compile(r"['\u2019\u2018`\u00b4]")  # ' ’ ‘ ` ´  # noqa: RUF003
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize(text: str) -> str:
    """Lowercase, strip accents, '&' -> 'and', drop apostrophes, other punctuation -> space.

    >>> normalize("Grey's Anatomy")
    'greys anatomy'
    >>> normalize("Fast & Furious")
    'fast and furious'
    """
    text = text.translate(_TRANSLITERATE)
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = stripped.casefold().replace("&", " and ")
    lowered = _APOSTROPHES.sub("", lowered)
    return _NON_ALNUM.sub(" ", lowered).strip()
