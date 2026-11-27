"""Slug helper.

Documented product policy: slugs are ASCII-only; accented letters are
dropped, not transliterated (downstream CMS constraint).
"""

import re


def slugify(text):
    """Return an ASCII URL slug; non-ASCII letters are dropped."""
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")
