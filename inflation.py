"""Normalize monthly inflation data and convert between index levels and rates."""

import csv
import io
import re
import subprocess
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext

HUNDRED = Decimal(100)
MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")


@dataclass(frozen=True)
class Observation:
    month: str
    value: Decimal | None
    source_url: str = ""


def month_number(month):
    if not MONTH.fullmatch(month):
        raise ValueError(f"Expected YYYY-MM, got {month!r}")
    year, number = map(int, month.split("-"))
    if year == 0:
        raise ValueError(f"Invalid year in {month!r}")
    return year * 12 + number - 1


def month_name(number):
    year, month = divmod(number, 12)
    return f"{year:04d}-{month + 1:02d}"


def decimal_value(value):
    if value.strip() in ("", "-"):
        return None
    try:
        result = Decimal(value.strip().replace(",", "."))
    except InvalidOperation as error:
        raise ValueError(f"Invalid number: {value!r}") from error
    if not result.is_finite():
        raise ValueError(f"Expected a finite number, got {value!r}")
    return result


def monthly(observations, *, positive=False):
    by_month = {}
    for row in observations:
        number = month_number(row.month)
        if number in by_month:
            raise ValueError(f"Duplicate month: {row.month}")
        if positive and row.value is not None and row.value <= 0:
            raise ValueError(f"Index must be positive in {row.month}")
        by_month[number] = row
    if not by_month:
        raise ValueError("No observations")
    return [
        by_month.get(number, Observation(month_name(number), None))
        for number in range(min(by_month), max(by_month) + 1)
    ]


def rates_to_index(observations, anchor_month, anchor_value):
    rows = monthly(observations)
    if anchor_value is None or anchor_value <= 0 or not anchor_value.is_finite():
        raise ValueError("A positive anchor index is required")
    if month_number(rows[0].month) != month_number(anchor_month) + 1:
        raise ValueError("Anchor month must immediately precede the first rate")
    result = [Observation(anchor_month, anchor_value)]
    with localcontext() as ctx:
        ctx.prec = 40
        index = anchor_value
        for row in rows:
            if row.value is None:
                raise ValueError(f"Cannot chain past missing rate for {row.month}")
            if row.value <= -HUNDRED:
                raise ValueError(f"Rate must exceed -100% in {row.month}")
            index *= 1 + row.value / HUNDRED
            result.append(Observation(row.month, index, row.source_url))
    return result


def index_to_rates(observations):
    rows = monthly(observations, positive=True)
    result = []
    previous = None
    with localcontext() as ctx:
        ctx.prec = 40
        for row in rows:
            value = None
            if row.value is not None and previous is not None:
                value = (row.value / previous - 1) * HUNDRED
            result.append(Observation(row.month, value, row.source_url))
            previous = row.value
    return result


def merge_rates(preferred, fallback):
    """Fill absent monthly changes from a fallback without replacing known data."""
    chosen = {row.month: row for row in monthly(fallback)}
    for row in monthly(preferred):
        if row.value is not None or row.month not in chosen:
            chosen[row.month] = row
    return monthly(chosen.values())


def rates_around_anchor(observations, anchor: Observation):
    """Apply monthly changes on either side of one index level."""
    rows = monthly(observations)
    anchor_offset = month_number(anchor.month) - month_number(rows[0].month)
    if not 0 <= anchor_offset < len(rows):
        raise ValueError("Anchor must be within the rate range")

    def factor(row):
        if row.value is None or row.value <= -HUNDRED:
            raise ValueError(
                f"Cannot chain past missing or invalid rate for {row.month}"
            )
        return 1 + row.value / HUNDRED

    before = []
    with localcontext() as ctx:
        ctx.prec = 40
        value = anchor.value
        for offset in range(anchor_offset, 0, -1):
            value /= factor(rows[offset])
            # The first level has no incoming change. Attribute it to the
            # first change used to derive it from the next month's level.
            source = (
                rows[offset - 1].source_url if offset > 1 else rows[offset].source_url
            )
            before.append(Observation(rows[offset - 1].month, value, source))
    after = (
        rates_to_index(rows[anchor_offset + 1 :], anchor.month, anchor.value)[1:]
        if anchor_offset < len(rows) - 1
        else []
    )
    return [*reversed(before), anchor, *after]


def table(text, delimiter, field):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), delimiter=delimiter)
    if not {"month", field}.issubset(reader.fieldnames or []):
        raise ValueError(f"Input needs month and {field} columns")
    return [
        Observation(
            row["month"], decimal_value(row[field] or ""), row.get("source_url") or ""
        )
        for row in reader
    ]


def enag_rates(text):
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter="\t")
    observations = []
    for row in reader:
        if not row:
            continue
        if len(row) not in (2, 3):
            raise ValueError(
                f"Expected month, rate, and optional URL on line {reader.line_num}"
            )
        observations.append(
            Observation(row[0], decimal_value(row[1]), row[2] if len(row) == 3 else "")
        )
    return observations


def tuik_rates(text):
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter="\t")
    header = next(reader, [])
    if len(header) != 13 or header[0] != "Yıl":
        raise ValueError("Expected a TÜİK year column followed by 12 month columns")
    observations = []
    for row in reader:
        if not row:
            continue
        for month, value in enumerate(row[1:], start=1):
            if value.strip():
                observations.append(
                    Observation(f"{row[0]}-{month:02d}", decimal_value(value))
                )
    return observations


def bls_indices(text):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), delimiter="\t")
    reader.fieldnames = [field.strip() for field in reader.fieldnames or []]
    observations = []
    for row in reader:
        period = row["period"].strip()
        if row["series_id"].strip() == "CUUR0000SA0" and period != "M13":
            if not period.startswith("M"):
                raise ValueError(f"Invalid BLS period: {period!r}")
            observations.append(
                Observation(
                    f"{row['year'].strip()}-{period[1:]}", decimal_value(row["value"])
                )
            )
    return observations


def write_table(rows, field, stream):
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["month", field, "source_url"])
    for row in rows:
        writer.writerow(
            [row.month, "" if row.value is None else row.value, row.source_url]
        )


def series_payload(series_id, currency, source, basis, rows):
    observations = monthly(rows, positive=True)
    sources = {
        str(offset): row.source_url
        for offset, row in enumerate(observations)
        if row.source_url
    }
    return {
        "id": series_id,
        "currency": currency,
        "source_url": source,
        "index_basis": basis,
        "start_month": observations[0].month,
        "values": [
            None if row.value is None else format(row.value, "f")
            for row in observations
        ],
        **({"observation_sources": sources} if sources else {}),
    }


def fetch_text(url, *, method="GET", data=None, headers=None, encoding="utf-8-sig"):
    command = [
        "curl",
        "--fail",
        "--silent",
        "--show-error",
        "--location",
        "--connect-timeout",
        "15",
        "--max-time",
        "45",
        "--retry",
        "2",
        "--request",
        method,
    ]
    for name, value in (headers or {}).items():
        command.extend(["--header", f"{name}: {value}"])
    if data is not None:
        command.extend(["--data-binary", "@-"])
    result = subprocess.run(
        [*command, url], input=data, capture_output=True, check=False
    )
    if result.returncode:
        reason = result.stderr.decode("utf-8", errors="replace").strip()
        raise OSError(f"Could not fetch {url}: {reason}")
    return result.stdout.decode(encoding)
