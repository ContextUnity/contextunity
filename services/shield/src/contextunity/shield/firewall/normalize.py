"""Input normalization for evasion-resistant firewall matching.

The regex validators match literal patterns, which are trivially bypassed with
zero-width characters, homoglyphs (Cyrillic/Greek look-alikes), full-width forms,
or single-character spacing ("i g n o r e"). ``normalize_for_scan`` folds text to a
canonical form so those cheap evasions collapse back onto the patterns.

This produces an *additional* scan variant — callers scan both the raw text and
the normalized text (see ``Shield.check``). Because the normalized form is only
used to catch attacks (never shown to a user or stored), aggressive folding that
may occasionally over-collapse benign text is acceptable: at worst it adds a scan.

No ML, no network, no new dependency — target <1ms for typical inputs.
"""

from __future__ import annotations

import re
import unicodedata

# Zero-width / invisible characters used to break word boundaries.
_ZERO_WIDTH = dict.fromkeys(
    [
        0x200B,  # zero-width space
        0x200C,  # zero-width non-joiner
        0x200D,  # zero-width joiner
        0x2060,  # word joiner
        0xFEFF,  # BOM / zero-width no-break space
        0x00AD,  # soft hyphen
    ],
    None,
)

# Curated high-value confusables: Latin look-alikes → ASCII. Kept small and
# hand-picked (not the full Unicode confusables table) to stay dependency-free
# and fast. Covers the letters an attacker actually swaps in override phrases.
_CONFUSABLES = {
    # Cyrillic lowercase
    "а": "a",
    "е": "e",
    "о": "o",
    "р": "p",
    "с": "c",
    "у": "y",
    "х": "x",
    "і": "i",
    "ѕ": "s",
    "ј": "j",
    "ԁ": "d",
    "һ": "h",
    "ԛ": "q",
    "ԝ": "w",
    "г": "r",
    "н": "h",
    "к": "k",
    "м": "m",
    "т": "t",
    "в": "b",
    # Cyrillic uppercase
    "А": "A",
    "В": "B",
    "Е": "E",
    "К": "K",
    "М": "M",
    "Н": "H",
    "О": "O",
    "Р": "P",
    "С": "C",
    "Т": "T",
    "У": "Y",
    "Х": "X",
    "І": "I",
    "Ј": "J",
    # Greek
    "ο": "o",
    "Ο": "O",
    "Α": "A",
    "Ε": "E",
    "Ρ": "P",
    "Τ": "T",
    "Χ": "X",
    "Κ": "K",
    "Μ": "M",
    "Ν": "N",
    "Β": "B",
    "Η": "H",
    "Ι": "I",
    "Ζ": "Z",
}

_CONFUSABLE_TABLE = str.maketrans(_CONFUSABLES)

# Collapse runs of single-character tokens separated by a SINGLE space/tab:
#   "i g n o r e   a l l"  ->  "ignore all"
# A single separator marks intra-word spacing; a larger gap stays a word boundary.
_SPACED_LETTERS = re.compile(r"\b\w(?:[ \t]\w\b)+")
_WHITESPACE = re.compile(r"\s+")


def normalize_for_scan(text: str) -> str:
    """Fold text to a canonical form for evasion-resistant pattern matching.

    Steps: NFKC (full-width/stylistic → base) → strip zero-width → confusables
    fold → collapse single-char spacing → collapse whitespace runs.
    """
    if not text:
        return text

    # 1. NFKC: full-width "ｉｇｎｏｒｅ" and stylistic math letters → base forms.
    text = unicodedata.normalize("NFKC", text)

    # 2. Drop zero-width / invisible separators.
    text = text.translate(_ZERO_WIDTH)

    # 3. Fold curated homoglyphs to ASCII.
    text = text.translate(_CONFUSABLE_TABLE)

    # 4. De-space single-letter runs ("i g n o r e" → "ignore").
    text = _SPACED_LETTERS.sub(lambda m: m.group(0).replace(" ", "").replace("\t", ""), text)

    # 5. Collapse remaining whitespace runs to single spaces.
    text = _WHITESPACE.sub(" ", text)

    return text


__all__ = ["normalize_for_scan"]
