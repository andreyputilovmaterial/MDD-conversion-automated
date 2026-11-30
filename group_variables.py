#!/usr/bin/env python3
"""Group flat SPSS-style variables into hierarchical MDD-style groups.

Input CSV columns (matched case/space-insensitively):
    "Variable name" (or "name"), "Label", "Type", and an optional "Weight".

Output CSV = same rows plus columns describing the detected group and the
common/iterative parts of the variable name and label, plus reconstructed
name/label templates. Detection is statistical: names are tokenized into atoms
(maximal digit runs are atomic, every non-digit char is its own atom), every
(common prefix, common suffix) split is enumerated, rows sharing a split and
the same Type are bucketed, and each bucket is scored on weighted group size,
length of the common name part, purity/width of the iterative part, label
agreement (weak) and type leakage. No specific pattern (_001, r1c1, ...) is
hardcoded.
"""

import csv
import sys
from collections import defaultdict

# ---- Tunable scoring weights ----
W_COUNT = 1.0     # per weighted member
W_PREFIX = 2.0    # per char of common name prefix
W_SUFFIX = 2.0    # per char of common name suffix
W_RATIO = 1.0     # per unit of (common length / name length)
W_NUMERIC = 3.0   # iterative part is purely numeric
W_FIXED = 2.0     # numeric and zero-padded (fixed width)
W_MIDLEN = 1.0    # per extra char of iterative length (single char -> 0)
W_MIXED = 2.0     # penalty when iterative part mixes char classes
W_LABEL = 0.05    # per char of common label part (weak)
LABEL_CAP = 3.0   # cap on the label contribution
W_REACH = 0.2     # penalty per leaked row (matches pattern, different Type)

SCORE_THRESHOLD = 6.0
MIN_MEMBERS = 2
GV_PREFIX = ".gv"  # MDD grid-variable prefix for the reconstructed suffix

OUTPUT_COLS = [
    'Group', 'Group size', 'Group members', 'Group score',
    'Name common prefix', 'Name common suffix', 'Name iterative part',
    'Name iterative kind',
    'Label common prefix', 'Label common suffix', 'Label iterative part',
    'Reconstructed name', 'Reconstructed label', 'Pattern leakage',
]


def tokenize(s):
    """Split into (kind, value) atoms: digit runs atomic, other chars single."""
    atoms = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c.isdigit():
            j = i
            while j < n and s[j].isdigit():
                j += 1
            atoms.append(('digit', s[i:j]))
            i = j
        else:
            kind = 'letter' if c.isalpha() else ('sep' if c == '_' else 'other')
            atoms.append((kind, c))
            i += 1
    return atoms


def atoms_to_str(atoms):
    return ''.join(v for _k, v in atoms)


def common_prefix_chars(strings):
    m = min((len(s) for s in strings), default=0)
    for i in range(m):
        c = strings[0][i]
        if any(s[i] != c for s in strings[1:]):
            return i
    return m


def common_suffix_chars(strings):
    m = min((len(s) for s in strings), default=0)
    for i in range(1, m + 1):
        c = strings[0][-i]
        if any(s[-i] != c for s in strings[1:]):
            return i - 1
    return m


def strip_trailing_separators(s):
    while s and not s[-1].isalnum():
        s = s[:-1]
    return s


def score_candidate(pkey, skey, rows, leakage):
    weights = [r['weight'] for r in rows]
    n = sum(weights)
    k = len(rows)

    cp = sum(len(v) for _k, v in pkey)
    cs = sum(len(v) for _k, v in skey)
    name_len = sum(sum(len(v) for _k, v in r['name_atoms']) for r in rows) / k
    common_ratio = (cp + cs) / name_len if name_len else 0.0

    middles = []
    for r in rows:
        atoms = r['name_atoms']
        p = len(pkey)
        s = len(skey)
        middles.append(atoms[p:len(atoms) - s])

    all_digit = all(a[0] == 'digit' for mid in middles for a in mid)
    all_letter = all(a[0] == 'letter' for mid in middles for a in mid)
    mid_strs = [atoms_to_str(mid) for mid in middles]
    mid_lens = [len(ms) for ms in mid_strs]
    fixed = all_digit and len(set(mid_lens)) == 1
    mid_len = sum(mid_lens) / len(mid_lens)

    is_clean = all_digit or all_letter
    numeric_bonus = W_NUMERIC if all_digit else 0.0
    fixed_bonus = W_FIXED if fixed else 0.0
    midlen_score = W_MIDLEN * max(0.0, mid_len - 1.0) if is_clean else 0.0
    mixed_penalty = 0.0 if is_clean else W_MIXED

    labels = [r['label'] for r in rows]
    lcp = common_prefix_chars(labels)
    lcs = common_suffix_chars(labels)
    label_score = min(LABEL_CAP, W_LABEL * (lcp + lcs))

    reach_penalty = W_REACH * leakage

    count_score = W_COUNT * n
    name_score = W_PREFIX * cp + W_SUFFIX * cs + W_RATIO * common_ratio
    score = (count_score + name_score + numeric_bonus + fixed_bonus
             + midlen_score + label_score - mixed_penalty - reach_penalty)

    if all_digit and fixed:
        kind = 'numeric-fixed'
    elif all_digit:
        kind = 'numeric'
    elif all_letter:
        kind = 'alphabetic'
    else:
        kind = 'mixed'

    details = dict(
        count_score=count_score, name_score=name_score,
        numeric_bonus=numeric_bonus, fixed_bonus=fixed_bonus,
        midlen_score=midlen_score, mixed_penalty=mixed_penalty,
        label_score=label_score, reach_penalty=reach_penalty,
        score=score, cp=cp, cs=cs, lcp=lcp, lcs=lcs, n=n, k=k,
        kind=kind, prefix=atoms_to_str(pkey), suffix=atoms_to_str(skey),
    )
    return score, details


def build_candidates(rows, rows_by_id):
    by_pattern = defaultdict(list)
    by_pattern_type = defaultdict(list)
    for r in rows:
        atoms = r['name_atoms']
        n = len(atoms)
        for p in range(n + 1):
            for s in range(n - p):
                if p + s == 0:
                    continue
                pkey = tuple(atoms[:p])
                skey = tuple(atoms[n - s:]) if s else ()
                by_pattern[(pkey, skey)].append(r['id'])
                by_pattern_type[(pkey, skey, r['type'])].append(r['id'])

    candidates = []
    for (pkey, skey, typ), ids in by_pattern_type.items():
        if len(ids) < MIN_MEMBERS:
            continue
        middles = set()
        for i in ids:
            atoms = rows_by_id[i]['name_atoms']
            p = len(pkey)
            s = len(skey)
            middles.add(tuple(atoms[p:len(atoms) - s]))
        if len(middles) < 2:
            continue
        group_rows = [rows_by_id[i] for i in ids]
        leakage = len(by_pattern[(pkey, skey)]) - len(ids)
        score, details = score_candidate(pkey, skey, group_rows, leakage)
        details.update(pkey=pkey, skey=skey, type=typ, ids=ids, leakage=leakage)
        candidates.append(details)
    return candidates


def select_groups(candidates):
    scored = sorted(candidates, key=lambda c: (c['score'], c['k']), reverse=True)
    assigned = {}
    groups = []
    for c in scored:
        if c['score'] < SCORE_THRESHOLD:
            continue
        if any(i in assigned for i in c['ids']):
            continue
        for i in c['ids']:
            assigned[i] = c
        groups.append(c)
    return groups, assigned


def reconstruct_name(prefix, middle, suffix):
    base = strip_trailing_separators(prefix)
    out = base + '[' + middle + ']'
    if suffix:
        out += GV_PREFIX + suffix
    return out


def reconstruct_label(prefix, middle, suffix):
    return prefix + '{' + middle + '}' + suffix


def build_output_row(r, group):
    if group is None:
        out = {c: '' for c in OUTPUT_COLS}
        out['Reconstructed name'] = r['name']
        out['Reconstructed label'] = r['label']
        return out
    atoms = r['name_atoms']
    p = len(group['pkey'])
    s = len(group['skey'])
    middle = atoms_to_str(atoms[p:len(atoms) - s])
    prefix = atoms_to_str(group['pkey'])
    suffix = atoms_to_str(group['skey'])
    lcp = group['lcp']
    lcs = group['lcs']
    label = r['label']
    start = lcp
    end = len(label) - lcs if lcs else len(label)
    if end < start:
        end = start
    label_prefix = label[:start]
    label_middle = label[start:end]
    label_suffix = label[end:]
    return {
        'Group': strip_trailing_separators(prefix),
        'Group size': '%g' % group['n'],
        'Group members': group['k'],
        'Group score': '%.2f' % group['score'],
        'Name common prefix': prefix,
        'Name common suffix': suffix,
        'Name iterative part': middle,
        'Name iterative kind': group['kind'],
        'Label common prefix': label_prefix,
        'Label common suffix': label_suffix,
        'Label iterative part': label_middle,
        'Reconstructed name': reconstruct_name(prefix, middle, suffix),
        'Reconstructed label': reconstruct_label(label_prefix, label_middle, label_suffix),
        'Pattern leakage': group['leakage'],
    }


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
        raise SystemExit('Could not find name/label/type columns in header: %r' % keys)
    rows = []
    for idx, d in enumerate(raw):
        name = (d.get(name_key) or '').strip()
        if not name:
            continue
        label = (d.get(label_key) or '').strip()
        typ = (d.get(type_key) or '').strip()
        w = _to_float(d.get(weight_key) or '') if weight_key else 1.0
        if w is None:
            w = 1.0
        rows.append(dict(id=idx, name=name, label=label, type=typ,
                         weight=w, name_atoms=tokenize(name)))
    return rows, name_key, label_key, type_key


def print_summary(groups, assigned, rows, rows_by_id):
    print('Detected groups (sorted by score):')
    for g in groups:
        base = strip_trailing_separators(g['prefix'])
        members = [rows_by_id[i]['name'] for i in g['ids']]
        print('')
        print('  Group %-14s type=%-12s members=%d weighted=%-5s score=%.2f'
              % (base, g['type'], g['k'], '%g' % g['n'], g['score']))
        print('    name  prefix=%r suffix=%r iterative=%s leakage=%d'
              % (g['prefix'], g['suffix'], g['kind'], g['leakage']))
        print('    label prefix=%d chars suffix=%d chars' % (g['lcp'], g['lcs']))
        print('    breakdown count=%.2f name=%.2f numeric=%.2f fixed=%.2f midlen=%.2f '
              'mixed=%.2f label=%.2f reach=%.2f'
              % (g['count_score'], g['name_score'], g['numeric_bonus'], g['fixed_bonus'],
                 g['midlen_score'], g['mixed_penalty'], g['label_score'], g['reach_penalty']))
        print('    rows: ' + ', '.join(members))
    singletons = [r['name'] for r in rows if r['id'] not in assigned]
    print('')
    print('Singletons (not grouped): ' + ', '.join(singletons))


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        print('usage: group_variables.py INPUT.csv [OUTPUT.csv]')
        return 1
    in_path = argv[1]
    out_path = argv[2] if len(argv) > 2 else in_path.rsplit('.', 1)[0] + '.grouped.csv'

    rows, name_key, label_key, type_key = read_csv(in_path)
    rows_by_id = {r['id']: r for r in rows}

    candidates = build_candidates(rows, rows_by_id)
    groups, assigned = select_groups(candidates)

    fieldnames = [name_key, label_key, type_key, 'Weight'] + OUTPUT_COLS
    with open(out_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        for r in rows:
            row = {name_key: r['name'], label_key: r['label'], type_key: r['type'],
                   'Weight': '%g' % r['weight']}
            row.update(build_output_row(r, assigned.get(r['id'])))
            writer.writerow(row)

    print_summary(groups, assigned, rows, rows_by_id)
    print('')
    print('Wrote %s' % out_path)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))


