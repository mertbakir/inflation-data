# Inflation data

Monthly consumer price indices and conversion tools for the US, the euro area, Türkiye, the UK, Japan, and Canada.

## Convert monthly rates and indices

Use Python 3.11 or later through uv. The converters use the Python standard library. The network refresh also uses system `curl`.

```sh
uv run python cli.py rates-to-index rates.csv --anchor-month 2019-12 --anchor-value 100 > index.csv
uv run python cli.py index-to-rates index.csv > rates.csv
```

Rate inputs have `month,monthly_percent` columns and index inputs have `month,index` columns. Both accept an optional `source_url` column and tab-delimited input with `--format tsv`. Use `--format enag` for a headerless ENAG TSV, `--format tuik` for the TÜİK TSV with one row per year, and `--format bls` for the BLS CPI-U index TSV. The BLS format skips the annual average (`M13`). Output is CSV.

The anchor is the month immediately before the first rate. A January rate of 2% and a December anchor of 100 yield a January index of 102. The converted CSV includes the anchor so the reverse conversion can recover January's rate. The reverse converter leaves the first month blank and calculates a percentage only when both consecutive monthly index levels are available.

For the legacy TÜİK file that starts with a February 2003 rate, choose January 2003 as the anchor. This reconstructs an index from the supplied percentages. The live feed uses published levels for TÜİK.

## Maintained feed

[`data/inflation.json`](data/inflation.json) is the complete snapshot that Kin can consume. The default-branch URL is `https://raw.githubusercontent.com/mertbakir/inflation-data/master/data/inflation.json`. Clients can use one HTTPS request and retain a previously validated snapshot for offline use. Provider requests run only during maintenance of this repository.

[STATE.md](STATE.md) shows the first month, latest available month, and latest index level for each series in the checked-in snapshot, followed by any missing observations.

GitHub Actions fetches BLS CPI-U through FRED, Eurostat, TÜİK, İTO, the UK ONS, Japan’s Statistics Bureau, and Statistics Canada daily. It uses the ENAG rates already in the repository and produces one normalized snapshot. If the data or coverage table changed, it opens or updates a PR. The file Kin reads changes when that PR merges into `master`.

To refresh locally, run these commands in the checkout and review the diff.

```sh
uv run python cli.py refresh
uv run python cli.py state > STATE.md
uv run python -m unittest discover -s tests
git diff -- data STATE.md
```

A failed refresh leaves the previous output in place. To preview a refresh separately, pass `--output /path/to/inflation.json`.

| Series ID | Display currency | Source and coverage |
| --- | --- | --- |
| `us-cpi` | USD | United States BLS CPI-U through FRED. Monthly all-items index, 1982–84=100. |
| `euro-area-hicp` | EUR | Eurostat monthly all-items HICP, 2025=100. The published euro-area aggregate accounts for changes in membership over time. |
| `tuik-cpi` | TRY | TÜİK national all-items index, 2025=100. Official DataBrowser history starts in January 2005. |
| `enag-cpi` | TRY | ENAG national monthly rates with TÜİK changes where ENAG has no rate. |
| `ito-istanbul-cpi` | TRY | İTO monthly Istanbul CPI changes with TÜİK changes where İTO has no consecutive levels. The current headline table starts in January 2024. |
| `uk-cpi` | GBP | UK ONS all-items index, 2015=100 (series D7BT). |
| `japan-cpi` | JPY | Statistics Bureau of Japan nationwide all-items index, 2025=100, via e-Stat. |
| `canada-cpi` | CAD | Statistics Canada national all-items index, 2002=100 (vector 41690973). |

One currency can have several series. The euro area aggregate is the broad EUR measure. National HICP series from Eurostat can be added under their own IDs when country-specific comparisons are needed. İTO covers Istanbul and should be labeled accordingly.

### Add an ENAG month

1. Find the provider's bulletin for the reference month and verify the headline **month-over-month** rate.
2. Append the reference month, percentage without the percent sign, and bulletin URL to [`data/enag-monthly.tsv`](data/enag-monthly.tsv), separated by tabs. Record each month once. Leave unpublished ENAG months out of the input.
3. Run the same refresh and checks above. Review any revisions to existing months.

The initial ENAG inputs come from the operator-maintained TSV through July 2026. The August to November 2026 updates were cross-checked against ENAG’s public announcements. Rows with no link use the ENAG series landing page as attribution. ENAG's first tracked change is January 2020, relative to an index of 100 in December 2019.

### TÜİK fallback for ENAG and İTO

The feed uses the selected provider's month-over-month change wherever available. It uses TÜİK's change between consecutive months before the provider's coverage, across internal gaps, and for recent months as soon as TÜİK publishes them. For İTO, two consecutive published levels are needed to calculate a monthly change. When an İTO release fills a gap, its available changes take precedence on the next refresh.

Each series is built by multiplying or dividing by the monthly change around its own anchor. ENAG uses its December 2019 anchor and İTO uses its first published level. Neither series uses TÜİK's raw index levels. If neither source supports a needed monthly change, the refresh fails and keeps the last valid snapshot. The feed identifies the fallback with TÜİK URLs in `observation_sources`.

## Feed format

The JSON object has `schema_version` set to 2. Each entry in `series` includes a stable `id`, ISO `currency`, `source_url`, `index_basis`, `start_month` in YYYY-MM, and a chronological `values` array. Index values are exact decimal strings. Position zero is the start month, each next position advances one calendar month, and a missing observation is `null`. If present, `observation_sources` maps zero-based positions to release URLs and overrides the series-level source for those months.

For example, a series starting in December 2025 can have a gap in January and a source override for February.

```json
{"start_month":"2025-12","values":["100.00",null,"102.40"],"observation_sources":{"2":"https://example.com/cpi"}}
```

A change of index basis requires rebuilding the complete series together. Use `jq . data/inflation.json` to inspect the generated file with readable indentation.

## Missing observations

Run `uv run python cli.py gaps` to list every month explicitly marked `null` in the snapshot. Use `--input PATH` to inspect another snapshot and `--check` to exit with status 1 if any gap has no documented reason.

The US all-items CPI for October 2025 is deliberately `null`. The Bureau of Labor Statistics [did not publish the value](https://www.bls.gov/bls/2025-lapse-revised-release-dates.htm) after the federal shutdown interrupted data collection.

## Checks

```sh
uv run python -m unittest discover -s tests
uvx ruff check .
uvx ruff format --check .
```

## Daily exchange rates

Run `uv run fx.py` to build the historical snapshot from [Frankfurter](https://api.frankfurter.dev/v2/rates). The generator requests one year at a time from 1999 through yesterday. It caches responses in the ignored `.fx-cache/` directory. Remove the corresponding cached response before rebuilding a corrected year.

Each `data/fx/CODE.json` maps ISO dates to units of CODE per US dollar. USD is always 1. Dates without observations are omitted. Kin imports the files needed by a ledger in the background, stores the resulting currency pairs locally and gets subsequent closes directly from the provider.
