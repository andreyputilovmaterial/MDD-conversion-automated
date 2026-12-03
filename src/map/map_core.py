"""Pure logic for the conversion map (no xlsx, no third-party imports).

The "conversion map" is the single ``.xlsx`` file that both ``spss_read_vars``
and ``group`` keep updating. This module holds the data model and the pure
computation used to maintain it:

- the fixed column layout of the ``variables`` sheet,
- the merge/ordering logic that places new SPSS variables in position while
  keeping historic rows (nothing is removed),
- the versioning ``Status`` values and TZ-aware timestamps.

The actual xlsx read/write lives in :mod:`map.xlsx_io` (which imports
``openpyxl`` lazily, exactly like ``pyreadstat`` is imported lazily elsewhere).
"""

import re
from dataclasses import dataclass, field
from datetime import datetime

# Canonical column order of the "variables" sheet. Programs read/write these
# columns by *name*, but this order is what gets written to the file. The
# grouping columns are repeated once per level; ``variables_columns(max_level)``
# builds the full header for a map that has been grouped up to ``max_level``.
IDENTITY_COLS = ['Variable name', 'Label', 'Type', 'Weight']

# Per-level grouping columns, in this fixed order (the first column is the
# reversible group-name pattern, and the rest describe the group/member).
GROUPING_COLS = [
    'group name', 'group label', 'group type',
    'iter', 'iter label', 'group score',
]

TRACKING_COLS = ['Status', 'First discovered', 'First modified', 'Issues']


def level_columns(level):
    """Return the grouping column names for one level (``L{n} …``)."""
    return ['L%d %s' % (level, name) for name in GROUPING_COLS]


def variables_columns(max_level=1):
    """Return the full ``variables`` header up to ``max_level``."""
    max_level = max(1, int(max_level))
    cols = list(IDENTITY_COLS)
    for level in range(1, max_level + 1):
        cols.extend(level_columns(level))
    cols.extend(TRACKING_COLS)
    return cols


VARIABLES_COLS = variables_columns(1)

# ``L1 group name`` keeps the raw name common prefix/suffix around a reversible
# marker, so a partially-filled map can re-split it when extending an existing
# group. The label counterpart (``l1_group_label``) is display-only: it strips
# the common ``:`` / ``-`` separators before joining, so it is not reversible
# and the label common parts are re-derived from member labels on extension.
def level_name_sep(level):
    """Return the reversible name marker for one level (``[L{n}]``)."""
    return '[L%d]' % level


L1_NAME_SEP = level_name_sep(1)

# The default per-row ``Weight``. Blank weights are treated as 1 everywhere, and
# the map is normalised to store ``'1'`` explicitly so the column is never blank.
DEFAULT_WEIGHT = '1'

# The "overview" sheet is a simple two-column key/value table.
OVERVIEW_HEADER = ['Key', 'Value']

OVERVIEW_KEY_SOURCE_NAME = 'Source file name'
OVERVIEW_KEY_SOURCE_PATH = 'Source file path'
OVERVIEW_KEY_LAST_UPDATED = 'Last updated'
OVERVIEW_KEY_LAST_UPDATED_BY = 'Last updated by'

# Canonical order for freshly created overview sheets.
OVERVIEW_KEYS = [
    OVERVIEW_KEY_SOURCE_NAME,
    OVERVIEW_KEY_SOURCE_PATH,
    OVERVIEW_KEY_LAST_UPDATED,
    OVERVIEW_KEY_LAST_UPDATED_BY,
]

# Versioning status values for the ``Status`` column.
STATUS_NEW = 'new'          # first seen in the current SPSS file
STATUS_CURRENT = 'current'  # in the current SPSS file and already in the map
STATUS_HISTORIC = 'historic'  # not in the current SPSS file, kept from earlier


def now_iso():
    """Return a TZ-aware ISO-8601 timestamp (local time, preserving the offset)."""
    return datetime.now().astimezone().isoformat()


@dataclass
class MapData:
    """In-memory representation of a conversion map.

    ``overview`` maps an overview key to its value (insertion-ordered).
    ``variables`` is a list of dicts, one per variable row, each keyed by the
    :data:`VARIABLES_COLS` column names.
    """
    overview: dict = field(default_factory=dict)
    variables: list = field(default_factory=list)


def new_map():
    """Return an empty :class:`MapData` with the canonical overview keys."""
    return MapData(overview={k: '' for k in OVERVIEW_KEYS})


def normalise_weight(value):
    """Return the row weight as a non-empty string, defaulting blank to 1."""
    if value is None:
        return DEFAULT_WEIGHT
    s = str(value).strip()
    return s if s else DEFAULT_WEIGHT


def empty_variables_row(name='', label='', typ='', weight=DEFAULT_WEIGHT):
    """Return a blank variables row with the given identity columns set."""
    row = {c: '' for c in VARIABLES_COLS}
    row['Variable name'] = name
    row['Label'] = label
    row['Type'] = typ
    row['Weight'] = normalise_weight(weight)
    return row


def group_name(level, prefix, suffix):
    """Return the ``L{level} group name`` cell: ``Prefix[L{level}]Suffix``."""
    return '%s%s%s' % (prefix, level_name_sep(level), suffix)


def split_group_name(level, value):
    """Reverse :func:`group_name` into ``(prefix, suffix)``.

    A value without the level's separator is returned whole as the prefix
    (suffix ``''``).
    """
    value = value or ''
    prefix, sep, suffix = value.partition(level_name_sep(level))
    if not sep:
        return value, ''
    return prefix, suffix


def l1_group_name(prefix, suffix):
    """Return the ``L1 group name`` cell: ``Prefix[L1]Suffix``."""
    return group_name(1, prefix, suffix)


def split_l1_group_name(value):
    """Reverse :func:`l1_group_name` into ``(prefix, suffix)``."""
    return split_group_name(1, value)


_LABEL_TRAILING_SEP = re.compile(r'\s*[:-]\s*$')
_LABEL_LEADING_SEP = re.compile(r'^\s*[:-]\s*')


def _strip_trailing_label_sep(s):
    """Remove a trailing common separator (``:`` / ``-``) and its whitespace."""
    return _LABEL_TRAILING_SEP.sub('', (s or '')).rstrip()


def _strip_leading_label_sep(s):
    """Remove a leading common separator (``:`` / ``-``) and its whitespace."""
    return _LABEL_LEADING_SEP.sub('', (s or '')).lstrip()


def group_label(level, prefix, suffix):
    """Return the ``L{level} group label`` cell: ``Prefix - {L{level}} - Suffix``.

    The common ``:`` / ``-`` separators are stripped from the end of ``prefix``
    and the start of ``suffix`` before joining, so they are never doubled (e.g.
    ``Previx -  - {L1} - suffix`` collapses to ``Previx - {L1} - suffix``). A
    blank suffix (or prefix) drops its adjacent `` - `` separator.
    """
    prefix = _strip_trailing_label_sep(prefix)
    suffix = _strip_leading_label_sep(suffix)
    marker = '{L%d}' % level
    if prefix and suffix:
        return '%s - %s - %s' % (prefix, marker, suffix)
    if prefix:
        return '%s - %s' % (prefix, marker)
    if suffix:
        return '%s - %s' % (marker, suffix)
    return marker


def l1_group_label(prefix, suffix):
    """Return the ``L1 group label`` cell: ``Prefix - {L1} - Suffix``."""
    return group_label(1, prefix, suffix)


def merge_orders(existing, current):
    """Merge two ordered lists of unique names into one, tagging each name.

    ``existing`` is the order of rows already in the map; ``current`` is the
    order of variable names in the current SPSS file. Both are sequences of
    unique names.

    Returns a list of ``(name, status)`` pairs in the new row order:

    - rows present in ``current`` appear in ``current`` order, so a new row is
      placed *between* the variables that surround it in SPSS rather than being
      appended at the bottom;
    - rows present only in ``existing`` (historic) are kept — nothing is
      removed — and are slotted next to their old neighbours;
    - ``status`` is one of :data:`STATUS_NEW` / :data:`STATUS_CURRENT` /
      :data:`STATUS_HISTORIC`.
    """
    existing = list(existing)
    current = list(current)
    current_set = set(current)
    common = current_set & set(existing)

    pos_in_current = {name: i for i, name in enumerate(current)}
    pos_in_existing = {name: i for i, name in enumerate(existing)}

    # Historic rows, in their old order.
    historic = [name for name in existing if name not in current_set]

    def ideal_gap(name):
        """Best insertion slot (0..len(current)) for a historic name.

        Prefer "right before the next common neighbour" over "right after the
        previous one": when a row was removed and a new row was inserted in the
        same gap, this keeps the new row at its exact SPSS position and slots
        the historic row after it (instead of pushing the new row out of place).
        """
        i = pos_in_existing[name]
        for j in range(i + 1, len(existing)):
            if existing[j] in common:
                # right before the next common neighbour
                return pos_in_current[existing[j]]
        for j in range(i - 1, -1, -1):
            if existing[j] in common:
                # right after the previous common neighbour
                return pos_in_current[existing[j]] + 1
        # no common neighbour at all -> append at the end
        return len(current)

    # Assign non-decreasing gaps while walking historic rows in their old
    # order, so their relative order is preserved even when the surrounding
    # anchors were reordered between versions.
    placed = []
    prev_gap = -1
    for name in historic:
        gap = ideal_gap(name)
        if gap < prev_gap:
            gap = prev_gap
        placed.append((name, gap))
        prev_gap = gap

    gaps = [[] for _ in range(len(current) + 1)]
    for name, gap in placed:
        gaps[gap].append(name)

    merged = []
    for i, name in enumerate(current):
        merged.extend(gaps[i])
        merged.append(name)
    merged.extend(gaps[len(current)])

    result = []
    for name in merged:
        if name in current_set:
            status = STATUS_CURRENT if name in common else STATUS_NEW
        else:
            status = STATUS_HISTORIC
        result.append((name, status))
    return result
