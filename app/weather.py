import json
import urllib.parse
import urllib.request

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# WMO weather codes (subset) -> plain-English description.
WEATHER_CODES = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "heavy showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "severe thunderstorm",
}


class WeatherError(Exception):
    pass


def _get_json(url: str, params: dict) -> dict:
    full_url = f"{url}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(full_url, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        raise WeatherError(f"Couldn't reach the weather service: {e}") from e


def get_weather(lat: float, lon: float) -> dict:
    data = _get_json(FORECAST_URL, {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "auto",
        "temperature_unit": "celsius",
    })
    current = data.get("current", {})
    daily = data.get("daily", {})
    code = current.get("weather_code", 0)
    return {
        "temp_c": current.get("temperature_2m"),
        "condition": WEATHER_CODES.get(code, "unknown"),
        "high_c": (daily.get("temperature_2m_max") or [None])[0],
        "low_c": (daily.get("temperature_2m_min") or [None])[0],
        "precip_chance": (daily.get("precipitation_probability_max") or [None])[0],
    }
