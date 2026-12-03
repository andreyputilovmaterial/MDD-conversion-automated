"""Statistical grouping of flat variable names into hierarchical groups.

Pure computation module: no CSV, no CLI. Input is an iterable of row tuples;
output is native Python structures (dataclasses, tuples, dicts).

Contract
--------
detect_groups(rows) accepts an iterable of row tuples:
    (name, label, type)             # weight defaults to 1.0
    (name, label, type, weight)     # weight is a float

and returns a Detection with:
    groups     : tuple[Group]      group-level metadata + member indices
    assignment : tuple[int|None]   group index (into groups) per input row

The ``base`` of every group is a unique name built from both its common prefix
and its common suffix (see :func:`group_base`), so two patterns that share a
prefix but differ in suffix never collapse into one group.

Duplicate variable names are an integrity error: :func:`detect_groups` raises a
``ValueError`` because a group of identical names has no unique iterative part.

describe_member(group, name, label) returns a MemberInfo for one member.
"""

import math
from collections import defaultdict
from dataclasses import dataclass

# ---- Tunable scoring weights ----
# The core signal is statistical: a group scores high when its members share a
# common prefix/suffix that is both *cohesive* (covers a large fraction of each
# name) and *distinctive* (rare across the whole dataset). A one-letter prefix
# is therefore still possible, but it stays weak because it is not unique and
# leaves the members mostly dissimilar. There are no hardcoded minimum lengths.
W_NUMERIC = 3.0   # iterative part is purely numeric
W_FIXED = 2.0     # numeric and zero-padded (fixed width)
W_MIXED = 2.0     # penalty when iterative part mixes char classes
W_LABEL = 0.05    # per char of common label part (weak)
LABEL_CAP = 3.0   # cap on the label contribution
W_REACH = 0.2     # penalty per leaked row (matches pattern, different Type)

SCORE_THRESHOLD = 4.0
MIN_MEMBERS = 2


@dataclass(frozen=True)
class Group:
    base: str
    type: str
    prefix: str
    suffix: str
    prefix_atoms: int
    suffix_atoms: int
    iterative_kind: str
    score: float
    weighted_size: float
    member_count: int
    leakage: int
    label_common_prefix: str
    label_common_suffix: str
    member_indices: tuple
    breakdown: dict


@dataclass(frozen=True)
class MemberInfo:
    name_iterative: str
    label_iterative: str


@dataclass(frozen=True)
class Detection:
    groups: tuple
    assignment: tuple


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


def iterative_kind_of(parts):
    """Classify a group's iterative kind from its member iterative values.

    Mirrors the ``kind`` computed while scoring a candidate: purely digit values
    are ``numeric`` (``numeric-fixed`` when every value has the same length),
    purely letter values are ``alphabetic``, and anything else is ``mixed``.
    Empty values are ignored; an empty set is ``mixed``.
    """
    parts = [p for p in parts if p is not None]
    parts = [str(p).strip() for p in parts]
    parts = [p for p in parts if p]
    if not parts:
        return 'mixed'
    middles = [tokenize(p) for p in parts]
    all_digit = all(a[0] == 'digit' for mid in middles for a in mid)
    all_letter = all(a[0] == 'letter' for mid in middles for a in mid)
    if all_digit:
        lengths = [len(p) for p in parts]
        return 'numeric-fixed' if len(set(lengths)) == 1 else 'numeric'
    if all_letter:
        return 'alphabetic'
    return 'mixed'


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


def group_base(prefix, suffix):
    """Return the unique group name for a common prefix + suffix.

    The group name keeps both parts: the prefix with trailing separators
    stripped, followed by the raw suffix. Two patterns that share a prefix but
    differ in suffix therefore stay distinct (e.g. ``QA1_Nets`` + ``_000`` and
    ``QA1_Nets`` + ``_001`` become ``QA1_Nets_000`` / ``QA1_Nets_001``).
    """
    return strip_trailing_separators(prefix) + suffix


def _normalize(row):
    if len(row) == 3:
        return row[0], row[1], row[2], 1.0
    if len(row) == 4:
        return row[0], row[1], row[2], float(row[3])
    raise ValueError('row must be a (name, label, type[, weight]) tuple: %r' % (row,))


def _score_candidate(pkey, skey, rows, support, prefix_support, total):
    weights = [r['weight'] for r in rows]
    n = sum(weights)
    k = len(rows)

    cp = sum(len(v) for _k, v in pkey)
    cs = sum(len(v) for _k, v in skey)
    name_len = sum(sum(len(v) for _k, v in r['name_atoms']) for r in rows) / k
    common = cp + cs
    similarity = common / name_len if name_len else 0.0
    # Distinctiveness of the *anchor* (the common prefix). It is the inverse-
    # document-frequency of the prefix: 0 when every name shares it and growing
    # as it becomes rarer, so a generic one-letter prefix ("D", "Q", "S") is
    # weak while a specific stem ("S7_Ethnicity_") is strong. The suffix still
    # contributes through `similarity` (it is part of the shared name), but a
    # weak prefix cannot be rescued by a long suffix.
    uniqueness = math.log(total / prefix_support) if prefix_support > 0 else 0.0
    leakage = support - k

    middles = []
    for r in rows:
        atoms = r['name_atoms']
        p = len(pkey)
        s = len(skey)
        middles.append(atoms[p:len(atoms) - s])

    all_digit = all(a[0] == 'digit' for mid in middles for a in mid)
    all_letter = all(a[0] == 'letter' for mid in middles for a in mid)
    mid_lens = [len(atoms_to_str(mid)) for mid in middles]
    fixed = all_digit and len(set(mid_lens)) == 1

    is_clean = all_digit or all_letter
    numeric_bonus = W_NUMERIC * similarity if all_digit else 0.0
    fixed_bonus = W_FIXED * similarity if fixed else 0.0
    mixed_penalty = 0.0 if is_clean else W_MIXED

    labels = [r['label'] for r in rows]
    lcp = common_prefix_chars(labels)
    lcs = common_suffix_chars(labels)
    label_score = min(LABEL_CAP, W_LABEL * (lcp + lcs))

    # Cohesion x distinctiveness x support. The support term is sub-linear
    # (log-count) so a huge but incohesive set cannot swamp a small, tight one.
    evidence = math.log1p(n) * similarity * uniqueness
    # A pattern that also matches rows of a different Type is less trustworthy:
    # discount the evidence by the fraction of matching rows that leak (scaled
    # to evidence, not a fixed per-row charge, so a large but type-mixed family
    # is only mildly reduced).
    reach_penalty = W_REACH * evidence * (leakage / support) if support else 0.0
    score = (evidence + numeric_bonus + fixed_bonus + label_score
             - mixed_penalty - reach_penalty)

    if all_digit and fixed:
        kind = 'numeric-fixed'
    elif all_digit:
        kind = 'numeric'
    elif all_letter:
        kind = 'alphabetic'
    else:
        kind = 'mixed'

    details = dict(
        evidence=evidence, numeric_bonus=numeric_bonus, fixed_bonus=fixed_bonus,
        mixed_penalty=mixed_penalty,
        label_score=label_score, reach_penalty=reach_penalty,
        score=score, cp=cp, cs=cs, lcp=lcp, lcs=lcs, n=n, k=k,
        similarity=similarity, uniqueness=uniqueness,
        kind=kind, prefix=atoms_to_str(pkey), suffix=atoms_to_str(skey),
    )
    return score, details


def _build_candidates(internal, rows_by_id):
    total = len(internal)
    by_pattern = defaultdict(list)
    by_pattern_type = defaultdict(list)
    for r in internal:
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
        support = len(by_pattern[(pkey, skey)])
        prefix_support = len(by_pattern[(pkey, ())])
        score, details = _score_candidate(pkey, skey, group_rows, support,
                                          prefix_support, total)
        leakage = support - len(ids)
        details.update(pkey=pkey, skey=skey, type=typ, ids=ids, leakage=leakage)
        candidates.append(details)
    return candidates


def _select_groups(candidates):
    scored = sorted(candidates, key=lambda c: (c['score'], c['k']), reverse=True)
    assigned = {}
    selected = []
    for c in scored:
        if c['score'] < SCORE_THRESHOLD:
            continue
        if any(i in assigned for i in c['ids']):
            continue
        for i in c['ids']:
            assigned[i] = c
        selected.append(c)
    return selected, assigned


def detect_groups(rows):
    """Group rows; return Detection. rows: iterable of (name, label, type[, weight])."""
    rows = [_normalize(r) for r in rows]

    name_counts = defaultdict(int)
    for name, _label, _typ, _weight in rows:
        name_counts[name] += 1
    duplicates = {n: c for n, c in name_counts.items() if c > 1}
    if duplicates:
        listing = ', '.join('%r (x%d)' % (n, c)
                            for n, c in sorted(duplicates.items()))
        raise ValueError(
            'duplicate variable names are not allowed; each variable name must '
            'be unique (data integrity error): %s' % listing)

    internal = []
    for i, (name, label, typ, weight) in enumerate(rows):
        internal.append(dict(id=i, name=name, label=label, type=typ,
                             weight=weight, name_atoms=tokenize(name)))
    rows_by_id = {r['id']: r for r in internal}

    selected, assigned = _select_groups(_build_candidates(internal, rows_by_id))

    groups = []
    for c in selected:
        first = rows_by_id[c['ids'][0]]
        label_common_prefix = first['label'][:c['lcp']]
        label_common_suffix = (first['label'][len(first['label']) - c['lcs']:]
                               if c['lcs'] else '')
        groups.append(Group(
            base=group_base(c['prefix'], c['suffix']),
            type=c['type'],
            prefix=c['prefix'],
            suffix=c['suffix'],
            prefix_atoms=len(c['pkey']),
            suffix_atoms=len(c['skey']),
            iterative_kind=c['kind'],
            score=c['score'],
            weighted_size=c['n'],
            member_count=c['k'],
            leakage=c['leakage'],
            label_common_prefix=label_common_prefix,
            label_common_suffix=label_common_suffix,
            member_indices=tuple(c['ids']),
            breakdown=dict(
                evidence=c['evidence'], numeric=c['numeric_bonus'],
                fixed=c['fixed_bonus'], mixed=c['mixed_penalty'],
                label=c['label_score'], reach=c['reach_penalty'],
            ),
        ))

    idx_of = {id(c): j for j, c in enumerate(selected)}
    assignment = tuple(idx_of[id(assigned[i])] if i in assigned else None
                       for i in range(len(internal)))

    return Detection(groups=tuple(groups), assignment=assignment)


def describe_member(group, name, label):
    """Return per-member info for one member of a group."""
    atoms = tokenize(name)
    middle = atoms_to_str(atoms[group.prefix_atoms:len(atoms) - group.suffix_atoms])

    start = len(group.label_common_prefix)
    end = len(label) - len(group.label_common_suffix) if group.label_common_suffix else len(label)
    if end < start:
        end = start
    label_middle = label[start:end]

    return MemberInfo(
        name_iterative=middle,
        label_iterative=label_middle,
    )


def group_from_columns(base, prefix, suffix, iterative_kind,
                       label_prefix='', label_suffix=''):
    """Reconstruct a lightweight :class:`Group` from already-stored grouping data.

    ``base`` is the ``L1 group`` value, ``prefix``/``suffix`` the name common
    parts recovered from ``L1 group name``, ``label_prefix``/``label_suffix`` the
    label common parts recovered from ``L1 group label``, and ``iterative_kind``
    the kind derived from the members' ``L1 iter`` values. This rebuilds just
    enough of a :class:`Group` so :func:`fit_group` and :func:`describe_member`
    can be reused against it. Aggregate fields (``score``, ``weighted_size``,
    ...) are not meaningful here and are zeroed.
    """
    return Group(
        base=base,
        type='',
        prefix=prefix or '',
        suffix=suffix or '',
        prefix_atoms=len(tokenize(prefix or '')),
        suffix_atoms=len(tokenize(suffix or '')),
        iterative_kind=iterative_kind or '',
        score=0.0,
        weighted_size=0.0,
        member_count=0,
        leakage=0,
        label_common_prefix=label_prefix or '',
        label_common_suffix=label_suffix or '',
        member_indices=(),
        breakdown={},
    )


def fit_group(group, name, label):
    """Return a :class:`MemberInfo` if ``name`` fits ``group``'s pattern, else ``None``.

    A name "fits" when it starts with the group's common prefix, ends with its
    common suffix, leaves a non-empty iterative middle, and that middle matches
    the group's ``iterative_kind`` (numeric / alphabetic). This is used to
    extend an already-filled group to a newly discovered row without running a
    full detection pass over all rows.
    """
    atoms = tokenize(name)
    p = group.prefix_atoms
    s = group.suffix_atoms
    if p + s >= len(atoms):
        return None
    if atoms_to_str(atoms[:p]) != (group.prefix or ''):
        return None
    suffix_part = atoms_to_str(atoms[len(atoms) - s:]) if s else ''
    if suffix_part != (group.suffix or ''):
        return None

    middle = atoms[p:len(atoms) - s]
    if not middle:
        return None
    if group.iterative_kind in ('numeric', 'numeric-fixed'):
        if not all(a[0] == 'digit' for a in middle):
            return None
    elif group.iterative_kind == 'alphabetic':
        if not all(a[0] == 'letter' for a in middle):
            return None

    return describe_member(group, name, label)


