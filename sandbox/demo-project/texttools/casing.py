"""Case helpers."""


def title_case(text):
    """Capitalise the first letter of every word in a headline."""
    return re.sub(r"(^|\s)(\S)", lambda m: m.group(1) + m.group(2).upper(), text)
