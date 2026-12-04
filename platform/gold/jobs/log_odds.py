"""Weighted log-odds with an informative Dirichlet prior (Monroe, Colaresi and Quinn 2008).

Used by platform/gold/jobs/rising_terms.py (job-ad words of the latest twelve months against
the twelve before), with stop word lists also read by platform/gold/jobs/job_ad_words.py.
The prior for each n-gram is its pooled count over both corpora.
"""
from __future__ import annotations

import math
import re

TOKEN = re.compile(r"[0-9a-zåäöéü]+(?:-[0-9a-zåäöéü]+)*")
STOP_SV = set("""att av de dem den denna deras dess det detta dessa du där efter eller en ett för från
genom har hade han hon i inom inte ju kan man med mot när och om på sig sin sina sitt ska skall som
så till under upp ut vad var vara vid vilka vilken vilket än är även också samt enligt får bör sådana
sådan sådant andra annan annat alla all allt varje dock mellan utan""".split())
STOP_EN = set("""a an and any are as at be been by for from has have in into is it its may not of on
or such that the their them these this those to under where which who with shall should other all
each within between without referred""".split())


def allowed(gram: tuple[str, ...], stop: set[str]) -> bool:
    return gram[0] not in stop and gram[-1] not in stop and not any(t.isdigit() for t in gram)


def log_odds_z(y_a: int, n_a: int, y_b: int, n_b: int) -> float:
    """Monroe et al. (2008), eq. 16 and 18, with the pooled count as the n-gram's prior."""
    alpha, alpha0 = y_a + y_b, n_a + n_b
    delta = (math.log((y_a + alpha) / (n_a + alpha0 - y_a - alpha))
             - math.log((y_b + alpha) / (n_b + alpha0 - y_b - alpha)))
    return delta / math.sqrt(1 / (y_a + alpha) + 1 / (y_b + alpha))
