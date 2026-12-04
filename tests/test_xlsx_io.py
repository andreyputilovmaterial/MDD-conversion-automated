from src.map import map_core
from src.map import xlsx_io


def test_save_and_load_roundtrip(tmp_path):
    data = map_core.new_map()
    data.overview[map_core.OVERVIEW_KEY_SOURCE_NAME] = 'f.sav'
    data.overview[map_core.OVERVIEW_KEY_SOURCE_PATH] = '/abs/f.sav'
    data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED] = '2026-12-01T10:00:00+01:00'

    row = map_core.empty_variables_row('A', 'label A', 'text', '1')
    row['Status'] = map_core.STATUS_NEW
    row['First discovered'] = '2026-12-01T10:00:00+01:00'
    row['First modified'] = '2026-12-01T10:00:00+01:00'
    data.variables.append(row)

    path = tmp_path / 'map.xlsx'
    xlsx_io.save_map(str(path), data)

    loaded = xlsx_io.load_map(str(path))
    assert loaded.overview[map_core.OVERVIEW_KEY_SOURCE_NAME] == 'f.sav'
    assert loaded.overview[map_core.OVERVIEW_KEY_SOURCE_PATH] == '/abs/f.sav'
    # The "Key"/"Value" header must not leak in as a data entry.
    assert 'Key' not in loaded.overview
    assert 'Value' not in loaded.overview
    assert loaded.variables[0]['Variable name'] == 'A'
    assert loaded.variables[0]['Label'] == 'label A'
    assert loaded.variables[0]['Type'] == 'text'
    assert loaded.variables[0]['Weight'] == '1'
    assert loaded.variables[0]['Status'] == map_core.STATUS_NEW
    assert loaded.variables[0]['First discovered'] == '2026-12-01T10:00:00+01:00'


def test_save_map_creates_parent_directories(tmp_path):
    path = tmp_path / 'nested' / 'dir' / 'map.xlsx'
    xlsx_io.save_map(str(path), map_core.new_map())
    assert path.exists()
    loaded = xlsx_io.load_map(str(path))
    assert loaded.variables == []


def test_save_map_applies_formatting(tmp_path):
    import openpyxl

    data = map_core.new_map()
    data.overview[map_core.OVERVIEW_KEY_SOURCE_NAME] = 'f.sav'
    row = map_core.empty_variables_row('A', 'label A', 'text', '1')
    data.variables.append(row)

    path = tmp_path / 'map.xlsx'
    xlsx_io.save_map(str(path), data)

    wb = openpyxl.load_workbook(str(path))

    # Overview: column widths, 1.5x header height, bold header.
    ws = wb['overview']
    assert ws.column_dimensions['A'].width == 27.86
    assert ws.column_dimensions['B'].width == 102.86
    assert ws.row_dimensions[1].height == 22.5
    assert ws['A1'].font.bold is True
    assert ws['B1'].font.bold is True

    # Variables: identity columns and their group-level counterparts share
    # widths; the type width is 10% wider than before.
    ws = wb['variables']
    expected_widths = {
        'A': 32.14,   # Variable name
        'B': 40.00,   # Label
        'C': 14.93,   # Type (was 13.57, +10%)
        'D': 8.71,    # Weight
        'E': 32.14,   # L1 group name
        'F': 40.00,   # L1 group label
        'G': 14.93,   # L1 group type
    }
    for letter, width in expected_widths.items():
        assert ws.column_dimensions[letter].width == width

    # The remaining computed columns (iter, iter label, group score, tracking)
    # share one fixed width.
    for letter in ('H', 'I', 'J', 'N'):
        assert ws.column_dimensions[letter].width == 13.57

    assert ws.row_dimensions[1].height == 22.5
    assert ws.freeze_panes == 'A2'

    # Header: editable columns (A-E) are bold; computed columns (F+) are bold
    # with grey text and no background fill.
    for letter in ('A', 'B', 'C', 'D', 'E'):
        assert ws[f'{letter}1'].font.bold is True
    for letter in ('F', 'G', 'N'):
        cell = ws[f'{letter}1']
        assert cell.font.bold is True
        assert cell.font.color.rgb == 'FF888888'
        assert cell.fill.patternType is None

    # Data rows: computed columns are grey text with no background fill;
    # editable columns keep no fill either.
    assert ws['A2'].fill.patternType is None
    assert ws['F2'].font.color.rgb == 'FF888888'
    assert ws['F2'].fill.patternType is None
    assert ws['N2'].font.color.rgb == 'FF888888'
    assert ws['N2'].fill.patternType is None


def test_save_map_applies_group_level_widths(tmp_path):
    import openpyxl

    data = map_core.new_map()
    row = map_core.empty_variables_row('A', 'label A', 'text', '1')
    # A second-level grouping column makes save_map write the L2 block too.
    row['L2 group name'] = 'A[L2]'
    row['L2 group label'] = 'A - {L2}'
    row['L2 group type'] = 'grid-1'
    data.variables.append(row)

    path = tmp_path / 'map.xlsx'
    xlsx_io.save_map(str(path), data)

    wb = openpyxl.load_workbook(str(path))
    ws = wb['variables']

    # L2 group name/label/type share the variable name/label/type widths.
    assert ws.column_dimensions['K'].width == 32.14   # L2 group name
    assert ws.column_dimensions['L'].width == 40.00   # L2 group label
    assert ws.column_dimensions['M'].width == 14.93   # L2 group type
    # The other L2 computed columns keep the fixed computed width.
    assert ws.column_dimensions['N'].width == 13.57   # L2 iter


def test_load_map_normalises_blank_weight(tmp_path):
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'variables'
    ws.append(list(map_core.VARIABLES_COLS))
    values = [''] * len(map_core.VARIABLES_COLS)
    values[0] = 'A'
    values[1] = 'label A'
    values[2] = 'text'
    # Weight (index 3) is left blank and must load as '1'.
    ws.append(values)
    path = tmp_path / 'map.xlsx'
    wb.save(str(path))

    loaded = xlsx_io.load_map(str(path))
    assert loaded.variables[0]['Weight'] == '1'
