# autoconversion

Automates conversion of MDD and SPSS files. The currently shipped program is
`group`, which groups flat variable names into hierarchical groups (e.g. turning
`DataCollection_001`, `DataCollection_002`, … into a single `DataCollection` group).

## How to use it

The distributable is a single-file bundle (`dist/mdmautoconversion_bundle.py`) plus a
`LICENSE` and `README.md`. It needs only the Python standard library — no third-party
packages.

Run the grouping program:

```
python mdmautoconversion_bundle.py --program group --input variables.csv [--output grouped.csv]
```

The input CSV must have name/label/type columns (matched case/space-insensitively):
`Variable name` (or `name`), `Label`, `Type`, plus an optional `Weight` column. The
output CSV contains the same rows plus grouping columns; when `--output` is omitted it
is written next to the input as `<input>.grouped.csv`.

## For developers

To build the distributable yourself, run `build.sh` (macOS/Linux) or `build.bat`
(Windows). Both use the vendored `pinliner` fork to produce
`dist/mdmautoconversion_bundle.py`, copy `LICENSE`/`README.md` into `dist/`, and verify
the bundle with `--program done`.

A program can be started three equivalent ways:

- **Single-file bundle** (distribution): `python mdmautoconversion_bundle.py --program group --input foo.csv`
- **Direct module invocation** (development): `python -m src.group_variables --input foo.csv`
- **Launcher proxy** (development): `python -m src.launcher --program group --input foo.csv`

See [Architecture](docs/architecture.md) for the internals.

## Legacy SPSS conversion

The original SPSS `dmsrun` driver lives in `run_spss_convert.bat` (it is not part of
the pinliner bundle); its DMS script is `src/lib/RawSPSSConvert.dms`.

