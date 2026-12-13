"""Build daily USD history for Kin from Frankfurter reference rates."""

import json
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

QUOTES = [
    "AED",
    "AUD",
    "BRL",
    "CAD",
    "CHF",
    "CNY",
    "CZK",
    "DKK",
    "EUR",
    "GBP",
    "HKD",
    "HUF",
    "IDR",
    "ILS",
    "INR",
    "JPY",
    "KRW",
    "MXN",
    "MYR",
    "NOK",
    "NZD",
    "PHP",
    "PLN",
    "RON",
    "RUB",
    "SAR",
    "SEK",
    "SGD",
    "THB",
    "TRY",
    "TWD",
    "ZAR",
]


def year_rates(year):
    end = min(date.today() - timedelta(days=1), date(year, 12, 31))
    url = f"https://api.frankfurter.dev/v2/rates?base=USD&quotes={','.join(QUOTES)}&from={year}-01-01&to={end}"
    cache = Path(".fx-cache") / str(end)
    cache.parent.mkdir(exist_ok=True)
    if not cache.exists():
        time.sleep(5)
        try:
            with urlopen(url, timeout=90) as response:
                data = response.read()
        except HTTPError as error:
            if error.code != 429:
                raise
            time.sleep(int(error.headers.get("Retry-After", 60)) + 1)
            with urlopen(url, timeout=90) as response:
                data = response.read()
        json.loads(data)
        cache.write_bytes(data)
    rows = json.loads(cache.read_bytes())
    print(year, len(rows), flush=True)
    return rows


if __name__ == "__main__":
    rates = {code: {} for code in QUOTES}
    for rows in map(
        year_rates, range(1999, (date.today() - timedelta(days=1)).year + 1)
    ):
        for row in rows:
            if row["base"] != "USD" or row["rate"] <= 0:
                raise ValueError(row)
            # The API can include a lead-in quote from the preceding year.
            if row["date"] >= "1999-01-01":
                rates[row["quote"]][row["date"]] = row["rate"]
    output = Path("data/fx")
    output.mkdir(exist_ok=True)
    for code, history in rates.items():
        if not history:
            raise ValueError(code)
        (output / f"{code}.json").write_text(
            json.dumps(dict(sorted(history.items())), separators=(",", ":")) + "\n"
        )
