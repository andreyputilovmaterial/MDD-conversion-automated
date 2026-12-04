#!/usr/bin/env python3
"""CLI entry point: fill the grouping columns in the conversion map (.xlsx).

The conversion map is a single ``.xlsx`` file (see :mod:`map.map_core`) that is
updated in place by both this program and ``spss_read_vars``. This program reads
the ``variables`` sheet, runs :func:`grouping.grouping_core.detect_groups`, and
writes the grouping columns back.

Behaviour:

- fresh map (no ``L1 group name`` values yet) -> group every row, exactly as before;
- partially filled map -> leave already-filled rows untouched and only fill the
  unfilled rows (extending existing groups where a new row clearly fits, and
  detecting new groups among the remaining rows).
- higher pass levels (``--level L1``, ``L2``, ...) -> group the previous level's
  groups (or ungrouped rows, falling back to the previous level / variable names)
  into the next level's columns.

When an existing group has no detectable common prefix/suffix ("struggles"), the
program prints a red warning and records it in the ``Issues`` column of the
affected rows instead of extending that group.
"""

import argparse
import os
import re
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


# Default mixed-type tolerance for higher-level passes (L1, L2, ...). At L0 the
# default stays TYPE_MISMATCH_FACTOR (near-restrictive); at higher levels the
# default is relaxed so that a 3-row 2+1 pattern still groups, a 3+1 pattern
# groups only on a very strong name match, and a 5+ pattern keeps its odd row
# detached (see the per-row penalty in grouping_core).
TYPE_MISMATCH_FACTOR_HIGHER = 0.85


def _default_type_mismatch_factor(level):
    """Return the default type-mismatch factor for a pass level."""
    return TYPE_MISMATCH_FACTOR if int(level) == 0 else TYPE_MISMATCH_FACTOR_HIGHER


_LEVEL_RE = re.compile(r'\s*l?(\d+)\s*', re.IGNORECASE)


def _level_value(value):
    """Parse a pass-level flag: ``L0``/``l1``/``1``/``l12`` are all understood."""
    match = _LEVEL_RE.fullmatch(str(value))
    if not match:
        raise argparse.ArgumentTypeError(
            'expected a pass level like L0, L1, ...; got %r' % (value,))
    return int(match.group(1))


def _is_filled(row):
    return bool((row.get('L1 group name') or '').strip())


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


def _write_group(row, level, group, info):
    row['L%d group name' % level] = map_core.group_name(level, group.prefix, group.suffix)
    row['L%d group label' % level] = map_core.group_label(
        level, group.label_common_prefix, group.label_common_suffix)
    row['L%d iter' % level] = info.name_iterative
    row['L%d iter label' % level] = info.label_iterative
    row['L%d group score' % level] = '%.2f' % group.score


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
        name = (row.get('L1 group name') or '').strip()
        if not name:
            continue
        g = groups.setdefault(name, {'indices': [], 'iters': []})
        g['indices'].append(i)
        g['iters'].append((row.get('L1 iter') or '').strip())
        prefix, suffix = map_core.split_group_name(1, name)
        g.setdefault('prefix', prefix)
        g.setdefault('suffix', suffix)
        g.setdefault('copy', {
            'L1 group name': name,
            'L1 group score': row.get('L1 group score', ''),
        })
    for gmeta in groups.values():
        labels = [rows[i].get('Label', '') for i in gmeta['indices']]
        label_prefix = labels[0][:common_prefix_chars(labels)]
        label_suffix = common_suffix_string(labels)
        gmeta['label_prefix'] = label_prefix
        gmeta['label_suffix'] = label_suffix
        gmeta['copy']['L1 group label'] = map_core.group_label(
            1, label_prefix, label_suffix)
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
        name = (row.get('L1 group name') or '').strip()
        if not name:
            continue
        g = groups.setdefault(name, {'types': [], 'parts': []})
        g['types'].append(row.get('Type', ''))
        g['parts'].append((row.get('L1 iter') or '').strip())

    for row in rows:
        name = (row.get('L1 group name') or '').strip()
        if not name:
            row['L1 group type'] = ''
            continue
        g = groups[name]
        row['L1 group type'] = group_type_string(g['types'], g['parts'])


def _combined_weight(weights):
    """Combine member weights as ``1 - (1-w1)(1-w2)…`` (probabilistic OR)."""
    residual = 1.0
    for w in weights:
        residual *= (1.0 - w)
    return 1.0 - residual


def _row_weight(row):
    w = _to_float(row.get('Weight') or '')
    return w if w is not None else 1.0


def _source_level(row, level):
    """Deepest level ``<= level`` with a non-empty group name, else 0."""
    for lvl in range(level, 0, -1):
        if (row.get('L%d group name' % lvl) or '').strip():
            return lvl
    return 0


def _source_tuple(row, src_level):
    """Return the effective ``(name, label, type)`` for a row at ``src_level``."""
    if src_level == 0:
        return (row.get('Variable name', ''), row.get('Label', ''),
                row.get('Type', ''))
    return (row.get('L%d group name' % src_level, ''),
            row.get('L%d group label' % src_level, ''),
            row.get('L%d group type' % src_level, ''))


def _assign_level_group_types(rows, level, items, detection):
    """Derive ``L{level} group type`` for every row of a higher-level pass."""
    type_col = 'L%d group type' % level
    by_group = {}
    for k, item in enumerate(items):
        gi = detection.assignment[k]
        if gi is None:
            continue
        g = by_group.setdefault(gi, {'types': [], 'parts': []})
        g['types'].append(item['type'])
        g['parts'].append(item.get('iter', ''))

    for k, item in enumerate(items):
        gi = detection.assignment[k]
        value = group_type_string(by_group[gi]['types'], by_group[gi]['parts']) \
            if gi is not None else ''
        for i in item['indices']:
            rows[i][type_col] = value


def _run_level_pass(rows, level, now, type_mismatch_factor):
    """Produce the ``L{level+1}`` grouping columns from level ``level``."""
    out_level = level + 1
    for row in rows:
        for col in map_core.level_columns(out_level):
            row[col] = ''

    items = {}
    for i, row in enumerate(rows):
        src = _source_level(row, level)
        name, label, typ = _source_tuple(row, src)
        name = name.strip()
        item = items.setdefault(name, {
            'name': name, 'label': label, 'type': typ,
            'weights': [], 'indices': [],
        })
        item['weights'].append(_row_weight(row))
        item['indices'].append(i)

    ordered = list(items.values())
    tuples = [
        (item['name'], item['label'], item['type'],
         _combined_weight(item['weights']))
        for item in ordered
    ]
    detection = detect_groups(tuples, type_mismatch_factor=type_mismatch_factor)

    for k, item in enumerate(ordered):
        gi = detection.assignment[k]
        if gi is None:
            continue
        group = detection.groups[gi]
        info = describe_member(group, item['name'], item['label'])
        item['iter'] = info.name_iterative
        for i in item['indices']:
            _write_group(rows[i], out_level, group, info)
            _mark_modified(rows[i], now)

    _assign_level_group_types(rows, out_level, ordered, detection)


def run_grouping(data, now=None, type_mismatch_factor=None, level=0):
    """Fill grouping columns; return ``(data, warnings)``.

    ``level`` selects which pass to run: ``0`` (default) groups variable names
    into the ``L1`` columns; ``1`` groups the ``L1`` groups into ``L2``; ``2``
    groups ``L2`` (falling back to ``L1`` / variable names) into ``L3``, etc.

    ``warnings`` is a list of ``(message, [row_indices])``. Mutates ``data``.
    ``type_mismatch_factor`` is forwarded to :func:`detect_groups` (``None``
    keeps the default).
    """
    now = now or map_core.now_iso()
    rows = data.variables
    names = [row.get('Variable name', '') for row in rows]
    warnings = []
    level = int(level)
    if type_mismatch_factor is None:
        type_mismatch_factor = _default_type_mismatch_factor(level)

    if level >= 1:
        _run_level_pass(rows, level, now, type_mismatch_factor)
        data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED] = now
        data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED_BY] = 'group'
        return data, warnings

    if not any(_is_filled(row) for row in rows):
        # Fresh map: group everything, exactly like before.
        tuples = [_row_tuple(row) for row in rows]
        detection = detect_groups(tuples, type_mismatch_factor=type_mismatch_factor)
        for i, row in enumerate(rows):
            gi = detection.assignment[i]
            group = detection.groups[gi] if gi is not None else None
            if group is not None:
                info = describe_member(group, names[i], row.get('Label', ''))
                _write_group(row, 1, group, info)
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
                _write_group(rows[i], 1, group, info)
                _mark_modified(rows[i], now)

    _assign_group_types(rows)
    data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED] = now
    data.overview[map_core.OVERVIEW_KEY_LAST_UPDATED_BY] = 'group'
    return data, warnings


def print_summary(data, level=0):
    rows = data.variables
    group_col = 'L%d group name' % (level + 1)
    grouped = [r for r in rows if (r.get(group_col) or '').strip()]
    singletons = [r for r in rows if not (r.get(group_col) or '').strip()]
    print('Variables: %d total, %d grouped, %d ungrouped'
          % (len(rows), len(grouped), len(singletons)))
    groups = {}
    for r in grouped:
        groups.setdefault(r[group_col], []).append(r['Variable name'])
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
        '--level',
        type=_level_value,
        default='L0',
        help=(
            'Pass level: L0 (default) groups variable names into the L1 '
            'columns; L1 groups the L1 groups into L2; L2 groups L2 into L3, '
            'and so on. The value is case-insensitive (l1 == L1).'
        ),
    )
    parser.add_argument(
        '--tune-type-mismatch-factor',
        type=_probability_factor,
        default=None,
        help=(
            'Mixed-type grouping tolerance in [0, 1]; a mixed-type group is '
            'penalised per mismatched row, scaled by (1 - this factor). '
            '1 = no penalty (mixed allowed), 0 = maximum penalty. When omitted, '
            'the default depends on --level: L0 uses %.4f (near-restrictive), '
            'L1 and above use %.2f.'
            % (TYPE_MISMATCH_FACTOR, TYPE_MISMATCH_FACTOR_HIGHER)
        ),
    )
    args, _ = parser.parse_known_args()

    map_path = os.path.abspath(args.map)
    data = xlsx_io.load_map(map_path) if os.path.exists(map_path) else map_core.new_map()
    data, warnings = run_grouping(
        data,
        type_mismatch_factor=args.tune_type_mismatch_factor,
        level=args.level,
    )

    for msg, indices in warnings:
        print(f'{STDOUT_COLOR_RED}Warning: {msg}{STDOUT_COLOR_RESET}', file=sys.stderr)
        for i in indices:
            data.variables[i]['Issues'] = _append_issue(data.variables[i]['Issues'], msg)

    xlsx_io.save_map(map_path, data)
    print_summary(data, level=args.level)
    print(f'{STDOUT_COLOR_GREEN}saving as "{map_path}"{STDOUT_COLOR_RESET}')
    return 0


if __name__ == '__main__':
    sys.exit(entry_point())
