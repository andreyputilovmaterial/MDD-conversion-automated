from src.map import map_core


def test_merge_orders_fresh_file_is_current_order():
    result = map_core.merge_orders([], ['A', 'B', 'C'])
    assert result == [
        ('A', map_core.STATUS_NEW),
        ('B', map_core.STATUS_NEW),
        ('C', map_core.STATUS_NEW),
    ]


def test_merge_orders_unchanged_file_is_all_current():
    result = map_core.merge_orders(['A', 'B'], ['A', 'B'])
    assert result == [
        ('A', map_core.STATUS_CURRENT),
        ('B', map_core.STATUS_CURRENT),
    ]


def test_merge_orders_inserts_new_between_neighbours():
    result = map_core.merge_orders(['A', 'C'], ['A', 'B', 'C'])
    assert result == [
        ('A', map_core.STATUS_CURRENT),
        ('B', map_core.STATUS_NEW),
        ('C', map_core.STATUS_CURRENT),
    ]


def test_merge_orders_keeps_removed_as_historic_in_place():
    result = map_core.merge_orders(['A', 'B', 'C'], ['A', 'C'])
    assert result == [
        ('A', map_core.STATUS_CURRENT),
        ('B', map_core.STATUS_HISTORIC),
        ('C', map_core.STATUS_CURRENT),
    ]


def test_merge_orders_reorder_keeps_all_rows_once():
    result = map_core.merge_orders(['X', 'Y'], ['Y', 'X'])
    names = [n for n, _s in result]
    assert names == ['Y', 'X']
    assert [s for _n, s in result] == [map_core.STATUS_CURRENT, map_core.STATUS_CURRENT]


def test_merge_orders_historic_leading_and_trailing():
    result = map_core.merge_orders(['OLD', 'A', 'B', 'NEW'], ['A', 'B'])
    names = [n for n, _s in result]
    assert names == ['OLD', 'A', 'B', 'NEW']
    assert result[0][1] == map_core.STATUS_HISTORIC
    assert result[3][1] == map_core.STATUS_HISTORIC


def test_merge_orders_no_common_appends_historic_at_end():
    result = map_core.merge_orders(['H1', 'H2'], ['A', 'B'])
    names = [n for n, _s in result]
    assert names == ['A', 'B', 'H1', 'H2']


def test_merge_orders_new_and_removed_in_same_gap():
    # B was removed, A_003 was inserted between A_002 and C: the new row keeps
    # its exact SPSS position and the historic row yields to it.
    result = map_core.merge_orders(['A_002', 'B', 'C'], ['A_002', 'A_003', 'C'])
    names = [n for n, _s in result]
    assert names == ['A_002', 'A_003', 'B', 'C']


def test_empty_variables_row_has_all_columns():
    row = map_core.empty_variables_row('X', 'lbl', 'text', '1')
    assert set(row.keys()) == set(map_core.VARIABLES_COLS)
    assert row['Variable name'] == 'X'
    assert row['Weight'] == '1'


def test_empty_variables_row_defaults_weight_to_1():
    row = map_core.empty_variables_row('X', 'lbl', 'text')
    assert row['Weight'] == '1'


def test_normalise_weight_blank_defaults_to_1():
    assert map_core.normalise_weight('') == '1'
    assert map_core.normalise_weight('   ') == '1'
    assert map_core.normalise_weight(None) == '1'
    assert map_core.normalise_weight('2') == '2'
    assert map_core.normalise_weight(' 2.5 ') == '2.5'


def test_now_iso_includes_tz_offset():
    ts = map_core.now_iso()
    # ISO 8601 with a +HH:MM / -HH:MM offset (or Z).
    assert '+' in ts or ts.endswith('Z') or '-' in ts[10:]


def test_l1_group_name_round_trips():
    assert map_core.l1_group_name('DataCollection_', '_000') == \
        'DataCollection_[L1]_000'
    assert map_core.split_l1_group_name('DataCollection_[L1]_000') == \
        ('DataCollection_', '_000')


def test_split_l1_group_name_without_separator():
    assert map_core.split_l1_group_name('DataCollection') == ('DataCollection', '')
    assert map_core.split_l1_group_name('') == ('', '')


def test_l1_group_label_strips_separators_and_joins():
    assert map_core.l1_group_label('Previx - ', ' - suffix') == \
        'Previx - {L1} - suffix'
    assert map_core.l1_group_label('Previx :', 'suffix') == \
        'Previx - {L1} - suffix'
    assert map_core.l1_group_label('How much ', ' - agree') == \
        'How much - {L1} - agree'


def test_l1_group_label_omits_blank_suffix():
    assert map_core.l1_group_label('Previx - ', '') == 'Previx - {L1}'
    assert map_core.l1_group_label('Previx - ', '   ') == 'Previx - {L1}'


def test_l1_group_label_omits_blank_prefix():
    assert map_core.l1_group_label('', ' - suffix') == '{L1} - suffix'
    assert map_core.l1_group_label('', '') == '{L1}'
def test_level_columns_order():
    assert map_core.level_columns(1) == [
        'L1 group name', 'L1 group label', 'L1 group type',
        'L1 iter', 'L1 iter label', 'L1 group score',
    ]
    assert map_core.level_columns(2) == [
        'L2 group name', 'L2 group label', 'L2 group type',
        'L2 iter', 'L2 iter label', 'L2 group score',
    ]


def test_variables_columns_grows_per_level():
    assert map_core.variables_columns(1) == map_core.VARIABLES_COLS
    assert map_core.variables_columns(1) == (
        ['Variable name', 'Label', 'Type', 'Weight']
        + map_core.level_columns(1)
        + ['Status', 'First discovered', 'First modified', 'Issues']
    )
    cols = map_core.variables_columns(2)
    assert cols.index('L1 group score') < cols.index('L2 group name')
    assert cols.index('L2 group score') < cols.index('Status')
    assert len(cols) == len(map_core.variables_columns(1)) + 6


def test_group_name_and_split_generalise_per_level():
    assert map_core.group_name(2, 'M5_[L1]_', '') == 'M5_[L1]_[L2]'
    assert map_core.split_group_name(2, 'M5_[L1]_[L2]') == ('M5_[L1]_', '')
    assert map_core.group_name(3, 'M5_', '_001') == 'M5_[L3]_001'
    assert map_core.split_group_name(3, 'M5_[L3]_001') == ('M5_', '_001')


def test_group_label_generalises_per_level():
    assert map_core.group_label(2, 'M5 - {L1} - ', '') == 'M5 - {L1} - {L2}'
    assert map_core.group_label(2, '', '') == '{L2}'
    assert map_core.group_label(2, 'M5', 'agree') == 'M5 - {L2} - agree'

