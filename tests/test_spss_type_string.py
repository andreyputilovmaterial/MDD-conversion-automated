from src.type_string.spss_type_string import type_string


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
