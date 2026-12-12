import unittest
from decimal import Decimal

from inflation import (
    Observation,
    enag_rates,
    index_to_rates,
    merge_rates,
    rates_around_anchor,
    rates_to_index,
    series_payload,
    table,
)
from providers import (
    ITO_SOURCE,
    extend_ito,
    japan_csv_url,
    parse_eurostat,
    parse_fred,
    parse_ito,
    parse_japan,
    parse_ons,
    parse_statcan,
    parse_tuik,
)


class ConversionsTest(unittest.TestCase):
    def test_chain_from_an_explicit_anchor_and_recover_the_rates(self):
        rows = enag_rates("2020-01\t2.00\n2020-02\t3.00\thttps://enagrup.org/\n")
        index = rates_to_index(rows, "2019-12", Decimal(200))
        self.assertEqual([row.value for row in index], [200, 204, Decimal("210.12")])
        self.assertEqual(index[2].source_url, "https://enagrup.org/")
        self.assertEqual(index_to_rates(index)[1:], rows)

    def test_deflation(self):
        index = rates_to_index(
            [Observation("2024-01", Decimal("-2.5"))], "2023-12", Decimal(100)
        )
        self.assertEqual(index[-1].value, Decimal("97.5"))

    def test_anchor_must_precede_the_first_rate(self):
        with self.assertRaisesRegex(ValueError, "immediately precede"):
            rates_to_index(enag_rates("2020-02\t3"), "2019-12", Decimal(100))

    def test_reject_missing_and_invalid_rates(self):
        with self.assertRaisesRegex(ValueError, "missing rate for 2020-02"):
            rates_to_index(
                enag_rates("2020-01\t2\n2020-03\t3"), "2019-12", Decimal(100)
            )
        with self.assertRaisesRegex(ValueError, "exceed -100"):
            rates_to_index(enag_rates("2020-01\t-100"), "2019-12", Decimal(100))

    def test_skip_monthly_changes_on_both_sides_of_an_index_gap(self):
        rows = table(
            "month,index\n2025-09,100\n2025-11,110\n2025-12,121\n", ",", "index"
        )
        self.assertEqual(
            [row.value for row in index_to_rates(rows)], [None, None, None, 10]
        )

    def test_index_payload_rejects_duplicates_and_nonpositive_levels(self):
        row = Observation("2005-01", Decimal(1))
        with self.assertRaisesRegex(ValueError, "Duplicate month"):
            series_payload("id", "TRY", "", "", [row, row])
        with self.assertRaisesRegex(ValueError, "must be positive"):
            series_payload("id", "TRY", "", "", [Observation("2005-01", Decimal(0))])

    def test_compact_payload_keeps_a_gap_and_source_offset(self):
        first = Observation("2025-12", Decimal("100.00"))
        second = Observation(
            "2026-02", Decimal("101.234567890123456789"), "https://example.com/cpi"
        )
        series = series_payload("id", "TRY", "", "", [second, first])
        self.assertEqual(series["start_month"], "2025-12")
        self.assertEqual(series["values"], ["100.00", None, "101.234567890123456789"])
        self.assertEqual(
            series["observation_sources"], {"2": "https://example.com/cpi"}
        )

    def test_fallback_fills_gaps_and_chains_around_the_preserved_anchor(self):
        selected = [
            Observation("2020-01", Decimal(2), "selected"),
            Observation("2020-03", Decimal(4), "selected"),
        ]
        fallback = [
            Observation("2019-12", Decimal(1), "tuik"),
            Observation("2020-01", Decimal(9), "tuik"),
            Observation("2020-02", Decimal(3), "tuik"),
            Observation("2020-03", Decimal(8), "tuik"),
            Observation("2020-04", Decimal(5), "tuik"),
        ]
        rates = merge_rates(selected, fallback)
        index = rates_around_anchor(rates, Observation("2020-01", Decimal(100)))
        self.assertEqual(
            [row.month for row in index],
            ["2019-12", "2020-01", "2020-02", "2020-03", "2020-04"],
        )
        self.assertEqual(index[1].value, Decimal(100))
        self.assertEqual(index[2].value, Decimal(103))
        self.assertEqual(index[3].value, Decimal("107.12"))
        self.assertEqual(index[4].value, Decimal("112.476"))
        self.assertEqual(index[2].source_url, "tuik")

    def test_zero_monthly_change_takes_precedence_over_fallback(self):
        primary = [Observation("2024-02", Decimal(0), "selected")]
        fallback = [Observation("2024-02", Decimal(5), "tuik")]
        self.assertEqual(merge_rates(primary, fallback), primary)

    def test_ito_resumes_its_own_monthly_changes_after_a_filled_gap(self):
        ito = [
            Observation("2024-01", Decimal(200)),
            Observation("2024-03", Decimal(240)),
            Observation("2024-04", Decimal(252)),
        ]
        tuik = enag_rates("2024-02\t2\n2024-03\t3\n2024-04\t4\n2024-05\t1")
        extended = extend_ito(ito, tuik)
        self.assertEqual(extended[0].source_url, ITO_SOURCE)
        self.assertEqual(
            [row.value for row in extended],
            [
                Decimal(value)
                for value in ("200", "204", "210.12", "220.626", "222.83226")
            ],
        )

    def test_ito_keeps_exact_published_levels_and_anchor_attribution(self):
        published = [
            Observation("2024-01", Decimal("105.19"), "ito-release"),
            Observation("2024-02", Decimal("111.09")),
            Observation("2024-03", Decimal("116.83")),
        ]
        fallback = enag_rates("2023-12\t5\n2024-01\t2\n2024-02\t3\n2024-03\t4")
        extended = extend_ito(published, fallback)
        self.assertEqual(extended[1:], published)


class UpstreamTest(unittest.TestCase):
    def test_fred_preserves_explicit_missing_observation(self):
        source = "observation_date,CPIAUCNS\n2025-09-01,324.800\n2025-10-01,\n"
        self.assertEqual(parse_fred(source)[-1], Observation("2025-10", None))

    def test_tuik_selects_monthly_all_items_index_in_current_base(self):
        source = (
            "REF_AREA,FREQ,INDICATOR,DEGISIM,BASE_PER,COICOP_2018,TIME_PERIOD,OBS_VALUE\n"
            "TR,M,F_TFE,1,2025,0,2026-11,142.33\n"
            "TR,M,F_TFE,2,2025,0,2026-11,1.11\n"
            "TR,M,F_TFE,1,2003,0,2026-11,3500\n"
        )
        self.assertEqual(
            parse_tuik(source), [Observation("2026-11", Decimal("142.33"))]
        )

    def test_eurostat_uses_time_offsets_and_preserves_a_gap(self):
        source = """{
          "id": ["freq", "unit", "coicop18", "geo", "time"],
          "dimension": {
            "freq": {"category": {"index": {"M": 0}}},
            "unit": {"category": {"index": {"I25": 0}}},
            "coicop18": {"category": {"index": {"TOTAL": 0}}},
            "geo": {"category": {"index": {"EA": 0}}},
            "time": {"category": {"index": {"2026-01": 0, "2026-02": 1, "2026-03": 2}}}
          },
          "value": {"0": 101.25, "2": 102.75}
        }"""
        self.assertEqual(
            parse_eurostat(source),
            [
                Observation("2026-01", Decimal("101.25")),
                Observation("2026-02", None),
                Observation("2026-03", Decimal("102.75")),
            ],
        )
        with self.assertRaisesRegex(ValueError, "Unexpected Eurostat"):
            parse_eurostat(source.replace('"EA"', '"EU27_2020"'))

    def test_ito_uses_localized_indices_and_skips_future_months(self):
        month_columns = "".join(f"<th>{month}.Ay</th>" for month in range(1, 13))
        levels = "<td>275,47</td><td><span>286,07</span></td>" + "<td>-</td>" * 10
        source = (
            "<b>İstanbul Tüketici Fiyat İndeksi 2023=100 / Genel İndeks Değerleri</b>"
            f'<table class="table table-ito"><tr><th>Yıl</th>{month_columns}</tr>'
            f"<tr><th>2026</th>{levels}</tr></table>"
        )
        self.assertEqual(
            parse_ito(source),
            [
                Observation("2026-01", Decimal("275.47")),
                Observation("2026-02", Decimal("286.07")),
            ],
        )

    def test_ons_uses_monthly_all_items_observations(self):
        source = (
            '{"description":{"cdid":"D7BT"},"months":[{"date":"2026 OCT","value":"144.9"}],'
            '"quarters":[{"date":"2026 Q3","value":"144.6"}]}'
        )
        self.assertEqual(parse_ons(source), [Observation("2026-10", Decimal("144.9"))])

    def test_statcan_requires_the_complete_national_monthly_vector(self):
        source = (
            '[{"status":"SUCCESS","object":{"vectorId":41690973,"vectorDataPoint":['
            '{"refPer":"2026-10-01","value":170.4},{"refPer":"1914-01-01","value":6.0}]}}]'
        )
        self.assertEqual(
            parse_statcan(source),
            [
                Observation("2026-10", Decimal("170.4")),
                Observation("1914-01", Decimal("6.0")),
            ],
        )
        with self.assertRaisesRegex(ValueError, "history is incomplete"):
            parse_statcan(source.replace("1914-01-01", "1914-02-01"))

    def test_japan_discovers_and_reads_the_all_items_csv(self):
        html = (
            '<a href="/en/stat-search/files?cycle=0&amp;stat_infid=123">Subgroup Index</a>'
            '<a href="/en/stat-search/files?cycle=0&amp;stat_infid=456">'
            "Indices of Items (January 1970 - the Recent Month)</a>"
        )
        self.assertTrue(japan_csv_url(html).endswith("statInfId=456&fileKind=1"))
        source = "Group/Item,Food,All items\n197001,22.4,27.0\n202610,104.3,103.1\n"
        self.assertEqual(
            parse_japan(source),
            [
                Observation("1970-01", Decimal("27.0")),
                Observation("2026-10", Decimal("103.1")),
            ],
        )
