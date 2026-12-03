import json
import tools.weather as weather

class FakeResponse:
    def __init__(self, payload): self.payload = payload
    def raise_for_status(self): return None
    def json(self): return self.payload

class FakeClient:
    def __init__(self, *args, **kwargs): pass
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def get(self, url, params=None, **kwargs):
        if "geocoding" in url:
            return FakeResponse({"results": [{"name": "Lagos", "country": "Nigeria", "latitude": 6.52, "longitude": 3.38}]})
        return FakeResponse({
            "timezone": "Africa/Lagos",
            "current": {"temperature_2m": 29.4, "apparent_temperature": 33.0, "relative_humidity_2m": 78, "precipitation": 0.0, "rain": 0.0, "weather_code": 2, "wind_speed_10m": 12.1, "wind_direction_10m": 210, "is_day": 1},
            "daily": {"time": ["2026-10-04", "2026-10-05"], "weather_code": [2, 61], "temperature_2m_max": [31.0, 29.0], "temperature_2m_min": [25.0, 24.0], "apparent_temperature_max": [35.0, 31.0], "apparent_temperature_min": [26.0, 24.0], "precipitation_sum": [0.0, 4.2], "rain_sum": [0.0, 4.2], "precipitation_probability_max": [20, 70], "wind_speed_10m_max": [18.0, 22.0], "sunrise": ["2026-10-04T06:30", "2026-10-05T06:30"], "sunset": ["2026-10-04T18:30", "2026-10-05T18:30"]}
        })

def test_get_weather_shapes_open_meteo_data(monkeypatch):
    monkeypatch.setattr(weather.httpx, "Client", FakeClient)
    result = weather.get_weather("Lagos")
    assert result["ok"] is True
    assert result["source"] == "Open-Meteo"
    assert result["location"]["name"] == "Lagos"
    assert result["current"]["temperature_c"] == 29.4
    assert result["daily"][0]["high_c"] == 31.0
    assert result["daily"][1]["condition"] == "Light rain"

def test_clothing_suggestion_uses_daily_weather_and_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(weather, "CACHE_FILE", tmp_path / "weather.json")
    calls = []
    monkeypatch.setattr(weather, "chat_once", lambda *args, **kwargs: calls.append(1) or {"content": "Wear light breathable clothes and carry a compact umbrella."})
    payload = {"daily": [{"date": "2026-10-04", "high_c": 31, "low_c": 25, "rain_mm": 0, "precipitation_probability": 20, "max_wind_kmh": 18, "condition": "Partly cloudy"}]}
    first = weather.clothing_suggestion(payload)
    second = weather.clothing_suggestion(payload)
    assert first == second
    assert len(calls) == 1
    assert json.loads((tmp_path / "weather.json").read_text())["clothing"] == first


def test_manual_location_is_geocoded_and_persisted(monkeypatch, tmp_path):
    monkeypatch.setattr(weather, "LOCATION_STATE_FILE", tmp_path / "location.json")
    monkeypatch.setattr(weather, "_get_json", lambda url, params: {"results": [{
        "name": "Abuja", "country": "Nigeria", "latitude": 9.0765, "longitude": 7.3986,
    }]})
    result = weather.set_manual_location("Abuja")
    assert result["ok"] is True
    assert result["mode"] == "manual"
    assert result["name"] == "Abuja"
    assert weather.location_state()["latitude"] == 9.0765


def test_auto_location_uses_coordinates_and_reverse_geocoding(monkeypatch, tmp_path):
    monkeypatch.setattr(weather, "LOCATION_STATE_FILE", tmp_path / "location.json")
    calls = []

    def fake_get_json(url, params, **kwargs):
        calls.append((url, params, kwargs))
        assert "nominatim" in url
        return {"address": {"city": "Lagos", "country": "Nigeria"}}

    monkeypatch.setattr(weather, "_get_json", fake_get_json)
    result = weather.set_auto_location(6.5244, 3.3792)
    assert result["ok"] is True
    assert result["mode"] == "auto"
    assert result["name"] == "Lagos"
    assert result["latitude"] == 6.524
    assert calls


def test_auto_location_still_works_when_reverse_geocoding_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(weather, "LOCATION_STATE_FILE", tmp_path / "location.json")

    def fake_get_json(url, params):
        raise RuntimeError("reverse geocoder unavailable")

    monkeypatch.setattr(weather, "_get_json", fake_get_json)
    result = weather.set_auto_location(6.5244, 3.3792)
    assert result["ok"] is True
    assert result["mode"] == "auto"
    assert result["name"] == "Detected location"
    assert result["source"] == "browser geolocation"


def test_saved_location_coordinates_are_used_without_forward_geocoding(monkeypatch, tmp_path):
    monkeypatch.setattr(weather, "LOCATION_STATE_FILE", tmp_path / "location.json")
    weather._location_state_save({
        "mode": "auto", "name": "Lagos", "country": "Nigeria",
        "latitude": 6.5244, "longitude": 3.3792, "source": "browser geolocation",
    })

    def fake_forecast(lat, lon):
        assert lat == 6.5244 and lon == 3.3792
        return {"timezone": "Africa/Lagos", "current": {}, "daily": {"time": []}}

    monkeypatch.setattr(weather, "_forecast", fake_forecast)
    monkeypatch.setattr(weather, "_location", lambda name: (_ for _ in ()).throw(AssertionError("should not forward-geocode saved coordinates")))
    result = weather.get_weather()
    assert result["ok"] is True
    assert result["location"]["mode"] == "auto"
