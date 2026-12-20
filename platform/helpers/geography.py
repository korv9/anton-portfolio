"""Deterministic Swedish geographic normalization for job advertisements.

Covers all 290 official Swedish municipalities (SCB) and 21 counties (län),
ASCII diacritic folding (å/ä->a, ö->o, é->e), English exonyms (Gothenburg, Malmo),
and unambiguous Swedish urban districts/suburbs.

Policy:
- Never fabricate a municipality from a county or employer HQ.
- Distinguish explicit geo scopes:
    municipality_resolved | county_only | remote | nationwide | unresolved
- When a raw location lists multiple Swedish municipalities (e.g. "Stockholm, Gothenburg"),
  split on standard separators and take the first resolved municipality deterministically.
"""
from __future__ import annotations

import re

# All 290 official Swedish municipalities grouped by their canonical JobTech/SCB county (21 län).
COUNTY_MUNICIPALITIES: dict[str, tuple[str, ...]] = {
    "Stockholms län": (
        "Botkyrka", "Danderyd", "Ekerö", "Haninge", "Huddinge", "Järfälla",
        "Lidingö", "Nacka", "Norrtälje", "Nykvarn", "Nynäshamn", "Salem",
        "Sigtuna", "Sollentuna", "Solna", "Stockholm", "Sundbyberg", "Södertälje",
        "Tyresö", "Täby", "Upplands Väsby", "Upplands-Bro", "Vallentuna",
        "Vaxholm", "Värmdö", "Österåker",
    ),
    "Uppsala län": (
        "Enköping", "Heby", "Håbo", "Knivsta", "Tierp", "Uppsala", "Älvkarleby",
        "Östhammar",
    ),
    "Södermanlands län": (
        "Eskilstuna", "Flen", "Gnesta", "Katrineholm", "Nyköping", "Oxelösund",
        "Strängnäs", "Trosa", "Vingåker",
    ),
    "Östergötlands län": (
        "Boxholm", "Finspång", "Kinda", "Linköping", "Mjölby", "Motala",
        "Norrköping", "Söderköping", "Vadstena", "Valdemarsvik", "Ydre",
        "Åtvidaberg", "Ödeshög",
    ),
    "Jönköpings län": (
        "Aneby", "Eksjö", "Gislaved", "Gnosjö", "Habo", "Jönköping", "Mullsjö",
        "Nässjö", "Sävsjö", "Tranås", "Vaggeryd", "Vetlanda", "Värnamo",
    ),
    "Kronobergs län": (
        "Alvesta", "Lessebo", "Ljungby", "Markaryd", "Tingsryd", "Uppvidinge",
        "Växjö", "Älmhult",
    ),
    "Kalmar län": (
        "Borgholm", "Emmaboda", "Hultsfred", "Högsby", "Kalmar", "Mönsterås",
        "Mörbylånga", "Nybro", "Oskarshamn", "Torsås", "Vimmerby", "Västervik",
    ),
    "Gotlands län": (
        "Gotland",
    ),
    "Blekinge län": (
        "Karlshamn", "Karlskrona", "Olofström", "Ronneby", "Sölvesborg",
    ),
    "Skåne län": (
        "Bjuv", "Bromölla", "Burlöv", "Båstad", "Eslöv", "Helsingborg",
        "Hässleholm", "Höganäs", "Hörby", "Höör", "Klippan", "Kristianstad",
        "Kävlinge", "Landskrona", "Lomma", "Lund", "Malmö", "Osby", "Perstorp",
        "Simrishamn", "Sjöbo", "Skurup", "Staffanstorp", "Svalöv", "Svedala",
        "Tomelilla", "Trelleborg", "Vellinge", "Ystad", "Åstorp", "Ängelholm",
        "Örkelljunga", "Östra Göinge",
    ),
    "Hallands län": (
        "Falkenberg", "Halmstad", "Hylte", "Kungsbacka", "Laholm", "Varberg",
    ),
    "Västra Götalands län": (
        "Ale", "Alingsås", "Bengtsfors", "Bollebygd", "Borås", "Dals-Ed",
        "Essunga", "Falköping", "Färgelanda", "Grästorp", "Gullspång",
        "Göteborg", "Götene", "Herrljunga", "Hjo", "Härryda", "Karlsborg",
        "Kungälv", "Lerum", "Lidköping", "Lilla Edet", "Lysekil", "Mariestad",
        "Mark", "Mellerud", "Munkedal", "Mölndal", "Orust", "Partille",
        "Skara", "Skövde", "Sotenäs", "Stenungsund", "Strömstad", "Svenljunga",
        "Tanum", "Tibro", "Tidaholm", "Tjörn", "Tranemo", "Trollhättan",
        "Töreboda", "Uddevalla", "Ulricehamn", "Vara", "Vårgårda", "Vänersborg",
        "Åmål", "Öckerö",
    ),
    "Värmlands län": (
        "Arvika", "Eda", "Filipstad", "Forshaga", "Grums", "Hagfors", "Hammarö",
        "Karlstad", "Kil", "Kristinehamn", "Munkfors", "Storfors", "Sunne",
        "Säffle", "Torsby", "Årjäng",
    ),
    "Örebro län": (
        "Askersund", "Degerfors", "Hallsberg", "Hällefors", "Karlskoga",
        "Kumla", "Laxå", "Lekeberg", "Lindesberg", "Ljusnarsberg", "Nora",
        "Örebro",
    ),
    "Västmanlands län": (
        "Arboga", "Fagersta", "Hallstahammar", "Kungsör", "Köping", "Norberg",
        "Sala", "Skinnskatteberg", "Surahammar", "Västerås",
    ),
    "Dalarnas län": (
        "Avesta", "Borlänge", "Falun", "Gagnef", "Hedemora", "Leksand",
        "Ludvika", "Malung-Sälen", "Mora", "Orsa", "Rättvik", "Smedjebacken",
        "Säter", "Vansbro", "Älvdalen",
    ),
    "Gävleborgs län": (
        "Bollnäs", "Gävle", "Hofors", "Hudiksvall", "Ljusdal", "Nordanstig",
        "Ockelbo", "Ovanåker", "Sandviken", "Söderhamn",
    ),
    "Västernorrlands län": (
        "Härnösand", "Kramfors", "Sollefteå", "Sundsvall", "Timrå", "Ånge",
        "Örnsköldsvik",
    ),
    "Jämtlands län": (
        "Berg", "Bräcke", "Härjedalen", "Krokom", "Ragunda", "Strömsund",
        "Åre", "Östersund",
    ),
    "Västerbottens län": (
        "Bjurholm", "Dorotea", "Lycksele", "Malå", "Nordmaling", "Norsjö",
        "Robertsfors", "Skellefteå", "Sorsele", "Storuman", "Umeå", "Vilhelmina",
        "Vindeln", "Vännäs", "Åsele",
    ),
    "Norrbottens län": (
        "Arjeplog", "Arvidsjaur", "Boden", "Gällivare", "Haparanda", "Jokkmokk",
        "Kalix", "Kiruna", "Luleå", "Pajala", "Piteå", "Älvsbyn", "Överkalix",
        "Övertorneå",
    ),
}

MUNICIPALITY_TO_COUNTY: dict[str, str] = {
    muni: county
    for county, munis in COUNTY_MUNICIPALITIES.items()
    for muni in munis
}

# Explicit English exonyms and unambiguous Swedish districts/suburbs/localities.
# Only include places whose municipality mapping is 100% unambiguous in Swedish job ads.
PLACE_ALIASES: dict[str, str] = {
    # English exonyms & common variants
    "gothenburg": "Göteborg",
    "gottenburg": "Göteborg",
    "stockholm city": "Stockholm",
    "central stockholm": "Stockholm",
    "malmo city": "Malmö",
    # Gotland (Visby is the sole city/seat)
    "visby": "Gotland",
    # Stockholm districts & suburbs (unambiguous)
    "kista": "Stockholm",
    "vallingby": "Stockholm",
    "skarholmen": "Stockholm",
    "hagersten": "Stockholm",
    "johanneshov": "Stockholm",
    "bromma": "Stockholm",
    "farsta": "Stockholm",
    "alvsjo": "Stockholm",
    "spanga": "Stockholm",
    "sodermalm": "Stockholm",
    "ostermalm": "Stockholm",
    "kungsholmen": "Stockholm",
    "vasastan": "Stockholm",
    "liljeholmen": "Stockholm",
    "hammarby sjostad": "Stockholm",
    "alvik": "Stockholm",
    "arsta": "Stockholm",
    "globen": "Stockholm",
    "marsta": "Sigtuna",
    "arlanda": "Sigtuna",
    "rosersberg": "Sigtuna",
    "kungens kurva": "Huddinge",
    "norsborg": "Botkyrka",
    "tumba": "Botkyrka",
    "sickla": "Nacka",
    "frosunda": "Solna",
    "arenastaden": "Solna",
    "morby": "Danderyd",
    # Göteborg / Malmö / Jönköping / Helsingborg unambiguous districts
    "torslanda": "Göteborg",
    "lindholmen": "Göteborg",
    "hisings backa": "Göteborg",
    "hisings karra": "Göteborg",
    "hyllie": "Malmö",
    "limhamn": "Malmö",
    "huskvarna": "Jönköping",
    "odakra-vala": "Helsingborg",
    "odakra": "Helsingborg",
    # Official hyphen/spacing variants
    "upplands vasby": "Upplands Väsby",
    "upplands-vasby": "Upplands Väsby",
    "upplands bro": "Upplands-Bro",
    "malung-salen": "Malung-Sälen",
    "malung": "Malung-Sälen",
    "salen": "Malung-Sälen",
    "dals ed": "Dals-Ed",
    "lilla edet": "Lilla Edet",
    "ostra goinge": "Östra Göinge",
}

# County aliases (folded lowercase -> canonical county name).
COUNTY_ALIASES: dict[str, str] = {}
for _county in COUNTY_MUNICIPALITIES:
    _base = _county.removesuffix(" län").strip()
    _bases = [_base]
    if _base.endswith("s") and len(_base) > 4:
        _bases.append(_base[:-1])
    for _b in _bases:
        for _variant in (_county, _b, f"{_b} county", f"{_b} region", f"{_b} lan", f"{_b} län"):
            _folded = (
                _variant.lower()
                .replace("å", "a")
                .replace("ä", "a")
                .replace("ö", "o")
                .replace("é", "e")
            )
            COUNTY_ALIASES[_folded] = _county
COUNTY_ALIASES.update({
    "greater stockholm": "Stockholms län",
    "skane": "Skåne län",
    "scania": "Skåne län",
    "vastra gotaland": "Västra Götalands län",
    "west sweden": "Västra Götalands län",
    "dalarna": "Dalarnas län",
    "halland": "Hallands län",
    "smaland": "Jönköpings län",  # only when explicitly county-named; not used unless exact
    "blekinge": "Blekinge län",
    "varmland": "Värmlands län",
    "jamtland": "Jämtlands län",
    "vasterbotten": "Västerbottens län",
    "norrbotten": "Norrbottens län",
    "vasternorrland": "Västernorrlands län",
    "vastmanland": "Västmanlands län",
    "sormland": "Södermanlands län",
    "sodermanland": "Södermanlands län",
    "ostergotland": "Östergötlands län",
    "gavleborg": "Gävleborgs län",
    "kronoberg": "Kronobergs län",
})
# Remove historic province "smaland" (spans 3 counties — never fabricate a county!)
COUNTY_ALIASES.pop("smaland", None)

_SPLIT_RE = re.compile(r"[,;|/•\n]+|\s+-\s+|\s+&\s+|\s+or\s+|\s+eller\s+", re.IGNORECASE)
_REMOTE_RE = re.compile(
    r"\b(remote|distans|hemarbete|hemifr[aå]n|work\s+from\s+home|wfh|fully\s+remote|remote\s+first)\b",
    re.IGNORECASE,
)
_NATIONWIDE_RE = re.compile(
    r"\b(hela\s+sverige|sweden|sverige|nationwide|anywhere\s+in\s+sweden|multiple\s+locations?|flera\s+orter|valfri\s+ort|se)\b",
    re.IGNORECASE,
)


def fold_geo(text: str | None) -> str:
    """Fold Swedish diacritics and normalize whitespace for deterministic matching."""
    if not text:
        return ""
    s = str(text).strip().lower()
    s = (
        s.replace("å", "a")
        .replace("ä", "a")
        .replace("ö", "o")
        .replace("é", "e")
        .replace("ü", "u")
        .replace("ø", "o")
        .replace("æ", "ae")
    )
    return re.sub(r"\s+", " ", s)


# Build exact lookup maps (both native-casefolded and ASCII-folded)
# Note: "Håbo" (Uppsala län) and "Habo" (Jönköpings län) collide under ASCII folding!
# Keep exact Swedish spelling first, and only fold unambiguous keys.
_EXACT_MUNI: dict[str, str] = {m.casefold(): m for m in MUNICIPALITY_TO_COUNTY}
_FOLDED_MUNI_CANDIDATES: dict[str, set[str]] = {}
for _m in MUNICIPALITY_TO_COUNTY:
    _FOLDED_MUNI_CANDIDATES.setdefault(fold_geo(_m), set()).add(_m)
_FOLDED_MUNI: dict[str, str] = {
    k: next(iter(v)) for k, v in _FOLDED_MUNI_CANDIDATES.items() if len(v) == 1
}

# Build word-boundary regexes for substring extraction inside longer raw strings
# (e.g. "Stockholm Office (Hybrid)" or "Lindholmen Science Park, Gothenburg").
_ALL_EXACT_TERMS: list[tuple[str, str]] = sorted(
    [(m, m) for m in MUNICIPALITY_TO_COUNTY],
    key=lambda kv: len(kv[0]),
    reverse=True,
)
_EXACT_WORD_RE = re.compile(
    r"(?<![\wåäöÅÄÖ])(" + "|".join(re.escape(k) for k, _ in _ALL_EXACT_TERMS) + r")(?![\wåäöÅÄÖ])",
    re.IGNORECASE,
)

_ALL_FOLDED_TERMS: dict[str, str] = {**_FOLDED_MUNI, **PLACE_ALIASES}
# Exclude very short ambiguous tokens from free-text substring search (still matched on exact segment!)
_SUBSTRING_STOP = {"ale", "kil", "eda", "hjo", "are", "berg", "mark", "nora", "sala", "vara", "flen", "orust", "tjorn"}
_FOLDED_SUBSTRING_KEYS = sorted(
    [k for k in _ALL_FOLDED_TERMS if len(k) >= 4 and k not in _SUBSTRING_STOP],
    key=len,
    reverse=True,
)
_FOLDED_WORD_RE = re.compile(
    r"(?<![a-z0-9])(" + "|".join(re.escape(k) for k in _FOLDED_SUBSTRING_KEYS) + r")(?![a-z0-9])"
)


def _match_municipality_segment(segment: str) -> str | None:
    """Resolve a single location segment to a canonical Swedish municipality or None."""
    cleaned = segment.strip(" \t\r\n.,;:()[]{}-–—")
    if not cleaned:
        return None
    # Never fabricate a municipality from an explicit county/region qualifier or metro area (e.g. "Uppsala län", "Greater Stockholm").
    if re.search(r"\b(l[aä]n|county|region)\b", cleaned, re.IGNORECASE):
        return None
    if fold_geo(cleaned) in COUNTY_ALIASES and fold_geo(cleaned) not in _FOLDED_MUNI and cleaned.casefold() not in _EXACT_MUNI:
        return None
    # Strip trailing "kommun" or "stad" (e.g. "Stockholms kommun", "Göteborgs stad")
    cleaned_no_suffix = re.sub(r"\s+(kommun|municipality|stad|city|office|hq|hub)$", "", cleaned, flags=re.IGNORECASE).strip()
    for candidate in (cleaned, cleaned_no_suffix):
        cf = candidate.casefold()
        if cf in _EXACT_MUNI:
            return _EXACT_MUNI[cf]
        # Handle Swedish genitive -s (e.g. "Stockholms", "Göteborgs")
        if cf.endswith("s") and cf[:-1] in _EXACT_MUNI:
            return _EXACT_MUNI[cf[:-1]]
        fg = fold_geo(candidate)
        if fg in PLACE_ALIASES:
            return PLACE_ALIASES[fg]
        if fg in _FOLDED_MUNI:
            return _FOLDED_MUNI[fg]

    # Word-boundary match inside a longer phrase (exact Swedish spelling first, then folded/aliases)
    m_exact = _EXACT_WORD_RE.search(cleaned)
    if m_exact:
        hit = _EXACT_MUNI.get(m_exact.group(1).casefold())
        # Guard short stop-words when embedded in English phrases like "Mark", "Berg", "Kil"
        if hit and (fold_geo(hit) not in _SUBSTRING_STOP or len(cleaned.split()) <= 2):
            return hit

    folded_seg = fold_geo(cleaned)
    m_folded = _FOLDED_WORD_RE.search(folded_seg)
    if m_folded:
        return _ALL_FOLDED_TERMS.get(m_folded.group(1))
    return None


def _match_county_segment(segment: str) -> str | None:
    """Resolve a single location segment to a canonical Swedish county or None."""
    fg = fold_geo(segment.strip(" \t\r\n.,;:()[]{}-–—"))
    if not fg:
        return None
    if fg in COUNTY_ALIASES:
        return COUNTY_ALIASES[fg]
    for alias, county in sorted(COUNTY_ALIASES.items(), key=lambda kv: len(kv[0]), reverse=True):
        if len(alias) >= 5 and re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", fg):
            return county
    return None


def normalize_location(
    location_raw: str | None = None,
    municipality: str | None = None,
    region: str | None = None,
    workplace_model: str | None = None,
) -> tuple[str | None, str | None, str]:
    """Normalize a job ad's geographic fields into (municipality, region, geo_scope).

    Returns:
        (canonical_municipality, canonical_region, geo_scope)
        where geo_scope is one of:
          'municipality_resolved', 'county_only', 'remote', 'nationwide', 'unresolved'
    """
    # 1. Check explicit municipality field first
    for raw_muni in (municipality,):
        if raw_muni and str(raw_muni).strip():
            resolved = _match_municipality_segment(str(raw_muni))
            if resolved:
                return resolved, MUNICIPALITY_TO_COUNTY[resolved], "municipality_resolved"

    # 2. Check multi-location segments in location_raw
    raw_text = str(location_raw).strip() if location_raw else ""
    if raw_text:
        segments = [seg.strip() for seg in _SPLIT_RE.split(raw_text) if seg.strip()]
        for seg in segments:
            resolved = _match_municipality_segment(seg)
            if resolved:
                return resolved, MUNICIPALITY_TO_COUNTY[resolved], "municipality_resolved"

    # 3. Check county-only (from explicit region or location_raw) — never fabricate municipality!
    for candidate_region in (region, raw_text):
        if candidate_region and str(candidate_region).strip():
            for seg in _SPLIT_RE.split(str(candidate_region)):
                county = _match_county_segment(seg)
                if county:
                    # Gotland is a single-municipality county, only resolve county here if not already matched
                    return None, county, "county_only"

    # 4. Classify remote vs nationwide vs unresolved
    combined = " ".join(x for x in (raw_text, str(municipality or ""), str(workplace_model or "")) if x)
    if _REMOTE_RE.search(combined):
        return None, None, "remote"
    if _NATIONWIDE_RE.search(raw_text) or _NATIONWIDE_RE.search(str(municipality or "")):
        return None, None, "nationwide"
    return None, None, "unresolved"
