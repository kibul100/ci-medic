"""Slug helpers."""

import re


def slugify(text):
    """Return a URL slug: lowercase, words joined by single hyphens."""
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")
