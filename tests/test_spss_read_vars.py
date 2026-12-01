import os
import sys

import src.program_spss_read_vars as spss_read_vars
from src.map import map_core
from src.map import xlsx_io


class FakeMeta:
    column_names = ['Status', 'RespondentID', 'Q1']
    column_names_to_labels = {
        'Status': 'Completion Indicator',
        'RespondentID': 'ID',
        'Q1': 'Question 1',
    }
    original_variable_types = {
        'Status': 'F8.0',
        'RespondentID': 'A20',
        'Q1': 'DATE11',
    }
    variable_measure = {
        'Status': 'nominal',
        'RespondentID': 'nominal',
        'Q1': 'scale',
    }
    variable_value_labels = {
        'Status': {1: 'Complete', 2: 'Incomplete'},
    }


class FakePyreadstat:
    @staticmethod
    def read_sav(path, metadataonly=False, output_format=None):
        return None, FakeMeta()


def test_read_metadata_and_build_rows(monkeypatch):
    monkeypatch.setattr(spss_read_vars, '_load_pyreadstat', lambda: FakePyreadstat)

    names, labels, formats, measures, value_labels = spss_read_vars.read_metadata('whatever.sav')

    assert names == ['Status', 'RespondentID', 'Q1']
    assert labels == FakeMeta.column_names_to_labels
    assert formats == FakeMeta.original_variable_types
    assert measures == FakeMeta.variable_measure
    assert value_labels == FakeMeta.variable_value_labels

    rows = spss_read_vars.build_rows(names, labels, formats, measures, value_labels)
    assert rows == [
        ('Status', 'Completion Indicator', 'numeric-codes-1=Complete,2=Incomplete'),
        ('RespondentID', 'ID', 'text'),
        ('Q1', 'Question 1', 'date'),
    ]


def test_build_rows_tolerates_missing_metadata():
    rows = spss_read_vars.build_rows(['X'], {}, {}, {})
    assert rows == [('X', '', '')]


T0 = '2026-12-01T10:00:00+01:00'
T1 = '2026-12-01T11:00:00+01:00'


def test_update_map_creates_new_rows_in_order():
    data = map_core.new_map()
    rows = [('A', 'label A', 'text'), ('B', 'label B', 'numeric'),
            ('C', 'label C', 'date')]
    spss_read_vars.update_map_with_spss(data, rows, 'f.sav', '/abs/f.sav', now=T0)

    assert [r['Variable name'] for r in data.variables] == ['A', 'B', 'C']
    assert all(r['Status'] == map_core.STATUS_NEW for r in data.variables)
    assert all(r['First discovered'] == T0 for r in data.variables)
    assert all(r['First modified'] == T0 for r in data.variables)
    assert data.overview[map_core.OVERVIEW_KEY_SOURCE_NAME] == 'f.sav'
    assert data.overview[map_core.OVERVIEW_KEY_SOURCE_PATH] == '/abs/f.sav'


def test_update_map_second_run_preserves_discovered():
    data = map_core.new_map()
    rows = [('A', 'label A', 'text'), ('B', 'label B', 'numeric')]
    spss_read_vars.update_map_with_spss(data, rows, 'f.sav', '/abs/f.sav', now=T0)
    spss_read_vars.update_map_with_spss(data, rows, 'f.sav', '/abs/f.sav', now=T1)

    assert [r['Variable name'] for r in data.variables] == ['A', 'B']
    assert all(r['Status'] == map_core.STATUS_CURRENT for r in data.variables)
    assert all(r['First discovered'] == T0 for r in data.variables)
    # Nothing changed, so the first-modification time stays at discovery.
    assert all(r['First modified'] == T0 for r in data.variables)


def test_update_map_label_change_updates_first_modified():
    data = map_core.new_map()
    spss_read_vars.update_map_with_spss(data, [('A', 'old', 'text')],
                                        'f.sav', '/abs/f.sav', now=T0)
    spss_read_vars.update_map_with_spss(data, [('A', 'new', 'text')],
                                        'f.sav', '/abs/f.sav', now=T1)

    r = data.variables[0]
    assert r['First discovered'] == T0
    assert r['First modified'] == T1
    assert r['Label'] == 'new'


def test_update_map_inserts_new_row_in_spss_position():
    data = map_core.new_map()
    spss_read_vars.update_map_with_spss(data, [('A', '', ''), ('C', '', '')],
                                        'f.sav', '/abs/f.sav', now=T0)
    spss_read_vars.update_map_with_spss(data, [('A', '', ''), ('B', '', ''), ('C', '', '')],
                                        'f.sav', '/abs/f.sav', now=T1)

    assert [r['Variable name'] for r in data.variables] == ['A', 'B', 'C']
    assert data.variables[1]['Status'] == map_core.STATUS_NEW
    assert data.variables[0]['Status'] == map_core.STATUS_CURRENT
    assert data.variables[2]['Status'] == map_core.STATUS_CURRENT


def test_update_map_keeps_removed_row_as_historic():
    data = map_core.new_map()
    spss_read_vars.update_map_with_spss(data, [('A', '', ''), ('B', '', ''), ('C', '', '')],
                                        'f.sav', '/abs/f.sav', now=T0)
    spss_read_vars.update_map_with_spss(data, [('A', '', ''), ('C', '', '')],
                                        'f.sav', '/abs/f.sav', now=T1)

    assert [r['Variable name'] for r in data.variables] == ['A', 'B', 'C']
    assert data.variables[1]['Status'] == map_core.STATUS_HISTORIC


def test_entry_point_writes_map(tmp_path, monkeypatch):
    monkeypatch.setattr(
        spss_read_vars,
        'read_metadata',
        lambda path: (
            ['A', 'B'],
            {'A': 'label A', 'B': 'label B'},
            {'A': 'F8.0', 'B': 'A10'},
            {},
            {},
        ),
    )
    path = tmp_path / 'map.xlsx'
    monkeypatch.setattr(sys, 'argv', ['spss_read_vars', '--input', 'x.sav', '--map', str(path)])
    spss_read_vars.entry_point()

    loaded = xlsx_io.load_map(str(path))
    assert [r['Variable name'] for r in loaded.variables] == ['A', 'B']
    assert loaded.variables[0]['Label'] == 'label A'
    assert loaded.variables[0]['Type'] == 'numeric'
    assert loaded.variables[1]['Type'] == 'text'
    assert loaded.overview[map_core.OVERVIEW_KEY_SOURCE_NAME] == 'x.sav'


def test_entry_point_prints_absolute_paths_and_saving_as(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        spss_read_vars,
        'read_metadata',
        lambda path: (
            ['A'],
            {'A': 'label A'},
            {'A': 'F8.0'},
            {},
            {},
        ),
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, 'argv', ['spss_read_vars', '--input', 'x.sav', '--map', 'map.xlsx'])
    spss_read_vars.entry_point()

    out = capsys.readouterr().out
    expected_in = os.path.abspath('x.sav')
    expected_map = os.path.abspath('map.xlsx')

    # The "read N variables" line is not colored, and shows the resolved input path.
    assert f'Read 1 variables from "{expected_in}"' in out
    assert 'Read 1 variables from "\x1b[' not in out
    # The final success line is green, says "saving as", and shows the resolved map path.
    assert (f'{spss_read_vars.STDOUT_COLOR_GREEN}saving as "{expected_map}"'
            f'{spss_read_vars.STDOUT_COLOR_RESET}') in out

    loaded = xlsx_io.load_map(expected_map)
    assert loaded.overview[map_core.OVERVIEW_KEY_SOURCE_PATH] == expected_in
