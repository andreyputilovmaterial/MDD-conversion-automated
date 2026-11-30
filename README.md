# autoconversion

Automates conversion of MDD and SPSS files. The shipped programs are:

- `group` — groups flat variable names into hierarchical groups (e.g. turning
  `DataCollection_001`, `DataCollection_002`, … into a single `DataCollection` group).
- `spss_read_vars` — reads variable metadata (name, label, type) from an SPSS `.sav`
  file into a CSV suitable for the `group` program.

## How to use it

The distributable is a single-file bundle (`dist/mdmautoconversion_bundle.py`) plus a
`LICENSE` and `README.md`. The `group` program needs only the Python standard library;
`spss_read_vars` additionally needs `pyreadstat` (see `requirements.txt`).

Run the grouping program:

```
python mdmautoconversion_bundle.py --program group --input variables.csv [--output grouped.csv]
```

The input CSV must have name/label/type columns (matched case/space-insensitively):
`Variable name` (or `name`), `Label`, `Type`, plus an optional `Weight` column. The
output CSV contains the same rows plus grouping columns; when `--output` is omitted it
is written next to the input as `<input>.grouped.csv`.

Run the SPSS variable reader:

```
pip install -r requirements.txt
python mdmautoconversion_bundle.py --program spss_read_vars --input data.sav [--output variables.csv]
```

It writes `Variable name`, `Label`, and `Type` columns (the `Type` wording is derived
from each variable's SPSS type). When `--output` is omitted it is written next to the
input as `<input>.variables.csv`.

## For developers

To build the distributable yourself, run `build.sh` (macOS/Linux) or `build.bat`
(Windows). Both use the vendored `pinliner` fork to produce
`dist/mdmautoconversion_bundle.py`, copy `LICENSE`/`README.md` into `dist/`, and verify
the bundle with `--program done`.

A program can be started three equivalent ways (using `group` as the example; the
same applies to `spss_read_vars`):

- **Single-file bundle** (distribution): `python mdmautoconversion_bundle.py --program group --input foo.csv`
- **Direct module invocation** (development): `python -m src.program_group_variables --input foo.csv`
- **Launcher proxy** (development): `python -m src.launcher --program group --input foo.csv`

See [Architecture](docs/architecture.md) for the internals.

## Legacy SPSS conversion

The original SPSS `dmsrun` driver lives in `run_spss_convert.bat` (it is not part of
the pinliner bundle); its DMS script is `src/lib/RawSPSSConvert.dms`.

