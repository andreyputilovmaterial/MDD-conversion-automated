"""openpyxl-backed read/write of the conversion map (``.xlsx``).

``openpyxl`` is imported lazily, exactly like ``pyreadstat`` in the SPSS
reader, so the pinliner bundle still builds and runs every other program
without it.
"""

import os

if __package__:
    from .map_core import MapData, VARIABLES_COLS, OVERVIEW_HEADER
else:
    from map.map_core import MapData, VARIABLES_COLS, OVERVIEW_HEADER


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
                d = {c: '' for c in VARIABLES_COLS}
                for i, col in enumerate(header):
                    if i < len(row):
                        d[col] = _cell_to_str(row[i])
                variables.append(d)

    return MapData(overview=overview, variables=variables)


def save_map(path, data):
    """Write :class:`MapData` to ``path`` as a two-sheet ``.xlsx`` file."""
    openpyxl = _load_openpyxl()

    wb = openpyxl.Workbook()

    ws_overview = wb.active
    ws_overview.title = 'overview'
    ws_overview.append(list(OVERVIEW_HEADER))
    for key, value in data.overview.items():
        ws_overview.append([key, value])

    ws_vars = wb.create_sheet('variables')
    ws_vars.append(list(VARIABLES_COLS))
    for row in data.variables:
        ws_vars.append([row.get(c, '') for c in VARIABLES_COLS])

    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    wb.save(path)
