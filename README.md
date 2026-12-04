# autoconversion

Automates conversion of MDD and SPSS files. The shipped programs are:

- `group` — groups flat variable names into hierarchical groups (e.g. turning
  `DataCollection_001`, `DataCollection_002`, … into a single `DataCollection` group).
- `spss_read_vars` — reads variable metadata (name, label, type) from an SPSS `.sav`
  file into the conversion map.

## The conversion map

Both programs read and write the **same** `.xlsx` file, called the *conversion map*
(passed with `--map`). It has two sheets:

- `overview` — basic info: the source `.sav` file name, its fully resolved path, and
  the time the map was last updated.
- `variables` — one row per variable, with identity columns (`Variable name`,
  `Label`, `Type`, `Weight`), grouping columns (`L1 group name`,
  `L1 group label`, `L1 group type`, `L1 iter`, `L1 iter label`,
  `L1 group score`), and tracking columns
  (`Status`, `First discovered`, `First modified`, `Issues`). Each pass level
  adds another such block prefixed with the next level (`L2 …`, `L3 …`, etc.).

`Weight` defaults to `1` (a blank cell is treated as `1`). `L1 group name`
records the group's name pattern (`Prefix[L1]Suffix`) and `L1 group label`
records the label pattern (`Prefix - {L1} - Suffix`).

The map is updated **in place** (nothing is removed). New variables are inserted at
their SPSS position rather than appended, and variables that disappeared from the
current `.sav` are kept and marked `historic`. Timestamps are time-zone-aware ISO
strings.

## How to use it

The distributable is a single-file bundle (`dist/mdmautoconversion_bundle.py`) plus a
`LICENSE` and `README.md`. The `group` program needs the Python standard library plus
`openpyxl`; `spss_read_vars` additionally needs `pyreadstat` (see `requirements.txt`).

Read SPSS variable metadata into the map:

```console
pip install -r requirements.txt
python mdmautoconversion_bundle.py --program spss_read_vars --input data.sav --map map.xlsx
```

Then fill the grouping columns (only the unfilled rows are touched when the map is
already partially grouped):

```console
python mdmautoconversion_bundle.py --program group --map map.xlsx
# optional: relax the mixed-type penalty (1 = no penalty, 0 = max).
# When omitted, the default is 0.0001 at L0 and 0.85 at L1+.
python mdmautoconversion_bundle.py --program group --map map.xlsx --tune-type-mismatch-factor 0.5
```

Grouping is hierarchical. The default pass (`L0`) groups variable names into the
`L1` columns; a `L1` pass groups those `L1` groups (and any ungrouped rows) into
`L2`; a `L2` pass groups `L2` (falling back to `L1`, then to the variable names)
into `L3`; and so on. The level flag is case-insensitive (`l1` == `L1`):

```console
python mdmautoconversion_bundle.py --program group --map map.xlsx --level L1
python mdmautoconversion_bundle.py --program group --map map.xlsx --level L2
```

## For developers

To build the distributable yourself, run `build.sh` (macOS/Linux) or `build.bat`
(Windows). Both use the vendored `pinliner` fork to produce
`dist/mdmautoconversion_bundle.py`, copy `LICENSE`/`README.md` into `dist/`, and verify
the bundle with `--program done`.

A program can be started three equivalent ways (using `group` as the example; the
same applies to `spss_read_vars`):

- **Single-file bundle** (distribution): `python mdmautoconversion_bundle.py --program group --map map.xlsx`
- **Direct module invocation** (development): `python -m src.program_group_variables --map map.xlsx`
- **Launcher proxy** (development): `python -m src.launcher --program group --map map.xlsx`

See [Architecture](docs/architecture.md) for the internals.

## Legacy SPSS conversion

The original SPSS `dmsrun` driver lives in `run_spss_convert.bat` (it is not part of
the pinliner bundle); its DMS script is `src/lib/RawSPSSConvert.dms`.

