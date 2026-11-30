# Architecture

## Data flow

The `group` program reads a CSV of flat variable rows (`name`, `label`, `type`, optional
`weight`), runs `src/grouping_core.detect_groups`, and writes the same rows plus grouping
columns to a `.grouped.csv` output.

## Submodules (`.gitmodules`)

| Path | Purpose | Remote |
| --- | --- | --- |
| `src/lib/MDD-read-py` | MDD → JSON (separate tool, not bundled) | <https://github.com/andreyputilovmaterial/MDD-read-py.git> |
| `src_dev_build/lib/pinliner` | Single-file bundling | <https://github.com/The-city-not-present/pinliner.git> |

## Build & distribution

`build.sh` (macOS/Linux) / `build.bat` (Windows) use the vendored `pinliner` fork to
produce a single-file `dist/mdmautoconversion_bundle.py` with a `--main src.launcher
--main-attr main` entry point, and copy `LICENSE`/`README.md` into `dist/`.

## Three ways to launch the group program

1. **Single-file bundle** (distribution):

   ```
   python mdmautoconversion_bundle.py --program group --input foo.csv
   ```

2. **Direct module invocation** (development):

   ```
   python -m src.group_variables --input foo.csv
   ```

3. **Launcher proxy** (development):

   ```
   python -m src.launcher --program group --input foo.csv
   ```
