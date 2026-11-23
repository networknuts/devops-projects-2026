import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import fakeredis
import psycopg
import pytest
import redis
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from weather import CACHE_SECONDS, OpenWeather, WeatherError, WeatherService, create_app, normalize


@pytest.fixture
def service():
    cache = fakeredis.FakeRedis(decode_responses=True)
    provider = Mock()
    provider.fetch.side_effect = lambda country, postal: {
        "country": country, "postal_code": postal, "place": "Bengaluru",
        "temperature": 26, "feels_like": 28, "humidity": 64,
        "wind_kmh": 12, "visibility_km": 10, "description": "partly cloudy",
        "condition_id": 802, "is_day": True,
        "fetched_at": int(time.time()), "observed_at": int(time.time()) - 100,
    }
    return WeatherService(cache, provider, Mock())


def test_repeated_lookup_reuses_data_without_extending_expiry(service):
    first = service.lookup("in", "560001")
    assert first["source"] == "provider"
    assert 21595 <= service.cache.ttl("weather:v1:IN:560001") <= CACHE_SECONDS
    service.cache.expire("weather:v1:IN:560001", 100)
    second = service.lookup(" IN ", " 560001 ")
    assert second["source"] == "cache"
    assert first["fetched_at"] == second["fetched_at"]
    assert first["expires_at"] == second["expires_at"]
    assert service.cache.ttl("weather:v1:IN:560001") <= 100
    assert service.provider.fetch.call_count == 1
    assert service.audit.record.call_count == 2


def test_different_countries_do_not_share_cache(service):
    service.lookup("US", "10001")
    service.lookup("IN", "10001")
    assert service.provider.fetch.call_count == 2


def test_expired_entry_is_fetched_again(service):
    service.lookup("IN", "560001")
    service.cache.pexpire("weather:v1:IN:560001", 1)
    time.sleep(.01)
    assert service.lookup("IN", "560001")["source"] == "provider"
    assert service.provider.fetch.call_count == 2


def test_concurrent_requests_share_one_provider_fetch(service):
    original = service.provider.fetch.side_effect
    def delayed(country, postal):
        time.sleep(.08)
        return original(country, postal)
    service.provider.fetch.side_effect = delayed
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: service.lookup("IN", "560001"), range(6)))
    assert service.provider.fetch.call_count == 1
    assert sum(r["source"] == "provider" for r in results) == 1


@pytest.mark.parametrize("country,postal", [("ZZ", "12345"), ("IN", ""), ("IN", "<script>"), ("USA", "12345"), ("US", "1" * 13)])
def test_invalid_input_never_reaches_provider(service, country, postal):
    with pytest.raises(WeatherError) as error:
        service.lookup(country, postal)
    assert error.value.status == 400
    service.provider.fetch.assert_not_called()


def test_postal_codes_keep_leading_zeroes_and_normalize_spaces():
    assert normalize("us", "02108") == ("US", "02108")
    assert normalize("gb", "sw1a 1aa") == ("GB", "SW1A1AA")


def test_upstream_failures_are_not_cached(service):
    service.provider.fetch.side_effect = WeatherError("Not found", 404)
    with pytest.raises(WeatherError):
        service.lookup("IN", "560001")
    assert service.cache.get("weather:v1:IN:560001") is None


def test_cache_failure_does_not_call_provider(service):
    service.cache = Mock()
    service.cache.get.side_effect = redis.ConnectionError()
    with pytest.raises(WeatherError):
        service.lookup("IN", "560001")
    service.provider.fetch.assert_not_called()


def test_database_failure_preserves_weather(service):
    service.audit.record.side_effect = psycopg.OperationalError()
    result = service.lookup("IN", "560001")
    assert result["temperature"] == 26
    assert result["audit_saved"] is False


@pytest.mark.parametrize("status,expected", [(404, 404), (401, 503), (429, 503)])
def test_provider_errors_hide_api_key(monkeypatch, status, expected):
    response = Mock(status_code=status)
    monkeypatch.setattr(requests, "get", Mock(return_value=response))
    with pytest.raises(WeatherError) as error:
        OpenWeather("secret-key").fetch("IN", "560001")
    assert error.value.status == expected
    assert "secret-key" not in error.value.message


def test_provider_uses_postal_geocoder_then_coordinates(monkeypatch):
    geo = Mock(status_code=200)
    geo.json.return_value = {"lat": 12.97, "lon": 77.59, "name": "Bengaluru"}
    weather = Mock(status_code=200)
    weather.json.return_value = {"main": {"temp": 26, "feels_like": 28, "humidity": 64},
        "wind": {"speed": 5}, "weather": [{"id": 802, "description": "scattered clouds", "icon": "03d"}], "dt": 1700000000}
    get = Mock(side_effect=[geo, weather])
    monkeypatch.setattr(requests, "get", get)
    result = OpenWeather("key").fetch("IN", "560001")
    assert get.call_args_list[0].kwargs["params"]["zip"] == "560001,IN"
    assert get.call_args_list[1].kwargs["params"]["lat"] == 12.97
    assert result["wind_kmh"] == 18
    assert result["visibility_km"] is None


def test_http_contract_and_missing_key_readiness(service):
    app = create_app({"openweather_api_key": ""}, service)
    client = app.test_client()
    assert client.get("/").status_code == 200
    assert client.get("/healthz/live").status_code == 200
    assert client.get("/healthz/ready").status_code == 503
    assert client.get("/api/weather?country=ZZ&postal_code=123").status_code == 400
    first = client.get("/api/weather?country=IN&postal_code=560001")
    second = client.get("/api/weather?country=IN&postal_code=560001")
    assert first.headers["X-Weather-Source"] == "provider"
    assert second.headers["X-Weather-Source"] == "cache"
    assert second.headers["Cache-Control"] == "no-store"
    assert len(client.get("/api/countries").json) > 200
