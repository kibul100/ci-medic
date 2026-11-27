"""Word statistics."""

from collections import Counter


def top_word(text, n=3):
    """Return the n most common words as (word, count) pairs."""
    words = [w.strip(".,!?;:\"'()[]").lower() for w in text.split()]
    return Counter(w for w in words if w).most_common(n)
