"""Wording for the ``Group type`` column of the conversion map.

This mirrors :mod:`type_string.spss_type_string`: the group type is a base
wording (``multi-punch`` / ``grid`` / ``block``) followed by a ``-`` and a
whitespace-free, lossless slug that lists every value the group's members take
in the ``Name iterative part`` column, e.g.::

    grid-001,002,003,004,005,006,007,008,009,010,011,012,098

The base wording is derived from the members' ``Type`` strings:

- ``multi-punch`` — every member is a ``numeric-code-catflag`` (a simple yes/no
  flag, i.e. a multi-punch question made of per-answer flag variables);
- ``grid``       — every member shares the same ``Type`` (a uniform grid);
- ``block``      — the members mix several ``Type`` strings.

The slug reuses the same lossless token encoding as
:mod:`type_string.spss_type_string`, so it is reversible via
:func:`parse_group_type_string`.
"""

if __package__:
    from .spss_type_string import CATFLAG_TYPE, decode_token, encode_token
else:
    from type_string.spss_type_string import CATFLAG_TYPE, decode_token, encode_token

GROUP_TYPE_MULTI_PUNCH = 'multi-punch'
GROUP_TYPE_GRID = 'grid'
GROUP_TYPE_BLOCK = 'block'

# Order matters for parsing: ``multi-punch`` contains a hyphen, so it must be
# recognised before the shorter ``grid``/``block``.
_GROUP_TYPE_BASES = (GROUP_TYPE_MULTI_PUNCH, GROUP_TYPE_GRID, GROUP_TYPE_BLOCK)

# Separator between the iterative-part values in the slug (mirrors the value-
# label slug separator in ``spss_type_string``).
_PARTS_SEP = ','


def _sort_key(token):
    """Order iterative parts numerically when pure digits, else lexicographically.

    The third tuple element breaks ties (e.g. ``"001"`` vs ``"1"``) so the
    order is fully deterministic regardless of set iteration order.
    """
    token = str(token)
    if token.isdigit():
        return (0, int(token), token)
    return (1, token, token)


def group_type_base(member_types):
    """Return the base group type for the given member ``Type`` strings."""
    types = [(t or '').strip() for t in member_types]
    if types and all(t == CATFLAG_TYPE for t in types):
        return GROUP_TYPE_MULTI_PUNCH
    if len(set(types)) <= 1:
        return GROUP_TYPE_GRID
    return GROUP_TYPE_BLOCK


def group_type_string(member_types, member_iterative_parts):
    """Return the ``Group type`` wording for one group.

    ``member_types`` is an iterable of the ``Type`` strings of every member and
    ``member_iterative_parts`` is the matching iterable of ``Name iterative part``
    values (same length/order). Empty iterative parts are skipped; the remaining
    parts are de-duplicated and listed in a deterministic order.
    """
    base = group_type_base(member_types)

    parts = set()
    for part in member_iterative_parts:
        part = str(part or '').strip()
        if part:
            parts.add(part)

    slug = _PARTS_SEP.join(encode_token(p) for p in sorted(parts, key=_sort_key))
    if slug:
        return '%s-%s' % (base, slug)
    return base


def parse_group_type_string(type_str):
    """Reverse :func:`group_type_string` into ``(base, parts)``.

    ``base`` is one of ``multi-punch`` / ``grid`` / ``block`` and ``parts`` is
    the list of iterative-part values in slug order. A string without a
    recognised base is returned as-is with an empty ``parts`` list.
    """
    type_str = (type_str or '').strip()
    if not type_str:
        return '', []

    for base in _GROUP_TYPE_BASES:
        if type_str == base:
            return base, []
        if type_str.startswith(base + '-'):
            rest = type_str[len(base) + 1:]
            if not rest:
                return base, []
            return base, [decode_token(p) for p in rest.split(_PARTS_SEP)]

    return type_str, []
