#!/usr/bin/env python3
"""CLI entry point: fill the grouping columns in the conversion map (.xlsx).

The conversion map is a single ``.xlsx`` file (see :mod:`map.map_core`) that is
updated in place by both this program and ``spss_read_vars``. This program reads
the ``variables`` sheet, runs :func:`grouping.grouping_core.detect_groups`, and
writes the grouping columns back.

Behaviour:

- fresh map (no ``L1 group`` values yet) -> group every row, exactly as before;
- partially filled map -> leave already-filled rows untouched and only fill the
  unfilled rows (extending existing groups where a new row clearly fits, and
  detecting new groups among the remaining rows).

When an existing group has no detectable common prefix/suffix ("struggles"), the
program prints a red warning and records it in the ``Issues`` column of the
affected rows instead of extending that group.
"""

import argparse
import os
import sys

if __package__:
    # package context: `python -m src.program_group_variables`, or imported via the pinliner bundle
    from .grouping.grouping_core import (
        TYPE_MISMATCH_FACTOR,
        common_prefix_chars, common_suffix_string, detect_groups,
        describe_member, fit_group, group_from_columns, iterative_kind_of,
    )
    from .type_string.group_type_string import group_type_string
    from .map import map_core
    from .map import xlsx_io
else:
    # flat context: inlined with no parent package
    from grouping.grouping_core import (
        TYPE_MISMATCH_FACTOR,
        common_prefix_chars, common_suffix_string, detect_groups,
        describe_member, fit_group, group_from_columns, iterative_kind_of,
    )
    from type_string.group_type_string import group_type_string
    from map import map_core
    from map import xlsx_io

STDOUT_COLOR_GREEN = "\033[32m"
STDOUT_COLOR_RESET = "\033[0m"
STDOUT_COLOR_RED = "\033[31m"


def _to_float(s):
    try:
        return float((s or '').strip())
    except ValueError:
        return None


def _probability_factor(value):
    """Parse a ``--tune-*`` probability factor, a number in ``[0, 1]``."""
    try:
        factor = float(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(
            'expected a number in [0, 1], got %r' % (value,))
    if not 0.0 <= factor <= 1.0:
        raise argparse.ArgumentTypeError(
            'expected a number in [0, 1], got %r' % (value,))
    return factor


def _is_filled(row):
    return bool((row.get('L1 group') or '').strip())


def _row_tuple(row):
    w = _to_float(row.get('Weight') or '')
    if w is None:
        w = 1.0
    return (row.get('Variable name', ''), row.get('Label', ''),
            row.get('Type', ''), w)


def _append_issue(existing, msg):
    existing = existing or ''
    if msg in existing:
        return existing
    if existing.strip():
        return existing + ' | ' + msg
    return msg


def _write_group(row, group, info):
    row['L1 group'] = group.base
    row['L1 group score'] = '%.2f' % group.score
    row['L1 group name'] = map_core.l1_group_name(group.prefix, group.suffix)
    row['L1 iter'] = info.name_iterative
    row['L1 group label'] = map_core.l1_group_label(
        group.label_common_prefix, group.label_common_suffix)
    row['L1 iter label'] = info.label_iterative


def _mark_modified(row, now):
    if not row.get('First discovered'):
        row['First discovered'] = now
    if not row.get('First modified'):
        row['First modified'] = now
    if row['First modified'] == row['First discovered']:
        row['First modified'] = now


def _collect_existing_groups(rows):
    groups = {}
    for i, row in enumerate(rows):
        name = (row.get('L1 group') or '').strip()
        if not name:
            continue
        g = groups.setdefault(name, {'indices': [], 'iters': []})
        g['indices'].append(i)
        g['iters'].append((row.get('L1 iter') or '').strip())
        name_prefix, name_suffix = map_core.split_l1_group_name(
            row.get('L1 group name'))
        g.setdefault('prefix', name_prefix)
        g.setdefault('suffix', name_suffix)
        g.setdefault('copy', {
            'L1 group': name,
            'L1 group score': row.get('L1 group score', ''),
            'L1 group name': row.get('L1 group name', ''),
        })
    for gmeta in groups.values():
        labels = [rows[i].get('Label', '') for i in gmeta['indices']]
        label_prefix = labels[0][:common_prefix_chars(labels)]
        label_suffix = common_suffix_string(labels)
        gmeta['label_prefix'] = label_prefix
        gmeta['label_suffix'] = label_suffix
        gmeta['copy']['L1 group label'] = map_core.l1_group_label(
            label_prefix, label_suffix)
        gmeta['iterative_kind'] = iterative_kind_of(gmeta['iters'])
    return groups


def _assign_group_types(rows):
    """Post-step: derive the ``L1 group type`` string for every grouped row.

    Group names are already assigned at this point. The group type is a pure
    function of each group's member ``Type`` strings and ``L1 iter`` values, so
    it is computed once per group over the final membership and written to every
    member row (rows without a group keep an empty value).
    """
    groups = {}
    for row in rows:
        name = (row.get('L1 group') or '').strip()
        if not name:
            continue
        g = groups.setdefault(name, {'types': [], 'parts': []})
        g['types'].append(row.get('Type', ''))
        g['parts'].append((row.get('L1 iter') or '').strip())

    for row in rows:
        name = (row.get('L1 group') or '').strip()
        if not name:
            row['L1 group type'] = ''
            continue
        g = groups[name]
        row['L1 group type'] = group_type_string(g['types'], g['parts'])


def run_grouping(data, now=None, type_mismatch_factor=None):
    """Fill grouping columns for unfilled rows; return ``(data, warnings)``.

    ``warnings`` is a list of ``(message, [row_indices])``. Mutates ``data``.
    ``type_mismatch_factor`` is forwarded to :func:`detect_groups` (``None``
    keeps the default).
    """
    now = now or map_core.now_iso()
    rows = data.variables
    names = [row.get('Variable name', '') for row in rows]
    warnings = []

    if not any(_is_filled(row) for row in rows):
        # Fresh map: group everything, exactly like before.
        tuples = [_row_tuple(row) for row in rows]
        detection = detect_groups(tuples, type_mismatch_factor=type_mismatch_factor)
        for i, row in enumerate(rows):
            gi = detection.assignment[i]
            group = detection.groups[gi] if gi is not None else None
            if group is not None:
                info = describe_member(group, names[i], row.get('Label', ''))
                _write_group(row, group, info)
                _mark_modified(row, now)
        _assign_group_types(rows)
        data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED] = now
        data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED_BY] = 'group'
        return data, warnings

    groups = _collect_existing_groups(rows)
    unfilled = [i for i, row in enumerate(rows) if not _is_filled(row)]

    # Existing groups with no detectable common part cannot be extended.
    for gname, gmeta in groups.items():
        if not gmeta['prefix'] and not gmeta['suffix']:
            warnings.append((
                'Group "%s" has no detectable common prefix/suffix; '
                'cannot extend it to new rows.' % gname,
                list(gmeta['indices']),
            ))

    # Try to extend each existing (extendable) group to each unfilled row.
    extended = {}
    for i in unfilled:
        matches = []
        for gname, gmeta in groups.items():
            if not gmeta['prefix'] and not gmeta['suffix']:
                continue
            g = group_from_columns(gname, gmeta['prefix'], gmeta['suffix'],
                                   gmeta['iterative_kind'],
                                   gmeta['label_prefix'], gmeta['label_suffix'])
            info = fit_group(g, names[i], rows[i].get('Label', ''))
            if info is not None:
                matches.append((gmeta, info))
        if len(matches) == 1:
            extended[i] = matches[0]

    for i, (gmeta, info) in extended.items():
        row = rows[i]
        for col, val in gmeta['copy'].items():
            row[col] = val
        row['L1 iter'] = info.name_iterative
        row['L1 iter label'] = info.label_iterative
        _mark_modified(row, now)

    remaining = [i for i in unfilled if i not in extended]
    if remaining:
        tuples = [_row_tuple(rows[i]) for i in remaining]
        detection = detect_groups(tuples, type_mismatch_factor=type_mismatch_factor)
        for k, i in enumerate(remaining):
            gi = detection.assignment[k]
            group = detection.groups[gi] if gi is not None else None
            if group is not None:
                info = describe_member(group, names[i], rows[i].get('Label', ''))
                _write_group(rows[i], group, info)
                _mark_modified(rows[i], now)

    _assign_group_types(rows)
    data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED] = now
    data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED_BY] = 'group'
    return data, warnings


def print_summary(data):
    rows = data.variables
    grouped = [r for r in rows if _is_filled(r)]
    singletons = [r for r in rows if not _is_filled(r)]
    print('Variables: %d total, %d grouped, %d ungrouped'
          % (len(rows), len(grouped), len(singletons)))
    groups = {}
    for r in grouped:
        groups.setdefault(r['L1 group'], []).append(r['Variable name'])
    for gname, members in groups.items():
        print('  Group %-14s members=%d: %s'
              % (gname, len(members), ', '.join(members)))
    if singletons:
        print('  Singletons (not grouped): '
              + ', '.join(r['Variable name'] for r in singletons))


def entry_point(*argcs, **kwargs):
    parser = argparse.ArgumentParser(
        description="Fill grouping columns in the conversion map",
        prog='group',
    )
    parser.add_argument(
        '--map',
        type=str,
        required=True,
        help='Conversion map .xlsx file (updated in place)',
    )
    parser.add_argument(
        '--tune-type-mismatch-factor',
        type=_probability_factor,
        default=TYPE_MISMATCH_FACTOR,
        help=(
            'Mixed-type grouping probability factor in [0, 1]; a mixed-type '
            "group's score is multiplied by it. 0.5 = 50%% less likely, 1 = no "
            'penalty. Default: %(default)s.'
        ),
    )
    args, _ = parser.parse_known_args()

    map_path = os.path.abspath(args.map)
    data = xlsx_io.load_map(map_path) if os.path.exists(map_path) else map_core.new_map()
    data, warnings = run_grouping(
        data, type_mismatch_factor=args.tune_type_mismatch_factor)

    for msg, indices in warnings:
        print(f'{STDOUT_COLOR_RED}Warning: {msg}{STDOUT_COLOR_RESET}', file=sys.stderr)
        for i in indices:
            data.variables[i]['Issues'] = _append_issue(data.variables[i]['Issues'], msg)

    xlsx_io.save_map(map_path, data)
    print_summary(data)
    print(f'{STDOUT_COLOR_GREEN}saving as "{map_path}"{STDOUT_COLOR_RESET}')
    return 0


if __name__ == '__main__':
    sys.exit(entry_point())
