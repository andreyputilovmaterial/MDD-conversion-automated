#!/usr/bin/env python3
"""CLI entry point: fill the grouping columns in the conversion map (.xlsx).

The conversion map is a single ``.xlsx`` file (see :mod:`map.map_core`) that is
updated in place by both this program and ``spss_read_vars``. This program reads
the ``variables`` sheet, runs :func:`grouping.grouping_core.detect_groups`, and
writes the grouping columns back.

Behaviour:

- fresh map (no ``Group`` values yet) -> group every row, exactly as before;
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
        detect_groups, describe_member, fit_group, group_from_columns,
    )
    from .type_string.group_type_string import group_type_string
    from .map import map_core
    from .map import xlsx_io
else:
    # flat context: inlined with no parent package
    from grouping.grouping_core import (
        detect_groups, describe_member, fit_group, group_from_columns,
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


def _is_filled(row):
    return bool((row.get('Group') or '').strip())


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
    row['Group'] = group.base
    row['Group size'] = '%g' % group.weighted_size
    row['Group members'] = group.member_count
    row['Group score'] = '%.2f' % group.score
    row['Name common prefix'] = group.prefix
    row['Name common suffix'] = group.suffix
    row['Name iterative part'] = info.name_iterative
    row['Name iterative kind'] = group.iterative_kind
    row['Label common prefix'] = group.label_common_prefix
    row['Label common suffix'] = group.label_common_suffix
    row['Label iterative part'] = info.label_iterative
    row['Reconstructed name'] = info.reconstructed_name
    row['Reconstructed label'] = info.reconstructed_label
    row['Pattern leakage'] = group.leakage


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
        name = (row.get('Group') or '').strip()
        if not name:
            continue
        g = groups.setdefault(name, {'indices': []})
        g['indices'].append(i)
        g.setdefault('prefix', (row.get('Name common prefix') or '').strip())
        g.setdefault('suffix', (row.get('Name common suffix') or '').strip())
        g.setdefault('iterative_kind', (row.get('Name iterative kind') or '').strip())
        g.setdefault('label_prefix', (row.get('Label common prefix') or '').strip())
        g.setdefault('label_suffix', (row.get('Label common suffix') or '').strip())
        g.setdefault('copy', {
            'Group': name,
            'Group size': row.get('Group size', ''),
            'Group members': row.get('Group members', ''),
            'Group score': row.get('Group score', ''),
            'Name common prefix': row.get('Name common prefix', ''),
            'Name common suffix': row.get('Name common suffix', ''),
            'Name iterative kind': row.get('Name iterative kind', ''),
            'Label common prefix': row.get('Label common prefix', ''),
            'Label common suffix': row.get('Label common suffix', ''),
            'Pattern leakage': row.get('Pattern leakage', ''),
        })
    return groups


def _assign_group_types(rows):
    """Post-step: derive the ``Group type`` string for every grouped row.

    Group names are already assigned at this point. The group type is a pure
    function of each group's member ``Type`` strings and ``Name iterative part``
    values, so it is computed once per group over the final membership and
    written to every member row (rows without a group keep an empty value).
    """
    groups = {}
    for row in rows:
        name = (row.get('Group') or '').strip()
        if not name:
            continue
        g = groups.setdefault(name, {'types': [], 'parts': []})
        g['types'].append(row.get('Type', ''))
        g['parts'].append((row.get('Name iterative part') or '').strip())

    for row in rows:
        name = (row.get('Group') or '').strip()
        if not name:
            row['Group type'] = ''
            continue
        g = groups[name]
        row['Group type'] = group_type_string(g['types'], g['parts'])


def run_grouping(data, now=None):
    """Fill grouping columns for unfilled rows; return ``(data, warnings)``.

    ``warnings`` is a list of ``(message, [row_indices])``. Mutates ``data``.
    """
    now = now or map_core.now_iso()
    rows = data.variables
    names = [row.get('Variable name', '') for row in rows]
    warnings = []

    if not any(_is_filled(row) for row in rows):
        # Fresh map: group everything, exactly like before.
        tuples = [_row_tuple(row) for row in rows]
        detection = detect_groups(tuples)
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
        row['Name iterative part'] = info.name_iterative
        row['Label iterative part'] = info.label_iterative
        row['Reconstructed name'] = info.reconstructed_name
        row['Reconstructed label'] = info.reconstructed_label
        _mark_modified(row, now)

    remaining = [i for i in unfilled if i not in extended]
    if remaining:
        tuples = [_row_tuple(rows[i]) for i in remaining]
        detection = detect_groups(tuples)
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
        groups.setdefault(r['Group'], []).append(r['Variable name'])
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
    args, _ = parser.parse_known_args()

    map_path = os.path.abspath(args.map)
    data = xlsx_io.load_map(map_path) if os.path.exists(map_path) else map_core.new_map()
    data, warnings = run_grouping(data)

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
