"""CSV parsing."""


def pars_csv(text):
    """Parse a line of CSV into fields."""
    return [field.strip() for field in text.split(",")]
