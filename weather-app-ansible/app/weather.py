"""Weatherly: validated postal lookup, fixed six-hour cache, durable audit trail."""
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg
import pycountry
import redis
import requests
from flask import Flask, jsonify, request

CACHE_SECONDS = 21600
LOG = logging.getLogger(__name__)


class WeatherError(Exception):
    def __init__(self, message, status=503):
        self.message, self.status = message, status


def normalize(country, postal):
    country = (country or "").strip().upper()
    postal = re.sub(r"\s+", "", (postal or "").strip().upper())
    if not pycountry.countries.get(alpha_2=country):
        raise WeatherError("Choose a valid country.", 400)
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,11}", postal):
        raise WeatherError("Enter a valid PIN or postal code (1–12 letters, numbers or hyphens).", 400)
    return country, postal


class OpenWeather:
    def __init__(self, key):
        self.key = key

    def get(self, path, **params):
        if not self.key:
            raise WeatherError("Weather lookups will be available once the API key is configured.")
        try:
            response = requests.get(
                "https://api.openweathermap.org/" + path,
                params={**params, "appid": self.key}, timeout=(3, 8),
            )
            if response.status_code == 404:
                raise WeatherError("We couldn't find that postal code in this country. Please check and try again.", 404)
            if response.status_code in (401, 403):
                raise WeatherError("The weather service is not configured correctly. Please try again later.")
            if response.status_code == 429:
                raise WeatherError("The weather provider is busy. Please try again shortly.")
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError):
            # Never log request URLs: they contain appid.
            raise WeatherError("The weather provider is temporarily unavailable. Please try again.") from None

    def fetch(self, country, postal):
        geo = self.get("geo/1.0/zip", zip=f"{postal},{country}")
        try:
            data = self.get("data/2.5/weather", lat=geo["lat"], lon=geo["lon"], units="metric")
            condition = data["weather"][0]
            return {
                "country": country, "postal_code": postal,
                "place": geo.get("name") or data.get("name") or postal,
                "temperature": data["main"]["temp"],
                "feels_like": data["main"]["feels_like"],
                "humidity": data["main"]["humidity"],
                "wind_kmh": round(data["wind"]["speed"] * 3.6, 1),
                "visibility_km": round(data["visibility"] / 1000, 1) if "visibility" in data else None,
                "description": condition["description"], "condition_id": condition["id"],
                "is_day": condition.get("icon", "01d").endswith("d"),
                "observed_at": data["dt"], "fetched_at": int(time.time()),
            }
        except (KeyError, TypeError, IndexError, ValueError):
            raise WeatherError("The weather provider returned incomplete data. Please try again.") from None


class AuditStore:
    def __init__(self, config):
        self.config = config

    def connect(self):
        return psycopg.connect(**self.config, connect_timeout=3, options="-c statement_timeout=3000")

    def healthy(self):
        with self.connect() as connection:
            connection.execute("SELECT 1")

    def record(self, payload, source):
        with self.connect() as connection:
            if source == "provider":
                connection.execute(
                    "INSERT INTO weather_snapshots (country, postal_code, payload, fetched_at) "
                    "VALUES (%s, %s, %s::jsonb, to_timestamp(%s)) "
                    "ON CONFLICT (country, postal_code) DO UPDATE "
                    "SET payload = EXCLUDED.payload, fetched_at = EXCLUDED.fetched_at",
                    (payload["country"], payload["postal_code"], json.dumps(payload), payload["fetched_at"]),
                )
            connection.execute(
                "INSERT INTO lookup_events (country, postal_code, source) VALUES (%s, %s, %s)",
                (payload["country"], payload["postal_code"], source),
            )


class WeatherService:
    def __init__(self, cache, provider, audit):
        self.cache, self.provider, self.audit = cache, provider, audit

    def lookup(self, country, postal):
        country, postal = normalize(country, postal)
        key = f"weather:v1:{country}:{postal}"
        try:
            raw = self.cache.get(key)
            source = "cache"
            if raw is None:
                # Double-check under a distributed lock to coalesce concurrent misses.
                with self.cache.lock(key + ":lock", timeout=45, blocking_timeout=25):
                    raw = self.cache.get(key)
                    if raw is None:
                        payload = self.provider.fetch(country, postal)
                        raw = json.dumps(payload)
                        self.cache.set(key, raw, ex=CACHE_SECONDS)
                        source = "provider"
            payload = json.loads(raw)
        except redis.exceptions.LockError:
            raise WeatherError("This location is being refreshed. Please try again shortly.") from None
        except redis.exceptions.RedisError:
            # Fail closed during cache outages; do not flood the paid upstream API.
            raise WeatherError("Weather lookups are temporarily unavailable. Please try again shortly.") from None
        try:
            self.audit.record(payload, source)
            audit_saved = True
        except psycopg.Error:
            LOG.warning("Weather lookup succeeded but database audit could not be saved")
            audit_saved = False
        return {**payload, "source": source, "cache_seconds": CACHE_SECONDS,
                "expires_at": payload["fetched_at"] + CACHE_SECONDS,
                "audit_saved": audit_saved}


def create_app(config=None, service=None):
    app = Flask(__name__, static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 2048
    if config is None:
        config = json.loads(Path(os.environ.get("WEATHER_CONFIG", "/etc/weather/config.json")).read_text())
    if service is None:
        cache = redis.Redis(**config["cache"], decode_responses=True,
                            socket_connect_timeout=2, socket_timeout=2)
        service = WeatherService(cache, OpenWeather(config.get("openweather_api_key", "")), AuditStore(config["database"]))

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/api/countries")
    def countries():
        return jsonify(sorted([{"code": c.alpha_2, "name": c.name} for c in pycountry.countries], key=lambda c: c["name"]))

    @app.get("/api/weather")
    def weather():
        result = service.lookup(request.args.get("country"), request.args.get("postal_code"))
        response = jsonify(result)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Weather-Source"] = result["source"]
        return response

    @app.get("/healthz/live")
    def live():
        return jsonify(status="ok")

    @app.get("/healthz/ready")
    def ready():
        checks = {"api_key_configured": bool(config.get("openweather_api_key"))}
        for name, check in (("cache", service.cache.ping), ("database", service.audit.healthy)):
            try:
                check()
                checks[name] = True
            except (redis.exceptions.RedisError, psycopg.Error):
                checks[name] = False
        return jsonify(checks), 200 if all(checks.values()) else 503

    @app.errorhandler(WeatherError)
    def weather_error(error):
        return jsonify(error=error.message), error.status

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    return app
