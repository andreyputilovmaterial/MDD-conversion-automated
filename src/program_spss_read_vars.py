#!/usr/bin/env python3
"""CLI entry point: read variable metadata from an SPSS .sav file, write CSV.

Output CSV columns are exactly the three the ``group`` program reads:
``Variable name``, ``Label``, ``Type``. The ``Type`` wording comes from
``spss_type_string.type_string`` (edit that module to change the wording).

Requires the optional ``pyreadstat`` package at runtime; it is imported lazily
so the bundle still builds and runs every other program without it.
"""

import argparse
import csv
import sys

if __package__:
    # package context: `python -m src.program_spss_read_vars`, or imported via the pinliner bundle
    from .type_string.spss_type_string import type_string
else:
    # flat context: inlined with no parent package
    from type_string.spss_type_string import type_string

STDOUT_COLOR_GREEN = "\033[32m"
STDOUT_COLOR_RESET = "\033[0m"

OUTPUT_COLS = ['Variable name', 'Label', 'Type']


def _load_pyreadstat():
    try:
        import pyreadstat
    except ImportError as e:
        raise ImportError(
            'Reading .sav files requires the optional "pyreadstat" package. '
            'Install it with: pip install pyreadstat'
        ) from e
    return pyreadstat


def read_metadata(path):
    """Read variable metadata from an SPSS .sav file.

    Returns ``(names, labels, formats, measures)`` where ``names`` is a list of
    variable names (in file order) and ``labels``/``formats``/``measures`` are
    dicts keyed by variable name (empty dict when the file does not provide
    that metadata).
    """
    pyreadstat = _load_pyreadstat()
    # output_format="dict" returns numpy arrays instead of a pandas DataFrame,
    # so this program does not need pandas (only pyreadstat + numpy + narwhals).
    _df, meta = pyreadstat.read_sav(path, metadataonly=True, output_format='dict')

    names = list(meta.column_names)

    labels = getattr(meta, 'column_names_to_labels', None)
    if not labels:
        column_labels = getattr(meta, 'column_labels', None) or []
        labels = dict(zip(names, column_labels))

    formats = getattr(meta, 'original_variable_types', None) or {}
    measures = getattr(meta, 'variable_measure', None) or {}

    return names, labels, formats, measures


def build_rows(names, labels, formats, measures=None):
    """Turn raw metadata into ``(name, label, type)`` row tuples.

    ``labels``/``formats``/``measures`` are dicts keyed by variable name (any
    of them may be ``None`` or missing keys). ``type`` is produced by
    ``spss_type_string.type_string``.
    """
    labels = labels or {}
    formats = formats or {}
    measures = measures or {}

    rows = []
    for name in names:
        label = labels.get(name) or ''
        typ = type_string(formats.get(name), measures.get(name))
        rows.append((name, label, typ))
    return rows


def write_csv(rows, path):
    """Write ``(name, label, type)`` rows to ``path`` as CSV."""
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(OUTPUT_COLS)
        writer.writerows(rows)


def entry_point(*argcs, **kwargs):
    parser = argparse.ArgumentParser(
        description="Read variable metadata from an SPSS .sav file and write a CSV",
        prog='spss_read_vars',
    )
    parser.add_argument(
        '--input',
        type=str,
        required=True,
        help='Input SPSS .sav file',
    )
    parser.add_argument(
        '--output',
        type=str,
        help='Output CSV (default: INPUT with a .variables.csv suffix)',
    )
    args, _ = parser.parse_known_args()

    in_path = args.input
    out_path = args.output
    if not out_path:
        out_path = in_path.rsplit('.', 1)[0] + '.variables.csv'

    names, labels, formats, measures = read_metadata(in_path)
    rows = build_rows(names, labels, formats, measures)
    write_csv(rows, out_path)

    print(f'{STDOUT_COLOR_GREEN}Read {len(rows)} variables from "{in_path}"{STDOUT_COLOR_RESET}')
    print(f'{STDOUT_COLOR_GREEN}saving as "{out_path}"{STDOUT_COLOR_RESET}')
    return 0


if __name__ == '__main__':
    sys.exit(entry_point())
