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
