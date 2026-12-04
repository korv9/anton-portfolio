"""Where an award is performed and where a career-board position is, as the board's places: a county
(län, as JobTech writes it, "Stockholms län") and, for positions, a municipality.

An award's place is where the contract is performed (eForms BT-5071, a NUTS 3 code, or BT-727
anyw-cou for the whole country), never the buyer's or the supplier's address. A position's place is
its own location text matched to a municipality the ads name; a text that names none (or only a
country, or "Remote") gives no place. A head office is never read as a place.
"""
from __future__ import annotations

import re

# NUTS 3 (2021) for Sweden, the county each code is.
NUTS = {
    "SE110": "Stockholms län", "SE121": "Uppsala län", "SE122": "Södermanlands län",
    "SE123": "Östergötlands län", "SE124": "Örebro län", "SE125": "Västmanlands län",
    "SE211": "Jönköpings län", "SE212": "Kronobergs län", "SE213": "Kalmar län", "SE214": "Gotlands län",
    "SE221": "Blekinge län", "SE224": "Skåne län", "SE231": "Hallands län", "SE232": "Västra Götalands län",
    "SE311": "Värmlands län", "SE312": "Dalarnas län", "SE313": "Gävleborgs län",
    "SE321": "Västernorrlands län", "SE322": "Jämtlands län", "SE331": "Västerbottens län",
    "SE332": "Norrbottens län",
}


def performed(places: list[dict] | None) -> dict:
    """{"scope": national | eea | counties | unknown, "counties": [...]} for an award's places.
    national: performed anywhere in Sweden (anyw-cou, or only the country code SE); eea: anywhere in
    the EEA; counties: the counties its NUTS 3 codes name; unknown: the notice gives no place or only
    a broader region (a NUTS 1 or 2 code), which is not read as a county."""
    places = places or []
    if any(p.get("anywhere") == "anyw-cou" or p.get("nuts") == "SE" for p in places):
        return {"scope": "national", "counties": []}
    if any(p.get("anywhere") in ("anyw-eea", "anyw") for p in places):
        return {"scope": "eea", "counties": []}
    counties = sorted({NUTS[p["nuts"]] for p in places if p.get("nuts") in NUTS})
    return {"scope": "counties" if counties else "unknown", "counties": counties}


def matcher(municipalities: dict[str, str]):
    """A function from a position's location text to (municipality, county) or None, over the
    municipalities the ads name (municipality -> county). The longest name found as a word wins."""
    names = sorted(municipalities, key=len, reverse=True)
    pattern = re.compile(r"(?<![\wåäöÅÄÖ])(" + "|".join(map(re.escape, names)) + r")(?![\wåäöÅÄÖ])", re.I) \
        if names else None
    folded = {n.casefold(): n for n in names}

    def where(location: str | None):
        m = pattern.search(location or "") if pattern else None
        if not m:
            return None
        name = folded[m.group(1).casefold()]
        return name, municipalities[name]
    return where


if __name__ == "__main__":
    assert performed([{"nuts": None, "anywhere": "anyw-cou"}]) == {"scope": "national", "counties": []}
    assert performed([{"nuts": "SE232"}]) == {"scope": "counties", "counties": ["Västra Götalands län"]}
    assert performed([{"nuts": "SE11"}]) == {"scope": "unknown", "counties": []}
    assert performed(None)["scope"] == "unknown"
    where = matcher({"Stockholm": "Stockholms län", "Solna": "Stockholms län", "Lund": "Skåne län"})
    assert where("Stockholm, Sweden") == ("Stockholm", "Stockholms län")
    assert where("Remote, Sweden") is None and where("Lunden") is None
