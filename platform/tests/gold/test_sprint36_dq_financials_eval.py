"""Sprint 3.6 regression tests:
1. Bolagsverket K2/K3 iXBRL extraction (duration + instant contexts, start_date, ISO currency).
2. Statistical data quality monitoring (MAD + materiality floors, exact zero-integrity,
   insufficient_history gating, idempotent persistence, and 180-row bounded retention).
"""
from __future__ import annotations

from pathlib import Path

from bronze.job_assistant import companies
from helpers.observability import quality_monitor


RICH_IXBRL = """<html xmlns="http://www.w3.org/1999/xhtml"
  xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
  xmlns:xbrli="http://www.xbrl.org/2003/instance"
  xmlns:se-gen-base="http://www.taxonomier.se/se/fr/gaap/k2/2023-07-01"
  xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
  <head>
    <ix:header><ix:resources>
      <xbrli:context id="dur2025">
        <xbrli:entity><xbrli:identifier scheme="http://www.bolagsverket.se">5567321707</xbrli:identifier></xbrli:entity>
        <xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period>
      </xbrli:context>
      <xbrli:context id="inst2025">
        <xbrli:entity><xbrli:identifier scheme="http://www.bolagsverket.se">5567321707</xbrli:identifier></xbrli:entity>
        <xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period>
      </xbrli:context>
      <xbrli:unit id="sek"><xbrli:measure>iso4217:SEK</xbrli:measure></xbrli:unit>
      <xbrli:unit id="pure"><xbrli:measure>xbrli:pure</xbrli:measure></xbrli:unit>
    </ix:resources></ix:header>
  </head>
  <body>
    <ix:nonFraction name="se-gen-base:Nettoomsattning" contextRef="dur2025" unitRef="sek" scale="3">50 000</ix:nonFraction>
    <ix:nonFraction name="se-gen-base:Rorelseresultat" contextRef="dur2025" unitRef="sek" scale="3">8 500</ix:nonFraction>
    <ix:nonFraction name="se-gen-base:AretsResultat" contextRef="dur2025" unitRef="sek" scale="3">6 200</ix:nonFraction>
    <ix:nonFraction name="se-gen-base:Personalkostnader" contextRef="dur2025" unitRef="sek" scale="3" sign="-">22 000</ix:nonFraction>
    <ix:nonFraction name="se-gen-base:MedelantaletAnstallda" contextRef="dur2025" unitRef="pure">35</ix:nonFraction>
    <ix:nonFraction name="se-gen-base:EgetKapital" contextRef="inst2025" unitRef="sek" scale="3">18 000</ix:nonFraction>
    <ix:nonFraction name="se-gen-base:Tillgangar" contextRef="inst2025" unitRef="sek" scale="3">30 000</ix:nonFraction>
  </body>
</html>"""


def test_ixbrl_extracts_duration_instant_start_date_and_currency():
    parsed = companies.figures(RICH_IXBRL.encode("utf-8"))
    row = parsed["2025-12-31"]
    assert row["start_date"] == "2025-01-01"
    assert row["currency"] == "SEK"
    assert row["revenue"] == 50_000_000.0
    assert row["operating_profit"] == 8_500_000.0
    assert row["profit"] == 6_200_000.0
    assert row["personnel_costs"] == -22_000_000.0
    assert row["employees"] == 35.0
    assert row["equity"] == 18_000_000.0
    assert row["total_assets"] == 30_000_000.0


def test_statistical_monitor_synthetic_anomalies_and_gates():
    rate_spec = {"id": "geo_pct", "metric": "Geo %", "domain": "geography", "kind": "rate", "unit": "%"}
    vol_spec = {"id": "open_jobs", "metric": "Open jobs", "domain": "jobs", "kind": "volume", "unit": "jobs"}
    int_spec = {"id": "orphans", "metric": "Orphans", "domain": "integrity", "kind": "zero_integrity", "unit": "rows"}

    # 1. Insufficient history gate (< 5 prior observations)
    for n in (0, 1, 4):
        res = quality_monitor.evaluate_metric(rate_spec, 95.0, [95.0] * n)
        assert res["status"] == "insufficient_history"
        assert res["history_count"] == n

    # 2. Zero-MAD flat baseline: tiny jitter is OK; material drop is critical
    assert quality_monitor.evaluate_metric(rate_spec, 97.8, [98.0] * 10)["status"] == "ok"
    assert quality_monitor.evaluate_metric(rate_spec, 94.0, [98.0] * 10)["status"] == "warn"
    assert quality_monitor.evaluate_metric(rate_spec, 88.0, [98.0] * 10)["status"] == "critical"

    # 3. Normal variance volume: normal OK, -15% warn, -35% critical
    hist_vol = [4600, 4650, 4700, 4580, 4620, 4680, 4640, 4610, 4660, 4630]
    assert quality_monitor.evaluate_metric(vol_spec, 4650, hist_vol)["status"] == "ok"
    assert quality_monitor.evaluate_metric(vol_spec, 3900, hist_vol)["status"] == "warn"
    assert quality_monitor.evaluate_metric(vol_spec, 2900, hist_vol)["status"] == "critical"

    # 4. Exact zero-integrity contract triggers immediately even with 0 history
    assert quality_monitor.evaluate_metric(int_spec, 0, [])["status"] == "ok"
    assert quality_monitor.evaluate_metric(int_spec, 1, [])["status"] == "critical"


def test_quality_observations_idempotent_and_bounded(tmp_path: Path):
    # Idempotency on duplicate dataset re-run
    quality_monitor.save_observation(tmp_path, dataset="ds-1", metrics={"open_it_total": 5000})
    quality_monitor.save_observation(tmp_path, dataset="ds-1", metrics={"open_it_total": 5100})
    rows = quality_monitor.load_observations(tmp_path)
    assert len(rows) == 1
    assert rows[0]["metrics"]["open_it_total"] == 5100.0

    # Bounded retention at MAX_HISTORY (180)
    for i in range(quality_monitor.MAX_HISTORY + 15):
        quality_monitor.save_observation(tmp_path, dataset=f"ds-{i}", metrics={"open_it_total": 5000 + i})
    rows = quality_monitor.load_observations(tmp_path)
    assert len(rows) == quality_monitor.MAX_HISTORY
    assert rows[-1]["dataset"] == f"ds-{quality_monitor.MAX_HISTORY + 14}"
