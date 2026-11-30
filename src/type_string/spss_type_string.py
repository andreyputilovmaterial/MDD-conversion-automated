"""Wording for the ``Type`` column of the ``spss_read_vars`` output CSV.

This module is the **single place** to change how the ``Type`` column is
worded. ``spss_read_vars`` calls :func:`type_string` once per variable; it does
not know anything about SPSS formats itself.

It is a pure module: no CLI, no CSV, no third-party imports. The function takes
plain values and returns a plain string, so it is trivially unit-testable and
can be reused anywhere.
"""

import re

# ---------------------------------------------------------------------------
# SPSS variable types are encoded in a "print/write format" string such as
# "F8.2" (numeric), "A10" (string), "DATE11" (date), "DATETIME23.2"
# (timestamp). pyreadstat exposes this in ``meta.original_variable_types``.
#
# A format string starts with a letter code followed by width/decimals. The
# alphabetic prefix is the code; we classify the code into a coarse category,
# then word it through _TYPE_WORDING below.
# ---------------------------------------------------------------------------

# Date/time format codes (all map to the single "date" category by default).
_DATE_CODES = frozenset([
    'DATE', 'ADATE', 'EDATE', 'JDATE', 'SDATE',
    'TIME', 'DATETIME', 'DTIME',
    'WKDAY', 'MONTH', 'MOYR', 'QYR', 'WKYR',
])

# Category -> wording used in the "Type" column.
#
# >>> EDIT HERE to change how the "Type" column is worded. <<<
_TYPE_WORDING = {
    'string': 'text',
    'numeric': 'numeric',
    'date': 'date',
    'unknown': '',
}

# The alphabetic code at the start of a format string, e.g. "A" in "A10",
# "DATETIME" in "DATETIME23.2".
_CODE_RE = re.compile(r'^([A-Za-z]+)')


def type_string(format_spec, measure=None):
    """Return the wording used in the ``Type`` column for one SPSS variable.

    Parameters
    ----------
    format_spec : str | None
        The SPSS print/write format string for the variable, as reported by
        pyreadstat in ``meta.original_variable_types`` (e.g. ``"F8.2"``,
        ``"A10"``, ``"DATE11"``, ``"DATETIME23.2"``). ``None`` or an empty
        string means the format is unknown.
    measure : str | None
        The SPSS measurement level (``"scale"``, ``"nominal"``,
        ``"ordinal"``, ``"unknown"``) from ``meta.variable_measure``. Accepted
        for completeness and reserved for future wording tweaks; the default
        wording is derived from ``format_spec`` only.

    Returns
    -------
    str
        The wording for the variable's ``Type`` column.
    """
    spec = (format_spec or '').strip().upper()
    match = _CODE_RE.match(spec)
    code = match.group(1) if match else ''

    if code == 'A' or code == 'AHEX':
        category = 'string'
    elif code in _DATE_CODES:
        category = 'date'
    elif code:
        category = 'numeric'
    else:
        category = 'unknown'

    return _TYPE_WORDING[category]
