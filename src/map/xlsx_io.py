"""openpyxl-backed read/write of the conversion map (``.xlsx``).

``openpyxl`` is imported lazily, exactly like ``pyreadstat`` in the SPSS
reader, so the pinliner bundle still builds and runs every other program
without it.
"""

import os
import re

if __package__:
    from .map_core import (MapData, variables_columns, OVERVIEW_HEADER,
                           normalise_weight)
else:
    from map.map_core import (MapData, variables_columns, OVERVIEW_HEADER,
                              normalise_weight)

_LEVEL_COL_RE = re.compile(r'^L(\d+) ')


def _max_group_level(variables):
    """Return the highest ``L{n}`` grouping level present in any row."""
    max_level = 1
    for row in variables:
        for col in row.keys():
            match = _LEVEL_COL_RE.match(col)
            if match:
                max_level = max(max_level, int(match.group(1)))
    return max_level


# --- Formatting (applied on every save) -------------------------------------
#
# Column widths are in Excel "character" units — the number shown in Excel's
# "Column Width" dialog, which is not 1:1 with pixels. The pixel equivalents
# (from Excel) are noted in the comments.

# Overview sheet: "Key" column then "Value" column.
_OVERVIEW_COL_WIDTHS = [27.86, 102.86]  # 200 px, 725 px

# Variables sheet: the first five columns ("Variable name", "Label", "Type",
# "Weight", "L1 group name").
_VARIABLES_COL_WIDTHS = [32.14, 40.00, 13.57, 8.71, 28.57]
# 230 px, 285 px, 100 px, 66 px, 205 px

# Every column after "L1 group name" is a computed column: one fixed width, and grey text.
_COMPUTED_COL_WIDTH = 13.57   # 100 px

# Excel's default row height is 15 points; the header row is 1.5x that.
_HEADER_ROW_HEIGHT = 15.0 * 1.5

# The columns after "L1 group name" hold computed/derived values; their text is drawn
# in a mid grey (#888888) on both the header cell and every data cell (no fill).
_COMPUTED_COL_FONT = 'FF888888'


def _load_openpyxl():
    try:
        import openpyxl
    except ImportError as e:
        raise ImportError(
            'Reading/writing the conversion map (.xlsx) requires the optional '
            '"openpyxl" package. Install it with: pip install openpyxl'
        ) from e
    return openpyxl


def _cell_to_str(value):
    if value is None:
        return ''
    return str(value)


def load_map(path):
    """Load the conversion map from ``path``.

    Returns :class:`MapData`. Raises ``FileNotFoundError`` (or openpyxl's
    ``BadZipFile`` for a corrupt file) when the file cannot be read.
    """
    openpyxl = _load_openpyxl()
    wb = openpyxl.load_workbook(path)

    overview = {}
    if 'overview' in wb.sheetnames:
        ws = wb['overview']
        rows = list(ws.iter_rows(values_only=True))
        # The first row is the "Key"/"Value" header.
        for row in rows[1:]:
            if row is None or len(row) < 2:
                continue
            key = _cell_to_str(row[0]).strip()
            if not key:
                continue
            overview[key] = _cell_to_str(row[1])

    variables = []
    if 'variables' in wb.sheetnames:
        ws = wb['variables']
        raw_rows = list(ws.iter_rows(values_only=True))
        if raw_rows:
            header = [_cell_to_str(c) for c in raw_rows[0]]
            if 'Variable name' not in header:
                raise ValueError(
                    'The "variables" sheet has no "Variable name" column: %r'
                    % header
                )
            for row in raw_rows[1:]:
                if all(c is None or _cell_to_str(c).strip() == '' for c in row):
                    continue
                d = {c: '' for c in variables_columns(1)}
                for i, col in enumerate(header):
                    if i < len(row):
                        d[col] = _cell_to_str(row[i])
                d['Weight'] = normalise_weight(d.get('Weight', ''))
                variables.append(d)

    return MapData(overview=overview, variables=variables)


def _apply_overview_formatting(ws, openpyxl):
    """Apply column widths, header height and bold header to the overview sheet."""
    get_column_letter = openpyxl.utils.get_column_letter
    for i, width in enumerate(_OVERVIEW_COL_WIDTHS):
        ws.column_dimensions[get_column_letter(i + 1)].width = width

    ws.row_dimensions[1].height = _HEADER_ROW_HEIGHT

    bold = openpyxl.styles.Font(bold=True)
    for cell in ws[1]:
        cell.font = bold


def _apply_variables_formatting(ws, openpyxl, ncols):
    """Apply column widths, header height, bold header and grey computed columns.

    The columns after ``L1 group name`` (from ``L1 group label`` on) hold
    computed values, so their text is drawn in grey on both the header and
    every data cell (no background fill).
    """
    get_column_letter = openpyxl.utils.get_column_letter
    for i, width in enumerate(_VARIABLES_COL_WIDTHS):
        ws.column_dimensions[get_column_letter(i + 1)].width = width

    first_computed_col = len(_VARIABLES_COL_WIDTHS) + 1  # column F
    for col in range(first_computed_col, ncols + 1):
        ws.column_dimensions[get_column_letter(col)].width = _COMPUTED_COL_WIDTH

    ws.row_dimensions[1].height = _HEADER_ROW_HEIGHT

    # Freeze the header row so the column names stay visible when scrolling.
    ws.freeze_panes = 'A2'

    bold = openpyxl.styles.Font(bold=True)
    bold_grey = openpyxl.styles.Font(bold=True, color=_COMPUTED_COL_FONT)
    grey_font = openpyxl.styles.Font(color=_COMPUTED_COL_FONT)

    for col in range(1, ncols + 1):
        cell = ws.cell(row=1, column=col)
        cell.font = bold_grey if col >= first_computed_col else bold

    for row in ws.iter_rows(min_row=2, min_col=first_computed_col, max_col=ncols):
        for cell in row:
            cell.font = grey_font


def save_map(path, data):
    """Write :class:`MapData` to ``path`` as a two-sheet ``.xlsx`` file."""
    openpyxl = _load_openpyxl()

    wb = openpyxl.Workbook()

    ws_overview = wb.active
    ws_overview.title = 'overview'
    ws_overview.append(list(OVERVIEW_HEADER))
    for key, value in data.overview.items():
        ws_overview.append([key, value])
    _apply_overview_formatting(ws_overview, openpyxl)

    cols = variables_columns(_max_group_level(data.variables))
    ws_vars = wb.create_sheet('variables')
    ws_vars.append(list(cols))
    for row in data.variables:
        ws_vars.append([row.get(c, '') for c in cols])
    _apply_variables_formatting(ws_vars, openpyxl, ncols=len(cols))

    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    wb.save(path)
