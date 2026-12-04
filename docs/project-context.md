# Project context (permanent working memory)

## What this repository is

`MDD-conversion-automated` (a.k.a. "autoconversion") automates conversion of MDD and
SPSS files. The shipped programs are:

- `group` — groups flat variable names into hierarchical groups.
- `spss_read_vars` — reads variable metadata (name/label/type) from an SPSS `.sav`
  file into the conversion map.

Both programs read/write a single shared `.xlsx` "conversion map" (passed via
`--map`), with two sheets: `overview` (source file name/path + last-update time) and
`variables` (one row per variable + grouping + tracking columns).

## Architecture

- `src/` — the bundled Python package (single-file bundle via `pinliner`).
  - `src/launcher.py` — universal dispatcher (`--program <name>`).
  - `src/grouping/grouping_core.py` — pure computation (no xlsx, no CLI), plus
    `fit_group`/`group_from_columns` for extending an already-filled group.
  - `src/program_group_variables.py` — CLI entry point for the `group` program.
  - `src/type_string/spss_type_string.py` — pure module:
    `type_string(format_spec, measure=None)`, the single place where the `Type` column
    wording is defined.
  - `src/type_string/group_type_string.py` — pure module:
    `group_type_string(member_types, member_iterative_parts)` +
    `parse_group_type_string`, the single place where the group-type column
    wording (`L1 group type`, `L2 group type`, …) is defined.
  - `src/program_spss_read_vars.py` — CLI entry point for the `spss_read_vars` program;
    reads `.sav` metadata with `pyreadstat` and merges it into the map.
  - `src/map/map_core.py` — pure conversion-map data model + `merge_orders` (position-
    preserving merge of SPSS order vs existing rows).
  - `src/map/xlsx_io.py` — `openpyxl`-backed map read/write (lazy import).
- `src/lib/` — external submodules/tools, **not** bundled (`MDD-read-py`,
  `RawSPSSConvert.dms`).
- `src_dev_build/lib/pinliner` — vendored pinliner fork (git submodule) used by the build.
- `build.sh` / `build.bat` — produce `dist/mdmautoconversion_bundle.py` + LICENSE/README.
- `run_spss_convert.bat` — legacy SPSS `dmsrun` driver (preserved from the old build.bat).

## Decisions

- The `group` bundle excludes `src/lib/` by not giving `src/lib/` an `__init__.py`, so
  pinliner skips the whole directory (the `MDD-read-py` submodule is a separate tool).
- `spss_read_vars` reads `.sav` files with the third-party `pyreadstat` package, and the
  map is read/written with `openpyxl`; both are imported **lazily** so the bundle still
  builds and runs `group`/`done`/`test` without them. Running a program without its
  optional dependency raises a readable `ImportError` with install instructions.
- `spss_read_vars` reads with `output_format="dict"` so it needs only `pyreadstat`
  (+ its transitive `numpy`/`narwhals`) and not `pandas`.
- The `Type` column wording lives in one place:
  `src/type_string/spss_type_string._TYPE_WORDING` (mapping category → string).
- `spss_read_vars` also embeds SPSS value labels (`meta.variable_value_labels`,
  `{code: label}`) into the `Type` string via
  `type_string(format_spec, measure, value_labels)`. The codes are appended as a
  whitespace-free, lossless slug after a `-codes-` marker
  (e.g. `numeric-codes-1=Male,2=Female`); reserved chars (`% , = _`) and all
  other whitespace are percent-encoded, space maps to `_` for readability, so the
  encoding is one-to-one (uniqueness per label set) and reversible via
  `parse_type_string`. Numeric codes are canonicalised (`1.0` == `1`) and sorted
  numerically; string codes sort lexicographically. This makes the `Type` string
  a richer grouping discriminator: two numeric grids that share a name pattern
  but use different answer codes no longer collapse into one group.
- Special case: a numeric variable whose value labels form a simple yes/no flag
  (code `1` defined, no other code besides `0` — i.e. `1` alone = `1/sysmissing`,
  or `0`+`1` = `1/0`) gets the fixed wording `numeric-code-catflag` instead of the
  generic `numeric-codes-...` slug. This deliberately collapses the various flag
  label texts into one string (an intentional exception to the uniqueness rule).
- The group-type column is derived **after** group names are assigned (a post
  step in `run_grouping`), and its wording lives in
  `src/type_string/group_type_string.py`. It mirrors the variable `Type` slug: a
  base wording (`multi-punch` when every member is `numeric-code-catflag`,
  `grid` when all members share one `Type`, `block` when they mix) followed by
  `-` and a lossless, comma-separated slug of every ``iter`` value
  in the group (e.g. `grid-001,002,003`, `multi-punch-1,2`). `block` is now
  reachable in principle (mixed-type grouping is scored, not hard-rejected) but
  practically never appears: a mixed-type candidate is penalised per mismatched
  row (scaled by `(1 - TYPE_MISMATCH_FACTOR)`, `0.0001`), so it falls below the
  score threshold unless that factor is relaxed.
- The grouping columns were reorganised (2026-12-04): the separate `L1 group`
  (base) column was dropped, so `L1 group name` is now the single group-name
  column and doubles as the name input for the next pass. The per-level order is
  `L{n} group name`, `L{n} group label`, `L{n} group type`, `L{n} iter`,
  `L{n} iter label`, `L{n} group score`. `L{n} group name` combines the raw name
  common prefix/suffix as ``Prefix[L{n}]Suffix`` (reversible via
  `map_core.group_name`/`split_group_name`, with the `l1_*` wrappers kept), while
  `L{n} group label` is a display-only ``Prefix - {L{n}} - Suffix`` that strips
  the common ``:``/``-`` separators before joining and drops a blank
  prefix/suffix's adjacent `` - ``. Because the label cell is not reversible,
  extending a group re-derives the label common prefix/suffix from the members'
  ``Label`` values (`grouping_core.common_prefix_chars`/`common_suffix_string`).
  `Group size`, `Group members`, `Name iterative kind`, `Reconstructed name`,
  `Reconstructed label`, and `Pattern leakage` were dropped; the iterative kind is
  now re-derived from the members' `L1 iter` values via
  `grouping_core.iterative_kind_of` instead of being stored.
- The conversion map is the single source of truth; it is updated **in place** and
  nothing is removed. `Status` is `new`/`current`/`historic`; "unfilled" means an empty
  `L1 group name` cell (the `group` program fills only those at level `L0`). Timestamps
  are TZ-aware ISO strings. Order merge: current-SPSS rows keep SPSS order; historic rows
  are slotted next to their old neighbours (anchor-based, no LCS needed because names are
  unique).
- `grouping_core` scores a candidate with a single statistical signal (no hardcoded
  minimum lengths): `evidence = log1p(n) * similarity * uniqueness`, where `n` is the
  weighted member count, `similarity = (common prefix+suffix length) / avg name length`
  (cohesion), and `uniqueness = log(total / prefix_support)` is the inverse-document-
  frequency of the common *prefix* (distinctiveness of the anchor). The log-count makes
  huge but incohesive sets unable to swamp small tight ones. A one-letter prefix
  (`D`/`Q`/`C`/`S`) stays possible but weak: it is not unique (low IDF) and leaves the
  members mostly dissimilar. Numeric/fixed-index bonuses and the mixed-iterative
  penalty are scaled by `similarity` so they cannot rescue a weak anchor. This replaces
  the earlier hardcoded `MIN_PREFIX`/`MIN_COMMON`/`MIN_RATIO` gates and the removed
  `W_MIDLEN` reward for long iterative parts. Type is a graded discriminator: a
  name-pattern candidate whose rows share one `Type` is scored normally, while a
  mixed candidate is penalised, scaled by `(1 - TYPE_MISMATCH_FACTOR)` (`0.0001` =
  near-full penalty, `1` = no penalty). A clear type majority (one type with `>=
  MIN_MEMBERS` rows that is strictly larger than the others, e.g. `2+1` or `8+1`)
  is charged per mismatched row (`TYPE_MISMATCH_PENALTY`), so one odd row's cost is
  independent of group size and a small tight group absorbs it more readily than a
  large one (the `log1p` marginal size gain is bigger for a small group). A mix
  with no clear majority (`1+1`, `5+5`, ...) is charged a fixed
  `TYPE_BALANCE_PENALTY` instead, so it stays ungrouped unless the factor is close
  to 1. A clear type majority within a name pattern is recovered as its own
  homogeneous group by default (the minority rows are left as singletons), so
  `8X+1Y` groups the 8 and leaves the 1. The factor is overridable via
  `detect_groups(type_mismatch_factor=...)` and, on the `group` program, the
  `--tune-type-mismatch-factor` flag. The old type-leakage `reach_penalty` was
  removed.
- A name pattern that mixes a purely-numeric iterative part with a non-numeric
  one (e.g. `QA1_001` next to `QA1_Nets_001_000`) recovers the numeric rows as
  their own grid: digit runs are single atoms, so the numeric grid has no longer
  prefix of its own and lands in the same bucket as the nested rows.
  `_build_candidates` emits the purely-numeric rows as a separate candidate
  (numeric-only, not a general alphabetic/mixed split, to avoid two same-named
  groups). On the real survey maps this recovered 22 grids (QA1, QA2, QN1, QN2,
  QN3, …) with zero changes to existing groups.
- Generic single-letter iteration markers (`r` = row, `c` = column) are folded
  into the iterative part by a statistical pre-pass, not a hardcoded
  dictionary. `collect_markers` scans every name and counts, per letter that
  sits directly before a digit run and is not the first atom, how many distinct
  stems use it (`r` before a number in `C4r1`, `S8r1`, `C14Ar10c1`, …). A letter
  used by many stems is a generic marker: `_marker_genericity(m) = 1 - 1/count`
  (0 below 3 stems). `_score_candidate` then (a) treats a middle of the form
  `[marker][digits]` as a clean numeric grid over the digit tail, adding a
  `marker_bonus` (`W_MARKER`) scaled by similarity and genericity instead of the
  `W_MIXED` penalty; and (b) treats a generic marker left dangling at the end of
  the prefix over a numeric middle (`C4r` + `1..99`) as a wrong boundary, adding
  a `marker_penalty` (`W_MARKER_PENALTY`) and excluding the marker from the
  prefix's cohesion (`cp`), so `C4 | r1..r99` beats `C4r | 1..99`. Because a
  sub-question row (`C4ar1`) shares the `C4` prefix with `C4r1`,
  `_build_candidates` also recovers the marked-numeric subset from a mixed
  bucket (parallel to the numeric-grid recovery). Result on the real map:
  `C4r12` → `C4` + `r12`, `C4ar1` → `C4a` + `r1`, `C14Ar10c1` → `C14Ar10` +
  `c1`, `CTPr1` → `CTP` + `r1`.
- Scoring tuning knobs are exposed on the `group` program under a uniform `--tune-*`
  prefix (planned for a larger set of tuning overrides). The first is
  `--tune-type-mismatch-factor`, which accepts a value in `[0, 1]` (`0` = maximum
  mixed-type penalty, `1` = no penalty) and is threaded through `run_grouping` into
  `detect_groups`. The penalty constants are `TYPE_MISMATCH_PENALTY` (`4.0`, per
  mismatched row of a clear-majority mix) and `TYPE_BALANCE_PENALTY` (`100.0`, for
  a mix with no clear majority). When the flag is omitted, the default depends on
  the pass level: `L0` uses `TYPE_MISMATCH_FACTOR` (`0.0001`, near-restrictive) and
  `L1`+ uses `TYPE_MISMATCH_FACTOR_HIGHER` (`0.85`), chosen so a 3-row `2+1`
  pattern groups, a `3+1` pattern groups only on a very strong name match, and a
  `5+` pattern keeps its odd row detached.
- Label common prefix/suffix are word-boundary aware and truncation-tolerant.
  ``common_prefix_chars`` stops at a word boundary (never cuts a word in half),
  and ``common_suffix_string`` recovers a constant label tail that was truncated
  at different points per row: it returns the longest string that is a
  word-boundary suffix of at least one label and a word-boundary substring of all
  of them. This rejects a mid-word overlap (``Google``/``Apple``/``Nestle`` share
  ``le``) while keeping a separate trailing word (``company``). Because the
  recovered suffix is not necessarily at the end of every label,
  ``describe_member`` locates it via ``_rfind_word_boundary`` instead of slicing
  the last ``lcs`` characters.
- Group names (the ``L{n} group name`` column) are unique per (common prefix, common
  suffix): the stored pattern is ``prefix + [L{n}] + suffix``, so two patterns that
  share a prefix but differ in suffix (e.g. ``QA1_Nets_*_000`` vs ``QA1_Nets_*_001``)
  stay distinct groups instead of collapsing into one name. `grouping_core` still
  computes an internal ``base`` (``strip_trailing_separators(prefix) + suffix``) for
  its own scoring/tests, but the map no longer stores it.
- ``detect_groups`` raises a ``ValueError`` on duplicate variable names (an
  integrity error), because a group of identical names would have no unique
  iterative part.
- `xlsx_io.save_map` applies a fixed visual layout on every save: overview columns
  `Key`/`Value` = 27.86/102.86 wide with a 1.5x bold header row; variables columns
  are sized by role — name columns (`Variable name` and every `L{n} group name`) =
  32.14, label columns (`Label` and every `L{n} group label`) = 40.00, type columns
  (`Type` and every `L{n} group type`) = 14.93 (+10% over the old 13.57), `Weight`
  = 8.71 — with a 1.5x bold header; every other column after `L1 group name`
  (`L{n} iter`, `L{n} iter label`, `L{n} group score`, and the tracking columns,
  including any `L2 …`/`L3 …` blocks) is 13.57 wide with grey (`#888888`) text (no
  background fill) on both header and data cells. The `variables` header row is also
  frozen (`freeze_panes = 'A2'`) so it stays visible when scrolling. The number of
  grouping levels written is derived from the columns actually present in the rows
  (`xlsx_io._max_group_level`).
- The `Weight` column defaults to `1`: blank weights are normalised to `'1'` when a
  row is created (`map_core.empty_variables_row`) and when a map is loaded
  (`xlsx_io.load_map`), so the saved map never leaves that column blank. The
  per-group `weighted_size`/`member_count` aggregates are still computed internally
  for scoring/sorting, but they are no longer stored as map columns.
- The `group` program now accepts a `--level` flag (`L0` default; case-insensitive,
  so `l1` == `L1`). Level `L0` groups variable names into the `L1` columns (the old
  behaviour); level `L1` groups the `L1` groups into `L2`; level `L2` groups `L2`
  (falling back to `L1`, then to the variable name/label/type) into `L3`, etc. A
  higher-level pass builds one synthetic row per distinct group (or ungrouped
  variable), runs `detect_groups` on those synthetic rows, and writes the result to
  the next level's columns. A group's weight is `1 - (1-w1)(1-w2)…` over its member
  rows (`_combined_weight`), so a group of weight-1 rows has weight 1. Ungrouped
  singleton rows are left unfilled and are implied at runtime by falling back to the
  previous level, not written as `[L{n}]`-only patterns. `_level_value` parses the
  flag with a case-insensitive regex (`l`/`L` optional prefix + `\d+`), so any depth
  (`l12`, …) and surrounding whitespace are accepted.
- CLI paths (`--map`, `--input`) are resolved to absolute paths with `os.path.abspath`
  immediately at argument-parse time, so every logged path and the stored source path
  is a full resolved path (never a bare `./xxx.xlsx`). Only the final success line is
  green and it is worded `saving as "<absolute path>"`; the `Read N variables from …`
  line is uncoloured.

- `build.bat` aborts early with a clear message when `dist` cannot be cleared or
  created (e.g. a locked bundle file or open editor handle) instead of ignoring the
  `RMDIR`/`MKDIR` failure and letting `pinliner` fail later; it also checks
  `ERRORLEVEL` after each `COPY`.

## Roadmap / open questions

- Wire the MDD conversion step (`MDD-read-py`) into the launcher as its own
  `--program`.
- The legacy SPSS `dmsrun` conversion (`run_spss_convert.bat` / `RawSPSSConvert.dms`)
  remains separate from the pinliner bundle; `spss_read_vars` covers the simpler
  read-variable-metadata case but not the full raw-conversion flow.
- Extending an existing group to a new row copies the group's stored group-level
  cells (`L1 group name`, `L1 group score`, `L1 group label`) verbatim,
  so the score/pattern are not recomputed for the added member. Revisit if per-group
  score accuracy is needed.
- Trailing post-numeric markers are not yet folded: `oe` (open-ended text, as
  in `C4r98oe`) sits *after* the digit run, so it is outside the current
  pre-numeric marker pass. `C4r98oe` still groups as `C[L1]r98oe` + iter `4`
  (pre-existing behaviour, not a regression). Handling it needs a symmetric
  post-numeric marker table in `collect_markers`, recognition of a
  `[marker][digits][trailing-marker]` middle, and a decision on whether `r98oe`
  joins the `r98` row's group.


