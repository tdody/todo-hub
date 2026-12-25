"""Finds the city that you type for the Daylight theme, in a list that comes with the app: no request leaves the Mac."""

from __future__ import annotations

import json
import unicodedata
from importlib import resources

COUNTRY_ALIASES = {"usa": "us", "uk": "gb"}


def _key(text: str) -> str:
    """The text for a comparison: no accents, case or periods, and "Saint" as "St"."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    words = plain.casefold().replace(".", "").replace("-", " ").split()
    return " ".join("st" if w == "saint" else w for w in words)


def find(text: str) -> dict | None:
    """The city for "Burlington, VT" or "Paris, France", or None. A name alone gives its city with the most people."""
    data = json.loads(resources.files("todohub").joinpath("cities.json").read_text(encoding="utf-8"))
    name, *where = [k for part in text.split(",") if (k := _key(part))] or [""]
    where = [COUNTRY_ALIASES.get(w, w) for w in where]

    def search(name: str, where: list[str]) -> dict | None:
        for city, country, region, lat, lon in data["cities"]:
            if _key(city) != name:
                continue
            region_name, country_name = data["regions"].get(f"{country}.{region}", ""), data["countries"][country]
            if set(where) <= {_key(w) for w in (country, country_name, region, region_name)}:
                return {"place": f"{city}, {region if country == 'US' else country_name}", "latitude": lat, "longitude": lon}
        return None

    found = search(name, where) or search(f"{name} city", where)       # "New York" is "New York City" in the list
    if not found and not where and " " in name:                         # "Burlington VT"
        city, last = name.rsplit(" ", 1)
        return find(f"{city}, {last}")
    return found
