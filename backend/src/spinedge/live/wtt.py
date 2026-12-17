"""WTT men's singles: which OddsPapi tournaments to follow, and one identity per player.

OddsPapi lists each WTT event as several tournaments, one per draw, and the
names are not consistent:

* ``WTT Contender Doha, MS`` / ``…, WS`` / ``…, MD`` / ``…, XD``
* ``WTT Star Contender Doha, Singles`` (men) / ``…,Women, Singles``
* ``WTT Contender Tunis`` (men) / ``…, Women`` / ``…, Doubles`` / ``…, Mixed Doubles``

:func:`mens_singles_ids` picks the men's singles draw of every event.

Players: OddsPapi writes names as "Surname, First" while a results file may say
"First Surname". :func:`player_id` turns both into the same ``wtt:`` key, so
history imported from a file and live matches share one rating and one record.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

WTT_PREFIX = "wtt:"
"""Player identity keys for WTT data."""

_NOT_MENS_SINGLES = re.compile(
    r"\b(women|womens|ws|wd|md|xd|doubles?|mixed|team|teams|girls?|boys?|junior|youth|u\d+)\b"
)
_MENS_SINGLES_SUFFIX = re.compile(r",\s*(ms|singles|men'?s singles|men)\s*$")


def _event(name: str) -> str:
    """Event name without the draw part: ``WTT Contender Doha, MS`` -> ``wtt contender doha``."""
    return " ".join(name.split(",")[0].split()).casefold()


def is_mens_singles(name: str, siblings: Iterable[str] = ()) -> bool:
    """True when ``name`` is the men's singles draw of a WTT event.

    Args:
        name: OddsPapi tournament name.
        siblings: Every tournament name OddsPapi lists (used to tell whether a
            bare event name is the men's draw or an umbrella next to an explicit
            ``, MS`` draw).
    """
    low = " ".join(name.split()).casefold()
    if not low.startswith("wtt") or "series" in low.split(",")[0]:
        return False
    if _NOT_MENS_SINGLES.search(low):
        return False
    if _MENS_SINGLES_SUFFIX.search(low):
        return True
    if "," in low:  # some other draw we don't recognise
        return False
    event = _event(name)
    has_explicit = any(
        _event(s) == event and _MENS_SINGLES_SUFFIX.search(" ".join(s.split()).casefold())
        for s in siblings
    )
    return not has_explicit


def mens_singles_ids(tournaments: list[dict[str, Any]], *, active_only: bool = True) -> list[int]:
    """Tournament ids of WTT men's singles draws from a ``/tournaments`` response.

    With ``active_only`` only draws with fixtures now or coming up are kept.
    """
    names = [str(t.get("tournamentName", "")) for t in tournaments]
    ids = []
    for t in tournaments:
        if not is_mens_singles(str(t.get("tournamentName", "")), names):
            continue
        busy = any(
            int(t.get(k) or 0) > 0 for k in ("futureFixtures", "upcomingFixtures", "liveFixtures")
        )
        if busy or not active_only:
            ids.append(int(t["tournamentId"]))
    return ids


# --- player identity -----------------------------------------------------------------


def canonical_name(name: str) -> str:
    """Order-free, accent-free form of a name.

    "Lin Yun-Ju", "Lin, Yun Ju" and "YUN-JU LIN" all give ``ju lin yun``.
    """
    plain = unicodedata.normalize("NFKD", name)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    plain = re.sub(r"[-,.'\u2019]", " ", plain).casefold()
    return " ".join(sorted(plain.split()))


def load_aliases(path: Path) -> dict[str, str]:
    """``player_aliases.csv`` (``name,alias_of``): canonical name -> canonical name.

    For the few players whose two spellings differ by more than order or
    accents (e.g. transliterations). Missing file: no aliases.
    """
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as fh:
        return {
            canonical_name(row["name"]): canonical_name(row["alias_of"])
            for row in csv.DictReader(fh)
            if row.get("name") and row.get("alias_of")
        }


def player_id(name: str, aliases: Mapping[str, str] | None = None) -> str:
    """The shared ``wtt:`` identity key for a player name."""
    key = canonical_name(name)
    if aliases:
        key = aliases.get(key, key)
    return WTT_PREFIX + key
