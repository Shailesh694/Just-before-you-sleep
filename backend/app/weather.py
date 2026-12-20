"""Night minimum temperature (Open-Meteo, no API key) and Indian city lookup."""
import time
from datetime import timedelta

import httpx

OVERRIDE = {"temp": None}   # demo mode: force a temperature
_cache = {}


def night_min_temp(lat, lon, night_date):
    """Minimum temperature between 21:00 of night_date and 07:00 next day, in deg C. None if unknown."""
    if OVERRIDE["temp"] is not None:
        return OVERRIDE["temp"]
    if lat is None or lon is None:
        return None
    key = (round(lat, 2), round(lon, 2), str(night_date))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    value = None
    try:
        r = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={"latitude": lat, "longitude": lon, "hourly": "temperature_2m",
                    "timezone": "Asia/Kolkata", "forecast_days": 3},
            timeout=10,
        ).json()
        start = f"{night_date}T21:00"
        end = f"{night_date + timedelta(days=1)}T07:00"
        vals = [t for ts, t in zip(r["hourly"]["time"], r["hourly"]["temperature_2m"])
                if start <= ts <= end and t is not None]
        value = min(vals) if vals else None
    except Exception as e:  # network down etc.: caller treats None as "unknown"
        print("weather error:", e)
    _cache[key] = (time.time(), value)
    return value


def geocode(name):
    """First Indian match for a place name -> {name, state, lat, lon} or None."""
    try:
        r = httpx.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": name, "count": 10, "language": "en", "format": "json"},
            timeout=10,
        ).json()
        for x in r.get("results", []):
            if x.get("country_code") == "IN":
                return {"name": x["name"], "state": x.get("admin1", ""), "lat": x["latitude"], "lon": x["longitude"]}
    except Exception as e:
        print("geocode error:", e)
    return None
