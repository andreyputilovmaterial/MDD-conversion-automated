# Project context (permanent working memory)

## What this repository is

`MDD-conversion-automated` (a.k.a. "autoconversion") automates conversion of MDD and
SPSS files. The currently shipped program is `group`, which groups flat variable names
into hierarchical groups.

## Architecture

- `src/` — the bundled Python package (single-file bundle via `pinliner`).
  - `src/launcher.py` — universal dispatcher (`--program <name>`).
  - `src/grouping_core.py` — pure computation (no CSV, no CLI).
  - `src/group_variables.py` — CLI entry point for the `group` program.
- `src/lib/` — external submodules/tools, **not** bundled (`MDD-read-py`,
  `RawSPSSConvert.dms`).
- `src_dev_build/lib/pinliner` — vendored pinliner fork (git submodule) used by the build.
- `build.sh` / `build.bat` — produce `dist/mdmautoconversion_bundle.py` + LICENSE/README.
- `run_spss_convert.bat` — legacy SPSS `dmsrun` driver (preserved from the old build.bat).

## Decisions

- The `group` bundle excludes `src/lib/` by not giving `src/lib/` an `__init__.py`, so
  pinliner skips the whole directory (the `MDD-read-py` submodule is a separate tool).

## Roadmap / open questions

- Wire the MDD/SPSS conversion steps (MDD-read-py, dmsrun) into the launcher as their
  own `--program`s.
