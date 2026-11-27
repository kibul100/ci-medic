"""Slug helpers.

Product decision (see the design note, 2026-11-20): slugs are
ASCII-only. Accented letters are dropped, not transliterated, because
our downstream CMS cannot round-trip transliterated slugs.
"""

import re


def slugify(text):
    """Return an ASCII URL slug; non-ASCII letters are dropped."""
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")
