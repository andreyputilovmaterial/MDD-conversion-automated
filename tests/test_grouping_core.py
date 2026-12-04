import string

import pytest

from src.grouping import grouping_core


def _unrelated(count):
    """Build names that share no common prefix of length >= 2.

    Distinctiveness is measured against the whole dataset, so a realistic
    group must be rare relative to the other names. These filler names have a
    unique two-character leading pair, so they never form groups themselves.
    """
    alphabet = string.ascii_uppercase + string.digits  # 36 symbols
    names = []
    for i in range(count):
        names.append('%c%c_%d' % (alphabet[i // 36], alphabet[i % 36], i))
    return names


def _group_by_name(names, labels=None):
    labels = labels or [''] * len(names)
    rows = [(n, l, 'text') for n, l in zip(names, labels)]
    det = grouping_core.detect_groups(rows)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[names[i]] = det.groups[gi].base if gi is not None else None
    return result


def test_single_letter_prefix_is_not_grouped():
    # COMP and CensusRegion share only a one-letter "C" prefix.
    names = _unrelated(200) + ['COMP', 'CensusRegion']
    groups = _group_by_name(names)
    assert groups['COMP'] is None
    assert groups['CensusRegion'] is None


def test_d_prefix_is_not_grouped():
    # A one-letter "D" prefix must not pull derived variables together.
    names = _unrelated(200) + ['DV_Month', 'DV_Quarter', 'DV_Age', 'DV_IncomeNets']
    groups = _group_by_name(names)
    for n in ['DV_Month', 'DV_Quarter', 'DV_Age', 'DV_IncomeNets']:
        assert groups[n] is None


def test_single_letter_q_prefix_is_not_grouped():
    # Two different questions that share only a "Q" prefix stay ungrouped.
    names = _unrelated(200) + ['Q10_FirstAd', 'Q83_DecisionMaker']
    groups = _group_by_name(names)
    assert groups['Q10_FirstAd'] is None
    assert groups['Q83_DecisionMaker'] is None


def test_strong_alphabetic_stem_still_groups():
    # Rows sharing a real multi-character stem group together.
    names = _unrelated(200) + [
        'ColorPreference_Red', 'ColorPreference_Blue', 'ColorPreference_Green']
    groups = _group_by_name(names)
    assert groups['ColorPreference_Red'] == 'ColorPreference'
    assert groups['ColorPreference_Blue'] == 'ColorPreference'
    assert groups['ColorPreference_Green'] == 'ColorPreference'


def test_meaningful_numeric_group_still_groups():
    names = _unrelated(200) + ['DataCollection_001', 'DataCollection_002']
    groups = _group_by_name(names)
    assert groups['DataCollection_001'] == 'DataCollection'
    assert groups['DataCollection_002'] == 'DataCollection'


def test_type_mismatch_does_not_group_by_default():
    # A balanced stem shared across two different types does not group by
    # default: with no clear type majority the mixed candidate is penalised per
    # mismatched row and falls below the score threshold.
    names = ['QA1_001', 'QA1_002', 'QA1_003', 'QA1_004', 'QA1_005',
             'QA1_006', 'QA1_007', 'QA1_008', 'QA1_009', 'QA1_010']
    types = ['catflag'] * 5 + ['numeric-codes'] * 5
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    for n in names:
        assert result[n] is None


def test_type_mismatch_factor_can_be_overridden():
    # The catastrophic default is only a scoring factor, not a hard rejection:
    # an explicit type_mismatch_factor (the CLI override) lets the same mixed
    # family group again.
    names = ['QA1_001', 'QA1_002', 'QA1_003', 'QA1_004', 'QA1_005',
             'QA1_006', 'QA1_007', 'QA1_008', 'QA1_009', 'QA1_010']
    types = ['catflag'] * 5 + ['numeric-codes'] * 5
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows, type_mismatch_factor=1.0)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    for n in names:
        assert result[n] == 'QA1'


def test_mixed_type_majority_recovers_homogeneous_group():
    # A clear type majority (8 of one type) groups on its own by default; the
    # lone different-type row is left as a singleton.
    names = ['QA1_001', 'QA1_002', 'QA1_003', 'QA1_004', 'QA1_005',
             'QA1_006', 'QA1_007', 'QA1_008', 'QA1_009']
    types = ['catflag'] * 8 + ['numeric-codes']
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    for n in names[:8]:
        assert result[n] == 'QA1'
    assert result[names[8]] is None


def test_mixed_type_single_minority_recovers_majority():
    # Three rows of one type and one of another: the three group together and
    # the odd one stays a singleton.
    names = ['QA1_001', 'QA1_002', 'QA1_003', 'QA1_004']
    types = ['catflag'] * 3 + ['numeric-codes']
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    for n in names[:3]:
        assert result[n] == 'QA1'
    assert result[names[3]] is None


def test_mixed_type_high_factor_merges_majority():
    # With the factor at 1.0 (no penalty) the lone different-type row joins the
    # majority into a single mixed group.
    names = ['QA1_001', 'QA1_002', 'QA1_003', 'QA1_004', 'QA1_005',
             'QA1_006', 'QA1_007', 'QA1_008', 'QA1_009']
    types = ['catflag'] * 8 + ['numeric-codes']
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows, type_mismatch_factor=1.0)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    for n in names:
        assert result[n] == 'QA1'


def test_type_mismatch_per_row_penalty_merges_two_plus_one():
    # The per-row type charge is small enough that a single odd-type row joins a
    # 2-row majority at the relaxed factor (the L1+ default): the marginal size
    # gain of the third row outweighs one mismatched row.
    names = ['QA1_001', 'QA1_002', 'QA1_003']
    types = ['catflag'] * 2 + ['numeric-codes']
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows, type_mismatch_factor=0.85)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    for n in names:
        assert result[n] == 'QA1'


def test_type_mismatch_per_row_penalty_splits_three_plus_one():
    # The same odd row does NOT join a 3-row majority at the same relaxed factor:
    # the marginal size gain of the fourth row is smaller than the per-row type
    # charge, so the 3 group and the odd row is left as a singleton.
    names = ['QA1_001', 'QA1_002', 'QA1_003', 'QA1_004']
    types = ['catflag'] * 3 + ['numeric-codes']
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows, type_mismatch_factor=0.85)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    for n in names[:3]:
        assert result[n] == 'QA1'
    assert result[names[3]] is None


def test_type_mismatch_per_row_penalty_merges_strong_three_plus_one():
    # A very strong name match (long, rare prefix) outweighs the per-row type
    # charge for a 3+1 pattern, so the odd row joins at the same relaxed factor.
    names = ['ZXColorGrid_001', 'ZXColorGrid_002', 'ZXColorGrid_003',
             'ZXColorGrid_004']
    types = ['catflag'] * 3 + ['numeric-codes']
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows, type_mismatch_factor=0.85)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    for n in names:
        assert result[n] == 'ZXColorGrid'


def test_type_mismatch_per_row_penalty_splits_five_plus_one():
    # A single odd-type row never joins a 5+ majority at the relaxed factor: the
    # marginal size gain is too small, so the majority groups and the odd row
    # stays detached.
    names = ['QA1_%03d' % i for i in range(1, 7)]
    types = ['catflag'] * 5 + ['numeric-codes']
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows, type_mismatch_factor=0.85)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    for n in names[:5]:
        assert result[n] == 'QA1'
    assert result[names[5]] is None


def test_type_mismatch_no_majority_does_not_group():
    # A mix with no clear type majority (1+1) is charged the fixed balance
    # penalty and stays ungrouped even at the relaxed higher-level factor.
    names = ['QA1_001', 'QA1_002']
    types = ['catflag', 'numeric-codes']
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows, type_mismatch_factor=0.85)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    assert result['QA1_001'] is None
    assert result['QA1_002'] is None


def test_numeric_grid_recovered_from_nested_prefix():
    # A purely-numeric grid (QA1_001..003) that shares its prefix with a
    # nested grid (QA1_Nets_*) is still recovered as its own group: the digit
    # run "001" is one atom, so the numeric grid has no longer prefix of its
    # own and would otherwise be swallowed by the mixed nested bucket.
    names = ['QA1_001', 'QA1_002', 'QA1_003',
             'QA1_Nets_001_000', 'QA1_Nets_001_001',
             'QA1_Nets_001_002', 'QA1_Nets_001_003']
    types = ['numeric-codes'] * 3 + ['catflag'] * 4
    rows = [(n, '', t) for n, t in zip(names, types)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows)
    result = {}
    for i, gi in enumerate(det.assignment):
        result[rows[i][0]] = det.groups[gi].base if gi is not None else None
    for n in names[:3]:
        assert result[n] == 'QA1'
    for n in names[3:]:
        assert result[n] is not None


def test_generic_row_marker_folds_into_iterative_part():
    # "r" before a number in many distinct stems is a generic row marker, so it
    # belongs to the iterative part: C4r1 -> C4 + r1, not C4r + 1. The "C4a"
    # stem also exercises the marked-numeric recovery, because C4ar1 shares the
    # "C4" prefix with C4r1.
    names = []
    for stem in ['C4', 'C7', 'S8', 'C4a']:
        names += ['%sr%d' % (stem, i) for i in range(1, 9)]
    rows = [(n, '', 'text') for n in names]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows)
    by_prefix = {g.prefix: g for g in det.groups}
    for stem in ['C4', 'C7', 'S8', 'C4a']:
        g = by_prefix[stem]
        members = {names[i] for i in g.member_indices}
        iters = {grouping_core.describe_member(g, n, '').name_iterative
                 for n in members}
        assert members == {'%sr%d' % (stem, i) for i in range(1, 9)}
        assert iters == {'r%d' % i for i in range(1, 9)}


def test_generic_column_marker_folds_into_iterative_part():
    # "c" before a number in many distinct stems is a generic column marker, so
    # it belongs to the iterative part: C14Ar10c1 -> C14Ar10 + c1.
    names = []
    for stem in ['C14Ar10', 'C14Ar11', 'Q3r5', 'Q3r6']:
        names += ['%sc%d' % (stem, i) for i in range(1, 6)]
    rows = [(n, '', 'text') for n in names]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows)
    by_prefix = {g.prefix: g for g in det.groups}
    for stem in ['C14Ar10', 'C14Ar11', 'Q3r5', 'Q3r6']:
        g = by_prefix[stem]
        members = {names[i] for i in g.member_indices}
        iters = {grouping_core.describe_member(g, n, '').name_iterative
                 for n in members}
        assert members == {'%sc%d' % (stem, i) for i in range(1, 6)}
        assert iters == {'c%d' % i for i in range(1, 6)}


def test_single_stem_letter_not_treated_as_marker():
    # A letter before a number in only one stem is not a generic marker, so it
    # stays in the prefix: FooX1 -> FooX + 1, not Foo + X1.
    names = ['FooX1', 'FooX2', 'FooX3', 'FooX4', 'FooX5']
    rows = [(n, '', 'text') for n in names]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows)
    g = [g for g in det.groups if g.prefix == 'FooX']
    assert len(g) == 1
    iters = {grouping_core.describe_member(g[0], n, '').name_iterative
             for n in names}
    assert iters == {'1', '2', '3', '4', '5'}


def test_group_name_includes_suffix():
    # A constant trailing part stays in the group name, so the group keeps the
    # suffix (not just the stripped prefix).
    names = _unrelated(200) + [
        'M5_001_001', 'M5_002_001', 'M5_003_001',
    ]
    groups = _group_by_name(names)
    assert groups['M5_001_001'] == 'M5_001'
    assert groups['M5_002_001'] == 'M5_001'
    assert groups['M5_003_001'] == 'M5_001'


def test_suffix_differentiated_groups_get_distinct_names():
    # Two grids that share a prefix but differ only in their constant suffix
    # must become two differently-named groups, each with a unique iterative
    # part and an identical common prefix+suffix across its members.
    brands = ['%03d' % i for i in range(1, 13)]   # 12 brands
    nets = ['001', '002']
    grid = ['M5_%s_%s' % (b, n) for b in brands for n in nets]
    names = _unrelated(200) + grid
    rows = [(n, '', 'text') for n in names]
    det = grouping_core.detect_groups(rows)

    grid_groups = [g for g in det.groups if g.prefix == 'M5_']
    assert len(grid_groups) == 2
    assert {g.base for g in grid_groups} == {'M5_001', 'M5_002'}

    for g in grid_groups:
        mids = [grouping_core.describe_member(g, names[i], '').name_iterative
                for i in g.member_indices]
        assert len(mids) == len(set(mids))
        for i in g.member_indices:
            assert names[i].startswith(g.prefix)
            assert names[i].endswith(g.suffix)


def test_duplicate_variable_names_raise():
    rows = [('Foo_001', '', 'text'), ('Foo_001', '', 'text'),
            ('Foo_002', '', 'text')]
    with pytest.raises(ValueError):
        grouping_core.detect_groups(rows)


def test_iterative_kind_of_numeric_fixed():
    assert grouping_core.iterative_kind_of(['001', '002', '003']) == 'numeric-fixed'


def test_iterative_kind_of_numeric_variable_width():
    assert grouping_core.iterative_kind_of(['1', '10', '100']) == 'numeric'


def test_iterative_kind_of_alphabetic():
    assert grouping_core.iterative_kind_of(['A', 'B', 'C']) == 'alphabetic'


def test_iterative_kind_of_mixed():
    assert grouping_core.iterative_kind_of(['A1', 'B2']) == 'mixed'


def test_iterative_kind_of_ignores_empty_and_blank():
    assert grouping_core.iterative_kind_of(['', '001', None]) == 'numeric-fixed'
    assert grouping_core.iterative_kind_of([]) == 'mixed'


def test_common_suffix_ignores_mid_word_overlap():
    # "le" is shared by Google/Apple/Nestle but is mid-word, so it must not be
    # treated as a common suffix.
    assert grouping_core.common_suffix_string(['Google', 'Apple', 'Nestle']) == ''


def test_common_suffix_accepts_separate_word():
    # A genuinely separate trailing word is a valid common suffix; the leading
    # separating space is kept as part of the boundary.
    assert grouping_core.common_suffix_string(
        ['Google company', 'Apple company']) == ' company'


def test_common_suffix_recovers_truncated_tail():
    labels = [
        'B6 - Nike - How likely are you to recomme',
        'B6 - Coca Cola - How likely are you to re',
        'B6 - Tesla - How likely are you to recomm',
        'B6 - Disney - How likely are you to recom',
        'B6 - Google - How likely are you to recom',
        "B6 - Anthropic's Claude - How likely are ",
    ]
    assert grouping_core.common_suffix_string(labels) == ' - How likely are '


def test_common_prefix_stops_at_word_boundary():
    # The prefix must not cut a word in half (CocaCola vs CocaZero share "Coca"
    # only mid-word), but a complete word stays (Yes A vs Yes-B share "Yes").
    assert grouping_core.common_prefix_chars(['CocaCola', 'CocaZero']) == 0
    assert grouping_core.common_prefix_chars(['Yes A', 'Yes-B']) == 3


def test_label_iterative_excludes_truncated_suffix():
    # End-to-end: a truncated constant tail must be recovered as the label
    # suffix so the brand stays in the iterative part instead of leaking the
    # question text into it.
    names = ['Q6_%03d' % i for i in range(1, 7)]
    labels = [
        'B6 - Nike - How likely are you to recomme',
        'B6 - Coca Cola - How likely are you to re',
        'B6 - Tesla - How likely are you to recomm',
        'B6 - Disney - How likely are you to recom',
        'B6 - Google - How likely are you to recom',
        "B6 - Anthropic's Claude - How likely are ",
    ]
    rows = [(n, l, 'text') for n, l in zip(names, labels)]
    rows += [(n, '', 'text') for n in _unrelated(200)]
    det = grouping_core.detect_groups(rows)
    q6 = [g for g in det.groups if g.prefix == 'Q6_']
    assert len(q6) == 1
    g = q6[0]
    mids = sorted(
        grouping_core.describe_member(g, rows[i][0], rows[i][1]).label_iterative
        for i in g.member_indices)
    assert mids == sorted(['Nike', 'Coca Cola', 'Tesla', 'Disney', 'Google',
                           "Anthropic's Claude"])
