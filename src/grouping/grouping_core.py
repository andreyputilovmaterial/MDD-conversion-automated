"""Statistical grouping of flat variable names into hierarchical groups.

Pure computation module: no CSV, no CLI. Input is an iterable of row tuples;
output is native Python structures (dataclasses, tuples, dicts).

Contract
--------
detect_groups(rows, type_mismatch_factor=None) accepts an iterable of row tuples:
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

Rows of different ``Type`` may share one group, but a mixed-type candidate's
score is reduced by a type penalty scaled by ``(1 - type_mismatch_factor)``.
A clear type majority (one type with ``>= MIN_MEMBERS`` rows that is strictly
larger than the others, e.g. ``2+1`` or ``8+1``) is charged per mismatched row,
so one odd row costs the same whether it joins a 3-row or a 9-row group and a
small tight group absorbs it more readily (its ``log1p`` size gain is larger).
A mix with no clear majority (``1+1``, ``5+5``, ...) is charged a fixed
``TYPE_BALANCE_PENALTY`` and stays ungrouped unless the factor is close to 1.
With the default ``TYPE_MISMATCH_FACTOR`` (``0.0001``) a mixed group is
practically never selected, while a clear type majority within the same name
pattern is recovered as its own homogeneous group. Callers can override the
factor per detection via ``detect_groups(rows, type_mismatch_factor=...)``.

A name pattern that mixes a purely-numeric iterative part with a non-numeric
one (e.g. ``QA1_001`` next to ``QA1_Nets_001_000``) also recovers the numeric
rows as their own grid: because digit runs are single atoms, the numeric grid
has no longer prefix of its own and would otherwise be swallowed by the mixed
bucket.

A generic single-letter iteration marker (``r`` = row, ``c`` = column) that
sits directly before a digit run and recurs across many distinct stems is
folded into the iterative part instead of being kept in the common prefix:
``C4r1..C4r99`` groups as ``C4`` + ``r1..r99``, not ``C4r`` + ``1..99``. The
marker is recognised statistically by its cross-stem recurrence
(:func:`collect_markers`), not by a hardcoded dictionary.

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
W_MARKER = 1.5          # bonus for a generic iteration marker in the middle
W_MARKER_PENALTY = 1.5  # penalty for a generic marker left dangling in the prefix
W_LABEL = 0.05    # per char of common label part (weak)
LABEL_CAP = 3.0   # cap on the label contribution

# A candidate that mixes rows of different ``Type`` is not rejected outright:
# it is penalised and stays possible but is made drastically less likely.
# 1.0 = no penalty, 0.5 = half the penalty, 0.0001 = near-full penalty (the
# default). Two cases:
#   * a clear type majority (one type with >= MIN_MEMBERS rows that is strictly
#     larger than the others, e.g. 2+1 or 8+1) is charged per mismatched row, so
#     one odd row costs the same regardless of group size and a small tight group
#     absorbs it more readily than a large one (a granular, tunable dial);
#   * a mix with no clear majority (1+1, 5+5, ...) is genuinely ambiguous and is
#     charged a fixed TYPE_BALANCE_PENALTY, so it stays ungrouped unless the
#     factor is close to 1.
# Callers can override the factor per detection without changing the scoring
# shape.
TYPE_MISMATCH_FACTOR = 0.0001
TYPE_MISMATCH_PENALTY = 4.0    # points per mismatched row (clear-majority mix)
TYPE_BALANCE_PENALTY = 100.0   # points for a mix with no clear type majority

SCORE_THRESHOLD = 4.0
MIN_MEMBERS = 2


@dataclass(frozen=True)
class Group:
    base: str
    type: str            # single Type when homogeneous, '' when mixed
    prefix: str
    suffix: str
    prefix_atoms: int
    suffix_atoms: int
    iterative_kind: str
    score: float
    weighted_size: float
    member_count: int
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


def collect_markers(names):
    """Count distinct stems that place each letter directly before a digit run.

    A "marker" is a single letter atom that is immediately followed by a digit
    run and is not the first atom of the name (so a leading question letter
    ``Q``/``S``/``C`` is excluded). The same letter appearing before a number
    in many unrelated stems (``r`` in ``C4r1``, ``S8r1``, ``C14Ar10c1``) is a
    generic row/column iteration marker, while a letter seen in only one stem
    is a distinctive part of that stem's name.

    Returns ``{marker: set_of_stems}``; the stem is the name text up to (not
    including) the marker.
    """
    stems = defaultdict(set)
    for name in names:
        atoms = tokenize(name)
        for i, (kind, val) in enumerate(atoms):
            if kind != 'letter' or i == 0:
                continue
            if i + 1 < len(atoms) and atoms[i + 1][0] == 'digit':
                stems[val].add(atoms_to_str(atoms[:i]))
    return stems


def _marker_genericity(marker, marker_stems):
    """Return a [0, 1] weight for how generic ``marker`` is.

    0 when the marker is unknown or used by fewer than three stems (a
    distinctive part of a stem's name, or just noise); approaches 1 as it is
    shared by many unrelated stems (a generic row/column marker such as
    ``r``/``c``).
    """
    count = len(marker_stems.get(marker, ()))
    if count < 3:
        return 0.0
    return 1.0 - 1.0 / count


def _leading_marker_and_numeric_rest(middles):
    """Return (marker, rests) when every middle is a single letter + digit tail.

    ``middles`` is a list of atom lists. When every middle begins with the same
    single letter atom and its remaining atoms are all digit runs, returns
    ``(letter, [tail strings])``; otherwise ``(None, None)``.
    """
    first = middles[0]
    if not first or first[0][0] != 'letter':
        return None, None
    marker = first[0][1]
    rests = []
    for mid in middles:
        if (not mid or mid[0][0] != 'letter' or mid[0][1] != marker
                or len(mid) < 2 or not all(a[0] == 'digit' for a in mid[1:])):
            return None, None
        rests.append(atoms_to_str(mid[1:]))
    return marker, rests


def _trailing_letter(atoms):
    """Return the trailing single letter atom's value, else ``None``."""
    if atoms and atoms[-1][0] == 'letter':
        return atoms[-1][1]
    return None


def _is_word_char(c):
    """Return True for a regex ``\\w`` character (letter, digit or underscore)."""
    return c.isalnum() or c == '_'


def _starts_at_word_boundary(s, p):
    """Return True if position ``p`` is not between two word characters.

    A shared prefix/suffix may start at a word boundary but not in the middle of
    a word (i.e. not between two ``\\w`` characters). This rejects a coincidental
    mid-word overlap such as the ``le`` shared by ``Google``/``Apple``/``Nestle``
    while still accepting a genuinely separate trailing word (``company``).
    """
    return p == 0 or not (_is_word_char(s[p - 1]) and _is_word_char(s[p]))


def common_prefix_chars(strings):
    """Length of the common label prefix, stopping at a word boundary.

    The exact common prefix is computed character by character, then trimmed
    back while it ends in the middle of a word (its last character is a word
    character that some string continues with another word character), so the
    prefix never cuts a word in half.
    """
    m = min((len(s) for s in strings), default=0)
    lcp = 0
    for i in range(m):
        c = strings[0][i]
        if any(s[i] != c for s in strings[1:]):
            break
        lcp = i + 1
    while (lcp > 0 and _is_word_char(strings[0][lcp - 1])
           and any(len(s) > lcp and _is_word_char(s[lcp]) for s in strings)):
        lcp -= 1
    return lcp


def _contains_at_word_boundary(s, needle):
    start = s.find(needle)
    while start != -1:
        if _starts_at_word_boundary(s, start):
            return True
        start = s.find(needle, start + 1)
    return False


def common_suffix_string(strings):
    """Return the longest common label suffix that tolerates truncation.

    Each row's label may have been truncated at a different point, so the shared
    constant tail is recovered as the longest string that (a) is a suffix of at
    least one string (the most-truncated one ends with it) and (b) appears, at a
    word boundary, in every string. Requiring a word boundary prevents a mid-word
    overlap (``Google``/``Apple``/``Nestle`` all end in ``le``) from being
    mistaken for a common suffix, while still accepting a separate trailing word
    (``company``).
    """
    strings = [s for s in strings if s]
    if not strings:
        return ''
    min_len = min(len(s) for s in strings)
    candidates = set()
    for s in strings:
        for p in range(max(0, len(s) - min_len), len(s)):
            if _starts_at_word_boundary(s, p):
                candidates.add(s[p:])
    for cand in sorted(candidates, key=len, reverse=True):
        if all(_contains_at_word_boundary(s, cand) for s in strings):
            return cand
    return ''


def _rfind_word_boundary(s, needle, lo=0):
    """Return the last word-boundary start of ``needle`` in ``s`` at/after ``lo``.

    Returns ``len(s)`` when there is no such occurrence.
    """
    if not needle:
        return len(s)
    p = s.rfind(needle)
    while p >= lo:
        if _starts_at_word_boundary(s, p):
            return p
        p = s.rfind(needle, lo, p)
    return len(s)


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


def _score_candidate(pkey, skey, rows, prefix_support, total,
                     type_mismatch_factor, marker_stems):
    weights = [r['weight'] for r in rows]
    n = sum(weights)
    k = len(rows)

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

    # A "marked numeric" middle is a single leading letter shared by every
    # member followed by a pure digit tail (``r1``..``r99`` under the ``C4``
    # prefix). When that leading letter is a generic iteration marker
    # (``r``/``c``), the group really iterates over the digit tail and the
    # marker belongs to the iterative part, not the stem.
    marker, rests = _leading_marker_and_numeric_rest(middles)
    marker_genericity = (_marker_genericity(marker, marker_stems)
                         if marker is not None else 0.0)
    marked_numeric = marker is not None and marker_genericity > 0.0

    # A generic marker left dangling at the end of the prefix with a purely
    # numeric middle (``C4r`` + ``1..99``) is a sign the boundary is wrong: the
    # marker almost certainly belongs to the iterative part, so it should not
    # count toward the stem's cohesion.
    trailing = _trailing_letter(pkey)
    trailing_generic = (_marker_genericity(trailing, marker_stems)
                        if trailing is not None else 0.0)
    dangling_marker = trailing_generic if all_digit else 0.0

    cp = sum(len(v) for _k, v in pkey)
    if dangling_marker > 0.0:
        cp -= len(trailing)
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

    if marked_numeric:
        # Treat the marked-numeric middle as a clean numeric grid over its digit
        # tail: no mixed penalty, numeric/fixed bonuses on the tail, plus a bonus
        # proportional to how generic the marker is.
        rest_lens = [len(r) for r in rests]
        numeric_bonus = W_NUMERIC * similarity
        fixed_bonus = W_FIXED * similarity if len(set(rest_lens)) == 1 else 0.0
        mixed_penalty = 0.0
        marker_bonus = W_MARKER * similarity * marker_genericity
    else:
        numeric_bonus = W_NUMERIC * similarity if all_digit else 0.0
        fixed_bonus = W_FIXED * similarity if fixed else 0.0
        mixed_penalty = 0.0 if (all_digit or all_letter) else W_MIXED
        marker_bonus = 0.0

    marker_penalty = W_MARKER_PENALTY * similarity * dangling_marker

    labels = [r['label'] for r in rows]
    lcp = common_prefix_chars(labels)
    label_suffix = common_suffix_string(labels)
    lcs = len(label_suffix)
    label_score = min(LABEL_CAP, W_LABEL * (lcp + lcs))

    # Cohesion x distinctiveness x support. The support term is sub-linear
    # (log-count) so a huge but incohesive set cannot swamp a small, tight one.
    evidence = math.log1p(n) * similarity * uniqueness
    score = (evidence + numeric_bonus + fixed_bonus + label_score
             - mixed_penalty + marker_bonus - marker_penalty)

    # Type is a graded discriminator, not a hard rejection: a homogeneous
    # candidate is unpenalised, while a mixed candidate is penalised and scaled
    # by ``(1 - type_mismatch_factor)`` (factor 1 allows mixing freely, factor 0
    # applies the full penalty). A clear type majority (one type reaches
    # MIN_MEMBERS and is strictly larger than the others) is charged per
    # mismatched row, so one odd row's cost is independent of group size and a
    # small tight group absorbs it more readily than a large one. A mix with no
    # clear majority is charged a fixed balance penalty instead, so it stays
    # ungrouped unless the factor is close to 1.
    types = sorted({r['type'] for r in rows})
    type_mixed = len(types) > 1
    mismatched = 0
    has_clear_majority = False
    if type_mixed:
        type_counts = defaultdict(int)
        for r in rows:
            type_counts[r['type']] += 1
        counts = sorted(type_counts.values(), reverse=True)
        mismatched = len(rows) - counts[0]
        has_clear_majority = counts[0] >= MIN_MEMBERS and counts[0] > counts[1]
    impurity = mismatched / len(rows) if len(rows) else 0.0
    if type_mixed:
        if has_clear_majority:
            type_penalty = TYPE_MISMATCH_PENALTY * mismatched * (1.0 - type_mismatch_factor)
        else:
            type_penalty = TYPE_BALANCE_PENALTY * (1.0 - type_mismatch_factor)
    else:
        type_penalty = 0.0
    score -= type_penalty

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
        marker=marker, marker_genericity=marker_genericity,
        marker_bonus=marker_bonus, marker_penalty=marker_penalty,
        dangling_marker=dangling_marker,
        label_score=label_score,
        score=score, cp=cp, cs=cs, lcp=lcp, lcs=lcs, n=n, k=k,
        similarity=similarity, uniqueness=uniqueness,
        kind=kind, prefix=atoms_to_str(pkey), suffix=atoms_to_str(skey),
        label_suffix=label_suffix,
        types=types, type_mixed=type_mixed,
        type_factor=type_mismatch_factor, type_penalty=type_penalty,
        impurity=impurity, mismatched=mismatched,
        has_clear_majority=has_clear_majority,
    )
    return score, details


def _build_candidates(internal, rows_by_id, type_mismatch_factor, marker_stems):
    total = len(internal)
    by_pattern = defaultdict(list)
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

    candidates = []
    for (pkey, skey), ids in by_pattern.items():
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
        # ``(pkey, ())`` is always present except for the empty prefix (``()``),
        # whose key ``((), ())`` is deliberately skipped; use ``.get`` so we do
        # not mutate ``by_pattern`` while iterating over it.
        prefix_support = len(by_pattern.get((pkey, ()), ()))

        # Recover a clean numeric grid whose (prefix, suffix) is shared with
        # rows that have a non-numeric iterative part (e.g. QA1_001..099 vs
        # QA1_Nets_*). At atom granularity the digit run "001" is one atom, so
        # the numeric grid has no longer prefix of its own and lands in the same
        # bucket as the nested rows. Emit the purely-numeric rows as their own
        # candidate; the rest stays in the broad mixed candidate and is usually
        # captured by a more specific pattern anyway.
        numeric_ids = []
        for i in ids:
            atoms = rows_by_id[i]['name_atoms']
            mid = atoms[len(pkey):len(atoms) - len(skey)]
            if mid and all(a[0] == 'digit' for a in mid):
                numeric_ids.append(i)
        if len(numeric_ids) >= MIN_MEMBERS and len(numeric_ids) < len(ids):
            group_rows = [rows_by_id[i] for i in numeric_ids]
            score, details = _score_candidate(pkey, skey, group_rows,
                                              prefix_support, total,
                                              type_mismatch_factor, marker_stems)
            details.update(pkey=pkey, skey=skey, ids=numeric_ids)
            candidates.append(details)

        # Recover a "marked numeric" subset (a generic marker letter followed by
        # digits, e.g. C4r1..r99) from a bucket whose other rows have a
        # different middle structure (e.g. C4ar1..r99 also shares the "C4"
        # prefix). Without this, the marked rows stay in the broad mixed bucket
        # and the marker is wrongly kept in the prefix.
        by_marker = defaultdict(list)
        for i in ids:
            atoms = rows_by_id[i]['name_atoms']
            mid = atoms[len(pkey):len(atoms) - len(skey)]
            marker, _rests = _leading_marker_and_numeric_rest([mid])
            if marker is not None and _marker_genericity(marker, marker_stems) > 0.0:
                by_marker[marker].append(i)
        for marker_ids in by_marker.values():
            if len(marker_ids) < MIN_MEMBERS or len(marker_ids) == len(ids):
                continue
            group_rows = [rows_by_id[i] for i in marker_ids]
            score, details = _score_candidate(pkey, skey, group_rows,
                                              prefix_support, total,
                                              type_mismatch_factor, marker_stems)
            details.update(pkey=pkey, skey=skey, ids=marker_ids)
            candidates.append(details)

        # Split the name pattern by ``Type`` so a clear type majority can still
        # be recovered even when the whole pattern mixes types: the majority
        # rows form an unpenalised group while the minority rows are left as
        # singletons. When zero or several types qualify we do not split (a
        # balanced mix is ambiguous and would produce colliding group names).
        # Names are unique, so any subset of ``>= MIN_MEMBERS`` rows already has
        # ``>= 2`` distinct middles.
        by_type = defaultdict(list)
        for i in ids:
            by_type[rows_by_id[i]['type']].append(i)
        qualifying = [tids for tids in by_type.values()
                      if len(tids) >= MIN_MEMBERS]

        if len(qualifying) == 1:
            tids = qualifying[0]
            group_rows = [rows_by_id[i] for i in tids]
            score, details = _score_candidate(pkey, skey, group_rows,
                                              prefix_support, total,
                                              type_mismatch_factor, marker_stems)
            details.update(pkey=pkey, skey=skey, ids=tids)
            candidates.append(details)

        if len(by_type) > 1:
            group_rows = [rows_by_id[i] for i in ids]
            score, details = _score_candidate(pkey, skey, group_rows,
                                              prefix_support, total,
                                              type_mismatch_factor, marker_stems)
            details.update(pkey=pkey, skey=skey, ids=ids)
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


def detect_groups(rows, type_mismatch_factor=None):
    """Group rows; return Detection.

    rows: iterable of (name, label, type[, weight]).
    type_mismatch_factor: optional override for TYPE_MISMATCH_FACTOR (None = default).
    """
    if type_mismatch_factor is None:
        type_mismatch_factor = TYPE_MISMATCH_FACTOR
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

    marker_stems = collect_markers([r['name'] for r in internal])

    selected, assigned = _select_groups(
        _build_candidates(internal, rows_by_id, type_mismatch_factor,
                           marker_stems))

    groups = []
    for c in selected:
        first = rows_by_id[c['ids'][0]]
        label_common_prefix = first['label'][:c['lcp']]
        label_common_suffix = c['label_suffix']
        groups.append(Group(
            base=group_base(c['prefix'], c['suffix']),
            type=c['types'][0] if not c['type_mixed'] else '',
            prefix=c['prefix'],
            suffix=c['suffix'],
            prefix_atoms=len(c['pkey']),
            suffix_atoms=len(c['skey']),
            iterative_kind=c['kind'],
            score=c['score'],
            weighted_size=c['n'],
            member_count=c['k'],
            label_common_prefix=label_common_prefix,
            label_common_suffix=label_common_suffix,
            member_indices=tuple(c['ids']),
            breakdown=dict(
                evidence=c['evidence'], numeric=c['numeric_bonus'],
                fixed=c['fixed_bonus'], mixed=c['mixed_penalty'],
                marker=c['marker'], marker_bonus=c['marker_bonus'],
                marker_penalty=c['marker_penalty'],
                label=c['label_score'],
                type_mixed=c['type_mixed'], types=c['types'],
                type_factor=c['type_factor'], type_penalty=c['type_penalty'],
                impurity=c['impurity'], mismatched=c['mismatched'],
                has_clear_majority=c['has_clear_majority'],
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
    if group.label_common_suffix:
        end = _rfind_word_boundary(label, group.label_common_suffix, start)
    else:
        end = len(label)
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

    ``base`` is the group name value, ``prefix``/``suffix`` the name common
    parts recovered from the stored ``group name`` pattern, ``label_prefix``/
    ``label_suffix`` the label common parts recovered from the stored ``group
    label``, and ``iterative_kind`` the kind derived from the members' ``iter``
    values. This rebuilds just enough of a :class:`Group` so :func:`fit_group`
    and :func:`describe_member` can be reused against it. Aggregate fields
    (``score``, ``weighted_size``, ...) are not meaningful here and are zeroed.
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


