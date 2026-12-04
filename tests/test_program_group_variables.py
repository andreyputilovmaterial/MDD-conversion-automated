import argparse
import os
import sys

import pytest

import src.program_group_variables as pgroup
from src.grouping import grouping_core
from src.map import map_core
from src.map import xlsx_io

T0 = '2026-12-01T10:00:00+01:00'


def _filled_row(name, prefix, suffix='', label='', group_type=''):
    row = map_core.empty_variables_row(name, label or '', 'text')
    row['L1 group name'] = map_core.group_name(1, prefix, suffix)
    row['L1 group score'] = '1.00'
    row['L1 group label'] = map_core.group_label(1, '', '')
    if group_type:
        row['L1 group type'] = group_type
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
    assert data.variables[0]['L1 group name'] == 'DataCollection_[L1]'
    assert data.variables[1]['L1 group name'] == 'DataCollection_[L1]'
    assert data.variables[2]['L1 group name'] == ''  # singleton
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
    assert data.variables[0]['L1 group name'] == 'CheckAll_[L1]'
    assert data.variables[0]['L1 group type'] == 'multi-punch-1,2'
    assert data.variables[1]['L1 group type'] == 'multi-punch-1,2'


def test_run_grouping_sets_block_group_type_for_mixed_existing_group():
    data = map_core.new_map()
    data.variables = [
        _filled_row('X_1', 'X_'),
        _filled_row('X_2', 'X_'),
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
        _filled_row('DataCollection_001', 'DataCollection_'),
        _filled_row('DataCollection_002', 'DataCollection_'),
        map_core.empty_variables_row('DataCollection_003', 'C', 'text'),
    ]
    data, warnings = pgroup.run_grouping(data, now=T0)
    assert warnings == []
    assert data.variables[0]['L1 group name'] == 'DataCollection_[L1]'  # untouched
    assert data.variables[1]['L1 group name'] == 'DataCollection_[L1]'  # untouched
    assert data.variables[2]['L1 group name'] == 'DataCollection_[L1]'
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

    assert loaded.variables[2]['L1 group name'] == 'DataCollection_[L1]'
    assert loaded.variables[2]['L1 iter'] == '003'


def test_run_grouping_partial_extends_label_from_members():
    data = map_core.new_map()
    data.variables = [
        _filled_row('M5_001', 'M5_', label='M5 - Trust - agree'),
        _filled_row('M5_002', 'M5_', label='M5 - Value - agree'),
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
    assert data.variables[2]['L1 group name'] == 'M5_[L1]'
    assert data.variables[2]['L1 iter'] == '003'
    assert data.variables[2]['L1 iter label'] == 'Fun'
    assert data.variables[2]['L1 group label'] == 'M5 - {L1} - agree'


def test_run_grouping_struggles_produces_warning():
    data = map_core.new_map()
    data.variables = [
        _filled_row('foo', ''),
        _filled_row('bar', ''),
        map_core.empty_variables_row('baz', 'C', 'text'),
    ]
    data, warnings = pgroup.run_grouping(data, now=T0)
    assert len(warnings) == 1
    assert 'no detectable common prefix/suffix' in warnings[0][0]
    assert warnings[0][1] == [0, 1]
    # The unfilled row is not extended into the unexplained group.
    assert data.variables[2]['L1 group name'] == ''


def test_entry_point_writes_issues_to_map(tmp_path, monkeypatch):
    data = map_core.new_map()
    data.variables = [
        _filled_row('foo', ''),
        _filled_row('bar', ''),
    ]
    path = tmp_path / 'map.xlsx'
    xlsx_io.save_map(str(path), data)

    monkeypatch.setattr(sys, 'argv', ['group', '--map', str(path)])
    pgroup.entry_point()

    loaded = xlsx_io.load_map(str(path))
    assert 'no detectable common prefix/suffix' in loaded.variables[0]['Issues']
    assert 'no detectable common prefix/suffix' in loaded.variables[1]['Issues']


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


def test_default_type_mismatch_factor_by_level():
    assert pgroup._default_type_mismatch_factor(0) == grouping_core.TYPE_MISMATCH_FACTOR
    assert pgroup._default_type_mismatch_factor(1) == pgroup.TYPE_MISMATCH_FACTOR_HIGHER
    assert pgroup._default_type_mismatch_factor(2) == pgroup.TYPE_MISMATCH_FACTOR_HIGHER
    assert pgroup._default_type_mismatch_factor(12) == pgroup.TYPE_MISMATCH_FACTOR_HIGHER


def test_run_grouping_resolves_level_default_factor(monkeypatch):
    captured = {}

    def _fake_detect(rows, type_mismatch_factor=None):
        captured['factor'] = type_mismatch_factor
        return grouping_core.Detection(groups=(), assignment=(None,) * len(rows))

    monkeypatch.setattr(pgroup, 'detect_groups', _fake_detect)

    # L0 -> near-restrictive default.
    l0 = map_core.new_map()
    l0.variables = [
        map_core.empty_variables_row('A_1', 'A', 'text'),
        map_core.empty_variables_row('A_2', 'B', 'text'),
    ]
    pgroup.run_grouping(l0, now=T0, level=0)
    assert captured['factor'] == grouping_core.TYPE_MISMATCH_FACTOR

    # L1 -> relaxed higher-level default.
    captured.clear()
    l1 = map_core.new_map()
    l1.variables = [
        _filled_row('M5_001', 'M5_', '_001', group_type='grid-001,002'),
        _filled_row('M5_002', 'M5_', '_002', group_type='grid-001,002'),
    ]
    for row in l1.variables:
        row['L1 group label'] = ''
    pgroup.run_grouping(l1, now=T0, level=1)
    assert captured['factor'] == pgroup.TYPE_MISMATCH_FACTOR_HIGHER


def test_entry_point_parses_tune_flag(tmp_path, monkeypatch):
    captured = {}

    def _fake_run(data, now=None, type_mismatch_factor=None, level=0):
        captured['factor'] = type_mismatch_factor
        captured['level'] = level
        return data, []

    monkeypatch.setattr(pgroup, 'run_grouping', _fake_run)
    monkeypatch.setattr(sys, 'argv', [
        'group', '--map', str(tmp_path / 'map.xlsx'),
        '--tune-type-mismatch-factor', '0.5',
    ])
    pgroup.entry_point()
    assert captured['factor'] == 0.5
    assert captured['level'] == 0
def test_level_value_parses_case_insensitively():
    assert pgroup._level_value('L0') == 0
    assert pgroup._level_value('l1') == 1
    assert pgroup._level_value('L2') == 2
    assert pgroup._level_value('3') == 3
    assert pgroup._level_value('L12') == 12
    assert pgroup._level_value('l123') == 123
    assert pgroup._level_value(' 4 ') == 4


def test_level_value_rejects_invalid_values():
    for bad in ('L', 'x', '-1', 'L-1', '', 'l 1', 'L1x'):
        with pytest.raises(argparse.ArgumentTypeError):
            pgroup._level_value(bad)


def test_entry_point_parses_level_flag(tmp_path, monkeypatch):
    captured = {}

    def _fake_run(data, now=None, type_mismatch_factor=None, level=0):
        captured['level'] = level
        return data, []

    monkeypatch.setattr(pgroup, 'run_grouping', _fake_run)
    monkeypatch.setattr(sys, 'argv', [
        'group', '--map', str(tmp_path / 'map.xlsx'), '--level', 'L1',
    ])
    pgroup.entry_point()
    assert captured['level'] == 1


def test_combined_weight():
    assert pgroup._combined_weight([1.0, 1.0, 1.0]) == 1.0
    assert pgroup._combined_weight([0.5, 0.5]) == 0.75
    assert pgroup._combined_weight([0.0]) == 0.0


def test_run_grouping_level1_groups_l1_groups():
    data = map_core.new_map()
    rows = [
        _filled_row('M5_001', 'M5_', '_001', group_type='grid-001,002'),
        _filled_row('M5_002', 'M5_', '_002', group_type='grid-001,002'),
        map_core.empty_variables_row('ZZ_9', 'z', 'text'),
        map_core.empty_variables_row('YY_8', 'y', 'text'),
    ]
    for row in rows[:2]:
        row['L1 group label'] = ''
    data.variables = rows

    data, warnings = pgroup.run_grouping(data, now=T0, level=1)
    assert warnings == []
    assert data.variables[0]['L2 group name'] == 'M5_[L1]_[L2]'
    assert data.variables[1]['L2 group name'] == 'M5_[L1]_[L2]'
    assert data.variables[0]['L2 iter'] == '001'
    assert data.variables[1]['L2 iter'] == '002'
    assert data.variables[0]['L2 group type'] == 'grid-001,002'
    # Ungrouped variables are left ungrouped at L2 as well.
    assert data.variables[2]['L2 group name'] == ''
    assert data.variables[3]['L2 group name'] == ''


def test_run_grouping_level2_falls_back_to_l1():
    data = map_core.new_map()
    rows = [
        _filled_row('M5_001', 'M5_', '_001', group_type='grid-001,002'),
        _filled_row('M5_002', 'M5_', '_002', group_type='grid-001,002'),
        map_core.empty_variables_row('ZZ_9', 'z', 'text'),
        map_core.empty_variables_row('YY_8', 'y', 'text'),
    ]
    for row in rows[:2]:
        row['L1 group label'] = ''
    data.variables = rows

    data, warnings = pgroup.run_grouping(data, now=T0, level=2)
    assert warnings == []
    # No L2 groups exist yet, so the pass reads the L1 group names.
    assert data.variables[0]['L3 group name'] == 'M5_[L1]_[L3]'
    assert data.variables[1]['L3 group name'] == 'M5_[L1]_[L3]'
    assert data.variables[2]['L3 group name'] == ''
    assert data.variables[3]['L3 group name'] == ''


def test_run_grouping_level1_combines_group_weight(monkeypatch):
    data = map_core.new_map()
    r1 = _filled_row('M5_001a', 'M5_', '_001', group_type='grid-001,002')
    r1['Weight'] = '0.5'
    r1['L1 group label'] = ''
    r2 = _filled_row('M5_001b', 'M5_', '_001', group_type='grid-001,002')
    r2['Weight'] = '0.5'
    r2['L1 group label'] = ''
    r3 = _filled_row('M5_002', 'M5_', '_002', group_type='grid-001,002')
    r3['Weight'] = '0.5'
    r3['L1 group label'] = ''
    data.variables = [r1, r2, r3]

    captured = {}

    def _fake_detect(rows, type_mismatch_factor=None):
        captured['rows'] = rows
        return grouping_core.Detection(groups=(), assignment=(None,) * len(rows))

    monkeypatch.setattr(pgroup, 'detect_groups', _fake_detect)
    pgroup.run_grouping(data, now=T0, level=1)

    # Two synthetic rows: the two-member L1 group (0.75) and the single-member
    # L1 group (0.5).
    assert [r[3] for r in captured['rows']] == [0.75, 0.5]

