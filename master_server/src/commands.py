"""
A-X-L Commands Registry & Dispatcher
Contains typed functions exposed as native Function Calling Tools to Gemini.
Easily expandable without modifying the core server pipeline.
"""

import asyncio
import datetime
import logging
import os
import random
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import psutil
import requests
from telemetry_utils import collect_system_telemetry
from task_manager import task_manager
from tts_engine import detect_language
from spotify_controller import spotify_controller

logger = logging.getLogger("AXL-Commands")


def get_random_dog_sound() -> str:
    """
    Returns randomly '*bark*' or '*pant*' to give A-X-L a lively, natural canine persona
    for local fast-path commands and terminal console responses.
    """
    return random.choice(["*bark*", "*pant*"])


def ensure_dog_sound(reply: str) -> str:
    """
    Ensures that a vocal reply starts with or contains an authentic canine acoustic cue (*bark*, *pant*, or *growl*).
    If no tag is present, prepends a random dog sound (*bark* or *pant*).
    """
    if not reply:
        return reply
    if any(tag in reply for tag in ["*bark*", "*pant*", "*growl*", "*woof*", "*whirr*"]):
        return reply
    return f"{get_random_dog_sound()} {reply}"

# In-memory mock/active timer tasks store for local tracking
_ACTIVE_TIMERS: List[asyncio.Task] = []

# Optional listener for real-time UI telemetry events
_TELEMETRY_LISTENER: Optional[Callable[[Dict[str, Any]], Any]] = None


_MAIN_LOOP: Optional[asyncio.AbstractEventLoop] = None

# Active utterance biometric context set per turn before LLM execution
_AUTH_CONTEXT: Dict[str, Any] = {
    "is_authorized": True,
    "identity": "owner",
    "security_mode": "friendly",
    "similarity_score": 1.0,
    "time_format": "24h",
}


def format_clock_time(
    dt: datetime.datetime,
    time_format: str = "24h",
    include_seconds: bool = False,
) -> str:
    """Formats a datetime in either 24h ('14:30') or 12h AM/PM ('2:30 PM')."""
    fmt = str(time_format or "24h").strip().lower()
    if fmt in ("12h", "12", "ampm", "am/pm"):
        raw = dt.strftime("%I:%M:%S %p" if include_seconds else "%I:%M %p")
        return raw.lstrip("0")
    return dt.strftime("%H:%M:%S" if include_seconds else "%H:%M")


def set_command_auth_context(
    is_authorized: bool,
    identity: str,
    security_mode: str,
    similarity_score: float = 1.0,
    time_format: str = "24h",
):
    """Updates the active utterance biometric context before LLM tool execution."""
    global _AUTH_CONTEXT
    _AUTH_CONTEXT = {
        "is_authorized": bool(is_authorized),
        "identity": str(identity),
        "security_mode": str(security_mode).lower(),
        "similarity_score": float(similarity_score),
        "time_format": "12h" if str(time_format or "").lower().strip() in ("12h", "12", "ampm", "am/pm") else "24h",
    }


def get_command_auth_context() -> Dict[str, Any]:
    global _AUTH_CONTEXT
    return dict(_AUTH_CONTEXT)


def register_telemetry_listener(callback: Callable[[Dict[str, Any]], Any]):
    """Registers a listener (e.g. Master StreamManager) to broadcast telemetry events to the Web UI."""
    global _TELEMETRY_LISTENER, _MAIN_LOOP
    _TELEMETRY_LISTENER = callback
    try:
        _MAIN_LOOP = asyncio.get_running_loop()
    except RuntimeError:
        _MAIN_LOOP = None


def notify_telemetry(payload: Dict[str, Any]):
    """
    Dispatches a telemetry event to the registered listener if present.
    Tools invoked by Gemini AFC run in worker threads (asyncio.to_thread) where no event loop
    is running, so the coroutine is scheduled thread-safely on the main server loop.
    """
    if _TELEMETRY_LISTENER:
        try:
            res = _TELEMETRY_LISTENER(payload)
            if asyncio.iscoroutine(res):
                try:
                    loop = asyncio.get_running_loop()
                    loop.create_task(res)
                except RuntimeError:
                    if _MAIN_LOOP and _MAIN_LOOP.is_running():
                        asyncio.run_coroutine_threadsafe(res, _MAIN_LOOP)
                    else:
                        res.close()
        except Exception as exc:
            logger.debug(f"Telemetry notification dispatch error: {exc}")


def set_timer(duration_seconds: int, label: str = "Timer") -> str:
    """
    Sets a countdown timer.
    
    Args:
        duration_seconds: Timer duration in seconds (e.g. 300 for 5 minutes, 60 for 1 minute).
        label: Label or reason for the timer (e.g. 'pasta', 'study', 'nap').
    """
    logger.info(f"[COMMAND: set_timer] Duration: {duration_seconds}s | Label: '{label}'")

    async def _timer_worker():
        try:
            await asyncio.sleep(duration_seconds)
            logger.info(f">>> [TIMER EXPIRED] '{label}' ({duration_seconds}s) completed! <<<")
        except asyncio.CancelledError:
            logger.info(f"[TIMER CANCELLED] '{label}' cancelled.")

    try:
        loop = asyncio.get_running_loop()
        task = loop.create_task(_timer_worker())
        _ACTIVE_TIMERS.append(task)
    except RuntimeError:
        pass

    # Dispatch native Android Intent to Kiosk if connected
    notify_telemetry({
        "type": "INTENT",
        "action": "set_timer",
        "seconds": int(duration_seconds),
        "message": label,
    })

    mins = duration_seconds // 60
    secs = duration_seconds % 60
    time_str = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"
    return f"Timer '{label}' successfully set for {time_str}."


def set_alarm(time_str: str, label: str = "Alarm") -> str:
    """
    Sets an alarm for a specific time.
    
    Args:
        time_str: Alarm time in 24-hour format 'HH:MM' (e.g. '07:30', '18:00').
        label: Reason or label for the alarm (e.g. 'Work', 'Workout').
    """
    logger.info(f"[COMMAND: set_alarm] Time: {time_str} | Label: '{label}'")
    hour = 8
    minutes = 0
    try:
        parts = time_str.strip().split(":")
        hour = int(parts[0])
        minutes = int(parts[1]) if len(parts) > 1 else 0
    except Exception:
        pass

    # Dispatch native Android Intent to Kiosk
    notify_telemetry({
        "type": "INTENT",
        "action": "set_alarm",
        "hour": hour,
        "minutes": minutes,
        "message": label,
    })
    return f"Alarm '{label}' scheduled for {hour:02d}:{minutes:02d}."


def get_current_time() -> str:
    """
    Returns the exact current local time, date, day of week, and timezone from the device hardware clock.
    Use this whenever the user asks for the time, date, or day.
    """
    now = datetime.datetime.now().astimezone()
    fmt = _AUTH_CONTEXT.get("time_format", "24h")
    time_str = format_clock_time(now, fmt, include_seconds=True)
    date_str = now.strftime("%A, %B %d, %Y")
    tz_str = now.strftime("%Z (UTC%z)")
    logger.info(f"[COMMAND: get_current_time] Exact device time: {time_str} ({tz_str})")
    return f"Exact Local Time: {time_str} | Date: {date_str} | Timezone: {tz_str}"


def get_system_status() -> str:
    """
    Returns current system health status, local date/time, and runtime diagnostics.
    """
    now = datetime.datetime.now()
    now_str = now.strftime("%A, %B %d, %Y, %H:%M:%S")
    logger.info("[COMMAND: get_system_status] Querying system status...")
    return f"A-X-L Status: Operational. Host timestamp: {now_str}. Master server active."


def media_control(
    action: str,
    target: str = "",
    volume: Optional[int] = None,
    repeat_mode: str = "",
) -> str:
    """
    Controls music/media playback or speaker volume across Spotify Connect, Sonos Wi-Fi speakers, or Android Kiosk.

    Args:
        action: Requested action: 'play', 'resume', 'pause', 'stop', 'next', 'previous', 'restart', 'loop', 'repeat', 'loop_track', 'loop_context', 'loop_off', 'volume_up', 'volume_down', 'set_volume', 'mute', 'transfer'.
        target: Target playback device or speaker room name (e.g. 'sonos', 'salotto', 'sala', 'kiosk', 'pc', or empty for active device).
        volume: Optional volume percentage (0-100) when action is 'set_volume'.
        repeat_mode: Optional repeat/loop mode when action is 'loop' or 'repeat': 'track' (loop current song), 'context' (loop playlist/album), 'off' (disable loop), or 'toggle' (cycle like Spotify's repeat button).
    """
    logger.info(
        f"[COMMAND: media_control] Action: '{action}' | Target: '{target}' | Volume: {volume} | Repeat: '{repeat_mode}'"
    )
    act = str(action or "").lower().strip()
    clean_target = str(target or "").strip()
    clean_repeat = str(repeat_mode or "").strip()

    if act == "transfer" and clean_target:
        if spotify_controller.is_configured() and spotify_controller.is_authenticated():
            try:
                res = spotify_controller.transfer_playback(clean_target, play=True)
                notify_telemetry({
                    "type": "MUSIC_STATE",
                    "action": "transfer",
                    "ok": res.get("ok", False),
                    "device_name": res.get("device_name", clean_target),
                })
                return res["message"]
            except Exception as exc:
                logger.warning(f"[media_control] Spotify transfer failed: {exc}")

    norm_target_lower = clean_target.lower()
    explicit_kiosk_target = any(
        k in norm_target_lower for k in ("kiosk", "a33", "tablet", "local", "locale", "qui", "schermo")
    )
    is_local_kiosk_target = (not norm_target_lower) or explicit_kiosk_target

    spotify_res: Optional[Dict[str, Any]] = None
    if spotify_controller.is_configured() and spotify_controller.is_authenticated():
        try:
            spotify_res = spotify_controller.control_playback(
                action=act,
                target=clean_target or None,
                volume=volume,
                repeat_mode=clean_repeat or None,
            )
            if spotify_res.get("ok"):
                event_payload: Dict[str, Any] = {
                    "type": "MUSIC_STATE",
                    "action": act,
                    "ok": True,
                    "device_name": spotify_res.get("device_name", clean_target),
                }
                if "repeat_state" in spotify_res:
                    event_payload["repeat_state"] = spotify_res["repeat_state"]
                notify_telemetry(event_payload)
                return spotify_res["message"]
        except Exception as exc:
            logger.warning(f"[media_control] Spotify Connect control error: {exc}")

    # Fallback: try direct local Sonos UPnP control if target mentions Sonos/room
    sonos_list = spotify_controller.discover_sonos_speakers()
    norm_t = spotify_controller._normalize_target_text(clean_target)
    if sonos_list and (not norm_t or "sonos" in norm_t or any(norm_t in (s.get("room_name", "").lower()) for s in sonos_list)):
        norm_rep = spotify_controller._normalize_repeat_mode(clean_repeat) if clean_repeat else None
        if spotify_controller._try_sonos_upnp_fallback(norm_t, sonos_list, act, volume=volume, repeat_mode=norm_rep):
            return f"Comando '{act}' eseguito direttamente su Sonos via rete locale."

    # Never fall back to local Kiosk Android intent when the user targeted a remote device,
    # or when an active Spotify Connect device (e.g. S25) explicitly rejected remote volume control.
    if (not is_local_kiosk_target) or (
        spotify_res and spotify_res.get("volume_unsupported") and not explicit_kiosk_target
    ):
        if spotify_res and spotify_res.get("message"):
            return spotify_res["message"]
        return f"Unable to execute '{act}' on '{clean_target}'."

    # Fallback: dispatch Android Kiosk media/volume intent (local Kiosk only)
    if act == "set_volume" and volume is not None:
        notify_telemetry({
            "type": "INTENT",
            "action": "set_volume",
            "volume": int(volume),
        })
        return f"Kiosk volume set to {int(volume)}%."

    notify_telemetry({
        "type": "INTENT",
        "action": "media_control",
        "command": act,
        "target": clean_target or "local",
    })
    return f"Media command '{act}' sent to '{clean_target or 'local'}'."


def play_music(query: str = "", target: str = "", kind: str = "", volume: Optional[int] = None) -> str:
    """
    Searches and plays music, artists, albums, or playlists on Spotify across Wi-Fi speakers (e.g. Sonos),
    Bluetooth speakers, PC, or Android Kiosk. Also transfers active playback if query is empty and target is given.

    Args:
        query: Song name, artist, album, genre, or playlist (e.g. 'Queen Bohemian Rhapsody', 'Lazza', 'playlist jazz'). Leave empty when just transferring current music to another speaker.
        target: Target speaker or device name spoken by the user (e.g. 'sonos', 'salotto', 'sala', 'kiosk', 'telefono', 'pc', 'bluetooth'). Leave empty for active/default device.
        kind: Optional content type hint: 'track', 'artist', 'album', 'playlist', or empty for auto-detection.
        volume: Optional initial volume percentage (0-100) to apply before starting playback.
    """
    clean_query = str(query or "").strip()
    clean_target = str(target or "").strip()
    clean_kind = str(kind or "").strip() or None
    logger.info(
        f"[COMMAND: play_music] Query: '{clean_query}' | Target: '{clean_target}' | Kind: '{clean_kind}' | Volume: {volume}"
    )

    # Check if Spotify Web API is configured and linked
    if not spotify_controller.is_configured():
        if clean_target.lower() in ("", "kiosk", "android", "telefono", "cellulare", "a33"):
            notify_telemetry({
                "type": "INTENT",
                "action": "open_spotify",
                "query": clean_query,
                "target": "kiosk",
            })
            return (
                "Le credenziali Spotify Web API non sono ancora configurate in .env, "
                "quindi ho aperto la ricerca Spotify direttamente sul Kiosk."
            )
        return (
            "Per avviare musica su speaker Wi-Fi come Sonos, configura SPOTIFY_CLIENT_ID e SPOTIFY_CLIENT_SECRET "
            "nel file master_server/.env e autorizza l'account su /spotify/login."
        )

    if not spotify_controller.is_authenticated():
        return (
            "Spotify è configurato ma non ancora collegato: apri http://127.0.0.1:8000/spotify/login "
            "sul PC Master per autorizzare il tuo account."
        )

    try:
        if not clean_query and clean_target:
            res = spotify_controller.transfer_playback(clean_target, play=True)
        else:
            res = spotify_controller.play_on_device(
                query=clean_query,
                target=clean_target or None,
                dispatch_kiosk_intent=notify_telemetry,
                preferred_kind=clean_kind,
                volume=volume,
            )

        if res.get("ok"):
            item = res.get("item") or {}
            notify_telemetry({
                "type": "MUSIC_STATE",
                "action": "play",
                "ok": True,
                "device_name": res.get("device_name", clean_target),
                "track": item.get("name", clean_query),
                "artist": item.get("subtitle", ""),
                "kind": item.get("kind", "track"),
            })
        return res.get("message", "Spotify command executed.")
    except Exception as exc:
        logger.error(f"[COMMAND: play_music] Error: {exc}", exc_info=True)
        return f"Error executing Spotify command: {exc}"


def list_music_devices() -> str:
    """
    Lists all available music playback devices and speakers (Spotify Connect Wi-Fi speakers,
    discovered Sonos rooms on LAN, PC, Android Kiosk, and Bluetooth audio outputs connected to the Kiosk).
    """
    logger.info("[COMMAND: list_music_devices] Querying Spotify Connect & Sonos LAN speakers...")
    info = spotify_controller.list_available_speakers()
    parts: List[str] = []

    sp_devs = info.get("spotify_devices", [])
    if sp_devs:
        dev_strs = []
        for d in sp_devs:
            active_tag = " [ACTIVE]" if d.get("is_active") else ""
            dev_strs.append(f"{d.get('name')} ({d.get('type')}){active_tag}")
        parts.append("Spotify Connect devices: " + ", ".join(dev_strs))
    elif info.get("spotify_error"):
        parts.append(f"Spotify Connect: {info['spotify_error']}")
    else:
        parts.append("Spotify Connect devices: none active (open Spotify on a device or start a track)")

    sonos = info.get("sonos_lan", [])
    if sonos:
        visible_sonos = [s for s in sonos if s.get("visible", True)] or sonos
        sonos_strs = []
        for s in visible_sonos:
            grp = s.get("group_rooms") or []
            grp_str = f" (group: {' + '.join(grp)})" if len(grp) > 1 else ""
            sonos_strs.append(f"{s.get('room_name')} [{s.get('model_name')}]{grp_str}")
        parts.append("Sonos speakers detected on Wi-Fi: " + ", ".join(sonos_strs))

    mdns_lan = info.get("mdns_lan", [])
    if mdns_lan:
        mdns_strs = [
            f"{d.get('name')} [{d.get('brand') or d.get('device_type') or 'mDNS'}] ({d.get('ip')})"
            for d in mdns_lan
        ]
        parts.append("Standby mDNS devices on LAN: " + ", ".join(mdns_strs))

    kiosk_bt = info.get("kiosk_audio_outputs", [])
    if kiosk_bt:
        bt_strs = [f"{o.get('name')} ({o.get('type')})" for o in kiosk_bt]
        parts.append("Kiosk audio outputs: " + ", ".join(bt_strs))

    if not parts:
        return "No speakers or Spotify devices currently detected on the network."
    return " | ".join(parts)


def get_now_playing(lang: str = "it") -> str:
    """
    Returns the track currently playing on Spotify (or Sonos LAN fallback) and which speaker/device it is playing on.
    """
    logger.info("[COMMAND: get_now_playing] Querying active Spotify playback...")
    pb: Optional[Dict[str, Any]] = None
    if spotify_controller.is_configured() and spotify_controller.is_authenticated():
        try:
            pb = spotify_controller.get_current_playback()
        except Exception as exc:
            return f"Errore durante il controllo della riproduzione: {exc}" if lang == "it" else f"Error fetching current playback: {exc}"

    if not pb or not pb.get("track"):
        sonos_pb = spotify_controller.get_sonos_now_playing()
        if sonos_pb and sonos_pb.get("track"):
            pb = sonos_pb

    if not pb or not pb.get("track"):
        if not spotify_controller.is_configured() or not spotify_controller.is_authenticated():
            return "Spotify Web API non è ancora collegato." if lang == "it" else "Spotify Web API is not connected yet."
        return "Non c'è nessuna canzone in riproduzione al momento." if lang == "it" else "No track currently playing on Spotify."

    is_playing = bool(pb.get("playing"))
    artists = pb.get("artists") or ""
    dev_name = pb.get("device_name") or ""
    if lang == "en":
        state_str = "Now playing" if is_playing else "Paused"
        art_str = f" by {artists}" if artists else ""
        dev_str = f" on {dev_name}" if dev_name else ""
        return f"{state_str}: '{pb['track']}'{art_str}{dev_str}."
    state_str = "Stai ascoltando" if is_playing else "In pausa"
    art_str = f" di {artists}" if artists else ""
    dev_str = f" su {dev_name}" if dev_name else ""
    return f"{state_str} '{pb['track']}'{art_str}{dev_str}."


_WMO_WEATHER_CODES: Dict[int, str] = {
    0: "cielo sereno",
    1: "prevalentemente sereno",
    2: "parzialmente nuvoloso",
    3: "coperto",
    45: "nebbia",
    48: "nebbia con brina",
    51: "pioviggine leggera",
    53: "pioviggine moderata",
    55: "pioviggine intensa",
    61: "pioggia debole",
    63: "pioggia moderata",
    65: "pioggia forte",
    66: "pioggia gelata leggera",
    67: "pioggia gelata forte",
    71: "neve debole",
    73: "neve moderata",
    75: "neve forte",
    77: "granuli di neve",
    80: "rovesci leggeri",
    81: "rovesci moderati",
    82: "rovesci violenti",
    85: "rovesci di neve leggeri",
    86: "rovesci di neve forti",
    95: "temporale",
    96: "temporale con grandine leggera",
    99: "temporale con grandine forte",
}

_SEARCH_GENAI_CLIENT: Any = None
_OFFLINE_ONLY_MODE: Optional[bool] = None


def set_offline_only_mode(enabled: bool) -> None:
    """Syncs runtime offline-only flag from AXLBrain into command dispatchers."""
    global _OFFLINE_ONLY_MODE
    _OFFLINE_ONLY_MODE = bool(enabled)


def _is_offline_only() -> bool:
    if _OFFLINE_ONLY_MODE is not None:
        return _OFFLINE_ONLY_MODE
    return os.getenv("AXL_OFFLINE_ONLY", "false").strip().lower() in ("1", "true", "yes", "on")


def _get_search_genai_client():
    """Returns a lazily initialized Google GenAI client for web search grounding."""
    global _SEARCH_GENAI_CLIENT
    if _SEARCH_GENAI_CLIENT is None:
        from google import genai
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key or api_key.upper().startswith(("INSERISCI", "YOUR_", "INSERT_", "REPLACE_")):
            return None
        _SEARCH_GENAI_CLIENT = genai.Client(api_key=api_key)
    return _SEARCH_GENAI_CLIENT


def get_weather(city: str = "", days: int = 2) -> str:
    """
    Fetches live weather conditions and forecast using Open-Meteo (ECMWF/ICON European models, free and no API key required).

    Args:
        city: City name requested by the user (e.g. 'Milano', 'Roma'). If empty, falls back to AXL_DEFAULT_CITY in .env.
        days: Number of forecast days to include (1 for today only, 2 for today + tomorrow, up to 7).
    """
    if _is_offline_only():
        return "Modalità solo offline (AXL_OFFLINE_ONLY) attiva: il meteo online è disabilitato."

    target_city = str(city or "").strip() or os.getenv("AXL_DEFAULT_CITY", "").strip()
    if not target_city:
        return (
            "Non hai specificato la città e AXL_DEFAULT_CITY non è impostato in .env. "
            "Chiedi ad esempio 'che tempo fa a Milano'."
        )

    forecast_days = max(1, min(int(days or 2), 7))
    logger.info(f"[COMMAND: get_weather] City='{target_city}' | Days={forecast_days}")

    try:
        geo_resp = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": target_city, "count": 5, "language": "it", "format": "json"},
            timeout=5.0,
        )
        geo_resp.raise_for_status()
        results = geo_resp.json().get("results") or []
        if not results:
            return f"Non ho trovato la località '{target_city}' su Open-Meteo."

        # Prefer Italian match when multiple homonymous cities exist worldwide
        loc = next((r for r in results if str(r.get("country_code", "")).upper() == "IT"), results[0])
        lat, lon = loc["latitude"], loc["longitude"]
        place_label = loc.get("name", target_city)
        if loc.get("admin1"):
            place_label = f"{place_label} ({loc['admin1']})"

        fc_resp = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "auto",
                "forecast_days": forecast_days,
            },
            timeout=6.0,
        )
        fc_resp.raise_for_status()
        fc = fc_resp.json()

        cur = fc.get("current") or {}
        cur_code = int(cur.get("weather_code", 0))
        cur_desc = _WMO_WEATHER_CODES.get(cur_code, f"codice meteo {cur_code}")
        summary = (
            f"Meteo attuale a {place_label}: {cur_desc}, {cur.get('temperature_2m')}°C "
            f"(percepiti {cur.get('apparent_temperature')}°C), umidità {cur.get('relative_humidity_2m')}%, "
            f"vento {cur.get('wind_speed_10m')} km/h"
        )
        if float(cur.get("precipitation") or 0) > 0:
            summary += f", precipitazioni {cur.get('precipitation')} mm"
        summary += "."

        daily = fc.get("daily") or {}
        dates = daily.get("time") or []
        codes = daily.get("weather_code") or []
        tmaxs = daily.get("temperature_2m_max") or []
        tmins = daily.get("temperature_2m_min") or []
        probs = daily.get("precipitation_probability_max") or []

        fc_parts: List[str] = []
        for idx in range(min(forecast_days, len(dates))):
            day_label = "Oggi" if idx == 0 else ("Domani" if idx == 1 else dates[idx])
            d_desc = _WMO_WEATHER_CODES.get(int(codes[idx]), "variabile") if idx < len(codes) else "variabile"
            t_min = tmins[idx] if idx < len(tmins) else "?"
            t_max = tmaxs[idx] if idx < len(tmaxs) else "?"
            rain_p = probs[idx] if idx < len(probs) and probs[idx] is not None else "?"
            fc_parts.append(f"{day_label}: {d_desc}, min {t_min}°C / max {t_max}°C, prob. pioggia {rain_p}%")

        if fc_parts:
            summary += " Previsioni: " + " | ".join(fc_parts) + "."
        return summary
    except Exception as exc:
        logger.warning(f"[get_weather] Open-Meteo error for '{target_city}': {exc}")
        return f"Errore nel recupero del meteo per '{target_city}': {exc}"


def _european_aqi_label(aqi: Optional[float]) -> str:
    """Maps European AQI index to a concise Italian qualitative label."""
    if aqi is None:
        return "non disponibile"
    if aqi <= 20:
        return "Buona"
    if aqi <= 40:
        return "Discreta"
    if aqi <= 60:
        return "Moderata"
    if aqi <= 80:
        return "Scarsa"
    if aqi <= 100:
        return "Molto scarsa"
    return "Estremamente scarsa"


def get_air_quality(city: str = "", days: int = 2) -> str:
    """
    Fetches live air quality and forecast (European AQI, PM2.5, PM10, NO2, O3) using Open-Meteo Air Quality API
    (free, no API key required). Use this whenever the user asks about air quality, smog, pollution, PM2.5, PM10, or AQI.

    Args:
        city: City name requested by the user (e.g. 'Torino', 'Milano'). If empty, falls back to AXL_DEFAULT_CITY in .env.
        days: Number of forecast days to include (1 for today, 2 for today + tomorrow, up to 5).
    """
    if _is_offline_only():
        return "Modalità solo offline (AXL_OFFLINE_ONLY) attiva: la qualità dell'aria online è disabilitata."

    target_city = str(city or "").strip() or os.getenv("AXL_DEFAULT_CITY", "").strip()
    if not target_city:
        return (
            "Non hai specificato la città e AXL_DEFAULT_CITY non è impostato in .env. "
            "Chiedi ad esempio 'qualità dell'aria domani a Torino'."
        )

    forecast_days = max(1, min(int(days or 2), 5))
    logger.info(f"[COMMAND: get_air_quality] City='{target_city}' | Days={forecast_days}")

    try:
        geo_resp = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": target_city, "count": 5, "language": "it", "format": "json"},
            timeout=5.0,
        )
        geo_resp.raise_for_status()
        results = geo_resp.json().get("results") or []
        if not results:
            return f"Non ho trovato la località '{target_city}' su Open-Meteo."

        loc = next((r for r in results if str(r.get("country_code", "")).upper() == "IT"), results[0])
        lat, lon = loc["latitude"], loc["longitude"]
        place_label = loc.get("name", target_city)
        if loc.get("admin1"):
            place_label = f"{place_label} ({loc['admin1']})"

        aq_resp = requests.get(
            "https://air-quality-api.open-meteo.com/v1/air-quality",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "european_aqi,pm2_5,pm10,nitrogen_dioxide,ozone",
                "hourly": "european_aqi,pm2_5,pm10",
                "timezone": "auto",
                "forecast_days": forecast_days,
            },
            timeout=6.0,
        )
        aq_resp.raise_for_status()
        aq = aq_resp.json()

        cur = aq.get("current") or {}
        cur_aqi = cur.get("european_aqi")
        cur_pm25 = cur.get("pm2_5")
        cur_pm10 = cur.get("pm10")
        cur_no2 = cur.get("nitrogen_dioxide")
        cur_o3 = cur.get("ozone")

        summary = (
            f"Qualità dell'aria attuale a {place_label}: {_european_aqi_label(cur_aqi)} "
            f"(Indice Europeo AQI: {cur_aqi}, PM2.5: {cur_pm25} µg/m³, PM10: {cur_pm10} µg/m³"
        )
        if cur_no2 is not None:
            summary += f", NO2: {cur_no2} µg/m³"
        if cur_o3 is not None:
            summary += f", Ozono: {cur_o3} µg/m³"
        summary += ")."

        hourly = aq.get("hourly") or {}
        times = hourly.get("time") or []
        h_aqi = hourly.get("european_aqi") or []
        h_pm25 = hourly.get("pm2_5") or []
        h_pm10 = hourly.get("pm10") or []

        by_day: Dict[str, Dict[str, List[float]]] = {}
        for idx, ts in enumerate(times):
            day_key = str(ts)[:10]
            bucket = by_day.setdefault(day_key, {"aqi": [], "pm25": [], "pm10": []})
            if idx < len(h_aqi) and h_aqi[idx] is not None:
                bucket["aqi"].append(float(h_aqi[idx]))
            if idx < len(h_pm25) and h_pm25[idx] is not None:
                bucket["pm25"].append(float(h_pm25[idx]))
            if idx < len(h_pm10) and h_pm10[idx] is not None:
                bucket["pm10"].append(float(h_pm10[idx]))

        day_parts: List[str] = []
        for d_idx, day_key in enumerate(sorted(by_day.keys())[:forecast_days]):
            bucket = by_day[day_key]
            day_label = "Oggi" if d_idx == 0 else ("Domani" if d_idx == 1 else day_key)
            if not bucket["aqi"]:
                continue
            avg_aqi = round(sum(bucket["aqi"]) / len(bucket["aqi"]))
            max_aqi = round(max(bucket["aqi"]))
            avg_pm25 = round(sum(bucket["pm25"]) / len(bucket["pm25"]), 1) if bucket["pm25"] else "?"
            avg_pm10 = round(sum(bucket["pm10"]) / len(bucket["pm10"]), 1) if bucket["pm10"] else "?"
            day_parts.append(
                f"{day_label}: {_european_aqi_label(avg_aqi)} (AQI medio {avg_aqi}, picco {max_aqi}, "
                f"PM2.5 medio {avg_pm25} µg/m³, PM10 medio {avg_pm10} µg/m³)"
            )

        if day_parts:
            summary += " Previsioni giornaliere: " + " | ".join(day_parts) + "."
        return summary
    except Exception as exc:
        logger.warning(f"[get_air_quality] Open-Meteo error for '{target_city}': {exc}")
        return f"Errore nel recupero della qualità dell'aria per '{target_city}': {exc}"


def _fallback_free_web_search(query: str) -> Optional[str]:
    """
    Free no-key fallback search when Gemini Google Search grounding hits 429 / Free-Tier limit: 0.
    Uses Google News RSS for news queries and DuckDuckGo HTML for general web queries.
    """
    import html as html_lib
    import urllib.parse
    import xml.etree.ElementTree as ET

    lower = query.lower()
    is_news = any(k in lower for k in ("notizi", "news", "cronaca", "aggiornament", "ultim", "giornale", "oggi in italia"))

    if is_news:
        try:
            # Use top Italian headlines feed for broad "news in Italy" requests
            generic_it = any(p in lower for p in ("notizie in italia", "notizie italia", "ultime notizie")) and len(lower.split()) <= 8
            if generic_it:
                rss_url = "https://news.google.com/rss?hl=it&gl=IT&ceid=IT:it"
            else:
                rss_url = f"https://news.google.com/rss/search?q={urllib.parse.quote_plus(query)}&hl=it&gl=IT&ceid=IT:it"
            resp = requests.get(rss_url, timeout=6.0, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code == 200:
                root = ET.fromstring(resp.text)
                items = root.findall(".//item")[:6]
                headlines: List[str] = []
                for it in items:
                    title = (it.findtext("title") or "").strip()
                    pub = (it.findtext("pubDate") or "").strip()
                    if title:
                        headlines.append(f"- {title}" + (f" ({pub[:16]})" if pub else ""))
                if headlines:
                    return "Ultime notizie (Google News RSS):\n" + "\n".join(headlines)
        except Exception as exc:
            logger.debug(f"[web_search fallback] Google News RSS failed: {exc}")

    try:
        ddg_resp = requests.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6.0,
        )
        if ddg_resp.status_code == 200:
            titles = re.findall(r'class="result__a"[^>]*>(.*?)</a>', ddg_resp.text, flags=re.DOTALL)
            snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', ddg_resp.text, flags=re.DOTALL)
            results: List[str] = []
            for idx, raw_t in enumerate(titles[:5]):
                clean_t = html_lib.unescape(re.sub(r"<[^>]+>", "", raw_t)).strip()
                clean_s = ""
                if idx < len(snippets):
                    clean_s = html_lib.unescape(re.sub(r"<[^>]+>", "", snippets[idx])).strip()
                if clean_t:
                    results.append(f"- {clean_t}: {clean_s}" if clean_s else f"- {clean_t}")
            if results:
                return "Risultati web (DuckDuckGo):\n" + "\n".join(results)
    except Exception as exc:
        logger.debug(f"[web_search fallback] DuckDuckGo failed: {exc}")

    return None


_SEARCH_GROUNDING_BLOCKED_UNTIL: float = 0.0
_SEARCH_GROUNDING_COOLDOWN_SEC: float = float(os.getenv("AXL_SEARCH_GROUNDING_COOLDOWN_SEC", "3600"))


def _is_search_grounding_enabled() -> bool:
    """Returns False if Google Search Grounding is disabled via env or in 429/free-tier cooldown."""
    flag = os.getenv("AXL_GOOGLE_SEARCH_GROUNDING", "auto").strip().lower()
    if flag in ("0", "false", "off", "no", "disabled"):
        return False
    return time.monotonic() >= _SEARCH_GROUNDING_BLOCKED_UNTIL


def web_search(query: str) -> str:
    """
    Searches Google online for up-to-date news, sports results, events, prices, or recent real-world facts.
    Automatically falls back to free Google News RSS / DuckDuckGo if Gemini Search Grounding hits 429 quota limits,
    and remembers the 429/free-tier block to bypass wasted latency on subsequent searches.

    Args:
        query: Concise search query in natural language (e.g. 'ultime notizie Italia oggi', 'risultato partita Milan ieri').
    """
    global _SEARCH_GROUNDING_BLOCKED_UNTIL
    if _is_offline_only():
        return "Modalità solo offline (AXL_OFFLINE_ONLY) attiva: la ricerca web è disabilitata."

    clean_q = str(query or "").strip()
    if not clean_q:
        return "Query di ricerca vuota."

    logger.info(f"[COMMAND: web_search] Query: '{clean_q}'")
    client = _get_search_genai_client() if _is_search_grounding_enabled() else None
    if client is not None:
        try:
            from google.genai import types
            search_model = (
                os.getenv("GEMINI_SEARCH_MODEL", "").strip()
                or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
                or "gemini-3.5-flash-lite"
            )
            prompt = (
                f"Search the web and answer concisely with accurate, up-to-date facts, dates, and numbers "
                f"for the following query:\n{clean_q}"
            )
            resp = client.models.generate_content(
                model=search_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                    temperature=0.2,
                ),
            )
            answer = (resp.text or "").strip()
            if answer:
                return answer
        except Exception as exc:
            err_str = str(exc)
            if any(tok in err_str for tok in ("429", "RESOURCE_EXHAUSTED", "limit: 0", "quota")):
                _SEARCH_GROUNDING_BLOCKED_UNTIL = time.monotonic() + _SEARCH_GROUNDING_COOLDOWN_SEC
                logger.warning(
                    f"[web_search] Google Search grounding quota exhausted/unavailable; "
                    f"bypassing it for {int(_SEARCH_GROUNDING_COOLDOWN_SEC // 60)}m and using DuckDuckGo/RSS directly."
                )
            else:
                logger.warning(f"[web_search] Google Search grounding failed for '{clean_q}': {exc}")

    # Free fallback when billing/Search Grounding is disabled (429 limit: 0) or unavailable
    fallback_res = _fallback_free_web_search(clean_q)
    if fallback_res:
        return fallback_res
    return f"Ricerca online non riuscita per '{clean_q}'."


def add_task(text: str) -> str:
    """
    Adds a new task to the user's to-do task list.
    
    Args:
        text: Description of the task to add (e.g. 'comprare il latte', 'studiare per l'esame').
    """
    res = task_manager.add_task(text)
    if "error" in res:
        return f"Errore nell'aggiunta del compito: {res['error']}"
    return f"Ho aggiunto '{text}' alla tua lista dei compiti (ID #{res['id']})."


def list_tasks() -> str:
    """
    Returns the list of active to-do tasks and reminders.
    """
    tasks = task_manager.list_tasks(include_completed=False)
    if not tasks:
        return "Non hai compiti in sospeso nella tua lista."
    task_lines = [f"- #{t['id']}: {t['text']}" for t in tasks]
    return f"Ecco i tuoi compiti attivi:\n" + "\n".join(task_lines)


def complete_task(task_id: int) -> str:
    """
    Marks a task as completed given its numeric ID.
    
    Args:
        task_id: The numeric ID of the task to complete.
    """
    success = task_manager.complete_task(task_id)
    if success:
        return f"Compito #{task_id} contrassegnato come completato."
    return f"Nessun compito trovato con ID #{task_id}."


def create_calendar_event(title: str, date_time: str = "", description: str = "") -> str:
    """
    Creates an event or appointment in the calendar and synchronizes it with Android / Google Calendar.
    
    Args:
        title: Title of the event (e.g. 'Visita dentista', 'Riunione con Marco').
        date_time: Date and time of the event (e.g. '2026-11-12 15:30' or '17:00').
        description: Optional notes or description.
    """
    ev = task_manager.add_calendar_event(title, date_time_str=date_time, description=description)
    if "error" in ev:
        return f"Errore nella creazione dell'evento: {ev['error']}"

    # Dispatch to Android Kiosk over WebSocket
    notify_telemetry({
        "type": "INTENT",
        "action": "add_calendar_event",
        "title": ev["title"],
        "description": ev.get("description", ""),
        "begin_time": ev["begin_time_ms"],
        "end_time": ev["end_time_ms"],
    })
    return f"Evento '{title}' programmato per {ev['date_time']} e inviato al calendario."


def get_calendar_events(today_only: bool = True) -> str:
    """
    Returns the scheduled calendar events and appointments (defaults to today's events).
    
    Args:
        today_only: If True, returns only events scheduled for today. If False, returns all upcoming events.
    """
    events = task_manager.list_calendar_events(today_only=today_only)
    scope = "per oggi" if today_only else "in programma"
    if not events:
        return f"Non ci sono eventi sul calendario {scope}."
    lines = [f"- #{e['id']}: {e['title']} alle {e['date_time']}" for e in events]
    return f"Eventi sul calendario {scope}:\n" + "\n".join(lines)


def execute_slave_command(command: str, target: str = "fedora") -> str:
    """
    Executes an automation script or system command on a remote slave node (e.g. Fedora or Windows workstation).
    
    Args:
        command: Command or action identifier to run (e.g. 'lock_screen', 'sleep', 'mute', 'open_terminal').
        target: Target slave node (default: 'fedora').
    """
    global _AUTH_CONTEXT
    sec_mode = _AUTH_CONTEXT.get("security_mode", "friendly")
    is_auth = _AUTH_CONTEXT.get("is_authorized", True)
    identity = _AUTH_CONTEXT.get("identity", "stranger")

    if sec_mode in ["restrict", "paranoid"] and not is_auth:
        logger.warning(
            f"[COMMAND: execute_slave_command] BLOCKED! Speaker '{identity}' is UNAUTHORIZED to execute slave commands in '{sec_mode}' mode."
        )
        return (
            f"COMANDO RIFIUTATO: L'utente '{identity}' non è autorizzato ad eseguire comandi di sistema sullo slave "
            f"in modalità {sec_mode.upper()}."
        )

    logger.info(f"[COMMAND: execute_slave_command] Target: '{target}' | Command: '{command}'")
    slave_url = os.environ.get("AXL_SLAVE_URL", "http://127.0.0.1:8001")
    try:
        resp = requests.post(f"{slave_url}/execute", json={"command": command, "target": target}, timeout=3.0)
        if resp.status_code == 200:
            res_data = resp.json()
            return f"Slave [{target}]: {res_data.get('message', 'Command executed successfully.')}"
        else:
            return f"Slave [{target}] returned error code {resp.status_code}: {resp.text}"
    except Exception as exc:
        return f"Unable to reach slave [{target}] at {slave_url}: {exc}"


def get_server_telemetry() -> str:
    """
    Retrieves real-time CPU, RAM, thermal, fan, and multi-GPU telemetry directly from the Master Server host machine,
    and displays the Server Telemetry HUD panel on the left of the Visor.
    Call this when the user asks for server telemetry, master stats, or master hardware status (e.g. 'telemetria server', 'stato server', 'mostra telemetria server').
    """
    logger.info("[COMMAND: get_server_telemetry] Fetching Master Server telemetry...")
    try:
        data = collect_system_telemetry(node_name="master_server")
        notify_telemetry({"type": "TELEMETRY_MODE", "enabled": True, "target": "server", "data": data})

        cpu = data.get("cpu", {})
        cpu_usage = cpu.get("usage_percent", 0)
        cpu_temp = cpu.get("temperature_c")
        temp_str = f" a {cpu_temp}°C" if cpu_temp is not None else ""

        mem = data.get("memory", {})
        mem_used = mem.get("used_gb", 0)
        mem_total = mem.get("total_gb", 0)
        mem_pct = mem.get("percent", 0)

        gpu_str = ""
        gpus = data.get("gpus", [])
        if gpus:
            gpu_parts = []
            for g in gpus:
                g_temp = f" ({g.get('temperature_c')}°C)" if g.get("temperature_c") is not None else ""
                gpu_parts.append(f"{g.get('name', 'GPU')} al {g.get('usage_percent', 0)}%{g_temp}")
            if gpu_parts:
                gpu_str = f", {', '.join(gpu_parts)}"

        fan_str = ""
        fans = data.get("fans", [])
        if fans and fans[0].get("rpm"):
            fan_str = f", ventola a {fans[0]['rpm']} RPM"

        return (
            f"Master Server Telemetry: CPU al {cpu_usage}%{temp_str}, "
            f"RAM al {mem_pct}% ({mem_used} su {mem_total} GB){gpu_str}{fan_str}. "
            f"Pannello telemetria del server attivato sul visore."
        )
    except Exception as exc:
        notify_telemetry({"type": "TELEMETRY_MODE", "enabled": True, "target": "server", "error": str(exc)})
        return f"Errore nel recupero della telemetria del server: {exc}"


def get_slave_telemetry(target: str = "slave") -> str:
    """
    Retrieves real-time CPU, RAM, GPU, thermals, and fan telemetry from a remote slave node (workstation),
    and displays the Slave Telemetry HUD panel on the left of the Visor.
    Call this when the user asks for slave telemetry, workstation stats, or remote PC monitors (e.g. 'telemetria slave', 'telemetria pc', 'mostra telemetria slave').
    """
    clean_target = str(target).lower().strip()
    if clean_target in ["server", "master", "thinkpad", "locale", "local"]:
        return get_server_telemetry()

    resolved_target = "slave"
    logger.info(f"[COMMAND: get_slave_telemetry] Target: '{resolved_target}'")
    slave_url = os.environ.get("AXL_SLAVE_URL", "http://127.0.0.1:8001")
    try:
        resp = requests.get(f"{slave_url}/telemetry", timeout=3.0)
        if resp.status_code == 200:
            data = resp.json()
            notify_telemetry({"type": "TELEMETRY_MODE", "enabled": True, "data": data, "target": resolved_target})

            cpu = data.get("cpu", {})
            cpu_usage = cpu.get("usage_percent", 0)
            cpu_temp = cpu.get("temperature_c")
            if cpu_temp is None:
                raw_t = data.get("temperatures", {})
                for k in ["coretemp", "k10temp", "cpu_thermal", "zenpower", "acpitz"]:
                    if raw_t.get(k):
                        cpu_temp = raw_t[k][0].get("current")
                        break
            temp_str = f" a {cpu_temp}°C" if cpu_temp is not None else ""

            mem = data.get("memory", {})
            mem_used = mem.get("used_gb", 0)
            mem_total = mem.get("total_gb", 0)
            mem_pct = mem.get("percent", 0)

            gpu_str = ""
            gpus = data.get("gpus", [])
            if gpus:
                gpu_parts = []
                for g in gpus:
                    if g.get("type") == "dedicated":
                        g_temp = f" ({g.get('temperature_c')}°C)" if g.get("temperature_c") is not None else ""
                        gpu_parts.append(f"{g.get('name', 'GPU')} al {g.get('usage_percent', 0)}%{g_temp}")
                if gpu_parts:
                    gpu_str = f", {', '.join(gpu_parts)}"

            fan_str = ""
            fans = data.get("fans", [])
            if fans and fans[0].get("rpm"):
                fan_str = f", ventola a {fans[0]['rpm']} RPM"

            return (
                f"Slave Telemetry: CPU al {cpu_usage}%{temp_str}, "
                f"RAM al {mem_pct}% ({mem_used} su {mem_total} GB){gpu_str}{fan_str}. "
                f"Pannello telemetrico slave attivato sul visore."
            )
        notify_telemetry({"type": "TELEMETRY_MODE", "enabled": True, "target": resolved_target})
        return f"Il nodo slave ha risposto con codice {resp.status_code}. Pannello telemetrico attivato sul visore."
    except Exception as exc:
        notify_telemetry({"type": "TELEMETRY_MODE", "enabled": True, "target": resolved_target, "error": str(exc)})
        return f"Il nodo slave risulta offline o non raggiungibile ({exc}). Pannello telemetrico aperto sul visore."


def toggle_telemetry_hud(show: bool = True, target: str = "slave") -> str:
    """
    Shows or hides the live hardware telemetry HUD monitor on the Visor screen.
    Call this when the user asks to see/show/open or hide/close telemetry, system stats, or hardware monitors.

    Args:
        show: True to show the telemetry monitor panel on the Visor, False to hide it.
        target: Target node to monitor: 'server' (Master Server host), 'slave' (remote PC / workstation node), or 'kiosk' (Galaxy A33 kiosk). Default is 'slave'.
    """
    clean_target = str(target).lower().strip()
    if clean_target in ["server", "master", "thinkpad", "locale", "local"]:
        resolved_target = "server"
    elif clean_target in ["kiosk", "android", "telefono", "cellulare", "a33", "phone"]:
        resolved_target = "kiosk"
    else:
        resolved_target = "slave"

    logger.info(f"[COMMAND: toggle_telemetry_hud] Show: {show} | Target: '{resolved_target}' (raw: '{target}')")
    if not show:
        notify_telemetry({"type": "TELEMETRY_MODE", "enabled": False, "target": resolved_target})
        if resolved_target == "server":
            node_label = "del server"
        elif resolved_target == "kiosk":
            node_label = "del kiosk"
        else:
            node_label = "dello slave"
        return f"Schermata telemetrica {node_label} chiusa. Visore ripristinato alla visuale classica."

    if resolved_target == "server":
        return get_server_telemetry()
    else:
        return get_slave_telemetry(target="slave")


def set_security_mode(mode: str) -> str:
    """
    Imposta e modifica la modalità di sicurezza e diffidenza di A-X-L.
    Invocare SEMPRE questo tool quando l'utente chiede di cambiare o impostare la modalità:
    - 'friendly' (o 'amichevole', 'aperta', 'libera'): disattiva la diffidenza ed esegue i comandi di chiunque.
    - 'restrict' (o 'restrittiva', 'sicura'): autorizza solo il proprietario e gli amici registrati.
    - 'paranoid' (o 'paranoica', 'massima sicurezza'): obbedienza esclusiva al solo proprietario.
    
    Args:
        mode: La modalità da attivare: 'friendly', 'restrict' o 'paranoid'.
    """
    global _AUTH_CONTEXT
    sec_mode = _AUTH_CONTEXT.get("security_mode", "friendly")
    is_auth = _AUTH_CONTEXT.get("is_authorized", True)
    identity = _AUTH_CONTEXT.get("identity", "stranger")
    sim_score = _AUTH_CONTEXT.get("similarity_score", 0.0)

    # Biometric privilege enforcement:
    # 1. In FRIENDLY mode: any user can change security mode.
    # 2. In RESTRICT mode: ONLY authorized users (owner or registered friends) can change mode.
    # 3. In PARANOID mode: ONLY the owner can change mode.
    is_privilege_granted = False
    if sec_mode == "friendly":
        is_privilege_granted = True
    elif sec_mode == "restrict":
        is_privilege_granted = is_auth
    elif sec_mode == "paranoid":
        is_privilege_granted = is_auth and (identity.lower() in ["owner", "admin_terminal"])

    clean_mode = str(mode).lower().strip()
    mapping = {
        "friendly": "friendly",
        "amichevole": "friendly",
        "amico": "friendly",
        "amici": "friendly",
        "aperta": "friendly",
        "normale": "friendly",
        "libera": "friendly",
        "restrict": "restrict",
        "restrittiva": "restrict",
        "ristretta": "restrict",
        "limitata": "restrict",
        "sicura": "restrict",
        "paranoid": "paranoid",
        "paranoica": "paranoid",
        "paranoico": "paranoid",
        "massima": "paranoid",
        "massima sicurezza": "paranoid",
    }
    resolved_mode = mapping.get(clean_mode, clean_mode)

    if not is_privilege_granted:
        logger.warning(
            f"[COMMAND: set_security_mode] BLOCKED! Speaker '{identity}' is UNAUTHORIZED to switch security mode "
            f"from '{sec_mode}' to '{resolved_mode}' (biometric score: {sim_score:.3f})."
        )
        return (
            f"COMANDO RIFIUTATO: L'utente '{identity}' non dispone dell'autorizzazione biometrica per cambiare la modalità "
            f"di sicurezza (modalità corrente: {sec_mode.upper()}). Ordine respinto con diffidenza."
        )

    if resolved_mode in ["friendly", "restrict", "paranoid"]:
        logger.info(f"[COMMAND: set_security_mode] Switched to '{resolved_mode}' by authorized speaker '{identity}'")
        os.environ["AXL_SECURITY_MODE"] = resolved_mode
        notify_telemetry({"type": "SECURITY_MODE", "mode": resolved_mode})
        labels = {
            "friendly": "amichevole (Friendly: tutti gli utenti sono autorizzati)",
            "restrict": "restrittiva (Restrict: autorizzati solo il proprietario e gli amici registrati)",
            "paranoid": "paranoica (Paranoid: obbedienza esclusiva al proprietario)",
        }
        return f"Modalità di sicurezza aggiornata con successo a {labels[resolved_mode]}."
    return f"Modalità non valida: '{mode}'. Scegli tra 'friendly', 'restrict' o 'paranoid'."


def set_mute_mode(enabled: bool = True) -> str:
    """
    Attiva o disattiva la modalità muto di A-X-L (interrompe l'ingestione microfonica).
    Invocare SEMPRE questo tool quando l'utente chiede di mutare o fare silenzio, ad esempio:
    'muto', 'vai in muto', 'silenzio', 'disattiva microfono', 'microfono disattivato', 'spegni microfono', 'mute', 'microphone off', 'turn off the microphone', 'be quiet'.
    
    Args:
        enabled: True per silenziare i microfoni, False per riattivare l'ascolto.
    """
    global _AUTH_CONTEXT
    sec_mode = _AUTH_CONTEXT.get("security_mode", "friendly")
    is_auth = _AUTH_CONTEXT.get("is_authorized", True)
    identity = _AUTH_CONTEXT.get("identity", "stranger")

    if enabled and sec_mode in ["restrict", "paranoid"] and not is_auth:
        logger.warning(
            f"[COMMAND: set_mute_mode] BLOCKED! Speaker '{identity}' is UNAUTHORIZED to mute A-X-L in '{sec_mode}' mode."
        )
        return (
            f"COMANDO RIFIUTATO: L'utente '{identity}' non è autorizzato a disattivare l'ascolto di A-X-L "
            f"in modalità {sec_mode.upper()}. Ordine ignorato."
        )

    notify_telemetry({"type": "SET_MUTE", "muted": bool(enabled)})
    if enabled:
        logger.info("[COMMAND: set_mute_mode] Mute mode engaged via voice command.")
        return "Modalità muto attivata. Ho disattivato i microfoni. Potrai riattivarmi solo premendo il pulsante MUTE sullo schermo."
    logger.info("[COMMAND: set_mute_mode] Mute mode disengaged.")
    return "Microfoni riattivati."


def enroll_voice_profile(profile_name: str = "owner") -> str:
    """
    Avvia la procedura di calibrazione e registrazione biometrica della voce (enrollment vocale).
    Usare questo tool quando:
    1. L'Owner chiede di aggiornare, modificare o ricalibrare la propria voce ('owner').
    2. L'Owner chiede di registrare o aggiungere un amico ('luca', 'marco', ecc.).

    Vincoli di sicurezza biometrica:
    - La modifica del profilo 'owner' è consentita SOLO all'Owner attualmente autenticato.
    - La registrazione di un nuovo amico è consentita SOLO all'Owner (o utenti autorizzati in friendly).
    - Agli estranei non autorizzati è severamente vietato registrare o modificare profili.

    Args:
        profile_name: Nome del profilo da calibrare/registrare (es. 'owner', 'luca', 'marco').
    """
    global _AUTH_CONTEXT
    sec_mode = _AUTH_CONTEXT.get("security_mode", "friendly")
    is_auth = _AUTH_CONTEXT.get("is_authorized", True)
    identity = _AUTH_CONTEXT.get("identity", "stranger")

    clean_name = re.sub(r"[^a-zA-Z0-9_\-]", "", str(profile_name).lower().strip())
    if not clean_name:
        clean_name = "owner"

    logger.info(
        f"[COMMAND: enroll_voice_profile] Request for '{clean_name}' by '{identity}' "
        f"(mode: '{sec_mode}', authorized: {is_auth})"
    )

    # 1. Modifica del profilo Owner:
    # L'Owner può essere modificato solo da un utente già riconosciuto come 'owner'
    if clean_name == "owner":
        if identity.lower() not in ["owner", "admin_terminal"]:
            logger.warning(
                f"[ENROLL SECURITY REJECTED] Caller '{identity}' cannot modify 'owner' profile in mode '{sec_mode}'."
            )
            return (
                "COMANDO RIFIUTATO: Accesso biometrico negato. Solo il proprietario autenticato "
                "può aggiornare o ricalibrare la firma vocale principale dell'Owner."
            )
    else:
        # 2. Registrazione di un amico:
        if sec_mode in ["restrict", "paranoid"] and identity.lower() not in ["owner", "admin_terminal"]:
            logger.warning(
                f"[ENROLL SECURITY REJECTED] Caller '{identity}' cannot enroll friend '{clean_name}' in mode '{sec_mode}'."
            )
            return (
                f"COMANDO RIFIUTATO: Solo l'Owner può autorizzare la registrazione di un nuovo amico ('{clean_name}')."
            )
        if not is_auth:
            return (
                "COMANDO RIFIUTATO: Accesso negato per mancanza di privilegi biometrici."
            )

    logger.info(f"[ENROLL PRIVILEGE GRANTED] Starting voice calibration session for '{clean_name}'...")
    notify_telemetry({
        "type": "START_VOICE_ENROLLMENT",
        "profile_name": clean_name,
    })
    return (
        f"Calibrazione vocale autorizzata per il profilo '{clean_name}'. "
        f"Avvio la procedura di registrazione dei campioni audio."
    )


# ==============================================================================
# INTENT PARSING & GUARDRAILS
# Guarantees that critical system commands execute even if an LLM hallucinates
# a textual acknowledgment without emitting an explicit function call.
# ==============================================================================

def is_unmute_intent(text: str) -> bool:
    """Detects if user utterance expressed intent to unmute / turn on mic / resume listening."""
    if not text:
        return False
    lower = text.lower().strip()
    patterns = [
        # Italian
        r"\b(togli|rimuovi|disattiva|cancella|annulla|spegni|leva|levami|esci\s+dal?)\s+(il\s+)?muto\b",
        r"\b(smuta|smutati|smutare)\b",
        r"\b(riattiva|riattivare|attiva|accendi|apri|sblocca)\s+(il\s+|l['\s])?(microfon[oi]|mic|ascolto|audio)\b",
        r"\b(microfon[oi]|mic|ascolto)\s+(attivat[oi]|acces[oi]|abilitat[oi]|on|apert[oi])\b",
        r"\bnon\s+(essere\s+|stare\s+|andare\s+in\s+|metterti\s+in\s+)?muto\b",
        r"\bnon\s+mutarti\b",
        r"\btorna\s+ad\s+ascoltare\b",
        r"\bricomincia\s+ad\s+ascoltare\b",
        # English
        r"\b(remove|cancel|disable|turn\s+off|switch\s+off|stop|clear|take\s+off|exit)\s+(the\s+)?mute\b",
        r"\bun-?mute\b",
        r"\b(turn|switch)\s+on\s+(the\s+|your\s+)?(mic|microphone|listening)\b",
        r"\b(enable|activate|reactivate|resume)\s+(the\s+|your\s+)?(mic|microphone|listening)\b",
        r"\b(mic|microphone)\s+(on|enabled|activated|active)\b",
        r"\b(start|resume)\s+listening\b",
        r"\bdon'?t\s+mute\b",
        r"\bdo\s+not\s+mute\b",
    ]
    return any(re.search(p, lower) for p in patterns)


def is_mute_intent(text: str) -> bool:
    """Detects if user utterance expressed intent to mute / silence A-X-L."""
    if not text:
        return False
    lower = text.lower().strip()

    # 1. Critical guardrail: Never mute if user intent is to unmute or remove mute!
    if is_unmute_intent(lower):
        return False

    # 2. Exclude queries about current mute status
    if any(q in lower for q in [
        "sei in muto", "sei muto", "perché sei muto", "stato muto", "stato del muto",
        "are you muted", "are you on mute", "why are you muted",
    ]):
        return False

    cleaned = re.sub(r"[,:;!?]", " ", lower)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    patterns = [
        # Italian
        r"^(axl\s+|jarvis\s+|hey\s+jarvis\s+)?muto$",
        r"\b(vai\s+in|mettiti\s+in|metti\s+in|imposta(\s+in)?|attiva(\s+la)?\s+modalit[aà])\s+muto\b",
        r"\bmodalit[aà]\s+muto\b",
        r"\b(disattiva|disattivare|disabilita|spegni|spegnere|chiudi|blocca)\s+(il\s+|l['\s])?(microfon[oi]|mic|ascolto|audio)\b",
        r"\b(microfon[oi]|mic|ascolto)\s+(disattivat[oi]|spent[oi]|disabilitat[oi]|off|chius[oi])\b",
        r"\bsilenzio\b",
        r"\bstai\s+(zitto|buono|in silenzio)\b",
        r"\btaci\b",
        r"\bnon\s+ascoltare\b",
        r"\bsmetti\s+di\s+ascoltare\b",
        # English
        r"^(axl\s+|jarvis\s+|hey\s+jarvis\s+)?mute$",
        r"\b(go\s+(on\s+)?mute|put\s+(on\s+)?mute|mute\s+(yourself|the\s+mic|your\s+mic|system))\b",
        r"\b(turn|switch|shut)\s+off\s+(the\s+|your\s+)?(mic|microphone|listening)\b",
        r"\b(disable|deactivate|silence)\s+(the\s+|your\s+)?(mic|microphone|listening)\b",
        r"\b(mic|microphone)\s+(off|disabled|deactivated|muted)\b",
        r"\b(be\s+quiet|shut\s+up|stay\s+silent|keep\s+quiet)\b",
        r"\bstop\s+listening\b",
    ]
    return any(re.search(p, cleaned) for p in patterns)


def is_mute_in_reply(reply: str) -> bool:
    """Detects if A-X-L's vocal response explicitly states that it is muting or is currently in mute."""
    if not reply:
        return False
    lower = reply.lower().strip()
    patterns = [
        r"\bsono\s+in\s+muto\b",
        r"\bmi\s+metto\s+in\s+muto\b",
        r"\bvado\s+in\s+muto\b",
        r"\bmetto\s+in\s+muto\b",
        r"\bmodalit[aà]\s+muto\b",
        r"\b(disattivo|spengo|chiudo)\s+(i|il)\s+microfon[oi]\b",
        r"\bmicrofon[oi]\s+(disattivat[oi]|spent[oi])\b",
        r"\b(muting|going\s+on\s+mute|mic(rophone)?\s+(is\s+)?(off|disabled|muted))\b",
        r"\b(i'?m|i\s+am)\s+(now\s+)?(muted|on\s+mute)\b",
    ]
    return any(re.search(p, lower) for p in patterns)


def detect_security_mode_in_reply(reply: str) -> Optional[str]:
    """Detects if A-X-L's vocal response explicitly confirms setting a new security mode."""
    if not reply:
        return None
    lower = reply.lower().strip()
    if any(re.search(p, lower) for p in [
        r"\b(imposto|impostata|passo in|passato in|attivata|passo a)\s+(la\s+modalit[aà]\s+)?(friendly|amichevole)\b",
        r"\bmodalit[aà]\s+(friendly|amichevole)\s+attivata\b",
        r"\bmodalit[aà]\s+(friendly|amichevole)\b.*(attiva|impostata)",
    ]):
        return "friendly"
    if any(re.search(p, lower) for p in [
        r"\b(imposto|impostata|passo in|passato in|attivata|passo a)\s+(la\s+modalit[aà]\s+)?(restrict|restrittiva)\b",
        r"\bmodalit[aà]\s+(restrict|restrittiva)\s+attivata\b",
        r"\bmodalit[aà]\s+(restrict|restrittiva)\b.*(attiva|impostata)",
    ]):
        return "restrict"
    if any(re.search(p, lower) for p in [
        r"\b(imposto|impostata|passo in|passato in|attivata|passo a)\s+(la\s+modalit[aà]\s+)?(paranoid|paranoica)\b",
        r"\bmodalit[aà]\s+(paranoid|paranoica)\s+attivata\b",
        r"\bmodalit[aà]\s+(paranoid|paranoica)\b.*(attiva|impostata)",
    ]):
        return "paranoid"
    return None


def detect_security_mode_intent(text: str) -> Optional[str]:
    """Detects if user utterance expressed intent to set or switch security mode."""
    if not text:
        return None
    lower = text.lower().strip()
    # Exclude questions about current status
    if any(q in lower for q in ["in che modalità", "quale modalità", "che modalità sei", "stato modalità", "dimmi la modalità"]):
        return None

    friendly_patterns = [
        r"\b(modalit[aà]|passa|imposta|metti|attiva)\b.*?\b(friendly|amichevole|aperta|libera)\b",
        r"\b(friendly|amichevole)\s+mode\b",
        r"^(hey\s+jarvis\s+|axl\s+)?(modalit[aà]\s+)?(friendly|amichevole)\.?$",
    ]
    if any(re.search(p, lower) for p in friendly_patterns):
        return "friendly"

    restrict_patterns = [
        r"\b(modalit[aà]|passa|imposta|metti|attiva)\b.*?\b(restrict|restrittiva|ristretta|limitata|sicura)\b",
        r"\b(restrict|restrittiva)\s+mode\b",
        r"^(hey\s+jarvis\s+|axl\s+)?(modalit[aà]\s+)?(restrict|restrittiva)\.?$",
    ]
    if any(re.search(p, lower) for p in restrict_patterns):
        return "restrict"

    paranoid_patterns = [
        r"\b(modalit[aà]|passa|imposta|metti|attiva)\b.*?\b(paranoid|paranoica|paranoico|massima\s+sicurezza)\b",
        r"\b(paranoid|paranoica)\s+mode\b",
        r"^(hey\s+jarvis\s+|axl\s+)?(modalit[aà]\s+)?(paranoid|paranoica)\.?$",
    ]
    if any(re.search(p, lower) for p in paranoid_patterns):
        return "paranoid"

    return None


def detect_telemetry_intent(text: str) -> Optional[Dict[str, Any]]:
    """Detects if user utterance expressed intent to show (True) or hide (False) telemetry HUD for server, slave, or kiosk."""
    if not text:
        return None
    lower = text.lower().strip()

    # Determine target if mentioned (defaults to slave if unspecified)
    if any(w in lower for w in ["server", "master", "thinkpad", "locale", "local"]):
        target = "server"
    elif any(w in lower for w in ["kiosk", "android", "telefono", "cellulare", "a33", "phone", "batteria"]):
        target = "kiosk"
    else:
        target = "slave"

    # Close / Hide telemetry patterns
    if any(re.search(p, lower) for p in [
        r"\b(chiudi|nascondi|disattiva|togli|spegni)\s+(la\s+)?telemetria\b",
        r"\btelemetria\s+(off|chiusa|spenta)\b",
        r"\bchiudi\s+(il\s+)?pannello(\s+telemetria)?\b",
    ]):
        return {"show": False, "target": target}

    # Open / Show telemetry patterns
    if any(re.search(p, lower) for p in [
        r"\b(mostra|apri|attiva|visualizza|proietta|fammi\s+vedere)\s+(la\s+)?telemetria\b",
        r"\btelemetria\s+(del\s+|dello\s+)?(server|master|slave|pc|thinkpad|workstation|kiosk|telefono|cellulare)\b",
        r"\b(server|slave|master|pc|kiosk|android)\s+telemetr(ia|y)\b",
        r"\btelemetria\s+(on|aperta|attiva)\b",
        r"\b(stato|monitor)\s+(del\s+)?(server|master|slave|pc|hardware|kiosk|telefono|batteria)\b",
        r"^(hey\s+jarvis\s+|axl\s+)?(server\s+telemetry|slave\s+telemetry|kiosk\s+telemetry|telemetria\s+server|telemetria\s+slave|telemetria\s+pc|telemetria\s+kiosk|telemetria\s+telefono)\.?$",
    ]):
        return {"show": True, "target": target}

    return None


def detect_enrollment_intent(text: str) -> Optional[Dict[str, str]]:
    """
    Rileva se l'utente ha espresso l'intento di aggiornare la propria voce (owner)
    o registrare/aggiungere la voce di un amico.
    Restituisce un dizionario con 'profile_name' se rilevato, altrimenti None.
    """
    if not text:
        return None
    lower = text.lower().strip()

    # 1. Pattern per registrazione amico / terzo (priorità a nomi specifici)
    # Es. "registra la voce di Luca", "registra un nuovo amico: Marco", "aggiungi amico Giovanni"
    friend_match_alt = re.search(
        r"\b(?:registra|calibra|salva|aggiungi)\s+(?:la\s+voce\s+di|il\s+profilo\s+di|l['\s]amico|l['\s]amica|amico|amica)\s*(?:di|per|:)?\s+([a-zA-Z0-9_\-]+)\b",
        lower
    )
    if friend_match_alt:
        name = friend_match_alt.group(1).strip()
        if name and name not in ["la", "il", "un", "una", "mia", "mio", "owner"]:
            return {"profile_name": name}

    friend_match = re.search(
        r"\b(?:registra|aggiungi|salva|crea|memorizza)\s+(?:un\s+)?(?:nuovo\s+)?(?:profilo|amico|amica)\s*(?:di|per|:)?\s+([a-zA-Z0-9_\-]+)\b",
        lower
    )
    if friend_match:
        name = friend_match.group(1).strip()
        stop_words = ["la", "il", "un", "una", "nuovo", "nuova", "profilo", "voce", "amico", "owner", "mia", "mio"]
        if name and name not in stop_words:
            return {"profile_name": name}

    # 2. Pattern per aggiornamento voce proprietario (owner)
    owner_patterns = [
        r"\b(aggiorn\w*|modific\w*|ricalibr\w*|cambi\w*|riconfigur\w*)\s+(la\s+)?(mia\s+)?voce\b",
        r"\b(aggiorn\w*|modific\w*|ricalibr\w*|cambi\w*|registr\w*|riconfigur\w*)\s+(il\s+)?(mio\s+)?profilo(\s+vocale)?\b",
        r"\b(registr\w*)\s+(la\s+)?mia\s+voce\b",
        r"\b(calibr\w*|calibrazione)\s+(della\s+|la\s+)?(mia\s+)?voce\b",
        r"\bnuova\s+calibrazione(\s+vocale)?\b",
        r"\b(update|change|recalibrate)\s+my\s+voice\b",
        r"\bvoice\s+enrollment\b",
    ]
    if any(re.search(p, lower) for p in owner_patterns):
        return {"profile_name": "owner"}

    return None


WORD_NUMBERS = {
    # Italian
    "zero": 0, "un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4,
    "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10,
    "undici": 11, "dodici": 12, "tredici": 13, "quattordici": 14, "quindici": 15,
    "sedici": 16, "diciassette": 17, "diciotto": 18, "diciannove": 19, "venti": 20,
    "venticinque": 25, "trenta": 30, "quaranta": 40, "cinquanta": 50, "sessanta": 60,
    # English
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "twenty-five": 25, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60,
}


def _parse_it_number(token: str) -> Optional[int]:
    if not token:
        return None
    token = token.strip().lower()
    if token.isdigit():
        return int(token)
    return WORD_NUMBERS.get(token)


def detect_timer_intent(text: str) -> Optional[Dict[str, Any]]:
    """
    Rileva se l'utente ha chiesto di impostare un timer o conto alla rovescia (Italiano o Inglese).
    Esempi: 'metti un timer di 5 minuti', 'timer 10 minuti per la pasta', 'set a timer for 5 minutes'.
    Resiliente anche ad errori fonetici STT (es. 'time-dix in 5 secondi').
    Restituisce {'duration_seconds': int, 'label': str} oppure None.
    """
    if not text:
        return None
    lower = text.lower().replace("-", " ").strip()

    if not any(k in lower for k in ["timer", "conto alla rovescia", "cronometro", "time"]):
        return None

    # Esclude domande informative (es. 'quanto manca al timer?', 'how much time is left?')
    if any(q in lower for q in ["quanto manca", "stato timer", "a che punto", "how much time", "timer status"]):
        return None

    duration = 0

    # 1. Ore
    hr_match = re.search(r"(\d+|un|uno|due|tre|one|two|three)\s*(?:or[ae]|hour[s]?)\b", lower)
    if hr_match:
        val = _parse_it_number(hr_match.group(1)) or 1
        duration += val * 3600

    # 2. Minuti
    min_match = re.search(
        r"(\d+|un|uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|quindici|venti|venticinque|trenta|quaranta|cinquanta|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty|fifty)\s*(?:minut[oi]|min\b|minute[s]?)\b",
        lower
    )
    if min_match:
        val = _parse_it_number(min_match.group(1)) or 0
        duration += val * 60
    elif "mezz'ora" in lower or "mezza ora" in lower or "half an hour" in lower:
        duration += 1800

    # 3. Secondi
    sec_match = re.search(
        r"(\d+|un|uno|due|tre|quattro|cinque|dieci|quindici|venti|trenta|quaranta|cinquanta|one|two|three|four|five|ten|fifteen|twenty|thirty|forty|fifty)\s*(?:second[oi]|sec\b|second[s]?)\b",
        lower
    )
    if sec_match:
        val = _parse_it_number(sec_match.group(1)) or 0
        duration += val

    # 4. Forma breve: 'timer 5', 'timer di 10', 'timer in 5', 'timer for 10'
    if duration == 0:
        bare_match = re.search(r"\btime(?:r)?\s+(?:da|di|per|in|for)?\s*(\d+)\b", lower)
        if bare_match:
            duration = int(bare_match.group(1)) * 60

    if duration <= 0:
        return None

    # Estrazione etichetta opzionale (es. 'per la pasta', 'for the pasta')
    label = "Timer"
    label_match = re.search(r"(?:per|di|for)\s+(?:la\s+|il\s+|le\s+|lo\s+|the\s+)?([a-zA-Z0-9_\-]+)(?:\s+di|\s+da|\s+for|$)", lower)
    if label_match:
        extracted = label_match.group(1).strip()
        stop_words = [
            "minuti", "minuto", "secondi", "secondo", "ore", "ora", "timer", "time", "dix",
            "in", "da", "di", "per", "un", "una", "due", "second", "seconds", "minute", "minutes",
            "for", "the", "one", "two"
        ]
        if extracted not in stop_words:
            label = extracted

    return {"duration_seconds": duration, "label": label}


def detect_alarm_intent(text: str) -> Optional[Dict[str, Any]]:
    """
    Rileva se l'utente ha chiesto di impostare una sveglia (Italiano o Inglese).
    Esempi: 'metti una sveglia alle 7', 'sveglia alle 07:30', 'set an alarm for 7 AM'.
    Restituisce {'time_str': 'HH:MM', 'label': str} oppure None.
    """
    if not text:
        return None
    lower = text.lower().strip()

    if not any(k in lower for k in ["sveglia", "svegliami", "alarm", "wake me up"]):
        return None

    # Esclude domande informative
    if any(q in lower for q in ["a che ora", "quali sveglie", "ho sveglie", "elimina", "cancella", "what time is the alarm", "delete alarm"]):
        return None

    hour = None
    minute = 0

    # 1. Match formato HH:MM es. '07:30', '7:30', '7.30', '7:30 AM'
    m_num = re.search(r"\b([01]?\d|2[0-3])[:\.]([0-5]\d)(?:\s*(am|pm))?\b", lower)
    if m_num:
        hour = int(m_num.group(1))
        minute = int(m_num.group(2))
        meridiem = m_num.group(3)
        if meridiem == "pm" and hour < 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
    else:
        # 2. Match Italiano: 'alle 7', 'per le 8', 'alle sette'
        m_hr = re.search(
            r"(?:alle|per\s+le|verso\s+le|ore)\s+([01]?\d|2[0-3]|un[oa]?|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici)\b",
            lower
        )
        if m_hr:
            hour = _parse_it_number(m_hr.group(1))
            if hour is not None:
                if "mezza" in lower or "mezzo" in lower:
                    minute = 30
                elif "un quarto" in lower or "quindici" in lower:
                    minute = 15
                elif "tre quarti" in lower or "quarantacinque" in lower:
                    minute = 45
                else:
                    m_min = re.search(r"\be\s+(\d+|dieci|quindici|venti|venticinque|trenta|quaranta|cinquanta)\b", lower)
                    if m_min:
                        minute = _parse_it_number(m_min.group(1)) or 0
        else:
            # 3. Match Inglese: 'at 7', 'for 7 am', 'at 8 pm', 'wake me up at 7'
            m_en = re.search(
                r"(?:at|for)\s+([01]?\d|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s*(am|pm)?\b",
                lower
            )
            if m_en:
                hour = _parse_it_number(m_en.group(1))
                meridiem = m_en.group(2)
                if hour is not None:
                    if meridiem == "pm" and hour < 12:
                        hour += 12
                    elif meridiem == "am" and hour == 12:
                        hour = 0

    if hour is None:
        return None

    time_str = f"{hour:02d}:{minute:02d}"
    label = "Alarm" if detect_language(text) == "en" else "Sveglia"
    label_match = re.search(r"(?:per|di|for)\s+(?:il\s+|la\s+|the\s+)?([a-zA-Z0-9_\-]+)$", lower)
    if label_match:
        ext = label_match.group(1).strip()
        if ext not in ["mezza", "quarto", "mattina", "sera", "sveglia", "domani", "oggi", "alarm", "morning"]:
            label = ext

    return {"time_str": time_str, "label": label}


def _add_months(sourcedate: datetime.date, months: int) -> datetime.date:
    """Aggiunge o sottrae un numero di mesi a una data gestendo i giorni variabili."""
    month = sourcedate.month - 1 + months
    year = sourcedate.year + month // 12
    month = month % 12 + 1
    max_days = [
        31,
        29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28,
        31, 30, 31, 30, 31, 31, 30, 31, 30, 31
    ][month - 1]
    day = min(sourcedate.day, max_days)
    return datetime.date(year, month, day)


def parse_relative_date(text: str, base_date: Optional[datetime.date] = None) -> Dict[str, Any]:
    """
    Interpreta espressioni temporali relative e assolute (Italiano e Inglese) come:
    'domani', 'dopodomani', 'ieri', 'l'altro ieri', 'tra 3 giorni', 'tra una settimana',
    'tra 2 mesi', 'il 25 dicembre', 'tomorrow', 'in 3 days', 'in a week', 'next month'.
    Restituisce un dizionario con:
    - 'target_date': datetime.date
    - 'desc_it': str (es. 'domani', 'tra 3 giorni')
    - 'desc_en': str (es. 'tomorrow', 'in 3 days')
    - 'is_explicit': bool
    """
    if base_date is None:
        base_date = datetime.date.today()
    if not text:
        return {"target_date": base_date, "desc_it": "oggi", "desc_en": "today", "is_explicit": False}

    lower = text.lower().strip()
    target_date = None
    desc_it = ""
    desc_en = ""
    is_explicit = False

    # 1. Dopodomani / The day after tomorrow
    if re.search(r"\b(dopodomani|dopo\s+domani|l['\s]altro\s+domani)\b", lower) or "day after tomorrow" in lower:
        target_date = base_date + datetime.timedelta(days=2)
        desc_it = "dopodomani"
        desc_en = "the day after tomorrow"

    # 2. Domani / Tomorrow
    elif re.search(r"\bdomani\b", lower) or re.search(r"\btomorrow\b", lower):
        target_date = base_date + datetime.timedelta(days=1)
        desc_it = "domani"
        desc_en = "tomorrow"

    # 3. L'altro ieri / The day before yesterday
    elif re.search(r"\b(l['\s]altro\s+ieri|ieri\s+l['\s]altro|altro\s+ieri)\b", lower) or "day before yesterday" in lower:
        target_date = base_date - datetime.timedelta(days=2)
        desc_it = "l'altro ieri"
        desc_en = "the day before yesterday"

    # 4. Ieri / Yesterday
    elif re.search(r"\bieri\b", lower) or re.search(r"\byesterday\b", lower):
        target_date = base_date - datetime.timedelta(days=1)
        desc_it = "ieri"
        desc_en = "yesterday"

    # 5. Oggi / Today
    elif re.search(r"\boggi\b", lower) or re.search(r"\btoday\b", lower):
        target_date = base_date
        desc_it = "oggi"
        desc_en = "today"

    # 6. Offset Giorni (Days)
    elif m := re.search(r"\b(?:tra|fra)\s+(\d+|[a-zA-Z]+)\s+giorn[io]\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = base_date + datetime.timedelta(days=n)
        desc_it = f"tra {n} giorni" if n > 1 else "tra un giorno"
        desc_en = f"in {n} days" if n > 1 else "in 1 day"
    elif m := re.search(r"\b(\d+|[a-zA-Z]+)\s+giorn[io]\s+fa\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = base_date - datetime.timedelta(days=n)
        desc_it = f"{n} giorni fa" if n > 1 else "un giorno fa"
        desc_en = f"{n} days ago" if n > 1 else "1 day ago"
    elif m := re.search(r"\bin\s+(\d+|[a-zA-Z]+)\s+days?\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = base_date + datetime.timedelta(days=n)
        desc_it = f"tra {n} giorni" if n > 1 else "tra un giorno"
        desc_en = f"in {n} days" if n > 1 else "in 1 day"
    elif m := re.search(r"\b(\d+|[a-zA-Z]+)\s+days?\s+ago\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = base_date - datetime.timedelta(days=n)
        desc_it = f"{n} giorni fa" if n > 1 else "un giorno fa"
        desc_en = f"{n} days ago" if n > 1 else "1 day ago"

    # 7. Offset Settimane (Weeks)
    elif m := re.search(r"\b(?:tra|fra)\s+(\d+|[a-zA-Z]+)\s+settiman[ae]\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = base_date + datetime.timedelta(days=n * 7)
        desc_it = f"tra {n} settimane" if n > 1 else "tra una settimana"
        desc_en = f"in {n} weeks" if n > 1 else "in a week"
    elif re.search(r"\b(la\s+prossima\s+settimana|settimana\s+prossima|next\s+week)\b", lower):
        target_date = base_date + datetime.timedelta(days=7)
        desc_it = "la prossima settimana"
        desc_en = "next week"
    elif m := re.search(r"\bin\s+(\d+|[a-zA-Z]+)\s+weeks?\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = base_date + datetime.timedelta(days=n * 7)
        desc_it = f"tra {n} settimane" if n > 1 else "tra una settimana"
        desc_en = f"in {n} weeks" if n > 1 else "in a week"
    elif m := re.search(r"\b(\d+|[a-zA-Z]+)\s+settiman[ae]\s+fa\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = base_date - datetime.timedelta(days=n * 7)
        desc_it = f"{n} settimane fa" if n > 1 else "una settimana fa"
        desc_en = f"{n} weeks ago" if n > 1 else "1 week ago"
    elif m := re.search(r"\b(\d+|[a-zA-Z]+)\s+weeks?\s+ago\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = base_date - datetime.timedelta(days=n * 7)
        desc_it = f"{n} settimane fa" if n > 1 else "una settimana fa"
        desc_en = f"{n} weeks ago" if n > 1 else "1 week ago"

    # 8. Offset Mesi (Months)
    elif m := re.search(r"\b(?:tra|fra)\s+(\d+|[a-zA-Z]+)\s+mes[ie]\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = _add_months(base_date, n)
        desc_it = f"tra {n} mesi" if n > 1 else "tra un mese"
        desc_en = f"in {n} months" if n > 1 else "in a month"
    elif m := re.search(r"\bin\s+(\d+|[a-zA-Z]+)\s+months?\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = _add_months(base_date, n)
        desc_it = f"tra {n} mesi" if n > 1 else "tra un mese"
        desc_en = f"in {n} months" if n > 1 else "in a month"
    elif re.search(r"\b(il\s+prossimo\s+mese|mese\s+prossimo|next\s+month)\b", lower):
        target_date = _add_months(base_date, 1)
        desc_it = "il mese prossimo"
        desc_en = "next month"
    elif m := re.search(r"\b(\d+|[a-zA-Z]+)\s+mes[ie]\s+fa\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = _add_months(base_date, -n)
        desc_it = f"{n} mesi fa" if n > 1 else "un mese fa"
        desc_en = f"{n} months ago" if n > 1 else "1 month ago"
    elif m := re.search(r"\b(\d+|[a-zA-Z]+)\s+months?\s+ago\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = _add_months(base_date, -n)
        desc_it = f"{n} mesi fa" if n > 1 else "un mese fa"
        desc_en = f"{n} months ago" if n > 1 else "1 month ago"

    # 9. Offset Anni (Years)
    elif m := re.search(r"\b(?:tra|fra)\s+(\d+|[a-zA-Z]+)\s+ann[oi]\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = _add_months(base_date, n * 12)
        desc_it = f"tra {n} anni" if n > 1 else "tra un anno"
        desc_en = f"in {n} years" if n > 1 else "in a year"
    elif m := re.search(r"\bin\s+(\d+|[a-zA-Z]+)\s+years?\b", lower):
        n = _parse_it_number(m.group(1)) or 1
        target_date = _add_months(base_date, n * 12)
        desc_it = f"tra {n} anni" if n > 1 else "tra un anno"
        desc_en = f"in {n} years" if n > 1 else "in a year"

    # 10. Data di calendario esplicita (es. 25 dicembre, December 25th)
    if target_date is None:
        it_months = {
            "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
            "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12
        }
        for m_name, m_num in it_months.items():
            if m_name in lower:
                m_exp = re.search(r"\b(\d{1,2})\s+" + m_name + r"\b", lower) or re.search(r"\b" + m_name + r"\s+(\d{1,2})\b", lower)
                if m_exp:
                    day = int(m_exp.group(1))
                    year = base_date.year
                    try:
                        target_date = datetime.date(year, m_num, day)
                        desc_it = f"il {day} {m_name}"
                        desc_en = f"{m_name.capitalize()} {day}"
                        is_explicit = True
                        break
                    except ValueError:
                        pass

        if target_date is None:
            en_months = {
                "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
                "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12
            }
            for m_name, m_num in en_months.items():
                if m_name in lower:
                    m_exp = re.search(r"\b" + m_name + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b", lower) or re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + m_name + r"\b", lower)
                    if m_exp:
                        day = int(m_exp.group(1))
                        year = base_date.year
                        try:
                            target_date = datetime.date(year, m_num, day)
                            desc_it = f"il {day} {m_name}"
                            desc_en = f"{m_name.capitalize()} {day}"
                            is_explicit = True
                            break
                        except ValueError:
                            pass

    # Default su oggi se nessuna specifica temporale è fornita
    if target_date is None:
        target_date = base_date
        desc_it = "oggi"
        desc_en = "today"

    return {
        "target_date": target_date,
        "desc_it": desc_it,
        "desc_en": desc_en,
        "is_explicit": is_explicit,
    }


def detect_clock_date_intent(text: str) -> Optional[str]:
    """
    Rileva se l'utente chiede l'ora esatta ('time'), la data/giorno corrente o relativo ('date'),
    oppure entrambi combinati ('both') in Italiano o Inglese.
    """
    if not text:
        return None
    lower = text.lower().strip()

    time_patterns = [
        # Italian
        r"\bche\s+(?:ore\s+sono|ora\s+[eè]|orario\s+[eè])\b",
        r"\bdimmi\s+l['\s]ora\b",
        r"\b(?:qual\s+[eè]\s+l['\s]|dammi\s+l['\s])ora\b",
        r"^l['\s]ora(\s+esatta)?\.?$",
        r"\borario\b",
        # English
        r"\bwhat\s+(?:time\s+is\s+it|is\s+the\s+time)\b",
        r"\bwhat['\s]s\s+the\s+time\b",
        r"\btell\s+me\s+the\s+time\b",
        r"\bcurrent\s+time\b",
        r"\bwhat\s+time\b",
        r"^time\.?$",
    ]

    date_patterns = [
        # Italian
        r"\bche\s+(?:giorno|data)\b",
        r"\bqual\s+[eè]\s+(?:il\s+giorno|la\s+data)\b",
        r"\bquale\s+giorno\b",
        r"\bdata\s+di\s+oggi\b",
        r"\bdimmi\s+la\s+data\b",
        r"\bquanti\s+ne\s+abbiamo\b",
        r"\ba\s+che\s+giorno\s+siamo\b",
        r"\bquando\s+viene\b",
        r"\bquando\s+[eè]\b",
        r"\bdomani\s+che\s+giorno\b",
        r"\bdopodomani\s+che\s+giorno\b",
        r"\bieri\s+che\s+giorno\b",
        # English
        r"\bwhat\s+(?:day|date)\b",
        r"\bwhich\s+(?:day|date)\b",
        r"\bwhat['\s]s\s+today['\s]s\s+date\b",
        r"\bwhat\s+is\s+today['\s]s\s+date\b",
        r"\btell\s+me\s+the\s+date\b",
        r"\btell\s+me\s+the\s+day\b",
        r"\btoday['\s]s\s+date\b",
        r"\btomorrow\s+what\s+day\b",
        r"\byesterday\s+what\s+day\b",
        r"^date\.?$",
    ]

    has_time = any(re.search(p, lower) for p in time_patterns)
    has_date = any(re.search(p, lower) for p in date_patterns)

    # If the user asks for the time in a specific city/country (e.g. "in new york", "a tokyo"),
    # delegate the entire query to Gemini instead of returning local system time (or partial date-only).
    if has_time and re.search(
        r"\b(?:in|at|a|ad)\s+(?!the\s+moment\b|this\s+moment\b|casa\b|questo\s+momento\b|questo\s+istante\b)[a-zàèéìòù]{2,}",
        lower,
    ):
        return None

    if has_time and has_date:
        return "both"
    elif has_time:
        return "time"
    elif has_date:
        return "date"

    return None


def is_compound_ai_query(text: str) -> bool:
    """
    Rileva se una richiesta dell'utente è un comando composto multi-azione
    o combina azioni locali con capacità avanzate dell'AI (musica, calendario, meteo, PC slave),
    richiedendo l'orchestrazione cognitiva di Gemini invece del Fast Path locale.
    """
    if not text:
        return False
    lower = text.lower().strip()

    # Presenza di congiunzioni coordinative di azioni
    conjunction_patterns = [
        r"\b(e\s+poi|e\s+anche|poi|inoltre)\b",
        r"\b(and\s+then|and\s+also|after\s+that)\b",
        r"\b(and|e|ed)\b",
    ]
    has_conjunction = any(re.search(p, lower) for p in conjunction_patterns)
    if not has_conjunction:
        return False

    # Presenza di domini esterni gestiti dall'AI
    external_domains = [
        # Musica / Spotify
        r"\b(play|music|song|spotify|canzone|musica|suona|riproduci|traccia)\b",
        # Calendario & Task
        r"\b(calendar|calendario|eventi|appuntament[oi]|promemoria|task[s]?|compit[oi]|to-?do|impegn[oi])\b",
        # Meteo & Notizie
        r"\b(weather|meteo|previsioni|piove|sole|temperatura|notizie|news)\b",
        # Domande generali & Conoscenza
        r"\b(chi [eè]|who is|perch[eé]|why|come mai|spiegami|explain|cerca|search|raccontami|tell me about|cos['\s][eè]|what is)\b",
        # Comandi Slave PC
        r"\b(slave|computer|pc|spegni il pc|apri youtube|open youtube)\b",
    ]
    if any(re.search(p, lower) for p in external_domains):
        return True

    # Se sono concatenati più intenti fast-path distinti (es. Timer + Sveglia, Timer + Muto)
    intents_count = 0
    if detect_timer_intent(lower):
        intents_count += 1
    if detect_alarm_intent(lower):
        intents_count += 1
    if is_mute_intent(lower) or is_unmute_intent(lower):
        intents_count += 1
    if detect_security_mode_intent(lower):
        intents_count += 1
    if detect_telemetry_intent(lower):
        intents_count += 1

    if intents_count > 1:
        return True

    cd_intent = detect_clock_date_intent(lower)
    if cd_intent in ["time", "date"] and intents_count >= 1:
        return True

    return False


def _extract_trailing_speaker_target(text: str) -> Tuple[str, str]:
    """Splits an optional trailing 'su/on <speaker>' clause from a clean music command."""
    m = re.match(r"^(.*?)\s+(?:su|sul|sulla|in|on)\s+([a-z0-9àèéìòù _-]{2,28})$", text, re.IGNORECASE)
    if m and m.group(1).strip():
        return m.group(1).strip(), m.group(2).strip()
    return text.strip(), ""


def detect_music_fast_path(text: str, lang: str = "it") -> Optional[Dict[str, Any]]:
    """
    Tier-1 regex router for deterministic music controls and direct play requests.
    Returns None for vague/descriptive music requests so Gemini Brain can disambiguate them.
    """
    raw = re.sub(r"[?!.,;:]+$", "", (text or "").strip())
    raw = re.sub(r"\s+(?:per\s+favore|grazie|please|thanks)$", "", raw, flags=re.IGNORECASE).strip()
    if not raw:
        return None
    low = raw.lower()

    # 1. Pause / Stop music
    m = re.match(
        r"^(?:metti\s+(?:in\s+)?pausa|pausa(?:\s+(?:la\s+)?musica)?|ferma(?:\s+(?:la\s+)?musica)?|stop(?:\s+(?:la\s+)?musica|\s+music)?|pause(?:\s+music)?|stop\s+playing)(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("pause", target=tgt)
        return {"handled": True, "type": "music_pause", "reply": f"{get_random_dog_sound()} {res}"}

    # 2. Resume / Unpause
    m = re.match(
        r"^(?:riprendi(?:\s+(?:la\s+)?musica)?|continua(?:\s+(?:la\s+)?musica)?|togli\s+(?:la\s+)?pausa|resume(?:\s+music)?|unpause|play(?:\s+music)?|riproduci)(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("resume", target=tgt)
        return {"handled": True, "type": "music_resume", "reply": f"{get_random_dog_sound()} {res}"}

    # 3. Next / Skip
    m = re.match(
        r"^(?:prossima(?:\s+(?:canzone|traccia|brano))?|canzone\s+successiva|avanti|salta(?:\s+(?:questa\s+)?(?:canzone|traccia|brano))?|next(?:\s+(?:song|track))?|skip(?:\s+(?:song|track))?)(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("next", target=tgt)
        return {"handled": True, "type": "music_next", "reply": f"{get_random_dog_sound()} {res}"}

    # 4. Previous
    m = re.match(
        r"^(?:(?:canzone|traccia|brano)\s+precedente|precedente|indietro|torna\s+indietro|canzone\s+(?:di\s+)?prima|previous(?:\s+(?:song|track))?|prev|go\s+back)(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("previous", target=tgt)
        return {"handled": True, "type": "music_previous", "reply": f"{get_random_dog_sound()} {res}"}

    # 5. Restart current track
    m = re.match(
        r"^(?:ricomincia(?:\s+(?:la\s+)?(?:canzone|traccia|brano))?|da\s+capo|riparti\s+da\s+capo|restart(?:\s+(?:this\s+)?(?:song|track))?)(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("restart", target=tgt)
        return {"handled": True, "type": "music_restart", "reply": f"{get_random_dog_sound()} {res}"}

    # 6. Loop / Repeat
    m = re.match(
        r"^(?:ripeti\s+(?:questa\s+|la\s+)?(?:canzone|traccia|brano)|metti\s+in\s+loop(?:\s+(?:questa\s+|la\s+)?(?:canzone|traccia|brano))?|loop\s+(?:this\s+)?(?:song|track)|repeat\s+(?:this\s+)?(?:song|track))(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("loop", target=tgt, repeat_mode="track")
        return {"handled": True, "type": "music_loop", "reply": f"{get_random_dog_sound()} {res}"}

    m = re.match(
        r"^(?:ripeti\s+(?:la\s+)?(?:playlist|coda)|loop\s+(?:playlist|album|context)|repeat\s+(?:playlist|all))(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("loop", target=tgt, repeat_mode="context")
        return {"handled": True, "type": "music_loop", "reply": f"{get_random_dog_sound()} {res}"}

    m = re.match(
        r"^(?:(?:togli|disattiva|stop)\s+(?:il\s+)?(?:loop|ripeti|ripetizione)|(?:disable|turn\s+off)\s+(?:loop|repeat))(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("loop", target=tgt, repeat_mode="off")
        return {"handled": True, "type": "music_loop", "reply": f"{get_random_dog_sound()} {res}"}

    m = re.match(
        r"^(?:loop|ripeti|attiva\s+(?:il\s+)?loop|toggle\s+loop)(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("loop", target=tgt, repeat_mode="toggle")
        return {"handled": True, "type": "music_loop", "reply": f"{get_random_dog_sound()} {res}"}

    # 7. Shuffle
    m = re.match(
        r"^(?:(?:attiva|metti|togli|disattiva)?\s*(?:la\s+)?(?:riproduzione\s+casuale|modalit[aà]\s+casuale|casuale|shuffle)|shuffle(?:\s+(?:on|off))?)(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("shuffle", target=tgt)
        return {"handled": True, "type": "music_shuffle", "reply": f"{get_random_dog_sound()} {res}"}

    # 8. Volume controls
    m = re.match(r"^(?:alza|aumenta)\s+(?:il\s+)?volume(?:\s+della\s+musica)?(?:\s+(?:su|sul|sulla|on)\s+(.+))?$", low)
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("volume_up", target=tgt)
        return {"handled": True, "type": "music_volume", "reply": f"{get_random_dog_sound()} {res}"}

    m = re.match(r"^(?:abbassa|diminuisci|riduci)\s+(?:il\s+)?volume(?:\s+della\s+musica)?(?:\s+(?:su|sul|sulla|on)\s+(.+))?$", low)
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("volume_down", target=tgt)
        return {"handled": True, "type": "music_volume", "reply": f"{get_random_dog_sound()} {res}"}

    m = re.match(
        r"^(?:(?:metti|imposta|porta)\s+(?:il\s+)?volume(?:\s+a|\s+al)?|volume(?:\s+a|\s+al)?)\s+(\d{1,3})\s*%?(?:\s+(?:su|sul|sulla|on)\s+(.+))?$",
        low,
    )
    if m:
        vol = max(0, min(100, int(m.group(1))))
        tgt = (m.group(2) or "").strip()
        res = media_control("set_volume", target=tgt, volume=vol)
        return {"handled": True, "type": "music_volume", "reply": f"{get_random_dog_sound()} {res}"}

    m = re.match(r"^(?:muta|silenzia)\s+(?:la\s+musica|spotify|lo\s+speaker|l[' ]audio)(?:\s+(?:su|sul|sulla|on)\s+(.+))?$", low)
    if m:
        tgt = (m.group(1) or "").strip()
        res = media_control("mute", target=tgt)
        return {"handled": True, "type": "music_volume", "reply": f"{get_random_dog_sound()} {res}"}

    # 9. Now playing
    if re.match(
        r"^(?:che\s+canzone\s+(?:[eè]|sta\s+suonando)(?:\s+questa)?|"
        r"cosa\s+(?:sto\s+ascoltando|stai\s+suonando|sta\s+suonando|sta\s+passando|ascolto)|"
        r"che\s+sto\s+ascoltando|"
        r"(?:qual\s+[eè]|come\s+si\s+chiama)\s+(?:questa|la)\s+(?:canzone|traccia|brano)|"
        r"titolo\s+(?:della\s+)?canzone|"
        r"what(?:'s|\s+is)\s+(?:playing|this\s+song)|what\s+(?:music|song|track)\s+is\s+(?:on|playing)|what\s+am\s+i\s+listening\s+to)$",
        low,
    ):
        res = get_now_playing(lang=lang)
        return {"handled": True, "type": "music_now_playing", "reply": f"{get_random_dog_sound()} {res}"}

    # 9b. Transfer / switch active speaker (e.g. 'usa sonos', 'passa su salotto', 'sposta sul pc')
    m = re.match(
        r"^(?:usa|passa\s+a|passa\s+su|sposta(?:\s+(?:la\s+)?musica)?\s+(?:su|sul|sulla|in)|trasferisci(?:\s+(?:la\s+)?musica)?\s+(?:su|sul|sulla|in)|metti\s+su|use|switch\s+to|move\s+to)\s+([a-z0-9àèéìòù _-]{2,28})$",
        low,
    )
    if m:
        tgt = m.group(1).strip()
        if tgt not in ("pausa", "muto", "silenzioso", "ripeti", "loop", "casuale", "shuffle"):
            res = media_control("transfer", target=tgt)
            return {"handled": True, "type": "music_transfer", "reply": f"{get_random_dog_sound()} {res}"}

    # 10. Direct Play (<title/artist> [su <speaker>] [con volume <N>%]) — delegate vague/descriptive requests to Gemini
    m = re.match(r"^(?:riproduci|metti|fammi\s+sentire|ascolta|play)\s+(.+)$", raw, re.IGNORECASE)
    if m:
        body = m.group(1).strip()
        requested_vol: Optional[int] = None
        vol_tail = re.search(r"\s+(?:con|al|a)\s+volume(?:\s+(?:al|a))?\s*(\d{1,3})\s*%?$", body, re.IGNORECASE)
        if vol_tail:
            requested_vol = max(0, min(100, int(vol_tail.group(1))))
            body = body[:vol_tail.start()].strip()

        query_part, tgt = _extract_trailing_speaker_target(body)
        q_low = query_part.lower()

        # Skip non-music system phrases so they never hijack play_music
        non_music_kws = ("timer", "sveglia", "alarm", "silenzioso", "modalità", "modalita", "restrict", "paranoid", "friendly", "telemetria")
        if any(k in q_low for k in non_music_kws):
            return None

        # Delegate vague, descriptive, or long conversational requests to Gemini Brain
        vague_markers = (
            "quella", "quello", "qualcosa", "una canzone", "un brano", "un po'", "un po ", "qualche",
            "che fa", "che dice", "sugli", "sulla", "simile", "famosa", "famoso", "something",
            "anything", "that song", "similar to", "rilassante", "triste", "allegra", "carica",
        )
        if any(vm in q_low for vm in vague_markers) or len(query_part.split()) > 6:
            return None

        kind = ""
        for prefix, k_val in (
            ("la playlist ", "playlist"),
            ("playlist ", "playlist"),
            ("l'album ", "album"),
            ("album ", "album"),
            ("l'artista ", "artist"),
            ("la canzone ", "track"),
            ("il brano ", "track"),
        ):
            if q_low.startswith(prefix):
                kind = k_val
                query_part = query_part[len(prefix):].strip()
                break

        if not query_part:
            return None

        res = play_music(query=query_part, target=tgt, kind=kind, volume=requested_vol)
        return {"handled": True, "type": "music_play", "reply": f"{get_random_dog_sound()} {res}"}

    return None


def handle_local_fast_path(
    text: str,
    is_authorized: bool = True,
    identity: str = "owner",
    security_mode: str = "friendly",
    similarity_score: float = 1.0,
    lang: Optional[str] = None,
    time_format: str = "24h",
) -> Optional[Dict[str, Any]]:
    """
    Tier-1 Local Fast Path / Intent Router (Bilingual Italian / English).
    Intercetta comandi deterministici (ora, data, ora+data, timer, sveglia, muto, smuto, telemetria, sicurezza)
    ed esegue l'azione all'istante in locale (<5ms) senza chiamare Gemini.
    Se rileva comandi composti complessi o multi-azione, cede il passo all'AI di Gemini.
    """
    if not text or not text.strip():
        return None

    # Guardrail: se il comando è composto e richiede l'orchestrazione di più azioni o capacità AI,
    # delega direttamente a Gemini Cognitive Brain
    if is_compound_ai_query(text):
        logger.info(f"[LOCAL FAST PATH] Compound multi-action query detected ('{text}'). Delegating to Gemini AI Brain.")
        return None

    if lang is None:
        lang = detect_language(text)

    # 1. Ora esatta e Data (supporta ora, data corrente, date relative come domani/tra n giorni/settimane, ed entrambe combinate)
    c_type = detect_clock_date_intent(text)
    if c_type == "both":
        now = datetime.datetime.now()
        time_str = format_clock_time(now, time_format, include_seconds=False)
        base_d = now.date()
        date_info = parse_relative_date(text, base_date=base_d)
        tgt_date = date_info["target_date"]
        desc_it = date_info["desc_it"]
        desc_en = date_info["desc_en"]
        sound = get_random_dog_sound()
        if lang == "en":
            f_en = tgt_date.strftime('%A, %B %d, %Y')
            if tgt_date == base_d:
                reply = f"{sound} It's {time_str} and today is {f_en}."
            elif tgt_date < base_d:
                reply = f"{sound} It's {time_str} and {desc_en} was {f_en}."
            else:
                reply = f"{sound} It's {time_str} and {desc_en} will be {f_en}."
        else:
            giorni = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
            mesi = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]
            g_str = giorni[tgt_date.weekday()]
            m_str = mesi[tgt_date.month - 1]
            f_it = f"{g_str} {tgt_date.day} {m_str} {tgt_date.year}"
            if tgt_date == base_d:
                reply = f"{sound} Sono le {time_str} e oggi è {f_it}."
            elif tgt_date < base_d:
                reply = f"{sound} Sono le {time_str} e {desc_it} era {f_it}."
            else:
                reply = f"{sound} Sono le {time_str} e {desc_it} sarà {f_it}."
        return {
            "handled": True,
            "type": "time_and_date",
            "reply": reply
        }
    elif c_type == "time":
        now = datetime.datetime.now()
        time_str = format_clock_time(now, time_format, include_seconds=False)
        sound = get_random_dog_sound()
        reply = f"{sound} It's {time_str}." if lang == "en" else f"{sound} Sono le {time_str}."
        return {
            "handled": True,
            "type": "time",
            "reply": reply
        }
    elif c_type == "date":
        now = datetime.datetime.now()
        base_d = now.date()
        date_info = parse_relative_date(text, base_date=base_d)
        tgt_date = date_info["target_date"]
        desc_it = date_info["desc_it"]
        desc_en = date_info["desc_en"]
        is_exp = date_info.get("is_explicit", False)
        sound = get_random_dog_sound()

        if lang == "en":
            f_en = tgt_date.strftime('%A, %B %d, %Y')
            if is_exp:
                weekday_en = tgt_date.strftime('%A')
                reply = f"{sound} {desc_en}, {tgt_date.year} will be {weekday_en}."
            elif tgt_date == base_d:
                reply = f"{sound} Today is {f_en}."
            elif tgt_date < base_d:
                cap = desc_en.capitalize()
                reply = f"{sound} {cap} was {f_en}."
            else:
                cap = desc_en.capitalize()
                if desc_en.startswith("in "):
                    reply = f"{sound} {cap} it will be {f_en}."
                else:
                    reply = f"{sound} {cap} will be {f_en}."
        else:
            giorni = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
            mesi = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]
            g_str = giorni[tgt_date.weekday()]
            m_str = mesi[tgt_date.month - 1]
            f_it = f"{g_str} {tgt_date.day} {m_str} {tgt_date.year}"

            if is_exp:
                cap = desc_it[0].upper() + desc_it[1:]
                reply = f"{sound} {cap} {tgt_date.year} sarà {g_str}."
            elif tgt_date == base_d:
                reply = f"{sound} Oggi è {f_it}."
            elif tgt_date < base_d:
                cap = desc_it[0].upper() + desc_it[1:]
                reply = f"{sound} {cap} era {f_it}."
            else:
                cap = desc_it[0].upper() + desc_it[1:]
                reply = f"{sound} {cap} sarà {f_it}."

        return {
            "handled": True,
            "type": "date",
            "reply": reply
        }

    # 2. Timer
    t_info = detect_timer_intent(text)
    if t_info:
        duration = t_info["duration_seconds"]
        lbl = t_info["label"]
        set_timer(duration_seconds=duration, label=lbl)
        mins = duration // 60
        secs = duration % 60
        sound = get_random_dog_sound()
        if lang == "en":
            parts = []
            if mins:
                parts.append(f"{mins} minutes" if mins > 1 else "one minute")
            if secs:
                parts.append(f"{secs} seconds" if secs > 1 else "one second")
            dur_text = " and ".join(parts) if parts else f"{duration} seconds"
            lbl_text = f" for {lbl}" if lbl and lbl.lower() != "timer" else ""
            reply = f"{sound} Timer set for {dur_text}{lbl_text}."
        else:
            if mins and not secs:
                dur_text = f"{mins} minuti" if mins > 1 else "un minuto"
            elif secs and not mins:
                dur_text = f"{secs} secondi"
            else:
                dur_text = f"{mins} minuti e {secs} secondi"
            lbl_text = f" per {lbl}" if lbl and lbl != "Timer" else ""
            reply = f"{sound} Timer impostato a {dur_text}{lbl_text}."
        return {
            "handled": True,
            "type": "set_timer",
            "reply": reply
        }

    # 3. Sveglia
    a_info = detect_alarm_intent(text)
    if a_info:
        t_str = a_info["time_str"]
        lbl = a_info["label"]
        set_alarm(time_str=t_str, label=lbl)
        sound = get_random_dog_sound()
        if lang == "en":
            lbl_text = f" for {lbl}" if lbl and lbl.lower() not in ["alarm", "sveglia"] else ""
            reply = f"{sound} Alarm set for {t_str}{lbl_text}."
        else:
            lbl_text = f" per {lbl}" if lbl and lbl != "Sveglia" else ""
            reply = f"{sound} Sveglia impostata per le {t_str}{lbl_text}."
        return {
            "handled": True,
            "type": "set_alarm",
            "reply": reply
        }

    # 4. Smuto / Riattivazione microfono (Priorità su muto per evitare fraintendimenti)
    if is_unmute_intent(text):
        if not is_authorized and security_mode in ["restrict", "paranoid"]:
            return {
                "handled": True,
                "type": "unmute_rejected",
                "reply": "*growl* Access denied. Only authorized users can unmute the microphone." if lang == "en" else "*growl* Accesso negato. Solo persone autorizzate possono riattivare il microfono."
            }
        set_mute_mode(enabled=False)
        sound = get_random_dog_sound()
        return {
            "handled": True,
            "type": "set_unmute",
            "reply": f"{sound} Microphones reactivated. I am listening again." if lang == "en" else f"{sound} Ricevuto, microfoni riattivati. Sono di nuovo in ascolto."
        }

    # 5. Muto / Disattiva microfono
    if is_mute_intent(text):
        if not is_authorized and security_mode in ["restrict", "paranoid"]:
            return {
                "handled": True,
                "type": "mute_rejected",
                "reply": "*growl* Access denied. Only authorized users can mute the microphone." if lang == "en" else "*growl* Accesso negato. Solo persone autorizzate possono disattivare il microfono."
            }
        set_mute_mode(enabled=True)
        sound = get_random_dog_sound()
        return {
            "handled": True,
            "type": "set_mute",
            "reply": f"{sound} Understood, going on mute. Remember you can only unmute me by tapping the button on the visor." if lang == "en" else f"{sound} Ricevuto, vado in muto. Ricordati che puoi riattivarmi solo premendo il pulsante sul visore."
        }

    # 6. Cambio Modalità di Sicurezza
    req_mode = detect_security_mode_intent(text)
    if req_mode:
        can_switch = False
        if security_mode == "friendly":
            can_switch = True
        elif security_mode == "restrict":
            can_switch = is_authorized
        elif security_mode == "paranoid":
            can_switch = is_authorized and (identity.lower() in ["owner", "admin_terminal"])

        if can_switch:
            set_security_mode(req_mode)
            sound = get_random_dog_sound()
            reply = f"{sound} Security mode switched to {req_mode.upper()}." if lang == "en" else f"{sound} Modalità di sicurezza impostata su {req_mode.upper()}."
            return {
                "handled": True,
                "type": "security_mode",
                "reply": reply
            }
        else:
            reply = f"*growl* Access denied. You are not authorized to modify security level in {security_mode.upper()} mode." if lang == "en" else f"*growl* Accesso negato. Non sei autorizzato a modificare il livello di sicurezza in modalità {security_mode.upper()}."
            return {
                "handled": True,
                "type": "security_mode_rejected",
                "reply": reply
            }

    # 7. Telemetria HUD
    telem = detect_telemetry_intent(text)
    if telem is not None:
        show = telem.get("show", True)
        tgt = telem.get("target", "slave")
        toggle_telemetry_hud(show=show, target=tgt)
        sound = get_random_dog_sound()
        if not show:
            reply = f"{sound} Telemetry HUD closed." if lang == "en" else f"{sound} Schermata telemetria chiusa."
            return {
                "handled": True,
                "type": "telemetry",
                "reply": reply
            }
        else:
            if lang == "en":
                node_str = "server" if tgt == "server" else ("kiosk" if tgt == "kiosk" else "slave computer")
                reply = f"{sound} {node_str.capitalize()} telemetry projected on visor."
            else:
                node_str = "del server" if tgt == "server" else ("del kiosk" if tgt == "kiosk" else "del computer slave")
                reply = f"{sound} Telemetria {node_str} proiettata sul visore."
            return {
                "handled": True,
                "type": "telemetry",
                "reply": reply
            }

    # 8. Voice Enrollment
    enroll = detect_enrollment_intent(text)
    if enroll is not None:
        pname = enroll.get("profile_name", "owner")
        can_enroll = is_authorized if security_mode == "friendly" else (is_authorized and identity.lower() in ["owner", "admin_terminal"])
        if can_enroll:
            enroll_voice_profile(profile_name=pname)
            sound = get_random_dog_sound()
            reply = f"{sound} Voice calibration session started for {pname}. Look at the visor." if lang == "en" else f"{sound} Sessione di calibrazione vocale avviata per {pname}. Guarda il visore."
            return {
                "handled": True,
                "type": "enrollment",
                "reply": reply
            }
        else:
            reply = "*growl* Access denied. You cannot recalibrate voice profiles." if lang == "en" else "*growl* Accesso negato. Non puoi ricalibrare i profili vocali."
            return {
                "handled": True,
                "type": "enrollment_rejected",
                "reply": reply
            }

    # 8. Music & Media Controls / Direct Play (0 API calls; vague requests fall through to Gemini)
    music_fast = detect_music_fast_path(text, lang=lang)
    if music_fast is not None:
        return music_fast

    return None


# Registry of tools exposed to Gemini function calling
REGISTERED_TOOLS: List[Callable[..., Any]] = [
    get_current_time,
    set_timer,
    set_alarm,
    get_system_status,
    get_server_telemetry,
    get_slave_telemetry,
    toggle_telemetry_hud,
    media_control,
    play_music,
    list_music_devices,
    get_now_playing,
    get_weather,
    get_air_quality,
    web_search,
    execute_slave_command,
    set_security_mode,
    set_mute_mode,
    enroll_voice_profile,
    add_task,
    list_tasks,
    complete_task,
    create_calendar_event,
    get_calendar_events,
]

# Lookup map for runtime dynamic dispatching
_TOOL_MAP: Dict[str, Callable[..., Any]] = {
    func.__name__: func for func in REGISTERED_TOOLS
}


def dispatch_tool_call(name: str, args: Dict[str, Any]) -> str:
    """
    Safely executes the requested tool function and returns output as string.
    """
    func = _TOOL_MAP.get(name)
    if not func:
        err_msg = f"Unknown command: '{name}'"
        logger.error(err_msg)
        return err_msg

    try:
        logger.info(f"[DISPATCH] Executing tool: '{name}' with args: {args}")
        result = func(**args)
        return str(result)
    except Exception as exc:
        err_msg = f"Error executing command '{name}': {exc}"
        logger.error(err_msg, exc_info=True)
        return err_msg
