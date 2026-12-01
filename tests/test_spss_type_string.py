from src.type_string.spss_type_string import (
    parse_type_string,
    type_string,
)


def test_string_formats_map_to_text():
    assert type_string('A10') == 'text'
    assert type_string('A255') == 'text'
    assert type_string('AHEX12') == 'text'


def test_numeric_formats_map_to_numeric():
    assert type_string('F8.2') == 'numeric'
    assert type_string('F8.0') == 'numeric'
    assert type_string('COMMA10.2') == 'numeric'
    assert type_string('DOLLAR12.2') == 'numeric'
    assert type_string('E12.2') == 'numeric'
    assert type_string('CCA12.2') == 'numeric'


def test_date_time_formats_map_to_date():
    for spec in (
        'DATE11',
        'ADATE10',
        'EDATE10',
        'JDATE10',
        'SDATE10',
        'TIME8',
        'DATETIME23.2',
        'DTIME8',
        'WKDAY',
        'MONTH',
        'MOYR',
        'QYR',
        'WKYR',
    ):
        assert type_string(spec) == 'date', spec


def test_unknown_formats_map_to_empty_string():
    assert type_string(None) == ''
    assert type_string('') == ''


def test_case_and_whitespace_insensitive():
    assert type_string('  f8.2  ') == 'numeric'
    assert type_string('a12') == 'text'
    assert type_string('date11') == 'date'


def test_measure_is_accepted_but_does_not_change_default_wording():
    assert type_string('F8.2', measure='scale') == 'numeric'
    assert type_string('A10', measure='nominal') == 'text'


def test_value_labels_are_appended_as_a_readable_slug():
    assert type_string('F8.0', value_labels={1: 'Male', 2: 'Female'}) == \
        'numeric-codes-1=Male,2=Female'
    assert type_string('F8.0', value_labels={2: 'No', 1: 'Yes'}) == \
        'numeric-codes-1=Yes,2=No'
    assert type_string('A10', value_labels={'a': 'Yes', 'b': 'No'}) == \
        'text-codes-a=Yes,b=No'


def test_value_labels_are_whitespace_free():
    result = type_string('F8.0', value_labels={1: "Don't know", 2: 'Male'})
    assert not any(ch.isspace() for ch in result)
    assert result == "numeric-codes-1=Don't_know,2=Male"


def test_different_value_label_sets_produce_different_types():
    male_female = type_string('F8.0', value_labels={1: 'Male', 2: 'Female'})
    ethnicity = type_string('F8.0', value_labels={1: 'White', 2: 'AA', 3: 'Asian'})
    assert male_female != ethnicity


def test_value_label_codes_canonicalise_integral_floats():
    assert type_string('F8.0', value_labels={1: 'Male'}) == \
        type_string('F8.0', value_labels={1.0: 'Male'})


def test_no_value_labels_leaves_default_wording_unchanged():
    assert type_string('F8.0', value_labels=None) == 'numeric'
    assert type_string('F8.0', value_labels={}) == 'numeric'


def test_parse_type_string_round_trips():
    assert parse_type_string('numeric-codes-1=Male,2=Female') == \
        ('numeric', {1: 'Male', 2: 'Female'})
    assert parse_type_string('text-codes-a=Yes,b=No') == \
        ('text', {'a': 'Yes', 'b': 'No'})
    assert parse_type_string('numeric') == ('numeric', {})
    assert parse_type_string('') == ('', {})


def test_value_labels_with_reserved_characters_round_trip():
    labels = {1: 'A_B,C=D%', 2: 'other'}
    encoded = type_string('F8.0', value_labels=labels)
    assert ' ' not in encoded
    base, decoded = parse_type_string(encoded)
    assert base == 'numeric'
    assert decoded == labels


def test_numeric_flag_codes_get_explicit_catflag_wording():
    assert type_string('F8.0', value_labels={1: 'Yes'}) == 'numeric-code-catflag'
    assert type_string('F8.0', value_labels={0: 'No', 1: 'Yes'}) == \
        'numeric-code-catflag'
    assert type_string('F8.0', value_labels={1.0: 'Checked'}) == \
        'numeric-code-catflag'


def test_non_flag_codes_keep_the_generic_slug():
    assert type_string('F8.0', value_labels={1: 'Yes', 2: 'No'}) == \
        'numeric-codes-1=Yes,2=No'
    assert type_string('F8.0', value_labels={0: 'No'}) == 'numeric-codes-0=No'
    assert type_string('F8.0', value_labels={1: 'Yes', 98: "Don't know"}) == \
        "numeric-codes-1=Yes,98=Don't_know"


def test_string_flag_codes_are_not_catflag():
    assert type_string('A10', value_labels={'1': 'Yes', '0': 'No'}) == \
        'text-codes-0=No,1=Yes'
