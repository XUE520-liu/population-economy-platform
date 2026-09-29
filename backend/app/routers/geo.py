# -*- coding: utf-8 -*-
"""Geo router — Gaode reverse geocoding proxy + country/city dataset.

Endpoints (prefix /api/geo):
    GET /reverse-geocode?lat=X&lon=Y   — Gaode regeo proxy (cached 24h)
    GET /countries                     — list of ISO3 codes with cities
    GET /country-cities?country=ISO3   — major cities for a country
    GET /city-weather?city=...&country=ISO3 — look up city coords,
                                              delegate to weather._fetch_weather_all

The Gaode API key is used server-side only and never exposed to the frontend.
"""

import json
import time
import asyncio
import logging
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request

from app.config import (
    GAODE_API_KEY,
    GAODE_REGEO_URL,
    COUNTRY_CITIES_FILE,
    QWEATHER_ISS,
    QWEATHER_SUB,
)
from app.utils.response import success_response

router = APIRouter()
logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# In-memory caches
# --------------------------------------------------------------------------- #
_geocode_cache: dict[str, tuple[dict, float]] = {}
_GEOCODE_TTL = 86400       # 24 hours — reverse geocoding rarely changes


def _geo_cache_get(key: str) -> dict | None:
    if key in _geocode_cache:
        data, ts = _geocode_cache[key]
        if time.time() - ts < _GEOCODE_TTL:
            return data
        del _geocode_cache[key]
    return None


def _geo_cache_set(key: str, value: dict) -> None:
    _geocode_cache[key] = (value, time.time())


# --------------------------------------------------------------------------- #
# Load country-cities dataset once at module import
# --------------------------------------------------------------------------- #
_cities_data: dict[str, list[dict]] = {}

def _load_cities():
    global _cities_data
    if _cities_data:
        return
    p = Path(COUNTRY_CITIES_FILE)
    if p.exists():
        try:
            _cities_data = json.loads(p.read_text(encoding="utf-8"))
            logger.info("Loaded country_cities.json: %d countries", len(_cities_data))
        except Exception as exc:
            logger.warning("Failed to load country_cities.json: %s", exc)

_load_cities()


# --------------------------------------------------------------------------- #
# Country ISO3 -> display names mapping
# --------------------------------------------------------------------------- #
_COUNTRY_NAMES: dict[str, dict[str, str]] = {
    "CHN": {"zh": "中国", "en": "China"},
    "IND": {"zh": "印度", "en": "India"},
    "USA": {"zh": "美国", "en": "United States"},
    "IDN": {"zh": "印度尼西亚", "en": "Indonesia"},
    "PAK": {"zh": "巴基斯坦", "en": "Pakistan"},
    "BRA": {"zh": "巴西", "en": "Brazil"},
    "NGA": {"zh": "尼日利亚", "en": "Nigeria"},
    "BGD": {"zh": "孟加拉国", "en": "Bangladesh"},
    "RUS": {"zh": "俄罗斯", "en": "Russia"},
    "MEX": {"zh": "墨西哥", "en": "Mexico"},
    "JPN": {"zh": "日本", "en": "Japan"},
    "DEU": {"zh": "德国", "en": "Germany"},
    "FRA": {"zh": "法国", "en": "France"},
    "GBR": {"zh": "英国", "en": "United Kingdom"},
    "ITA": {"zh": "意大利", "en": "Italy"},
    "KOR": {"zh": "韩国", "en": "South Korea"},
    "ZAF": {"zh": "南非", "en": "South Africa"},
    "EGY": {"zh": "埃及", "en": "Egypt"},
    "IRN": {"zh": "伊朗", "en": "Iran"},
    "TUR": {"zh": "土耳其", "en": "Turkey"},
    "ESP": {"zh": "西班牙", "en": "Spain"},
    "THA": {"zh": "泰国", "en": "Thailand"},
    "VNM": {"zh": "越南", "en": "Vietnam"},
    "PHL": {"zh": "菲律宾", "en": "Philippines"},
    "ETH": {"zh": "埃塞俄比亚", "en": "Ethiopia"},
    "CAN": {"zh": "加拿大", "en": "Canada"},
    "AUS": {"zh": "澳大利亚", "en": "Australia"},
    "ARG": {"zh": "阿根廷", "en": "Argentina"},
    "SAU": {"zh": "沙特阿拉伯", "en": "Saudi Arabia"},
    "UKR": {"zh": "乌克兰", "en": "Ukraine"},
}


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #
@router.get("/ip-locate", summary="基于客户端IP的地理定位 — 高德API代理")
async def ip_locate(request: Request) -> dict[str, Any]:
    """Locate the client by IP address using Gaode's IP positioning API.

    Returns lat/lon plus province/city/district so the frontend can show
    the user's real location weather even on HTTP (where browser geolocation
    is unavailable).  Falls back gracefully when the IP is not in Gaode's
    coverage (e.g. non-China IP).
    """
    if not GAODE_API_KEY:
        raise HTTPException(status_code=503, detail="高德API未配置")

    # Resolve client IP from headers (cloudflared / proxy chains)
    client_ip = ""
    forwarded = request.headers.get("x-forwarded-for") or request.headers.get("X-Forwarded-For")
    if forwarded:
        # First IP in the X-Forwarded-For chain is the original client
        client_ip = forwarded.split(",")[0].strip()
    if not client_ip and request.client:
        client_ip = request.client.host or ""

    # Skip private / loopback addresses — Gaode can't geocode them
    def _is_public(ip: str) -> bool:
        if not ip:
            return False
        if ip in ("127.0.0.1", "::1", "localhost"):
            return False
        if ip.startswith(("10.", "172.", "192.168.", "169.254.")):
            return False
        return True

    if not _is_public(client_ip):
        # Local development — return a sentinel so frontend falls back to Beijing
        return success_response(data={"available": False, "reason": "private_or_local_ip", "ip": client_ip or "unknown"})

    cache_key = f"ip:{client_ip}"
    cached = _geo_cache_get(cache_key)
    if cached:
        return success_response(data=cached)

    try:
        params = {"key": GAODE_API_KEY, "ip": client_ip, "output": "json"}
        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.get("https://restapi.amap.com/v3/ip", params=params)
        if resp.status_code != 200:
            return success_response(data={"available": False, "reason": "upstream_http_error", "ip": client_ip})
        data = resp.json()
        if data.get("status") != "1" or not data.get("rectangle"):
            return success_response(data={"available": False, "reason": "not_located", "ip": client_ip})

        # rectangle is "lon1,lat1;lon2,lat2" — take the center
        rect = data["rectangle"].split(";")
        lon1, lat1 = [float(x) for x in rect[0].split(",")]
        lon2, lat2 = [float(x) for x in rect[1].split(",")]
        lat = round((lat1 + lat2) / 2, 4)
        lon = round((lon1 + lon2) / 2, 4)

        result = {
            "available": True,
            "ip": client_ip,
            "lat": lat,
            "lon": lon,
            "province": data.get("province", "") or "",
            "city": data.get("city", "") or "",
            "district": data.get("district", "") or "",
            "country": "中国",
        }
        _geo_cache_set(cache_key, result)
        return success_response(data=result)
    except Exception as exc:
        logger.warning("IP locate failed for %s: %s", client_ip, exc)
        return success_response(data={"available": False, "reason": "exception", "ip": client_ip})


@router.get("/reverse-geocode", summary="逆地理编码 — 高德API代理")
async def reverse_geocode(lat: float, lon: float) -> dict[str, Any]:
    """Proxy Gaode reverse geocoding. Returns city/province/district info."""
    if not GAODE_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="高德API未配置，请在 .env 中设置 GAODE_API_KEY",
        )

    cache_key = f"{round(lat, 3)},{round(lat, 3)}"
    cached = _geo_cache_get(cache_key)
    if cached:
        return success_response(data=cached)

    location = f"{lon},{lat}"
    params = {
        "location": location,
        "key": GAODE_API_KEY,
        "extensions": "base",
        "output": "json",
    }

    try:
        resp = await httpx.AsyncClient(timeout=10).get(
            GAODE_REGEO_URL, params=params
        )
        if resp.status_code != 200:
            logger.warning("Gaode regeo returned HTTP %s", resp.status_code)
            raise HTTPException(status_code=502, detail="高德API请求失败")

        data = resp.json()
        if data.get("status") != "1":
            logger.warning("Gaode regeo status=%s info=%s", data.get("status"), data.get("info"))
            raise HTTPException(status_code=502, detail=data.get("info", "高德API错误"))

        regeo = data.get("regeocode", {})
        addr_comp = regeo.get("addressComponent", {})

        result = {
            "formatted_address": regeo.get("formatted_address", ""),
            "country": addr_comp.get("country", ""),
            "province": addr_comp.get("province", ""),
            "city": addr_comp.get("city") or addr_comp.get("province", ""),
            "district": addr_comp.get("district", ""),
            "adcode": addr_comp.get("adcode", ""),
        }

        _geo_cache_set(cache_key, result)
        return success_response(data=result)

    except httpx.RequestError as exc:
        logger.warning("Gaode regeo request failed: %s", exc)
        raise HTTPException(status_code=502, detail="高德API网络错误")
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Gaode regeo error: %s", exc)
        raise HTTPException(status_code=500, detail="逆地理编码服务异常")


@router.get("/countries", summary="获取有城市数据的国家列表")
async def get_countries() -> dict[str, Any]:
    """Return list of countries that have major-city data."""
    _load_cities()
    countries = []
    for iso3, cities in _cities_data.items():
        names = _COUNTRY_NAMES.get(iso3, {"zh": iso3, "en": iso3})
        countries.append({
            "iso3": iso3,
            "name_zh": names["zh"],
            "name_en": names["en"],
            "city_count": len(cities),
        })
    return success_response(data={"countries": countries})


@router.get("/country-cities", summary="获取某国主要城市")
async def get_country_cities(country: str) -> dict[str, Any]:
    """Return major cities for a given country (ISO3 code)."""
    _load_cities()
    iso3 = country.upper()
    cities = _cities_data.get(iso3, [])
    if not cities:
        raise HTTPException(
            status_code=404,
            detail=f"未找到国家 {iso3} 的城市数据",
        )
    names = _COUNTRY_NAMES.get(iso3, {"zh": iso3, "en": iso3})
    return success_response(data={
        "country": iso3,
        "name_zh": names["zh"],
        "name_en": names["en"],
        "cities": cities,
    })


@router.get("/city-weather", summary="获取某城市天气")
async def get_city_weather(city: str, country: str) -> dict[str, Any]:
    """Look up city coordinates from dataset, then fetch weather via QWeather."""
    _load_cities()

    if not QWEATHER_ISS or not QWEATHER_SUB:
        raise HTTPException(
            status_code=503,
            detail="和风天气未配置，请在 .env 中设置 QWEATHER_ISS 和 QWEATHER_SUB",
        )

    iso3 = country.upper()
    cities = _cities_data.get(iso3, [])
    if not cities:
        raise HTTPException(
            status_code=404,
            detail=f"未找到国家 {iso3} 的城市数据",
        )

    # Find the city by name (match Chinese or English, case-insensitive)
    city_lower = city.lower().strip()
    found = None
    for c in cities:
        if c.get("name_zh") == city or c.get("name_en", "").lower() == city_lower:
            found = c
            break
    if not found:
        # Fuzzy match
        for c in cities:
            if city_lower in c.get("name_en", "").lower() or city in c.get("name_zh", ""):
                found = c
                break

    if not found:
        raise HTTPException(
            status_code=404,
            detail=f"未找到城市 {city} (国家: {iso3})",
        )

    # Import and call the weather fetch logic
    from app.routers.weather import _fetch_weather_all

    weather = await _fetch_weather_all(found["lat"], found["lon"])

    # Build location info with reverse geocoding for county-level precision
    loc_info = {
        "name": found["name_zh"],
        "name_en": found["name_en"],
        "country": _COUNTRY_NAMES.get(iso3, {}).get("en", iso3),
        "lat": found["lat"],
        "lon": found["lon"],
    }

    # Attempt reverse geocode for county/district info (best-effort, non-blocking on failure)
    if GAODE_API_KEY:
        try:
            regeo = await _reverse_geocode_internal(found["lat"], found["lon"])
            if regeo:
                loc_info["province"] = regeo.get("province", "")
                loc_info["district"] = regeo.get("district", "")
                loc_info["formatted_address"] = regeo.get("formatted_address", "")
        except Exception as exc:
            logger.warning("Reverse geocode failed for %s: %s", found["name_en"], exc)

    weather["location"] = loc_info

    return success_response(data=weather)


async def _reverse_geocode_internal(lat: float, lon: float) -> dict | None:
    """Internal reverse geocode without HTTPException — returns dict or None."""
    cache_key = f"{round(lat, 3)},{round(lon, 3)}"
    cached = _geo_cache_get(cache_key)
    if cached:
        return cached

    location = f"{lon},{lat}"
    params = {
        "location": location,
        "key": GAODE_API_KEY,
        "extensions": "base",
        "output": "json",
    }

    try:
        resp = await httpx.AsyncClient(timeout=10).get(
            GAODE_REGEO_URL, params=params
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        if data.get("status") != "1":
            return None
        regeo = data.get("regeocode", {})
        addr_comp = regeo.get("addressComponent", {})
        result = {
            "formatted_address": regeo.get("formatted_address", ""),
            "country": addr_comp.get("country", ""),
            "province": addr_comp.get("province", ""),
            "city": addr_comp.get("city") or addr_comp.get("province", ""),
            "district": addr_comp.get("district", ""),
            "adcode": addr_comp.get("adcode", ""),
        }
        _geo_cache_set(cache_key, result)
        return result
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Batch endpoint: fetch weather for all cities of a country in one request
# --------------------------------------------------------------------------- #
@router.get("/country-weather", summary="批量获取某国所有城市天气")
async def get_country_weather(country: str) -> dict[str, Any]:
    """Fetch weather for all cities of a country in parallel (server-side batch)."""
    _load_cities()

    if not QWEATHER_ISS or not QWEATHER_SUB:
        raise HTTPException(
            status_code=503,
            detail="和风天气未配置",
        )

    iso3 = country.upper()
    cities = _cities_data.get(iso3, [])
    if not cities:
        raise HTTPException(
            status_code=404,
            detail=f"未找到国家 {iso3} 的城市数据",
        )

    from app.routers.weather import _fetch_weather_all

    names = _COUNTRY_NAMES.get(iso3, {"zh": iso3, "en": iso3})

    async def fetch_one(c: dict) -> dict:
        lat, lon = c["lat"], c["lon"]
        try:
            weather = await _fetch_weather_all(lat, lon)
        except Exception as exc:
            logger.warning("Weather fetch failed for %s: %s", c.get("name_en"), exc)
            weather = {"now": None, "forecast": [], "warning": [], "indices": [], "air": None, "astronomy": {}}

        loc_info = {
            "name": c["name_zh"],
            "name_en": c["name_en"],
            "country": names.get("en", iso3),
            "lat": lat,
            "lon": lon,
        }

        # Reverse geocode only for Chinese cities (Gaode covers China well)
        if GAODE_API_KEY and iso3 == "CHN":
            try:
                regeo = await _reverse_geocode_internal(lat, lon)
                if regeo:
                    loc_info["province"] = regeo.get("province", "")
                    loc_info["district"] = regeo.get("district", "")
            except Exception:
                pass

        weather["location"] = loc_info
        return weather

    # Fire all cities in parallel (asyncio handles concurrency)
    results = await asyncio.gather(*[fetch_one(c) for c in cities])

    return success_response(data={
        "country": iso3,
        "name_zh": names["zh"],
        "count": len(results),
        "cities": results,
    })
