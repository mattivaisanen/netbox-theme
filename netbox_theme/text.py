"""Checks for text that users type or import."""


def is_storable(value):
    """Whether `value` is text the database accepts: no NUL characters or broken Unicode."""
    if not isinstance(value, str) or '\x00' in value:
        return False
    try:
        value.encode()
    except UnicodeEncodeError:
        return False
    return True
