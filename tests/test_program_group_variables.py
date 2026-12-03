import argparse
import os
import sys

import pytest

import src.program_group_variables as pgroup
from src.grouping import grouping_core
from src.map import map_core
from src.map import xlsx_io

T0 = '2026-12-01T10:00:00+01:00'


def _filled_row(name, group, prefix, suffix='', label=''):
    row = map_core.empty_variables_row(name, label, 'text')
    row['L1 group'] = group
    row['L1 group score'] = '1.00'
    row['L1 group name'] = map_core.l1_group_name(prefix, suffix)
    row['L1 group label'] = map_core.l1_group_label('', '')
    return row


def test_run_grouping_fresh_groups_everything():
    data = map_core.new_map()
    data.variables = [
        map_core.empty_variables_row('DataCollection_001', 'A', 'text'),
        map_core.empty_variables_row('DataCollection_002', 'B', 'text'),
        map_core.empty_variables_row('RespondentID', 'ID', 'text'),
    ]
    data, warnings = pgroup.run_grouping(data, now=T0)
    assert warnings == []
    assert data.variables[0]['Weight'] == '1'
    assert data.variables[0]['L1 group'] == 'DataCollection'
    assert data.variables[1]['L1 group'] == 'DataCollection'
    assert data.variables[2]['L1 group'] == ''  # singleton
    assert data.variables[0]['First discovered'] == T0


def test_run_grouping_sets_grid_group_type():
    data = map_core.new_map()
    data.variables = [
        map_core.empty_variables_row('DataCollection_001', 'A', 'numeric'),
        map_core.empty_variables_row('DataCollection_002', 'B', 'numeric'),
        map_core.empty_variables_row('RespondentID', 'ID', 'text'),
    ]
    data, warnings = pgroup.run_grouping(data, now=T0)
    assert warnings == []
    assert data.variables[0]['L1 group type'] == 'grid-001,002'
    assert data.variables[1]['L1 group type'] == 'grid-001,002'
    assert data.variables[2]['L1 group type'] == ''  # singleton


def test_run_grouping_sets_multi_punch_group_type():
    data = map_core.new_map()
    data.variables = [
        map_core.empty_variables_row('CheckAll_1', 'A', 'numeric-code-catflag'),
        map_core.empty_variables_row('CheckAll_2', 'B', 'numeric-code-catflag'),
    ]
    data, warnings = pgroup.run_grouping(data, now=T0)
    assert warnings == []
    assert data.variables[0]['L1 group'] == 'CheckAll'
    assert data.variables[0]['L1 group type'] == 'multi-punch-1,2'
    assert data.variables[1]['L1 group type'] == 'multi-punch-1,2'


def test_run_grouping_sets_block_group_type_for_mixed_existing_group():
    data = map_core.new_map()
    data.variables = [
        _filled_row('X_1', 'X', 'X_'),
        _filled_row('X_2', 'X', 'X_'),
    ]
    data.variables[0]['Type'] = 'numeric'
    data.variables[0]['L1 iter'] = '1'
    data.variables[1]['Type'] = 'text'
    data.variables[1]['L1 iter'] = '2'
    data, warnings = pgroup.run_grouping(data, now=T0)
    assert warnings == []
    assert data.variables[0]['L1 group type'] == 'block-1,2'
    assert data.variables[1]['L1 group type'] == 'block-1,2'


def test_run_grouping_partial_extends_existing_group():
    data = map_core.new_map()
    data.variables = [
        _filled_row('DataCollection_001', 'DataCollection', 'DataCollection_'),
        _filled_row('DataCollection_002', 'DataCollection', 'DataCollection_'),
        map_core.empty_variables_row('DataCollection_003', 'C', 'text'),
    ]
    data, warnings = pgroup.run_grouping(data, now=T0)
    assert warnings == []
    assert data.variables[0]['L1 group'] == 'DataCollection'  # untouched
    assert data.variables[1]['L1 group'] == 'DataCollection'  # untouched
    assert data.variables[2]['L1 group'] == 'DataCollection'
    assert data.variables[2]['L1 iter'] == '003'


def test_run_grouping_partial_extends_after_xlsx_roundtrip(tmp_path):
    data = map_core.new_map()
    data.variables = [
        map_core.empty_variables_row('DataCollection_001', 'A', 'numeric'),
        map_core.empty_variables_row('DataCollection_002', 'B', 'numeric'),
    ]
    pgroup.run_grouping(data, now=T0)
    path = tmp_path / 'map.xlsx'
    xlsx_io.save_map(str(path), data)

    loaded = xlsx_io.load_map(str(path))
    loaded.variables.append(
        map_core.empty_variables_row('DataCollection_003', 'C', 'numeric'))
    pgroup.run_grouping(loaded, now=T0)

    assert loaded.variables[2]['L1 group'] == 'DataCollection'
    assert loaded.variables[2]['L1 iter'] == '003'


def test_run_grouping_partial_extends_label_from_members():
    data = map_core.new_map()
    data.variables = [
        _filled_row('M5_001', 'M5', 'M5_', label='M5 - Trust - agree'),
        _filled_row('M5_002', 'M5', 'M5_', label='M5 - Value - agree'),
        map_core.empty_variables_row('M5_003', 'M5 - Fun - agree', 'numeric'),
    ]
    data.variables[0]['L1 iter'] = '001'
    data.variables[0]['L1 iter label'] = 'Trust'
    data.variables[0]['L1 group label'] = 'M5 - {L1} - agree'
    data.variables[1]['L1 iter'] = '002'
    data.variables[1]['L1 iter label'] = 'Value'
    data.variables[1]['L1 group label'] = 'M5 - {L1} - agree'

    data, warnings = pgroup.run_grouping(data, now=T0)
    assert warnings == []
    assert data.variables[2]['L1 group'] == 'M5'
    assert data.variables[2]['L1 iter'] == '003'
    assert data.variables[2]['L1 iter label'] == 'Fun'
    assert data.variables[2]['L1 group label'] == 'M5 - {L1} - agree'


def test_run_grouping_struggles_produces_warning():
    data = map_core.new_map()
    data.variables = [
        _filled_row('foo', 'Mystery', ''),
        _filled_row('bar', 'Mystery', ''),
        map_core.empty_variables_row('baz', 'C', 'text'),
    ]
    data, warnings = pgroup.run_grouping(data, now=T0)
    assert len(warnings) == 1
    assert 'Mystery' in warnings[0][0]
    assert warnings[0][1] == [0, 1]
    # The unfilled row is not extended into the unexplained group.
    assert data.variables[2]['L1 group'] == ''


def test_entry_point_writes_issues_to_map(tmp_path, monkeypatch):
    data = map_core.new_map()
    data.variables = [
        _filled_row('foo', 'Mystery', ''),
        _filled_row('bar', 'Mystery', ''),
    ]
    path = tmp_path / 'map.xlsx'
    xlsx_io.save_map(str(path), data)

    monkeypatch.setattr(sys, 'argv', ['group', '--map', str(path)])
    pgroup.entry_point()

    loaded = xlsx_io.load_map(str(path))
    assert 'Mystery' in loaded.variables[0]['Issues']
    assert 'Mystery' in loaded.variables[1]['Issues']


def test_entry_point_prints_saving_as_with_absolute_path(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, 'argv', ['group', '--map', 'map.xlsx'])
    pgroup.entry_point()

    out = capsys.readouterr().out
    expected_map = os.path.abspath('map.xlsx')

    assert (f'{pgroup.STDOUT_COLOR_GREEN}saving as "{expected_map}"'
            f'{pgroup.STDOUT_COLOR_RESET}') in out
    loaded = xlsx_io.load_map(expected_map)
    assert loaded.variables == []


def test_probability_factor_parses_valid_values():
    assert pgroup._probability_factor('0') == 0.0
    assert pgroup._probability_factor('0.5') == 0.5
    assert pgroup._probability_factor('1') == 1.0


def test_probability_factor_rejects_invalid_values():
    for bad in ('-0.1', '1.5', 'abc', ''):
        with pytest.raises(argparse.ArgumentTypeError):
            pgroup._probability_factor(bad)


def test_run_grouping_passes_type_mismatch_factor(monkeypatch):
    data = map_core.new_map()
    data.variables = [
        map_core.empty_variables_row('A_1', 'A', 'text'),
        map_core.empty_variables_row('A_2', 'B', 'text'),
    ]

    captured = {}

    def _fake_detect(rows, type_mismatch_factor=None):
        captured['factor'] = type_mismatch_factor
        return grouping_core.Detection(
            groups=(), assignment=(None,) * len(rows))

    monkeypatch.setattr(pgroup, 'detect_groups', _fake_detect)
    pgroup.run_grouping(data, now=T0, type_mismatch_factor=0.5)
    assert captured['factor'] == 0.5


def test_entry_point_parses_tune_flag(tmp_path, monkeypatch):
    captured = {}

    def _fake_run(data, now=None, type_mismatch_factor=None):
        captured['factor'] = type_mismatch_factor
        return data, []

    monkeypatch.setattr(pgroup, 'run_grouping', _fake_run)
    monkeypatch.setattr(sys, 'argv', [
        'group', '--map', str(tmp_path / 'map.xlsx'),
        '--tune-type-mismatch-factor', '0.5',
    ])
    pgroup.entry_point()
    assert captured['factor'] == 0.5
