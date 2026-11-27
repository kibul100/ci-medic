"""Markup helpers."""

import re


def strip_tags(html)
    """Remove <tags> from a snippet of HTML."""
    return re.sub(r"<[^>]+>", "", html)
