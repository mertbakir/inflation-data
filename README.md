# Inflation data

Monthly consumer price indices and conversion tools for the US, the euro area, and Türkiye.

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

Run the refresh from the checkout, then review and commit the data diff.

```sh
uv run python cli.py refresh
uv run python -m unittest discover -s tests
git diff -- data
```

A failed refresh leaves the previous output in place. To preview a refresh separately, pass `--output /path/to/inflation.json`.

| Series ID | Display currency | Source and coverage |
| --- | --- | --- |
| `us-cpi` | USD | United States BLS CPI-U through FRED. Monthly all-items index, 1982–84=100. |
| `euro-area-hicp` | EUR | Eurostat monthly all-items HICP, 2025=100. The published euro-area aggregate accounts for changes in membership over time. |
| `tuik-cpi` | TRY | TÜİK national all-items index, 2025=100. Official DataBrowser history starts in January 2005. |
| `enag-cpi` | TRY | ENAG national series reconstructed from the tracked monthly rates. |
| `ito-istanbul-cpi` | TRY | İTO monthly Istanbul index, 2023=100. The current headline table starts in January 2024. |

One currency can have several series. The euro area aggregate is the broad EUR measure. National HICP series from Eurostat can be added under their own IDs when country-specific comparisons are needed. İTO covers Istanbul and should be labeled accordingly.

### Add an ENAG month

1. Find the provider's bulletin for the reference month and verify the headline **month-over-month** rate.
2. Append the reference month, percentage without the percent sign, and bulletin URL to [`data/enag-monthly.tsv`](data/enag-monthly.tsv), separated by tabs. Record each month once. Verify and fill any gap before extending the index.
3. Run the same refresh and checks above. Review any revisions to existing months.

The initial ENAG inputs come from the operator-maintained TSV through July 2026. The August to November 2026 updates were cross-checked against ENAG’s public announcements. Rows with no link use the ENAG series landing page as attribution. The series starts in January 2020 and uses a December 2019 anchor of 100. The anchor establishes the scale and is excluded from the feed.

## Feed format

The JSON object has `schema_version` set to 1. Each entry in `series` includes a stable `id`, ISO `currency`, `source_url`, `index_basis`, and month-sorted `observations`. Each observation includes `month` in YYYY-MM, `index` as a decimal string or null when missing, and an optional `source_url` for the specific release. A change of index basis requires rebuilding the complete series together.

## Checks

```sh
uv run python -m unittest discover -s tests
uvx ruff check .
uvx ruff format --check .
```
