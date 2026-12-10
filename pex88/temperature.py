"""Shared numeric validation for extraction request parameters."""


class ParameterError(ValueError):
    pass


def _strict_int(value, name):
    """Parse an integer without accepting booleans or truncating fractions."""
    if isinstance(value, bool):
        raise ParameterError("%s must be an integer" % name)
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text and (text.isdecimal() or
                     (text[0] in "+-" and text[1:].isdecimal())):
            return int(text)
    raise ParameterError("%s must be an integer" % name)


def resolve_temperature(value, default):
    """Use the configured default only when no temperature was supplied."""
    if value is None or value == "":
        value = default
    result = _strict_int(value, "temp")
    if not -40 <= result <= 200:
        raise ParameterError("temp must be -40..200 degC")
    return result


def resolve_threads(value, default):
    """Resolve a positive worker count within the supported safety bound."""
    if value is None or value == "":
        value = default
    result = _strict_int(value, "threads")
    if not 0 < result <= 1024:
        raise ParameterError("threads must be 1..1024")
    return result
