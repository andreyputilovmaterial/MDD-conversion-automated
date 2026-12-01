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

# ---------------------------------------------------------------------------
# Value labels (SPSS "value labels", ``meta.variable_value_labels``) are a dict
# ``{code: label}``, e.g. ``{1: 'Male', 2: 'Female'}``. When a variable has
# them, they are appended to the base wording after this marker, so the ``Type``
# string stays a single whitespace-free "slug" that is both unique per label set
# and human-readable:
#
#     numeric-codes-1=Male,2=Female
#
# The marker never appears inside a base wording, so the codes suffix is easy to
# split off (see :func:`parse_type_string`).
# ---------------------------------------------------------------------------
_CODES_MARKER = '-codes-'

# The codes suffix is whitespace-free *and* lossless: the reserved characters
# (the pair separator, the code/label separator, the escape character and the
# space shorthand) are percent-encoded, and every other whitespace character is
# percent-encoded too. Space maps to ``_`` as a readability shorthand (so
# "Don't know" reads "Don't_know"). Because ``_`` itself is percent-encoded
# (``%5F``), the encoding is one-to-one and can always be decoded back exactly.
_ESCAPES = {
    '%': '%25',
    ',': '%2C',
    '=': '%3D',
    '_': '%5F',
    ' ': '_',
}

_CODES_SEP = ','
_CODE_LABEL_SEP = '='

# A numeric variable whose value labels form a simple yes/no flag — code ``1``
# is defined, and no other code besides ``0`` exists — is given this explicit
# wording instead of the generic ``numeric-codes-...`` slug. This deliberately
# collapses the various flag label texts ("Yes"/"No", "True"/"False", a bare
# "1=Checked", ...) into one stable string, sacrificing the "different labels ->
# different string" uniqueness for these specific flag cases.
_CATFLAG_TYPE = 'numeric-code-catflag'


def _encode_token(text):
    """Encode one code/label so it is whitespace-free and lossless."""
    text = str(text)
    out = []
    for ch in text:
        if ch in _ESCAPES:
            out.append(_ESCAPES[ch])
        elif ch.isspace():
            out.append('%%%02X' % ord(ch))
        else:
            out.append(ch)
    return ''.join(out)


def _decode_token(text):
    """Reverse :func:`_encode_token`."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '%' and i + 2 < n:
            hex2 = text[i + 1:i + 3]
            try:
                out.append(chr(int(hex2, 16)))
                i += 3
                continue
            except ValueError:
                pass
        out.append(' ' if ch == '_' else ch)
        i += 1
    return ''.join(out)


def _format_code(code):
    """Canonicalise a numeric code so ``1`` and ``1.0`` serialize the same."""
    if isinstance(code, float) and code.is_integer():
        return int(code)
    return code


def _is_numeric_code(code):
    return isinstance(code, (int, float)) and not isinstance(code, bool)


def _encode_code(code):
    code = _format_code(code)
    if _is_numeric_code(code):
        # Digits/sign/dot/exponent only: no reserved characters to escape.
        return str(code)
    return _encode_token(code)


def _decode_code(code_s):
    s = _decode_token(code_s)
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


def _sort_key(code):
    code = _format_code(code)
    if _is_numeric_code(code):
        return (0, code)
    return (1, str(code))


def _serialize_value_labels(value_labels):
    items = sorted(value_labels.items(), key=lambda kv: _sort_key(kv[0]))
    return _CODES_SEP.join(
        '%s%s%s' % (_encode_code(code), _CODE_LABEL_SEP, _encode_token(label))
        for code, label in items
    )


def _is_catflag(value_labels):
    """True when the codes mark a simple categorical flag.

    The variable has value labels, every code is numeric, code ``1`` is present,
    and no other code exists besides ``0``. System-missing is not a defined
    value label, so the "code ``1`` only" case is exactly the ``1/sysmissing``
    flag; ``{0: ..., 1: ...}`` is the ``1/0`` flag.
    """
    codes = []
    for code in value_labels:
        code = _format_code(code)
        if not _is_numeric_code(code):
            return False
        codes.append(code)
    return 1 in codes and all(c in (0, 1) for c in codes)


def type_string(format_spec, measure=None, value_labels=None):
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
    value_labels : dict | None
        The SPSS value labels for the variable, as reported by pyreadstat in
        ``meta.variable_value_labels``: a mapping ``{code: label}`` (numeric
        codes for numeric variables, string codes for string variables). When
        non-empty, the labels are appended to the base wording as a
        whitespace-free, lossless "slug" so that different label sets produce
        different ``Type`` strings (e.g. ``numeric-codes-1=Male,2=Female``).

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

    wording = _TYPE_WORDING[category]
    if value_labels:
        if category == 'numeric' and _is_catflag(value_labels):
            wording = _CATFLAG_TYPE
        else:
            wording += _CODES_MARKER + _serialize_value_labels(value_labels)
    return wording


def parse_type_string(type_str):
    """Reverse :func:`type_string` into ``(base_wording, value_labels)``.

    ``base_wording`` is the part before the ``-codes-`` marker (``text``,
    ``numeric``, ``date`` or ``''``). ``value_labels`` decodes the suffix back
    into a ``{code: label}`` dict; numeric codes come back as ``int``/``float``
    and other codes as ``str``. A string with no ``-codes-`` marker returns
    ``(type_str, {})``.
    """
    type_str = type_str or ''
    if _CODES_MARKER not in type_str:
        return type_str, {}

    base, _, codes_part = type_str.partition(_CODES_MARKER)
    value_labels = {}
    if codes_part:
        for pair in codes_part.split(_CODES_SEP):
            code_s, sep, label_s = pair.partition(_CODE_LABEL_SEP)
            if not sep:
                continue
            value_labels[_decode_code(code_s)] = _decode_token(label_s)
    return base, value_labels
