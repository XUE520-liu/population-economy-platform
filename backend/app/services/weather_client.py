# -*- coding: utf-8 -*-
"""和风天气（QWeather）客户端服务。

路由层（routers/weather.py、routers/geo.py）只负责参数校验与响应封装，
JWT 签名、请求合并、图标分类与缓存都收敛在这里，避免路由之间互相 import
实现细节。
"""
import asyncio
import json
import logging
import time
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from app.config import (
    QWEATHER_API_HOST,
    QWEATHER_ISS,
    QWEATHER_KID,
    QWEATHER_PRIVATE_KEY_PATH,
    QWEATHER_SUB,
)
from app.services.cache import TTLCache

logger = logging.getLogger(__name__)

# 15 分钟缓存，坐标粒度约 1km
_cache = TTLCache(ttl=900)

# --------------------------------------------------------------------------- #
# QWeather icon-code -> category mapping (for frontend animated icons)
# --------------------------------------------------------------------------- #
_ICON_CATEGORIES: dict[str, str] = {
    # Sunny
    "100": "sunny", "150": "sunny",
    # Cloudy / few clouds
    "101": "cloudy", "151": "cloudy",
    "102": "cloudy", "152": "cloudy",
    "103": "cloudy", "153": "cloudy",
    # Overcast
    "104": "overcast", "154": "overcast",
    # Rain
    "300": "rain", "350": "rain",
    "301": "rain", "351": "rain",
    "305": "rain", "309": "rain",
    "306": "rain", "307": "rain",
    "308": "rain", "310": "rain",
    "311": "rain", "312": "rain",
    "313": "rain",
    # Thunderstorm
    "302": "thunder", "352": "thunder",
    "303": "thunder", "353": "thunder",
    "304": "thunder", "354": "thunder",
    # Snow
    "400": "snow", "456": "snow",
    "401": "snow", "457": "snow",
    "402": "snow", "458": "snow",
    "403": "snow", "459": "snow",
    "404": "snow", "460": "snow",
    "405": "snow", "461": "snow",
    "406": "snow", "462": "snow",
    "407": "snow", "463": "snow",
    "408": "snow", "409": "snow", "410": "snow",
    "454": "snow",
    # Fog
    "500": "fog", "510": "fog",
    "501": "fog", "511": "fog",
    "502": "fog", "512": "fog",
    # Haze / dust
    "503": "haze", "513": "haze",
    "504": "haze", "514": "haze",
    "507": "haze", "508": "haze",
    "509": "haze", "515": "haze",
}


def is_configured() -> bool:
    """和风天气是否已配置（ISS 开发者 ID + SUB 项目 ID）。"""
    return bool(QWEATHER_ISS and QWEATHER_SUB)


def _map_icon_category(icon_code: str) -> str:
    """Map a QWeather icon code to a frontend icon category."""
    return _ICON_CATEGORIES.get(str(icon_code), "unknown")


# --------------------------------------------------------------------------- #
# JWT generation — manually build JWT without `typ` (QWeather reserved field)
# --------------------------------------------------------------------------- #
def _load_private_key():
    """Load Ed25519 private key from PEM file and return a signing key object."""
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    key_path = Path(QWEATHER_PRIVATE_KEY_PATH)
    if not key_path.exists():
        raise FileNotFoundError(f"QWeather private key not found: {key_path}")
    return load_pem_private_key(key_path.read_bytes(), password=None)


def _b64url(data: bytes) -> str:
    """Base64URL-encode bytes without padding."""
    import base64

    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _generate_jwt() -> str:
    """Generate a QWeather JWT signed with Ed25519 (EdDSA), no `typ` field."""
    if not is_configured():
        raise ValueError(
            "QWeather not configured: set QWEATHER_ISS (developer ID) and "
            "QWEATHER_SUB (project ID) in .env"
        )
    private_key = _load_private_key()
    now = int(time.time())
    header = {"alg": "EdDSA", "kid": QWEATHER_KID}
    payload = {
        "iss": QWEATHER_ISS,
        "sub": QWEATHER_SUB,
        "iat": now - 30,
        "exp": now + 900,
    }
    header_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = _b64url(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{header_b64}.{payload_b64}".encode()
    signature = private_key.sign(signing_input)
    sig_b64 = _b64url(signature)
    return f"{header_b64}.{payload_b64}.{sig_b64}"


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_generate_jwt()}"}


# --------------------------------------------------------------------------- #
# QWeather API helpers
# --------------------------------------------------------------------------- #
async def _qweather_get(client: httpx.AsyncClient, url: str, **params) -> dict | None:
    """GET a QWeather v7 endpoint (query-param style). Returns parsed JSON or None."""
    try:
        resp = await client.get(url, params=params)
        if resp.status_code != 200:
            logger.warning("QWeather %s returned HTTP %s", url, resp.status_code)
            return None
        data = resp.json()
        if data.get("code") != "200":
            logger.info("QWeather %s returned code %s", url, data.get("code"))
            return None
        return data
    except Exception as exc:
        logger.warning("QWeather request failed for %s: %s", url, exc)
        return None


async def _qweather_get_path(client: httpx.AsyncClient, url: str) -> dict | None:
    """GET a QWeather v1+ endpoint (path-param style, e.g. airquality/v1)."""
    try:
        resp = await client.get(url)
        if resp.status_code != 200:
            logger.warning("QWeather %s returned HTTP %s", url, resp.status_code)
            return None
        return resp.json()
    except Exception as exc:
        logger.warning("QWeather request failed for %s: %s", url, exc)
        return None


# --------------------------------------------------------------------------- #
# Core weather fetch logic (reusable by other routers, e.g. geo.py)
# --------------------------------------------------------------------------- #
async def fetch_weather_all(lat: float, lon: float) -> dict[str, Any]:
    """Fetch combined weather data for a coordinate. Caller must check ``is_configured()``.

    Returns a dict with keys: location, now, forecast, warning, indices, air, astronomy.
    """
    # --- cache lookup --------------------------------------------------------
    cache_key = f"{round(lat, 2)},{round(lon, 2)}"
    cached = _cache.get(cache_key)
    if cached:
        return cached

    # --- prepare request parameters -----------------------------------------
    location = f"{lon},{lat}"          # QWeather uses lng,lat
    today = date.today().strftime("%Y%m%d")
    headers = _auth_headers()
    lat_s = f"{lat:.2f}"
    lon_s = f"{lon:.2f}"

    result: dict[str, Any] = {}

    # --- fire all API calls in parallel -------------------------------------
    # Skip GeoAPI (always returns 403 with current plan) to save a request
    async with httpx.AsyncClient(timeout=15, headers=headers) as client:
        api_base = f"https://{QWEATHER_API_HOST}"

        now_task = _qweather_get(client, f"{api_base}/v7/weather/now", location=location)
        fc_task = _qweather_get(client, f"{api_base}/v7/weather/3d", location=location)
        warn_task = _qweather_get_path(client, f"{api_base}/weatheralert/v1/current/{lat_s}/{lon_s}")
        idx_task = _qweather_get(client, f"{api_base}/v7/indices/1d", location=location, type="0")
        air_task = _qweather_get_path(client, f"{api_base}/airquality/v1/current/{lat_s}/{lon_s}")
        sun_task = _qweather_get(client, f"{api_base}/v7/astronomy/sun", location=location, date=today)
        moon_task = _qweather_get(client, f"{api_base}/v7/astronomy/moon", location=location, date=today)

        now_data, fc_data, warn_data, idx_data, air_data, sun_data, moon_data = \
            await asyncio.gather(
                now_task, fc_task, warn_task,
                idx_task, air_task, sun_task, moon_task,
            )

    # --- GeoAPI skipped (returns 403), location set by caller ---
    result["location"] = {"name": f"{lat:.2f}, {lon:.2f}"}

    # --- current weather -----------------------------------------------------
    if now_data and now_data.get("now"):
        now = now_data["now"]
        now["iconCategory"] = _map_icon_category(now.get("icon", ""))
        result["now"] = now
    else:
        result["now"] = None

    # --- 3-day forecast ------------------------------------------------------
    if fc_data and fc_data.get("daily"):
        daily = fc_data["daily"]
        for d in daily:
            d["iconDayCategory"] = _map_icon_category(d.get("iconDay", ""))
            d["iconNightCategory"] = _map_icon_category(d.get("iconNight", ""))
        result["forecast"] = daily
    else:
        result["forecast"] = []

    # --- warnings (new v1 API: alerts[] array) -------------------------------
    if warn_data and warn_data.get("alerts"):
        result["warning"] = warn_data["alerts"]
    else:
        result["warning"] = []

    # --- life indices --------------------------------------------------------
    if idx_data and idx_data.get("daily"):
        result["indices"] = idx_data["daily"]
    else:
        result["indices"] = []

    # --- air quality (new v1 API: indexes[] array) ---------------------------
    if air_data and air_data.get("indexes"):
        indexes = air_data["indexes"]
        aqi_info = None
        for idx in indexes:
            if idx.get("aqi") is not None:
                aqi_info = idx
                break
        if aqi_info:
            result["air"] = {
                "aqi": aqi_info.get("aqi"),
                "aqiDisplay": aqi_info.get("aqiDisplay"),
                "category": aqi_info.get("category"),
                "level": aqi_info.get("level"),
                "primaryPollutant": (aqi_info.get("primaryPollutant") or {}).get("name", ""),
            }
        else:
            result["air"] = None
    else:
        result["air"] = None

    # --- astronomy (sun/moon data is at top level of response) ----------------
    astronomy: dict[str, Any] = {}
    if sun_data and sun_data.get("sunrise"):
        astronomy["sun"] = {
            "sunrise": sun_data.get("sunrise"),
            "sunset": sun_data.get("sunset"),
        }
    if moon_data:
        moon_phase = moon_data.get("moonPhase")
        phase_name = ""
        if isinstance(moon_phase, list) and moon_phase:
            phase_name = moon_phase[0].get("name", "")
        elif isinstance(moon_phase, str):
            phase_name = moon_phase
        if phase_name:
            astronomy["moon"] = {
                "moonrise": moon_data.get("moonrise", ""),
                "moonset": moon_data.get("moonset", ""),
                "moonPhase": phase_name,
            }
    result["astronomy"] = astronomy

    # --- cache & return ------------------------------------------------------
    _cache.set(cache_key, result)
    return result
