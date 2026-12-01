#!/usr/bin/env python3
"""CLI entry point: read variable metadata from an SPSS .sav file into the conversion map.

The conversion map is a single ``.xlsx`` file (see :mod:`map.map_core`) that is
updated in place by both this program and ``group``. This program fills the
``variables`` sheet with ``Variable name`` / ``Label`` / ``Type`` (the ``Type``
wording comes from ``spss_type_string.type_string``) and updates the
``overview`` sheet with the source file name, its resolved path and the update
time.

Requires the optional ``pyreadstat`` and ``openpyxl`` packages at runtime; both
are imported lazily so the bundle still builds and runs every other program
without them.
"""

import argparse
import os
import sys

if __package__:
    # package context: `python -m src.program_spss_read_vars`, or imported via the pinliner bundle
    from .type_string.spss_type_string import type_string
    from .map import map_core
    from .map import xlsx_io
else:
    # flat context: inlined with no parent package
    from type_string.spss_type_string import type_string
    from map import map_core
    from map import xlsx_io

STDOUT_COLOR_GREEN = "\033[32m"
STDOUT_COLOR_RESET = "\033[0m"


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

    Returns ``(names, labels, formats, measures, value_labels)`` where ``names``
    is a list of variable names (in file order) and ``labels``/``formats``/
    ``measures``/``value_labels`` are dicts keyed by variable name (empty dict
    when the file does not provide that metadata).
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
    value_labels = getattr(meta, 'variable_value_labels', None) or {}

    return names, labels, formats, measures, value_labels


def build_rows(names, labels, formats, measures=None, value_labels=None):
    """Turn raw metadata into ``(name, label, type)`` row tuples.

    ``labels``/``formats``/``measures``/``value_labels`` are dicts keyed by
    variable name (any of them may be ``None`` or missing keys). ``type`` is
    produced by ``spss_type_string.type_string``.
    """
    labels = labels or {}
    formats = formats or {}
    measures = measures or {}
    value_labels = value_labels or {}

    rows = []
    for name in names:
        label = labels.get(name) or ''
        typ = type_string(formats.get(name), measures.get(name),
                          value_labels.get(name))
        rows.append((name, label, typ))
    return rows


def update_map_with_spss(data, rows, source_name, source_path, now=None):
    """Update a :class:`MapData` with metadata read from an SPSS file.

    ``rows`` is a list of ``(name, label, type)`` tuples in SPSS order.
    Existing rows are kept (nothing is removed); new rows are inserted at their
    SPSS position. Returns the same ``data`` object, mutated in place.
    """
    now = now or map_core.now_iso()

    current = {name: (label, typ) for (name, label, typ) in rows}
    current_names = [name for (name, _label, _typ) in rows]

    existing_by_name = {row['Variable name']: row for row in data.variables}
    existing_names = [row['Variable name'] for row in data.variables]

    order = map_core.merge_orders(existing_names, current_names)

    new_vars = []
    for name, status in order:
        if status == map_core.STATUS_HISTORIC:
            row = dict(existing_by_name[name])
            row['Status'] = map_core.STATUS_HISTORIC
            if not row.get('First discovered'):
                row['First discovered'] = now
            if not row.get('First modified'):
                row['First modified'] = now
            new_vars.append(row)
            continue

        label, typ = current[name]
        if status == map_core.STATUS_NEW:
            row = map_core.empty_variables_row(name, label, typ)
            row['Status'] = map_core.STATUS_NEW
            row['First discovered'] = now
            row['First modified'] = now
        else:  # STATUS_CURRENT
            old = existing_by_name[name]
            row = dict(old)
            row['Status'] = map_core.STATUS_CURRENT
            if not row.get('First discovered'):
                row['First discovered'] = now
            if not row.get('First modified'):
                row['First modified'] = now

            changed = (old.get('Label', '') != label) or (old.get('Type', '') != typ)
            if changed and row['First modified'] == row['First discovered']:
                # First modification after discovery.
                row['First modified'] = now
            row['Label'] = label
            row['Type'] = typ
        new_vars.append(row)

    data.variables = new_vars
    data.overview[map_core.OVERVIEW_KEY_SOURCE_NAME] = source_name
    data.overview[map_core.OVERVIEW_KEY_SOURCE_PATH] = source_path
    data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED] = now
    data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED_BY] = 'spss_read_vars'
    return data


def entry_point(*argcs, **kwargs):
    parser = argparse.ArgumentParser(
        description="Read variable metadata from an SPSS .sav file and update the conversion map",
        prog='spss_read_vars',
    )
    parser.add_argument(
        '--input',
        type=str,
        required=True,
        help='Input SPSS .sav file',
    )
    parser.add_argument(
        '--map',
        type=str,
        required=True,
        help='Conversion map .xlsx file (updated in place)',
    )
    args, _ = parser.parse_known_args()

    in_path = os.path.abspath(args.input)
    map_path = os.path.abspath(args.map)

    names, labels, formats, measures, value_labels = read_metadata(in_path)
    rows = build_rows(names, labels, formats, measures, value_labels)

    source_path = in_path
    source_name = os.path.basename(source_path)

    data = xlsx_io.load_map(map_path) if os.path.exists(map_path) else map_core.new_map()
    update_map_with_spss(data, rows, source_name, source_path)
    xlsx_io.save_map(map_path, data)

    print(f'Read {len(rows)} variables from "{in_path}"')
    print(f'{STDOUT_COLOR_GREEN}saving as "{map_path}"{STDOUT_COLOR_RESET}')
    return 0


if __name__ == '__main__':
    sys.exit(entry_point())
