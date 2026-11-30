# Project context (permanent working memory)

## What this repository is

`MDD-conversion-automated` (a.k.a. "autoconversion") automates conversion of MDD and
SPSS files. The shipped programs are:

- `group` — groups flat variable names into hierarchical groups.
- `spss_read_vars` — reads variable metadata (name/label/type) from an SPSS `.sav`
  file into a CSV suitable for `group`.

## Architecture

- `src/` — the bundled Python package (single-file bundle via `pinliner`).
  - `src/launcher.py` — universal dispatcher (`--program <name>`).
  - `src/grouping/grouping_core.py` — pure computation (no CSV, no CLI).
  - `src/program_group_variables.py` — CLI entry point for the `group` program.
  - `src/type_string/spss_type_string.py` — pure module:
    `type_string(format_spec, measure=None)`, the single place where the `Type` column
    wording is defined.
  - `src/program_spss_read_vars.py` — CLI entry point for the `spss_read_vars` program;
    reads `.sav` metadata with `pyreadstat` and writes the CSV.
- `src/lib/` — external submodules/tools, **not** bundled (`MDD-read-py`,
  `RawSPSSConvert.dms`).
- `src_dev_build/lib/pinliner` — vendored pinliner fork (git submodule) used by the build.
- `build.sh` / `build.bat` — produce `dist/mdmautoconversion_bundle.py` + LICENSE/README.
- `run_spss_convert.bat` — legacy SPSS `dmsrun` driver (preserved from the old build.bat).

## Decisions

- The `group` bundle excludes `src/lib/` by not giving `src/lib/` an `__init__.py`, so
  pinliner skips the whole directory (the `MDD-read-py` submodule is a separate tool).
- `spss_read_vars` reads `.sav` files with the third-party `pyreadstat` package (declared
  in `requirements.txt`). It is imported **lazily** inside
  `src/program_spss_read_vars.read_metadata`, so the bundle still builds and runs
  `group`/`done`/`test` without it; running `spss_read_vars` without `pyreadstat` raises
  a readable `ImportError` with install instructions.
- `spss_read_vars` reads with `output_format="dict"` so it needs only `pyreadstat`
  (+ its transitive `numpy`/`narwhals`) and not `pandas`.
- The `Type` column wording lives in one place:
  `src/type_string/spss_type_string._TYPE_WORDING` (mapping category → string).
  `spss_read_vars` never formats types itself; it calls
  `spss_type_string.type_string`.

## Roadmap / open questions

- Wire the MDD conversion step (`MDD-read-py`) into the launcher as its own
  `--program`.
- The legacy SPSS `dmsrun` conversion (`run_spss_convert.bat` / `RawSPSSConvert.dms`)
  remains separate from the pinliner bundle; `spss_read_vars` covers the simpler
  read-variable-metadata case but not the full raw-conversion flow.

