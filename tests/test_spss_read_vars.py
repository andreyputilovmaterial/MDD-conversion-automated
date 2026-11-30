import src.program_spss_read_vars as spss_read_vars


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


class FakePyreadstat:
    @staticmethod
    def read_sav(path, metadataonly=False, output_format=None):
        return None, FakeMeta()


def test_read_metadata_and_build_rows(monkeypatch):
    monkeypatch.setattr(spss_read_vars, '_load_pyreadstat', lambda: FakePyreadstat)

    names, labels, formats, measures = spss_read_vars.read_metadata('whatever.sav')

    assert names == ['Status', 'RespondentID', 'Q1']
    assert labels == FakeMeta.column_names_to_labels
    assert formats == FakeMeta.original_variable_types
    assert measures == FakeMeta.variable_measure

    rows = spss_read_vars.build_rows(names, labels, formats, measures)
    assert rows == [
        ('Status', 'Completion Indicator', 'numeric'),
        ('RespondentID', 'ID', 'text'),
        ('Q1', 'Question 1', 'date'),
    ]


def test_write_csv(tmp_path):
    rows = [
        ('Status', 'Completion Indicator', 'numeric'),
        ('RespondentID', 'ID', 'text'),
    ]
    out = tmp_path / 'out.csv'
    spss_read_vars.write_csv(rows, str(out))

    text = out.read_text(encoding='utf-8')
    assert 'Variable name,Label,Type' in text
    assert 'Status,Completion Indicator,numeric' in text
    assert 'RespondentID,ID,text' in text


def test_build_rows_tolerates_missing_metadata():
    rows = spss_read_vars.build_rows(['X'], {}, {}, {})
    assert rows == [('X', '', '')]
