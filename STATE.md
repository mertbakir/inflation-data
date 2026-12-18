# Published inflation series

Generated from [data/inflation.json](data/inflation.json). Index levels use each series’ own scale and are rounded to two decimals here.

| Series | Currency | From | Latest observation | Latest index | Scale |
| --- | --- | --- | --- | ---: | --- |
| [`us-cpi`](https://fred.stlouisfed.org/series/CPIAUCNS) | USD | 1913-01 | 2026-11 | 336.04 | published: 1982–84=100 |
| [`tuik-cpi`](https://databrowser2.tuik.gov.tr/#/tr/tuik/TR,DF_TUFE_SDMX_TT10,1.0) | TRY | 2005-01 | 2026-11 | 142.33 | published: 2025=100 |
| [`enag-cpi`](https://enagrup.org/) | TRY | 2005-01 | 2026-11 | 5431.52 | derived: 2019-12=100 with TÜİK fallback |
| [`euro-area-hicp`](https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table) | EUR | 1996-01 | 2026-11 | 104.12 | published: 2025=100 |
| [`ito-istanbul-cpi`](https://ististatistik.ito.org.tr/index.php) | TRY | 2005-01 | 2026-11 | 344.37 | derived: 2023=100 chained with TÜİK |
| [`uk-cpi`](https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7bt) | GBP | 1988-01 | 2026-11 | 144.50 | published: 2015=100 |
| [`japan-cpi`](https://www.e-stat.go.jp/en/stat-search/files?layout=datalist&cycle=0&toukei=00200573&tstat=000001243876&tclass1=000001243880&tclass2=000001243881&tclass3=000001243883&tclass4=000001243886) | JPY | 1970-01 | 2026-11 | 103.60 | published: 2025=100 |
| [`canada-cpi`](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1810000401) | CAD | 1914-01 | 2026-11 | 169.30 | published: 2002=100 |

## Missing observations

| Series | Month | Reason |
| --- | --- | --- |
| `us-cpi` | 2025-10 | [BLS did not publish all-items CPI for this month](https://www.bls.gov/bls/2025-lapse-revised-release-dates.htm) |
