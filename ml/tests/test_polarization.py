import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mlkit.tasks.party_mask import PARTY_NAMES, mask_party_names  # noqa: E402
from mlkit.tasks.polarization import _trend  # noqa: E402


def masked(text: str) -> str:
    return " ".join(mask_party_names([{"text": text}])[0]["text"].split())


def test_party_names_and_abbreviations_are_masked():
    assert masked("Vi socialdemokrater och Moderaterna (M) anser") == "Vi och ( ) anser"
    assert masked("Folkpartiet och Ny demokrati") == "och"


def test_bloc_names_and_leaders_are_masked():
    assert masked("Tidöpartierna och Tidöavtalet") == "och"
    assert masked("Alliansen mot de rödgröna och januaripartierna") == "mot de och"
    assert masked("Ulf Kristersson svarade Magdalena Andersson") == "svarade"
    assert masked("Löfvens regering och Åkesson") == "regering och"
    assert masked("Ebba Busch Thor talade") == "talade"


def test_ordinary_words_and_common_surnames_are_kept():
    text = "Statsministern och oppositionen talar om skolan med Anders Andersson"
    assert masked(text) == text
    assert not PARTY_NAMES.search("mesta vill kunna")


def test_trend_block_bootstrap_se_exceeds_ols_for_correlated_sessions():
    rng = np.random.default_rng(1)
    # A random walk around a flat line: neighbouring sessions move together.
    values = (0.65 + np.cumsum(rng.normal(0, 0.01, 33))).tolist()
    slope, se = _trend(values, rounds=500)
    _, covariance = np.polyfit(range(33), values, 1, cov=True)
    assert abs(slope - np.polyfit(range(33), values, 1)[0]) < 1e-12
    assert se > np.sqrt(covariance[0, 0])
    assert _trend([0.6, 0.7]) == (0.0, None)
