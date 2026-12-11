"""Upstream adapters for the monthly CPI feed."""

import csv
import io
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


def refresh_feed(enag: Path | None):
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
    if enag is not None:
        rows = enag_rates(enag.read_text(encoding="utf-8-sig"))
        index = rates_to_index(rows, "2019-12", decimal_value("100"))
        # The anchor sets the scale and predates ENAG's first observation.
        series.append(
            series_payload(
                "enag-cpi", "TRY", ENAG_SOURCE, "derived: 2019-12=100", index[1:]
            )
        )
    return {"schema_version": 1, "series": series}
