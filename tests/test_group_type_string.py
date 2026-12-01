from src.type_string.group_type_string import (
    GROUP_TYPE_BLOCK,
    GROUP_TYPE_GRID,
    GROUP_TYPE_MULTI_PUNCH,
    group_type_base,
    group_type_string,
    parse_group_type_string,
)


def test_group_type_base_all_catflag_is_multi_punch():
    assert group_type_base(
        ['numeric-code-catflag', 'numeric-code-catflag']) == GROUP_TYPE_MULTI_PUNCH
    # a single catflag member is also a multi-punch group
    assert group_type_base(['numeric-code-catflag']) == GROUP_TYPE_MULTI_PUNCH


def test_group_type_base_uniform_is_grid():
    assert group_type_base(['numeric', 'numeric']) == GROUP_TYPE_GRID
    assert group_type_base(['text', 'text']) == GROUP_TYPE_GRID


def test_group_type_base_mixed_is_block():
    assert group_type_base(['numeric', 'text']) == GROUP_TYPE_BLOCK


def test_group_type_string_grid_lists_sorted_iterative_parts():
    types = ['numeric'] * 3
    parts = ['002', '001', '010']
    assert group_type_string(types, parts) == 'grid-001,002,010'


def test_group_type_string_multi_punch():
    types = ['numeric-code-catflag', 'numeric-code-catflag']
    parts = ['2', '1']
    assert group_type_string(types, parts) == 'multi-punch-1,2'


def test_group_type_string_block():
    assert group_type_string(['numeric', 'text'], ['1', '2']) == 'block-1,2'


def test_group_type_string_sorts_numeric_before_alphabetic():
    assert group_type_string(['text', 'text'], ['B', '2', 'A', '10']) == \
        'grid-2,10,A,B'


def test_group_type_string_skips_empty_parts():
    assert group_type_string(['numeric'], ['', '001', '002']) == 'grid-001,002'


def test_group_type_string_encodes_reserved_characters_losslessly():
    result = group_type_string(['numeric', 'numeric'], ['A_B', 'A,B'])
    assert ' ' not in result
    base, parts = parse_group_type_string(result)
    assert base == GROUP_TYPE_GRID
    assert set(parts) == {'A_B', 'A,B'}


def test_parse_group_type_string_round_trips():
    assert parse_group_type_string('grid-001,002,010') == \
        (GROUP_TYPE_GRID, ['001', '002', '010'])
    assert parse_group_type_string('multi-punch-1,2') == \
        (GROUP_TYPE_MULTI_PUNCH, ['1', '2'])
    assert parse_group_type_string('block-1,2') == \
        (GROUP_TYPE_BLOCK, ['1', '2'])


def test_parse_group_type_string_without_slug():
    assert parse_group_type_string('grid') == (GROUP_TYPE_GRID, [])
    assert parse_group_type_string('multi-punch') == (GROUP_TYPE_MULTI_PUNCH, [])


def test_parse_group_type_string_unknown_base_is_returned_as_is():
    assert parse_group_type_string('unrecognized') == ('unrecognized', [])
    assert parse_group_type_string('') == ('', [])
