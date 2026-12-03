"""Open-Meteo weather tool and dashboard weather context."""

import json
import time
from pathlib import Path

import httpx

from config import CACHE_DIR, WEATHER_LOCATION, MODEL
from llm import chat_once

CACHE_FILE = CACHE_DIR / "weather_dashboard.json"
LOCATION_STATE_FILE = CACHE_DIR / "weather_location.json"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
REVERSE_GEOCODE_URL = "https://nominatim.openstreetmap.org/reverse"


def _get_json(url: str, params: dict, headers: dict | None = None) -> dict:
    with httpx.Client(timeout=8.0, follow_redirects=True, headers=headers or {}) as client:
        r = client.get(url, params=params)
        r.raise_for_status()
        return r.json()


def _location(name: str) -> dict:
    data = _get_json(GEOCODE_URL, {
        "name": name,
        "count": 1,
        "language": "en",
        "format": "json",
    })
    results = data.get("results") or []
    if not results:
        raise ValueError(f"location not found: {name}")
    return results[0]


def _location_state_load() -> dict:
    try:
        data = json.loads(LOCATION_STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _location_state_save(data: dict) -> None:
    LOCATION_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOCATION_STATE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def location_state() -> dict:
    state = _location_state_load()
    if state.get("mode") in {"manual", "auto"} and state.get("latitude") is not None and state.get("longitude") is not None:
        return {
            "ok": True,
            "mode": state["mode"],
            "name": state.get("name") or WEATHER_LOCATION or "Lagos",
            "country": state.get("country"),
            "latitude": state["latitude"],
            "longitude": state["longitude"],
            "source": state.get("source", "saved"),
            "updated_at": state.get("updated_at"),
        }
    return {
        "ok": True,
        "mode": "default",
        "name": WEATHER_LOCATION or "Lagos",
        "country": None,
        "latitude": None,
        "longitude": None,
        "source": "configured default",
        "updated_at": None,
    }


def set_manual_location(name: str) -> dict:
    name = (name or "").strip()
    if not name:
        raise ValueError("location is required")
    loc = _location(name)
    state = {
        "mode": "manual",
        "name": loc.get("name") or name,
        "country": loc.get("country"),
        "latitude": float(loc["latitude"]),
        "longitude": float(loc["longitude"]),
        "source": "Open-Meteo geocoding",
        "updated_at": time.time(),
    }
    _location_state_save(state)
    return {"ok": True, **state}


def set_auto_location(latitude: float, longitude: float) -> dict:
    latitude = round(float(latitude), 3)
    longitude = round(float(longitude), 3)
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("invalid latitude/longitude")

    # Reverse-geocode only to give the UI a useful human location label.
    # Weather itself still comes directly from Open-Meteo using the detected coordinates.
    try:
        data = _get_json(
            REVERSE_GEOCODE_URL,
            {
                "lat": latitude, "lon": longitude, "format": "jsonv2", "zoom": 10,
                "accept-language": "en",
            },
            headers={"User-Agent": "Craxxus/1.0 (local weather location)"},
        )
        address = data.get("address") or {}
        name = (address.get("city") or address.get("town") or address.get("municipality")
                or address.get("village") or address.get("county") or "Detected location")
        country = address.get("country")
        source = "browser geolocation + OpenStreetMap reverse geocoding"
    except Exception:
        name = "Detected location"
        country = None
        source = "browser geolocation"

    state = {
        "mode": "auto",
        "name": name,
        "country": country,
        "latitude": latitude,
        "longitude": longitude,
        "source": source,
        "updated_at": time.time(),
    }
    _location_state_save(state)
    return {"ok": True, **state}


def clear_location_override() -> dict:
    try:
        LOCATION_STATE_FILE.unlink()
    except FileNotFoundError:
        pass
    return location_state()


def _forecast(lat: float, lon: float) -> dict:
    return _get_json(FORECAST_URL, {
        "latitude": lat,
        "longitude": lon,
        "timezone": "auto",
        "forecast_days": 3,
        "current": ",".join([
            "temperature_2m", "apparent_temperature", "relative_humidity_2m",
            "precipitation", "rain", "weather_code", "wind_speed_10m",
            "wind_direction_10m", "is_day",
        ]),
        "daily": ",".join([
            "weather_code", "temperature_2m_max", "temperature_2m_min",
            "apparent_temperature_max", "apparent_temperature_min",
            "precipitation_sum", "rain_sum", "precipitation_probability_max",
            "wind_speed_10m_max", "sunrise", "sunset",
        ]),
    })


def _weather_label(code: int | None) -> str:
    labels = {
        0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
        45: "Fog", 48: "Rime fog", 51: "Light drizzle", 53: "Drizzle",
        55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Heavy freezing drizzle",
        61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain",
        67: "Heavy freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow",
        77: "Snow grains", 80: "Light showers", 81: "Showers", 82: "Heavy showers",
        85: "Snow showers", 86: "Heavy snow showers", 95: "Thunderstorm",
        96: "Thunderstorm with hail", 99: "Thunderstorm with heavy hail",
    }
    return labels.get(code, "Unknown")


def get_weather(location: str = "") -> dict:
    """Get current and short daily weather from Open-Meteo."""
    try:
        if (location or "").strip():
            loc = _location(location.strip())
            resolved_mode = "manual"
        else:
            state = location_state()
            if state.get("latitude") is not None and state.get("longitude") is not None:
                loc = {
                    "name": state.get("name"), "country": state.get("country"),
                    "latitude": state["latitude"], "longitude": state["longitude"],
                }
                resolved_mode = state.get("mode", "saved")
            else:
                loc = _location(state.get("name") or WEATHER_LOCATION or "Lagos")
                resolved_mode = "default"
        data = _forecast(float(loc["latitude"]), float(loc["longitude"]))
        cur = data.get("current") or {}
        daily = data.get("daily") or {}
        days = []
        n = len(daily.get("time") or [])
        for i in range(n):
            days.append({
                "date": daily["time"][i],
                "weather_code": daily.get("weather_code", [None] * n)[i],
                "condition": _weather_label(daily.get("weather_code", [None] * n)[i]),
                "high_c": daily.get("temperature_2m_max", [None] * n)[i],
                "low_c": daily.get("temperature_2m_min", [None] * n)[i],
                "feels_high_c": daily.get("apparent_temperature_max", [None] * n)[i],
                "feels_low_c": daily.get("apparent_temperature_min", [None] * n)[i],
                "precipitation_mm": daily.get("precipitation_sum", [None] * n)[i],
                "rain_mm": daily.get("rain_sum", [None] * n)[i],
                "precipitation_probability": daily.get("precipitation_probability_max", [None] * n)[i],
                "max_wind_kmh": daily.get("wind_speed_10m_max", [None] * n)[i],
                "sunrise": daily.get("sunrise", [None] * n)[i],
                "sunset": daily.get("sunset", [None] * n)[i],
            })
        return {
            "ok": True,
            "source": "Open-Meteo",
            "location": {
                "name": loc.get("name"), "country": loc.get("country"),
                "latitude": loc.get("latitude"), "longitude": loc.get("longitude"),
                "timezone": data.get("timezone"),
                "mode": resolved_mode,
            },
            "current": {
                "temperature_c": cur.get("temperature_2m"),
                "feels_like_c": cur.get("apparent_temperature"),
                "humidity_percent": cur.get("relative_humidity_2m"),
                "precipitation_mm": cur.get("precipitation"),
                "rain_mm": cur.get("rain"),
                "weather_code": cur.get("weather_code"),
                "condition": _weather_label(cur.get("weather_code")),
                "wind_kmh": cur.get("wind_speed_10m"),
                "wind_direction_deg": cur.get("wind_direction_10m"),
                "is_day": cur.get("is_day"),
            },
            "daily": days,
            "fetched_at": time.time(),
        }
    except Exception as e:
        return {"ok": False, "source": "Open-Meteo", "error": f"{type(e).__name__}: {e}"}


def _cache_load() -> dict:
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _cache_save(data: dict) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _clothing_key(weather: dict) -> str:
    d = (weather.get("daily") or [{}])[0]
    return json.dumps({
        "date": d.get("date"), "high": d.get("high_c"), "low": d.get("low_c"),
        "rain": d.get("rain_mm"), "pop": d.get("precipitation_probability"),
        "wind": d.get("max_wind_kmh"), "condition": d.get("condition"),
    }, sort_keys=True)


def clothing_suggestion(weather: dict) -> str:
    """Generate one concise daily clothing suggestion from the day's aggregate weather."""
    daily = (weather.get("daily") or [{}])[0]
    key = _clothing_key(weather)
    cached = _cache_load()
    if cached.get("clothing_key") == key and cached.get("clothing"):
        return cached["clothing"]

    prompt = (
        "Give one concise clothing suggestion for today using only this weather data. "
        "Consider the day's overall high/low, rain chance/amount, wind and condition, "
        "not hourly changes. Mention practical layers or rain protection only when justified. "
        "Do not invent activities or personal preferences. Return one friendly sentence, max 24 words.\n\n"
        f"Weather: high {daily.get('high_c')} C, low {daily.get('low_c')} C, "
        f"condition {daily.get('condition')}, rain {daily.get('rain_mm')} mm, "
        f"precipitation probability {daily.get('precipitation_probability')}%, "
        f"max wind {daily.get('max_wind_kmh')} km/h."
    )
    try:
        result = chat_once([
            {"role": "system", "content": "You are Craxxus's concise daily clothing advisor."},
            {"role": "user", "content": prompt},
        ], model=MODEL)
        text = (result.get("content") or "").strip().replace("\n", " ")
        if not text:
            raise ValueError("empty model response")
    except Exception:
        high, low = daily.get("high_c"), daily.get("low_c")
        rain = daily.get("precipitation_probability") or 0
        if rain >= 50:
            text = "Light, breathable clothing with a compact rain jacket or umbrella is a practical choice today."
        elif high is not None and high >= 30:
            text = "Light, breathable clothing should be comfortable today; keep fabrics loose for the heat."
        elif low is not None and low <= 20:
            text = "Wear light layers so you can adjust comfortably between the cooler morning and warmer daytime."
        else:
            text = "Light, comfortable clothing with an easy layer should work well for today's overall conditions."

    _cache_save({"clothing_key": key, "clothing": text, "saved_at": time.time()})
    return text


def weather_dashboard(location: str = "") -> dict:
    weather = get_weather(location)
    if not weather.get("ok"):
        return weather
    weather["clothing_suggestion"] = clothing_suggestion(weather)
    return weather


TOOLS = {
    "weather": {
        "fn": get_weather,
        "schema": {
            "name": "weather",
            "description": "Get current and short daily weather from Open-Meteo for a location.",
            "parameters": {
                "type": "object",
                "properties": {"location": {"type": "string", "description": "City or place name. Empty uses configured default."}},
                "required": [],
            },
        },
    },
}
