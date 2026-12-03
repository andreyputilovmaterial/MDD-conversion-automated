# Architecture

## Data flow

Both programs read and write a single shared **conversion map** (`.xlsx`) with two
sheets:

- `overview` — key/value pairs: source `.sav` file name, its fully resolved path, and
  the last-update time.
- `variables` — one row per variable. Identity columns (`Variable name`, `Label`,
  `Type`, `Weight`) are followed by the grouping columns (`L1 group name`,
  `L1 group label`, `L1 group type`, `L1 iter`, `L1 iter label`,
  `L1 group score`) and the tracking columns
  (`Status`, `First discovered`, `First modified`, `Issues`). Each additional
  pass level appends the same six columns prefixed with the next level
  (`L2 …`, `L3 …`, etc.).

`Weight` defaults to `1` (blank = `1`). `L1 group name` records the group's name
pattern (`Prefix[L1]Suffix`) and `L1 group label` records the label pattern
(`Prefix - {L1} - Suffix`).

`spss_read_vars` reads an SPSS `.sav` file's variable metadata with `pyreadstat`,
derives the `Type` wording via `src/type_string/spss_type_string.type_string`, and
merges those rows into the map. Rows are never removed: new variables are inserted at
their SPSS position and variables absent from the current file are marked `historic`.
The merge/ordering logic lives in `src/map/map_core.merge_orders`.

`group` reads the map's `variables` sheet, runs `src/grouping/grouping_core.detect_groups`,
writes the grouping columns back, and then derives the `L1 group type` string
(`src/type_string/group_type_string.py`) for every grouped row. On a fresh map it
groups every row; on a partially filled map it only fills the unfilled rows
(extending existing groups where a new row clearly fits). Existing groups with no
detectable common prefix/suffix are reported as red console warnings and recorded in
the `Issues` column.

A `--level L1` (or higher) pass groups the previous level's groups instead of the
variable names: it reads each row's deepest assigned level (falling back to the
variable name/label/type), collapses rows that share a group into one synthetic
row, and runs `detect_groups` on those synthetic rows. A group's weight is
`1 - (1-w1)(1-w2)…` over its member rows, so a group of weight-1 rows has
weight 1. The result is written to the next level's columns (`L2 …` for a `L1`
pass).

## Module layout

- `src/map/map_core.py` — pure data model and merge/ordering logic (no third-party deps).
- `src/map/xlsx_io.py` — `openpyxl`-backed read/write; `openpyxl` is imported lazily.
- `src/grouping/grouping_core.py` — pure grouping computation (plus
  `fit_group` / `group_from_columns` used to extend existing groups).
- `src/type_string/spss_type_string.py` — the `Type` column wording, including the
  value-label codes appended as a whitespace-free, lossless slug
  (e.g. `numeric-codes-1=Male,2=Female`).
- `src/type_string/group_type_string.py` — the group-type column wording (`L1 group type`,
  `L2 group type`, …), mirroring the variable `Type` slug (e.g. `grid-001,002,…`,
  `multi-punch-1,2`, `block-…`).

## Submodules (`.gitmodules`)

| Path | Purpose | Remote |
| --- | --- | --- |
| `src/lib/MDD-read-py` | MDD → JSON (separate tool, not bundled) | <https://github.com/andreyputilovmaterial/MDD-read-py.git> |
| `src_dev_build/lib/pinliner` | Single-file bundling | <https://github.com/The-city-not-present/pinliner.git> |

## Build & distribution

`build.sh` (macOS/Linux) / `build.bat` (Windows) use the vendored `pinliner` fork to
produce a single-file `dist/mdmautoconversion_bundle.py` with a `--main src.launcher
--main-attr main` entry point, and copy `LICENSE`/`README.md` into `dist/`.

`spss_read_vars` imports `pyreadstat` and `openpyxl` lazily (only when the relevant
program is invoked), so the bundle still builds and runs every other program without
those optional dependencies.

## Three ways to launch a program

1. **Single-file bundle** (distribution):

   ```
   python mdmautoconversion_bundle.py --program group --map map.xlsx
   ```

2. **Direct module invocation** (development):

   ```
   python -m src.program_group_variables --map map.xlsx
   ```

3. **Launcher proxy** (development):

   ```
   python -m src.launcher --program group --map map.xlsx
   ```

The same three patterns apply to `spss_read_vars` (swap `group` → `spss_read_vars`,
`program_group_variables` → `program_spss_read_vars`, and add `--input data.sav`).
