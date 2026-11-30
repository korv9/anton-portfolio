"""The party-name mask of the polarization task: text that names a party is blanked before training.

Members name their own party and its leader constantly, so without the mask a classifier reads the
label off the text instead of the language.
"""
from __future__ import annotations

import re

# Party names, members' nouns and abbreviations, historical names included, plus the names of
# bloc agreements and alliances ('Tidöpartierna', 'Alliansen', 'de rödgröna', 'januaripartierna'),
# which name a set of parties as surely as the party names do. Words that mark government or
# opposition are left in: that is the role effect, reported separately.
# Party leaders 1993-2026 (MP's spokespeople, NyD's leaders), as a fixed list: the repository has
# no dated leader table. Full names always; a surname alone only where it is rare enough not to
# hit other members. Ministers who never led a party are not masked; a minister's name is a
# weaker party cue than the leader's, and the list would need dates per government.
LEADERS = [
    # S
    "ingvar carlsson", "göran persson", "mona sahlin", "håkan juholt", "stefan löfven",
    "magdalena andersson",
    # M
    "carl bildt", "bo lundgren", "fredrik reinfeldt", "anna kinberg batra", "ulf kristersson",
    # C
    "olof johansson", "lennart daléus", "maud olofsson", "annie lööf", "annie johansson",
    "muharrem demirok", "anna-karin hatt", "elisabeth thand ringqvist",
    # L (FP until 2015)
    "bengt westerberg", "maria leissner", "lars leijonborg", "jan björklund", "nyamko sabuni",
    "johan pehrson", "simona mohamsson",
    # KD
    "alf svensson", "göran hägglund", "ebba busch thor", "ebba busch",
    # V
    "gudrun schyman", "ulla hoffmann", "lars ohly", "jonas sjöstedt", "nooshi dadgostar",
    # MP
    "birger schlaug", "marianne samuelsson", "lotta nilsson hedström", "lotta hedström",
    "peter eriksson", "maria wetterstrand", "åsa romson", "gustav fridolin", "isabella lövin",
    "per bolund", "märta stenevi", "amanda lind", "daniel helldén",
    # SD
    "jimmie åkesson", "mikael jansson",
    # NyD
    "ian wachtmeister", "bert karlsson", "harriet colliander", "john bouvin", "vivianne franzén",
]
LEADER_SURNAMES = [
    "löfven", "juholt", "sahlin", "reinfeldt", "kristersson", "bildt", "kinberg batra", "daléus",
    "lööf", "demirok", "thand ringqvist", "westerberg", "leissner", "leijonborg", "björklund",
    "sabuni", "pehrson", "mohamsson", "hägglund", "busch thor", "busch", "schyman", "ohly",
    "sjöstedt", "dadgostar", "schlaug", "wetterstrand", "romson", "fridolin", "lövin", "bolund",
    "stenevi", "helldén", "åkesson", "wachtmeister", "colliander",
]
_NAMES = "|".join(re.escape(n).replace(r"\ ", r"\s+")
                  for n in sorted(LEADERS + LEADER_SURNAMES, key=len, reverse=True))
PARTY_NAMES = re.compile(
    r"\b(socialdemokrat\w*|sossar\w*|moderat\w*|centerpartis?t?\w*|centern\w*|"
    r"liberal\w*|folkpartis?t?\w*|kristdemokrat\w*|vänsterpartis?t?\w*|vänstern\w*|"
    r"miljöpartis?t?\w*|sverigedemokrat\w*|ny\s+demokrati\w*|"
    r"tidö\w*|allians\w*|rödgrön\w*|januari(?:avtal|parti|överenskommels)\w*|"
    r"(?:" + _NAMES + r")(?:s)?|"
    r"s|m|c|l|kd|v|mp|sd|fp|nyd)\b", re.IGNORECASE)


def mask_party_names(rows: list[dict]) -> list[dict]:
    return [{**row, "text": PARTY_NAMES.sub(" ", row["text"])} for row in rows]
