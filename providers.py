"""Upstream adapters for the monthly CPI feed."""

import csv
import io
import json
import re
from datetime import datetime
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

from inflation import (
    Observation,
    decimal_value,
    enag_rates,
    fetch_text,
    index_to_rates,
    merge_rates,
    month_number,
    rates_around_anchor,
    series_payload,
)

FRED_SOURCE = "https://fred.stlouisfed.org/series/CPIAUCNS"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCNS"
TUIK_ROOT = "https://databrowser2.tuik.gov.tr"
TUIK_FLOW = "TR,DF_TUFE_SDMX_TT10,1.0"
TUIK_URL = f"{TUIK_ROOT}/api/core/nodes/1/datasets/{TUIK_FLOW}/download/csv"
TUIK_SOURCE = f"{TUIK_ROOT}/#/tr/tuik/{TUIK_FLOW}"
ENAG_SOURCE = "https://enagrup.org/"
EUROSTAT_SOURCE = (
    "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table"
)
EUROSTAT_URL = (
    "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
    "prc_hicp_minr?lang=en&freq=M&unit=I25&coicop18=TOTAL&geo=EA"
)
ITO_SOURCE = "https://ististatistik.ito.org.tr/index.php"
ITO_URL = "https://ististatistik.ito.org.tr/view/rapor01/index.php"

ONS_SOURCE = "https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7bt"
ONS_URL = f"{ONS_SOURCE}/mm23/data"
STATCAN_SOURCE = "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1810000401"
STATCAN_URL = (
    "https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods"
)
STATCAN_VECTOR = 41690973
JAPAN_HOST = "https://www.e-stat.go.jp"
JAPAN_SOURCE = (
    f"{JAPAN_HOST}/en/stat-search/files?layout=datalist&cycle=0"
    "&toukei=00200573&tstat=000001243876&tclass1=000001243880"
    "&tclass2=000001243881&tclass3=000001243883&tclass4=000001243886"
)


def parse_fred(text):
    return [
        Observation(row["observation_date"][:7], decimal_value(row["CPIAUCNS"]))
        for row in csv.DictReader(io.StringIO(text))
    ]


def parse_tuik(text):
    return [
        Observation(row["TIME_PERIOD"], decimal_value(row["OBS_VALUE"]))
        for row in csv.DictReader(io.StringIO(text))
        if row["REF_AREA"] == "TR"
        and row["FREQ"] == "M"
        and row["INDICATOR"] == "F_TFE"
        and row["DEGISIM"] == "1"
        and row["BASE_PER"] == "2025"
        and row["COICOP_2018"] == "0"
    ]


def parse_eurostat(text):
    data = json.loads(text, parse_float=Decimal)
    dimensions = data["dimension"]
    expected = {"freq": "M", "unit": "I25", "coicop18": "TOTAL", "geo": "EA"}
    if data["id"] != [*expected, "time"] or any(
        dimensions[key]["category"]["index"] != {code: 0}
        for key, code in expected.items()
    ):
        raise ValueError("Unexpected Eurostat euro-area index dimensions")
    months = dimensions["time"]["category"]["index"]
    values = data["value"]
    return [
        Observation(
            month, Decimal(values[str(offset)]) if str(offset) in values else None
        )
        for month, offset in months.items()
    ]


class ItoIndexTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.in_table = False
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "table" and "table-ito" in dict(attrs).get("class", "").split():
            self.in_table = True
        if self.in_table and tag == "tr":
            self.row = []
        if self.row is not None and tag in {"td", "th"}:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if self.cell is not None and tag in {"td", "th"}:
            self.row.append("".join(self.cell).strip())
            self.cell = None
        if self.row is not None and tag == "tr":
            self.rows.append(self.row)
            self.row = None
        if tag == "table":
            self.in_table = False


def parse_ito(text):
    parser = ItoIndexTable()
    parser.feed(text)
    if "İstanbul Tüketici Fiyat İndeksi 2023=100" not in text or not parser.rows:
        raise ValueError("Expected the İTO Istanbul 2023-base index table")
    header, *rows = parser.rows
    if [cell.split(".")[0] for cell in header[1:]] != [
        str(month) for month in range(1, 13)
    ]:
        raise ValueError("Unexpected month columns in the İTO index")
    observations = []
    for row in rows:
        if len(row) != 13 or len(row[0]) != 4 or not row[0].isdigit():
            raise ValueError("Unexpected row in the İTO index")
        for month, cell in enumerate(row[1:], start=1):
            value = decimal_value(cell)
            if value is not None:
                observations.append(Observation(f"{row[0]}-{month:02d}", value))
    return observations


def parse_ons(text):
    data = json.loads(text)
    if data["description"]["cdid"] != "D7BT":
        raise ValueError("Expected the ONS all-items CPI series D7BT")
    return [
        Observation(
            datetime.strptime(row["date"], "%Y %b").strftime("%Y-%m"),
            decimal_value(row["value"]),
        )
        for row in data["months"]
    ]


def parse_statcan(text):
    (result,) = json.loads(text, parse_float=Decimal)
    data = result["object"]
    if result["status"] != "SUCCESS" or data["vectorId"] != STATCAN_VECTOR:
        raise ValueError("Expected Statistics Canada's all-items CPI vector")
    rows = [
        Observation(
            row["refPer"][:7],
            Decimal(row["value"]) if row["value"] is not None else None,
        )
        for row in data["vectorDataPoint"]
    ]
    if min((row.month for row in rows), default=None) != "1914-01":
        raise ValueError(
            "Statistics Canada CPI history is incomplete from January 1914"
        )
    return rows


def japan_csv_url(listing):
    table_ids = re.findall(
        r'href="[^"]*[?&;]stat_infid=([0-9]+)"[^>]*>\s*'
        r"Indices of Items \(January 1970 - the Recent Month\)\s*</a>",
        listing,
    )
    if len(table_ids) != 1:
        raise ValueError("Expected a single Japanese all-items monthly CSV listing")
    return (
        f"{JAPAN_HOST}/en/stat-search/file-download?statInfId={table_ids[0]}&fileKind=1"
    )


def parse_japan(text):
    reader = csv.reader(io.StringIO(text))
    header = next((row for row in reader if row and row[0] == "Group/Item"), [])
    if "All items" not in header:
        raise ValueError("Expected the Japanese all-items CPI column")
    column = header.index("All items")
    return [
        Observation(f"{row[0][:4]}-{row[0][4:]}", decimal_value(row[column]))
        for row in reader
        if row and re.fullmatch(r"[0-9]{4}(0[1-9]|1[0-2])", row[0])
    ]


def extend_ito(ito, tuik_rates):
    published = sorted(ito, key=lambda row: row.month)
    ito_rates = index_to_rates(published)
    first = published[0]
    anchor = Observation(first.month, first.value, first.source_url or ITO_SOURCE)
    extended = rates_around_anchor(merge_rates(ito_rates, tuik_rates), anchor)

    # Reuse exact levels while we are still on the original published scale.
    # Once a gap needs TÜİK, the resumed İTO changes use the chained scale.
    exact = {anchor.month: anchor}
    for i, row in enumerate(published[1:], 1):
        if month_number(row.month) != month_number(anchor.month) + i:
            break
        exact[row.month] = row
    return [exact.get(row.month, row) for row in extended]


def refresh_feed(enag: Path):
    fred = parse_fred(fetch_text(FRED_URL))
    tuik = parse_tuik(
        fetch_text(
            TUIK_URL,
            method="POST",
            data=b"[]",
            headers={
                "Accept": "application/json, text/plain, */*",
                "Content-Type": "application/json",
                "Referer": f"{TUIK_ROOT}/",
                "UserLang": "tr",
            },
        )
    )
    series = [
        series_payload("us-cpi", "USD", FRED_SOURCE, "published: 1982–84=100", fred),
        series_payload("tuik-cpi", "TRY", TUIK_SOURCE, "published: 2025=100", tuik),
    ]
    rows = enag_rates(enag.read_text(encoding="utf-8-sig"))
    tuik_monthly = index_to_rates(tuik)
    tuik_rates = [
        Observation(row.month, row.value, TUIK_SOURCE) for row in tuik_monthly
    ]
    # Keep ENAG's 2019 anchor; TÜİK changes extend coverage and fill missing months.
    enag_rates_merged = merge_rates(rows, tuik_rates)
    index = rates_around_anchor(
        enag_rates_merged, Observation("2019-12", Decimal(100), TUIK_SOURCE)
    )
    series.append(
        series_payload(
            "enag-cpi",
            "TRY",
            ENAG_SOURCE,
            "derived: 2019-12=100 with TÜİK fallback",
            index,
        )
    )
    euro = parse_eurostat(fetch_text(EUROSTAT_URL))
    ito = parse_ito(
        fetch_text(
            ITO_URL,
            method="POST",
            data=b"IndeksId=1&Yil=2016",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Referer": ITO_SOURCE,
            },
        )
    )
    series.extend(
        [
            series_payload(
                "euro-area-hicp", "EUR", EUROSTAT_SOURCE, "published: 2025=100", euro
            ),
            series_payload(
                "ito-istanbul-cpi",
                "TRY",
                ITO_SOURCE,
                "derived: 2023=100 chained with TÜİK",
                extend_ito(ito, tuik_rates),
            ),
        ]
    )
    uk = parse_ons(fetch_text(ONS_URL))
    japan = parse_japan(
        fetch_text(japan_csv_url(fetch_text(JAPAN_SOURCE)), encoding="cp932")
    )
    canada = parse_statcan(
        fetch_text(
            STATCAN_URL,
            method="POST",
            data=json.dumps([{"vectorId": STATCAN_VECTOR, "latestN": 2000}]).encode(),
            headers={"Content-Type": "application/json"},
        )
    )
    series.extend(
        [
            series_payload("uk-cpi", "GBP", ONS_SOURCE, "published: 2015=100", uk),
            series_payload(
                "japan-cpi", "JPY", JAPAN_SOURCE, "published: 2025=100", japan
            ),
            series_payload(
                "canada-cpi", "CAD", STATCAN_SOURCE, "published: 2002=100", canada
            ),
        ]
    )
    return {"schema_version": 2, "series": series}
