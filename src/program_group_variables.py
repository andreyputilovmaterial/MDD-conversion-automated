#!/usr/bin/env python3
"""CLI entry point: read a CSV, run grouping.grouping_core.detect_groups, write CSV.

Input CSV columns (matched case/space-insensitively):
    "Variable name" (or "name"), "Label", "Type", optional "Weight".
Output CSV = same rows plus grouping columns (see OUTPUT_COLS).
"""

import argparse
import csv
import sys

if __package__:
    # package context: `python -m src.program_group_variables`, or imported via the pinliner bundle
    from .grouping.grouping_core import detect_groups, describe_member
else:
    # flat context: inlined with no parent package
    from grouping.grouping_core import detect_groups, describe_member

STDOUT_COLOR_GREEN = "\033[32m"
STDOUT_COLOR_RESET = "\033[0m"

OUTPUT_COLS = [
    'Group', 'Group size', 'Group members', 'Group score',
    'Name common prefix', 'Name common suffix', 'Name iterative part',
    'Name iterative kind',
    'Label common prefix', 'Label common suffix', 'Label iterative part',
    'Reconstructed name', 'Reconstructed label', 'Pattern leakage',
]


def _norm(h):
    return (h or '').lower().replace(' ', '').replace('_', '').replace('-', '')


def _find(keys, targets):
    norm = {_norm(k): k for k in keys}
    for t in targets:
        if t in norm:
            return norm[t]
    return None


def _to_float(s):
    try:
        return float((s or '').strip())
    except ValueError:
        return None


def read_csv(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        raw = list(csv.DictReader(f))
    keys = list(raw[0].keys()) if raw else []
    name_key = _find(keys, ['variablename', 'name', 'variable', 'var'])
    label_key = _find(keys, ['label', 'questiontext', 'text'])
    type_key = _find(keys, ['type', 'questiontype', 'responsetype', 'vartype'])
    weight_key = _find(keys, ['weight', 'w', 'importance'])
    if not (name_key and label_key and type_key):
        raise ValueError('Could not find name/label/type columns in header: %r' % keys)
    rows = []
    for d in raw:
        name = (d.get(name_key) or '').strip()
        if not name:
            continue
        label = (d.get(label_key) or '').strip()
        typ = (d.get(type_key) or '').strip()
        w = _to_float(d.get(weight_key) or '') if weight_key else 1.0
        if w is None:
            w = 1.0
        rows.append((name, label, typ, w))
    return rows, name_key, label_key, type_key


def build_output_row(name, label, group, info):
    if group is None:
        out = {c: '' for c in OUTPUT_COLS}
        out['Reconstructed name'] = name
        out['Reconstructed label'] = label
        return out
    return {
        'Group': group.base,
        'Group size': '%g' % group.weighted_size,
        'Group members': group.member_count,
        'Group score': '%.2f' % group.score,
        'Name common prefix': group.prefix,
        'Name common suffix': group.suffix,
        'Name iterative part': info.name_iterative,
        'Name iterative kind': group.iterative_kind,
        'Label common prefix': group.label_common_prefix,
        'Label common suffix': group.label_common_suffix,
        'Label iterative part': info.label_iterative,
        'Reconstructed name': info.reconstructed_name,
        'Reconstructed label': info.reconstructed_label,
        'Pattern leakage': group.leakage,
    }


def print_summary(detection, rows):
    print('Detected groups (sorted by score):')
    for g in detection.groups:
        members = [rows[i][0] for i in g.member_indices]
        print('')
        print('  Group %-14s type=%-12s members=%d weighted=%-5s score=%.2f'
              % (g.base, g.type, g.member_count, '%g' % g.weighted_size, g.score))
        print('    name  prefix=%r suffix=%r iterative=%s leakage=%d'
              % (g.prefix, g.suffix, g.iterative_kind, g.leakage))
        print('    label prefix=%d chars suffix=%d chars'
              % (len(g.label_common_prefix), len(g.label_common_suffix)))
        b = g.breakdown
        print('    breakdown count=%.2f name=%.2f numeric=%.2f fixed=%.2f midlen=%.2f '
              'mixed=%.2f label=%.2f reach=%.2f'
              % (b['count'], b['name'], b['numeric'], b['fixed'], b['midlen'],
                 b['mixed'], b['label'], b['reach']))
        print('    rows: ' + ', '.join(members))
    singletons = [rows[i][0] for i, gi in enumerate(detection.assignment) if gi is None]
    print('')
    print('Singletons (not grouped): ' + ', '.join(singletons))


def entry_point(*argcs, **kwargs):
    parser = argparse.ArgumentParser(
        description="Group flat variable names into hierarchical groups",
        prog='group',
    )
    parser.add_argument(
        '--input',
        type=str,
        required=True,
        help='Input CSV with name/label/type columns',
    )
    parser.add_argument(
        '--output',
        type=str,
        help='Output CSV (default: INPUT with a .grouped.csv suffix)',
    )
    args, _ = parser.parse_known_args()

    in_path = args.input
    out_path = args.output
    if not out_path:
        out_path = in_path.rsplit('.', 1)[0] + '.grouped.csv'

    rows, name_key, label_key, type_key = read_csv(in_path)
    detection = detect_groups(rows)

    fieldnames = [name_key, label_key, type_key, 'Weight'] + OUTPUT_COLS
    with open(out_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        for i, (name, label, typ, weight) in enumerate(rows):
            gi = detection.assignment[i]
            group = detection.groups[gi] if gi is not None else None
            info = describe_member(group, name, label) if group is not None else None
            row = {name_key: name, label_key: label, type_key: typ, 'Weight': '%g' % weight}
            row.update(build_output_row(name, label, group, info))
            writer.writerow(row)

    print_summary(detection, rows)
    print('')
    print(f'{STDOUT_COLOR_GREEN}saving as "{out_path}"{STDOUT_COLOR_RESET}')
    return 0


if __name__ == '__main__':
    sys.exit(entry_point())
