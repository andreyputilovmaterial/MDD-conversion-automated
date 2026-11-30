# Architecture

## Data flow

The `group` program reads a CSV of flat variable rows (`name`, `label`, `type`, optional
`weight`), runs `src/grouping/grouping_core.detect_groups`, and writes the same rows plus
grouping columns to a `.grouped.csv` output.

The `spss_read_vars` program reads an SPSS `.sav` file's variable metadata with
`pyreadstat`, derives the `Type` wording via `src/type_string/spss_type_string.type_string`,
and writes `Variable name` / `Label` / `Type` columns to a `.variables.csv` output — the
same three columns `group` consumes.

## Submodules (`.gitmodules`)

| Path | Purpose | Remote |
| --- | --- | --- |
| `src/lib/MDD-read-py` | MDD → JSON (separate tool, not bundled) | <https://github.com/andreyputilovmaterial/MDD-read-py.git> |
| `src_dev_build/lib/pinliner` | Single-file bundling | <https://github.com/The-city-not-present/pinliner.git> |

## Build & distribution

`build.sh` (macOS/Linux) / `build.bat` (Windows) use the vendored `pinliner` fork to
produce a single-file `dist/mdmautoconversion_bundle.py` with a `--main src.launcher
--main-attr main` entry point, and copy `LICENSE`/`README.md` into `dist/`.

`spss_read_vars` imports `pyreadstat` lazily (only when the program is invoked), so the
bundle still builds and runs every other program without that optional dependency.

## Three ways to launch a program

1. **Single-file bundle** (distribution):

   ```
   python mdmautoconversion_bundle.py --program group --input foo.csv
   ```

2. **Direct module invocation** (development):

   ```
   python -m src.program_group_variables --input foo.csv
   ```

3. **Launcher proxy** (development):

   ```
   python -m src.launcher --program group --input foo.csv
   ```

The same three patterns apply to `spss_read_vars` (swap `group` → `spss_read_vars` and
`program_group_variables` → `program_spss_read_vars`).
