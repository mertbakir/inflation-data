"""Upstream adapters for the monthly CPI feed."""

import csv
import io
import json
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

from inflation import (
    Observation,
    decimal_value,
    enag_rates,
    fetch_text,
    rates_to_index,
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
    index = rates_to_index(rows, "2019-12", decimal_value("100"))
    # The anchor sets the scale and predates ENAG's first observation.
    series.append(
        series_payload(
            "enag-cpi", "TRY", ENAG_SOURCE, "derived: 2019-12=100", index[1:]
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
                "ito-istanbul-cpi", "TRY", ITO_SOURCE, "published: 2023=100", ito
            ),
        ]
    )
    return {"schema_version": 2, "series": series}
