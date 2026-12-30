"""
A-X-L Spotify Connect & Local Sonos Controller.
Handles Spotify OAuth2 (via .env credentials), Spotify Connect device discovery and
playback routing, and lightweight local UPnP/SSDP Sonos room discovery on the LAN.
"""

import base64
import colorsys
import difflib
import html
import io
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

logger = logging.getLogger("AXL-Spotify")

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
TOKEN_FILE = DATA_DIR / "spotify_token.json"
ZEROCONF_CREDS_FILE = DATA_DIR / "spotify_zeroconf_credentials.json"

SPOTIFY_AUTH_URL = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_API_BASE = "https://api.spotify.com/v1"


def is_album_theme_enabled() -> bool:
    """Returns True when dynamic album-art gradient theming is enabled via .env."""
    return os.getenv("AXL_MUSIC_ALBUM_THEME", "true").strip().lower() in ("1", "true", "yes", "on")


def _normalize_hud_hsv(h: float, s: float, v: float) -> Tuple[float, float, float]:
    """Adjusts a sampled HSV color so it pops cleanly on A-X-L's dark HUD."""
    if s >= 0.14:
        return h, max(0.48, min(0.92, s)), max(0.66, min(0.96, v))
    # Monochrome / B&W cover: give a subtle cool silver/cyan tint
    return 0.54, 0.22, max(0.70, min(0.92, v))


def _hsv_to_rgb255(h: float, s: float, v: float) -> Tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return int(round(r * 255)), int(round(g * 255)), int(round(b * 255))


@lru_cache(maxsize=64)
def extract_album_theme_colors(image_url: str) -> Optional[Dict[str, str]]:
    """
    Downloads the small album-art thumbnail, extracts 2 contrasting vibrant colors,
    and immediately frees the image bytes and Pillow objects from RAM.
    Only the tiny 4-string result dict is cached (max 64 entries).
    """
    if not image_url:
        return None
    try:
        from PIL import Image
    except ImportError:
        logger.warning("[MUSIC THEME] Pillow (PIL) is not installed in the active Python environment. Install it with: pip install Pillow")
        return None

    raw_bytes: Optional[bytes] = None
    try:
        resp = requests.get(image_url, timeout=3.0)
        if resp.status_code != 200 or not resp.content:
            resp.close()
            return None
        raw_bytes = resp.content
        resp.close()
        del resp

        with io.BytesIO(raw_bytes) as buf:
            with Image.open(buf) as img:
                small = img.convert("RGB").resize((24, 24), Image.Resampling.BILINEAR)
                quant = small.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
                palette = quant.getpalette() or []
                color_counts = quant.getcolors() or []
                small.close()
                quant.close()
        del raw_bytes
        raw_bytes = None

        candidates: List[Tuple[float, float, float, float]] = []
        for count, idx in color_counts:
            base = idx * 3
            if base + 2 >= len(palette):
                continue
            r, g, b = palette[base], palette[base + 1], palette[base + 2]
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            if v < 0.18:
                continue
            score = float(count) * (0.25 + s * 1.4) * (0.35 + v)
            candidates.append((score, h, s, v))

        if not candidates:
            return None

        candidates.sort(key=lambda item: item[0], reverse=True)
        _, h1, s1, v1 = candidates[0]
        nh1, ns1, nv1 = _normalize_hud_hsv(h1, s1, v1)

        c2_hsv: Optional[Tuple[float, float, float]] = None
        for _, h, s, v in candidates[1:]:
            hue_dist = min(abs(h - h1), 1.0 - abs(h - h1))
            if hue_dist >= 0.08:
                c2_hsv = _normalize_hud_hsv(h, s, v)
                break

        if c2_hsv is None:
            c2_hsv = ((nh1 + 0.09) % 1.0, min(0.95, ns1 * 1.05), max(0.55, nv1 * 0.80))

        r1, g1, b1 = _hsv_to_rgb255(nh1, ns1, nv1)
        r2, g2, b2 = _hsv_to_rgb255(*c2_hsv)
        return {
            "c1": f"#{r1:02x}{g1:02x}{b1:02x}",
            "c2": f"#{r2:02x}{g2:02x}{b2:02x}",
            "c1_rgb": f"{r1}, {g1}, {b1}",
            "c2_rgb": f"{r2}, {g2}, {b2}",
        }
    except Exception as exc:
        logger.debug(f"[MUSIC THEME] Album color extraction failed: {exc}")
        return None
    finally:
        if raw_bytes is not None:
            del raw_bytes

SPOTIFY_SCOPES = " ".join([
    "user-read-playback-state",
    "user-modify-playback-state",
    "user-read-currently-playing",
    "user-library-read",
    "user-library-modify",
])

# Common prepositions and filler words stripped when resolving a spoken target name
_TARGET_FILLER_WORDS = {
    "su", "sul", "sulla", "sullo", "sui", "sugli", "sulle",
    "in", "nel", "nella", "nello", "nei", "negli", "nelle",
    "da", "dal", "dalla", "dallo", "al", "alla", "allo",
    "on", "in", "at", "to", "the", "speaker", "speakers",
    "cassa", "casse", "altoparlante", "altoparlanti", "dispositivo", "device",
}

_KIOSK_TARGET_HINTS = {
    "kiosk", "android", "telefono", "cellulare", "smartphone", "galaxy", "a33", "phone", "mobile",
}
_PC_TARGET_HINTS = {
    "pc", "computer", "slave", "fedora", "linux", "windows", "laptop", "desktop", "workstation",
}
_BLUETOOTH_TARGET_HINTS = {
    "bluetooth", "bt", "cuffie", "auricolari", "headphones", "earbuds",
}


class SpotifyController:
    """Orchestrates Spotify Connect Web API calls and local Sonos LAN discovery."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sonos_cache: List[Dict[str, Any]] = []
        self._sonos_cache_ts: float = 0.0
        self._sonos_cache_ttl: float = 20.0
        self._kiosk_audio_outputs: List[Dict[str, Any]] = []
        self._oauth_states: Dict[str, float] = {}

    @property
    def client_id(self) -> str:
        return os.getenv("SPOTIFY_CLIENT_ID", "").strip()

    @property
    def client_secret(self) -> str:
        return os.getenv("SPOTIFY_CLIENT_SECRET", "").strip()

    @property
    def redirect_uri(self) -> str:
        return os.getenv("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8000/spotify/callback").strip()

    @property
    def market(self) -> str:
        return os.getenv("SPOTIFY_MARKET", "IT").strip().upper() or "IT"

    def is_configured(self) -> bool:
        """Returns True if Spotify Developer credentials are present in environment."""
        cid = self.client_id
        csec = self.client_secret
        if not cid or not csec:
            return False
        if cid.startswith("your_") or csec.startswith("your_"):
            return False
        return True

    def is_authenticated(self) -> bool:
        """Returns True if a saved OAuth token file with refresh_token exists."""
        token_data = self._load_token_data()
        return bool(token_data and (token_data.get("refresh_token") or token_data.get("access_token")))

    def update_kiosk_audio_outputs(self, outputs: Optional[List[Dict[str, Any]]]):
        """Stores audio output routes (e.g. Bluetooth A2DP speakers) reported by the Android Kiosk."""
        if isinstance(outputs, list):
            self._kiosk_audio_outputs = outputs

    def get_kiosk_audio_outputs(self) -> List[Dict[str, Any]]:
        """Returns the latest audio output routes reported by the Android Kiosk."""
        return list(self._kiosk_audio_outputs)

    def _get_device_aliases(self) -> Dict[str, str]:
        """Parses optional SPOTIFY_DEVICE_ALIASES env var (e.g. 'sonos=Salotto,camera=Bedroom')."""
        raw = os.getenv("SPOTIFY_DEVICE_ALIASES", "").strip()
        aliases: Dict[str, str] = {}
        if not raw:
            return aliases
        for pair in raw.split(","):
            if "=" in pair:
                k, v = pair.split("=", 1)
                k_clean = k.strip().lower()
                v_clean = v.strip()
                if k_clean and v_clean:
                    aliases[k_clean] = v_clean
        return aliases

    # ------------------------------------------------------------------
    # OAuth2 Token Storage & Refresh
    # ------------------------------------------------------------------

    def _load_token_data(self) -> Optional[Dict[str, Any]]:
        if not TOKEN_FILE.exists():
            return None
        try:
            with open(TOKEN_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            logger.warning(f"Failed reading Spotify token file: {exc}")
            return None

    def _save_token_data(self, data: Dict[str, Any]):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def get_authorize_url(self) -> str:
        """Generates the Spotify OAuth2 authorization URL for one-time user login."""
        if not self.is_configured():
            raise RuntimeError("SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET are not configured in .env")
        state = base64.urlsafe_b64encode(os.urandom(18)).decode("ascii").rstrip("=")
        self._oauth_states[state] = time.time()
        # Prune old states older than 15 minutes
        cutoff = time.time() - 900
        self._oauth_states = {k: v for k, v in self._oauth_states.items() if v >= cutoff}

        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": self.redirect_uri,
            "scope": SPOTIFY_SCOPES,
            "state": state,
            "show_dialog": "true",
        }
        return f"{SPOTIFY_AUTH_URL}?{urllib.parse.urlencode(params)}"

    def validate_oauth_state(self, state: Optional[str]) -> bool:
        """Checks whether the returned OAuth state matches an active login request."""
        if not state:
            return False
        ts = self._oauth_states.pop(state, None)
        if ts is None:
            return False
        return (time.time() - ts) <= 900

    def exchange_code(self, code: str) -> Dict[str, Any]:
        """Exchanges an OAuth2 authorization code for access and refresh tokens."""
        if not self.is_configured():
            raise RuntimeError("Spotify credentials not configured in .env")

        auth_header = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode("utf-8")).decode("ascii")
        resp = requests.post(
            SPOTIFY_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
            },
            headers={
                "Authorization": f"Basic {auth_header}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            timeout=10.0,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Spotify token exchange failed ({resp.status_code}): {resp.text}")

        payload = resp.json()
        expires_in = int(payload.get("expires_in", 3600))
        token_data = {
            "access_token": payload["access_token"],
            "refresh_token": payload.get("refresh_token"),
            "token_type": payload.get("token_type", "Bearer"),
            "scope": payload.get("scope", SPOTIFY_SCOPES),
            "expires_at": time.time() + expires_in,
        }
        with self._lock:
            self._save_token_data(token_data)
        logger.info("Spotify OAuth2 tokens saved successfully.")
        return token_data

    def _ensure_access_token(self) -> str:
        """Returns a valid Spotify access token, refreshing automatically when needed."""
        if not self.is_configured():
            raise RuntimeError("Spotify credentials missing in master_server/.env")

        with self._lock:
            token_data = self._load_token_data()
            if not token_data:
                raise RuntimeError("Spotify account not linked yet. Open /spotify/login in your browser.")

            access_token = token_data.get("access_token")
            expires_at = float(token_data.get("expires_at", 0))
            if access_token and (time.time() < expires_at - 60):
                return access_token

            refresh_token = token_data.get("refresh_token")
            if not refresh_token:
                raise RuntimeError("Spotify refresh token missing. Re-authorize via /spotify/login.")

            auth_header = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode("utf-8")).decode("ascii")
            resp = requests.post(
                SPOTIFY_TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
                headers={
                    "Authorization": f"Basic {auth_header}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                timeout=10.0,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Spotify token refresh failed ({resp.status_code}): {resp.text}")

            refreshed = resp.json()
            expires_in = int(refreshed.get("expires_in", 3600))
            token_data["access_token"] = refreshed["access_token"]
            if refreshed.get("refresh_token"):
                token_data["refresh_token"] = refreshed["refresh_token"]
            token_data["expires_at"] = time.time() + expires_in
            self._save_token_data(token_data)
            logger.debug("Spotify access token refreshed successfully.")
            return token_data["access_token"]

    def _api_request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        timeout: float = 8.0,
    ) -> requests.Response:
        """Executes an authenticated request against Spotify Web API with 401 retry."""
        token = self._ensure_access_token()
        url = f"{SPOTIFY_API_BASE}{path}"
        headers = {"Authorization": f"Bearer {token}"}
        resp = requests.request(method, url, headers=headers, params=params, json=json_body, timeout=timeout)

        # Force token refresh once on 401 Unauthorized
        if resp.status_code == 401:
            with self._lock:
                data = self._load_token_data() or {}
                data["expires_at"] = 0
                if data:
                    self._save_token_data(data)
            token = self._ensure_access_token()
            headers = {"Authorization": f"Bearer {token}"}
            resp = requests.request(method, url, headers=headers, params=params, json=json_body, timeout=timeout)

        return resp

    # ------------------------------------------------------------------
    # Local Sonos LAN Discovery & UPnP Control (Zero External Dependencies)
    # ------------------------------------------------------------------

    def discover_sonos_speakers(self, timeout: float = 1.5, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """
        Discovers Sonos speakers on the local Wi-Fi LAN using SSDP M-SEARCH.
        Retrieves room names, model names, and group coordinator topology.
        """
        now = time.time()
        if not force_refresh and self._sonos_cache_ts > 0 and (now - self._sonos_cache_ts) < self._sonos_cache_ttl:
            return list(self._sonos_cache)

        ssdp_msg = (
            "M-SEARCH * HTTP/1.1\r\n"
            "HOST: 239.255.255.250:1900\r\n"
            'MAN: "ssdp:discover"\r\n'
            "MX: 1\r\n"
            "ST: urn:schemas-upnp-org:device:ZonePlayer:1\r\n"
            "\r\n"
        ).encode("utf-8")

        locations: Dict[str, str] = {}
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            sock.settimeout(timeout)
            sock.sendto(ssdp_msg, ("239.255.255.250", 1900))

            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                remaining = max(0.05, deadline - time.monotonic())
                sock.settimeout(remaining)
                try:
                    raw_data, addr = sock.recvfrom(4096)
                except socket.timeout:
                    break
                text = raw_data.decode("utf-8", errors="ignore")
                if "sonos" not in text.lower() and "zoneplayer" not in text.lower():
                    continue
                loc_match = re.search(r"^LOCATION:\s*(.+)$", text, re.IGNORECASE | re.MULTILINE)
                if loc_match:
                    loc_url = loc_match.group(1).strip()
                    ip = addr[0]
                    locations[ip] = loc_url
        except OSError as exc:
            logger.debug(f"Sonos SSDP discovery error: {exc}")
        finally:
            sock.close()

        speakers: List[Dict[str, Any]] = []
        for ip, loc_url in locations.items():
            info = self._fetch_sonos_device_info(ip, loc_url)
            if info:
                speakers.append(info)

        # Enrich with stereo-pair / group coordinator info from the first reachable speaker
        if speakers:
            group_map = self._fetch_sonos_zone_groups(speakers[0]["ip"])
            for sp in speakers:
                uuid = sp.get("uuid", "")
                if uuid and uuid in group_map:
                    sp.update(group_map[uuid])

        self._sonos_cache = speakers
        self._sonos_cache_ts = time.time()
        if speakers:
            names = ", ".join(f"{s['room_name']} ({s['ip']})" for s in speakers)
            logger.info(f"[Sonos LAN] Discovered {len(speakers)} speaker(s): {names}")
        return list(speakers)

    def _fetch_sonos_device_info(self, ip: str, location_url: str) -> Optional[Dict[str, Any]]:
        """Reads roomName, modelName, and UUID from Sonos device_description.xml."""
        try:
            resp = requests.get(location_url, timeout=1.5)
            if resp.status_code != 200:
                return None
            root = ET.fromstring(resp.text)
            ns = {"upnp": "urn:schemas-upnp-org:device-1-0"}
            device = root.find("upnp:device", ns)
            if device is None:
                return None
            room_name = (device.findtext("upnp:roomName", default="", namespaces=ns) or "").strip()
            model_name = (device.findtext("upnp:modelName", default="Sonos", namespaces=ns) or "Sonos").strip()
            udn = (device.findtext("upnp:UDN", default="", namespaces=ns) or "").strip()
            uuid = udn.replace("uuid:", "")
            return {
                "ip": ip,
                "room_name": room_name or f"Sonos ({ip})",
                "model_name": model_name,
                "uuid": uuid,
                "is_coordinator": True,
                "visible": True,
                "group_rooms": [room_name] if room_name else [],
            }
        except Exception as exc:
            logger.debug(f"Failed fetching Sonos XML from {location_url}: {exc}")
            return None

    def _fetch_sonos_zone_groups(self, ip: str) -> Dict[str, Dict[str, Any]]:
        """Queries ZoneGroupTopology to identify stereo pairs and grouped speakers."""
        soap_body = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            "<s:Body>"
            '<u:GetZoneGroupState xmlns:u="urn:schemas-upnp-org:service:ZoneGroupTopology:1"/>'
            "</s:Body>"
            "</s:Envelope>"
        )
        try:
            resp = requests.post(
                f"http://{ip}:1400/ZoneGroupTopology/Control",
                data=soap_body.encode("utf-8"),
                headers={
                    "Content-Type": 'text/xml; charset="utf-8"',
                    "SOAPACTION": '"urn:schemas-upnp-org:service:ZoneGroupTopology:1#GetZoneGroupState"',
                },
                timeout=1.5,
            )
            if resp.status_code != 200:
                return {}
            env = ET.fromstring(resp.text)
            state_el = env.find(".//ZoneGroupState")
            if state_el is None or not state_el.text:
                return {}
            zg_root = ET.fromstring(html.unescape(state_el.text))
            mapping: Dict[str, Dict[str, Any]] = {}
            for group in zg_root.findall(".//ZoneGroup"):
                coord_uuid = group.attrib.get("Coordinator", "")
                members = group.findall("ZoneGroupMember")
                visible_rooms: List[str] = []
                for m in members:
                    if m.attrib.get("Invisible", "0") != "1":
                        zname = m.attrib.get("ZoneName", "").strip()
                        if zname and zname not in visible_rooms:
                            visible_rooms.append(zname)
                for m in members:
                    muuid = m.attrib.get("UUID", "")
                    if not muuid:
                        continue
                    mapping[muuid] = {
                        "coordinator_uuid": coord_uuid,
                        "is_coordinator": (muuid == coord_uuid),
                        "visible": m.attrib.get("Invisible", "0") != "1",
                        "group_rooms": visible_rooms,
                    }
            return mapping
        except Exception as exc:
            logger.debug(f"Failed querying Sonos ZoneGroupTopology on {ip}: {exc}")
            return {}

    def get_sonos_volume(self, ip: str) -> Optional[int]:
        """Reads current Master volume (0-100) directly from a Sonos speaker via UPnP."""
        try:
            envelope = (
                '<?xml version="1.0" encoding="utf-8"?>'
                '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
                "<s:Body>"
                '<u:GetVolume xmlns:u="urn:schemas-upnp-org:service:RenderingControl:1">'
                "<InstanceID>0</InstanceID><Channel>Master</Channel>"
                "</u:GetVolume>"
                "</s:Body>"
                "</s:Envelope>"
            )
            resp = requests.post(
                f"http://{ip}:1400/MediaRenderer/RenderingControl/Control",
                data=envelope.encode("utf-8"),
                headers={
                    "Content-Type": 'text/xml; charset="utf-8"',
                    "SOAPACTION": '"urn:schemas-upnp-org:service:RenderingControl:1#GetVolume"',
                },
                timeout=2.0,
            )
            if resp.status_code == 200:
                m = re.search(r"<CurrentVolume>(\d+)</CurrentVolume>", resp.text)
                if m:
                    return int(m.group(1))
        except Exception as exc:
            logger.debug(f"Sonos UPnP GetVolume failed on {ip}: {exc}")
        return None

    @staticmethod
    def _parse_hhmmss_to_ms(ts: str) -> int:
        """Converts Sonos UPnP HH:MM:SS string to milliseconds."""
        if not ts:
            return 0
        parts = ts.strip().split(":")
        try:
            if len(parts) == 3:
                return (int(parts[0]) * 3600 + int(parts[1]) * 60 + int(float(parts[2]))) * 1000
            if len(parts) == 2:
                return (int(parts[0]) * 60 + int(float(parts[1]))) * 1000
        except ValueError:
            return 0
        return 0

    def get_sonos_now_playing(self) -> Optional[Dict[str, Any]]:
        """
        Reads live playback state directly from an active Sonos coordinator on the Wi-Fi LAN
        via UPnP (`GetTransportInfo` + `GetPositionInfo` + `GetVolume`).
        Returns a normalized payload matching `get_current_playback()` or None if idle/unreachable.
        """
        sonos_list = self.discover_sonos_speakers(timeout=0.9, force_refresh=False)
        coordinators = [s for s in sonos_list if s.get("is_coordinator", True)] or sonos_list
        if not coordinators:
            return None

        def _soap(ip: str, action: str) -> Optional[str]:
            env = (
                '<?xml version="1.0" encoding="utf-8"?>'
                '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
                "<s:Body>"
                f'<u:{action} xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">'
                "<InstanceID>0</InstanceID>"
                f"</u:{action}>"
                "</s:Body></s:Envelope>"
            )
            r = requests.post(
                f"http://{ip}:1400/MediaRenderer/AVTransport/Control",
                data=env.encode("utf-8"),
                headers={
                    "Content-Type": 'text/xml; charset="utf-8"',
                    "SOAPACTION": f'"urn:schemas-upnp-org:service:AVTransport:1#{action}"',
                },
                timeout=1.2,
            )
            return r.text if r.status_code == 200 else None

        for sp in coordinators:
            ip = sp.get("ip")
            if not ip:
                continue
            try:
                ti_xml = _soap(ip, "GetTransportInfo")
                if not ti_xml:
                    continue
                m_state = re.search(r"<CurrentTransportState>([^<]+)</CurrentTransportState>", ti_xml)
                t_state = (m_state.group(1) if m_state else "").strip().upper()
                if t_state not in ("PLAYING", "TRANSITIONING", "PAUSED_PLAYBACK"):
                    continue

                pi_xml = _soap(ip, "GetPositionInfo")
                if not pi_xml:
                    continue
                m_meta = re.search(r"<TrackMetaData>(.*?)</TrackMetaData>", pi_xml, re.DOTALL)
                m_dur = re.search(r"<TrackDuration>([^<]+)</TrackDuration>", pi_xml)
                m_rel = re.search(r"<RelTime>([^<]+)</RelTime>", pi_xml)
                m_uri = re.search(r"<TrackURI>([^<]+)</TrackURI>", pi_xml)

                title, artist, album, art_url = "", "", "", ""
                if m_meta and m_meta.group(1):
                    didl_raw = html.unescape(m_meta.group(1)).strip()
                    if didl_raw and didl_raw != "NOT_IMPLEMENTED":
                        try:
                            droot = ET.fromstring(didl_raw)
                            for el in droot.iter():
                                tag = el.tag.split("}")[-1]
                                txt = (el.text or "").strip()
                                if not txt:
                                    continue
                                if tag == "title" and not title:
                                    title = txt
                                elif tag == "creator" and not artist:
                                    artist = txt
                                elif tag == "album" and not album:
                                    album = txt
                                elif tag == "albumArtURI" and not art_url:
                                    art_url = txt
                        except Exception:
                            pass

                if not title:
                    continue
                if art_url.startswith("/"):
                    art_url = f"http://{ip}:1400{art_url}"

                vol = self.get_sonos_volume(ip)
                return {
                    "playing": t_state in ("PLAYING", "TRANSITIONING"),
                    "track": title,
                    "track_uri": html.unescape(m_uri.group(1)) if m_uri else "",
                    "artists": artist or "Sonos LAN",
                    "album": album,
                    "album_art": art_url,
                    "device_id": sp.get("uuid", ip),
                    "device_name": sp.get("room_name", "Sonos"),
                    "device_type": "Speaker",
                    "supports_volume": True,
                    "volume_percent": vol if vol is not None else 50,
                    "repeat_state": "off",
                    "shuffle_state": False,
                    "progress_ms": self._parse_hhmmss_to_ms(m_rel.group(1) if m_rel else ""),
                    "duration_ms": self._parse_hhmmss_to_ms(m_dur.group(1) if m_dur else ""),
                    "timestamp": int(time.time() * 1000),
                    "source": "sonos_lan",
                    "sonos_ip": ip,
                }
            except Exception as exc:
                logger.debug(f"[Sonos LAN] get_sonos_now_playing failed on {ip}: {exc}")
        return None

    def control_sonos_upnp(
        self,
        ip: str,
        action: str,
        volume: Optional[int] = None,
        repeat_mode: Optional[str] = None,
        position_ms: Optional[int] = None,
    ) -> bool:
        """Executes basic UPnP AVTransport/RenderingControl actions directly on a Sonos speaker."""
        action_norm = action.lower().strip()
        try:
            if action_norm in ("play", "resume"):
                service = "AVTransport"
                soap_action = "Play"
                inner = "<InstanceID>0</InstanceID><Speed>1</Speed>"
            elif action_norm in ("pause", "stop"):
                service = "AVTransport"
                soap_action = "Pause"
                inner = "<InstanceID>0</InstanceID>"
            elif action_norm == "next":
                service = "AVTransport"
                soap_action = "Next"
                inner = "<InstanceID>0</InstanceID>"
            elif action_norm in ("prev", "previous"):
                service = "AVTransport"
                soap_action = "Previous"
                inner = "<InstanceID>0</InstanceID>"
            elif action_norm == "restart":
                service = "AVTransport"
                soap_action = "Seek"
                inner = "<InstanceID>0</InstanceID><Unit>REL_TIME</Unit><Target>00:00:00</Target>"
            elif action_norm == "seek" and position_ms is not None:
                service = "AVTransport"
                soap_action = "Seek"
                total_sec = max(0, int(position_ms) // 1000)
                hh = total_sec // 3600
                mm = (total_sec % 3600) // 60
                ss = total_sec % 60
                inner = f"<InstanceID>0</InstanceID><Unit>REL_TIME</Unit><Target>{hh:02d}:{mm:02d}:{ss:02d}</Target>"
            elif action_norm in ("shuffle", "random"):
                service = "AVTransport"
                soap_action = "SetPlayMode"
                inner = "<InstanceID>0</InstanceID><NewPlayMode>SHUFFLE</NewPlayMode>"
            elif action_norm in ("loop", "repeat", "loop_track", "loop_context", "loop_playlist", "loop_off"):
                service = "AVTransport"
                soap_action = "SetPlayMode"
                rm = (repeat_mode or "").lower().strip()
                if action_norm == "loop_track" or rm == "track":
                    play_mode = "REPEAT_ONE"
                elif action_norm in ("loop_context", "loop_playlist") or rm == "context":
                    play_mode = "REPEAT_ALL"
                else:
                    play_mode = "NORMAL"
                inner = f"<InstanceID>0</InstanceID><NewPlayMode>{play_mode}</NewPlayMode>"
            elif action_norm in ("set_volume", "volume_up", "volume_down", "mute"):
                service = "RenderingControl"
                soap_action = "SetVolume"
                if action_norm == "mute":
                    vol = 0
                elif action_norm == "set_volume" and volume is not None:
                    vol = max(0, min(100, int(volume)))
                else:
                    cur = self.get_sonos_volume(ip)
                    base = cur if cur is not None else 40
                    vol = min(100, base + 12) if action_norm == "volume_up" else max(0, base - 12)
                inner = f"<InstanceID>0</InstanceID><Channel>Master</Channel><DesiredVolume>{vol}</DesiredVolume>"
            else:
                return False

            envelope = (
                '<?xml version="1.0" encoding="utf-8"?>'
                '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
                "<s:Body>"
                f'<u:{soap_action} xmlns:u="urn:schemas-upnp-org:service:{service}:1">'
                f"{inner}"
                f"</u:{soap_action}>"
                "</s:Body>"
                "</s:Envelope>"
            )
            endpoint = f"http://{ip}:1400/MediaRenderer/{service}/Control"
            resp = requests.post(
                endpoint,
                data=envelope.encode("utf-8"),
                headers={
                    "Content-Type": 'text/xml; charset="utf-8"',
                    "SOAPACTION": f'"urn:schemas-upnp-org:service:{service}:1#{soap_action}"',
                },
                timeout=2.0,
            )
            return resp.status_code == 200
        except Exception as exc:
            logger.debug(f"Sonos UPnP control '{action}' failed on {ip}: {exc}")
            return False

    # ------------------------------------------------------------------
    # Device Resolution & Spotify Connect Discovery
    # ------------------------------------------------------------------

    def get_spotify_devices(self) -> List[Dict[str, Any]]:
        """Fetches available Spotify Connect devices from GET /v1/me/player/devices."""
        resp = self._api_request("GET", "/me/player/devices")
        if resp.status_code != 200:
            raise RuntimeError(f"Spotify devices query failed ({resp.status_code}): {resp.text}")
        devices = resp.json().get("devices", [])
        if devices:
            summary = ", ".join(
                f"{d.get('name')} [{d.get('type')}, active={d.get('is_active')}]"
                for d in devices
            )
            logger.info(f"[Spotify Connect] Devices: {summary}")
        else:
            logger.info("[Spotify Connect] No active devices returned by Spotify API.")
        return devices

    def discover_mdns_spotify_devices(self, timeout: float = 2.2) -> List[Dict[str, Any]]:
        """
        Discovers dormant/active Spotify Connect devices on the local Wi-Fi LAN
        via mDNS (`_spotify-connect._tcp`) + HTTP `getInfo`.
        Uses pure-Python `zeroconf` (Windows/macOS/Linux) with `avahi-browse` fallback on Linux.
        Detects Sonos, Sky Q / decoders, smart TVs, and receivers even in standby.
        """
        raw_endpoints: List[Tuple[str, str, int, str]] = []  # (service_name, ip, port, cpath)

        try:
            from zeroconf import ServiceBrowser, ServiceListener, Zeroconf

            discovered_names: List[str] = []
            lock = threading.Lock()

            class _SpotifyListener(ServiceListener):
                def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
                    with lock:
                        if name not in discovered_names:
                            discovered_names.append(name)

                def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
                    self.add_service(zc, type_, name)

                def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
                    return

            zc = Zeroconf()
            try:
                ServiceBrowser(zc, "_spotify-connect._tcp.local.", _SpotifyListener())
                time.sleep(max(0.6, min(timeout, 3.0)))
                with lock:
                    names_snapshot = list(discovered_names)
                for svc_name in names_snapshot:
                    info = zc.get_service_info("_spotify-connect._tcp.local.", svc_name, timeout=800)
                    if not info or not info.port:
                        continue
                    ipv4_list = [a for a in info.parsed_addresses() if ":" not in a]
                    if not ipv4_list:
                        continue
                    cpath = "/spotifyconnect"
                    for k, v in (info.properties or {}).items():
                        k_str = k.decode("utf-8", errors="ignore") if isinstance(k, bytes) else str(k)
                        if k_str.lower() == "cpath" and v is not None:
                            cpath = v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else str(v)
                            break
                    if not cpath.startswith("/"):
                        cpath = "/" + cpath
                    short_name = svc_name.removesuffix("._spotify-connect._tcp.local.")
                    raw_endpoints.append((short_name, ipv4_list[0], int(info.port), cpath))
            finally:
                zc.close()
        except ImportError:
            if not shutil.which("avahi-browse"):
                logger.debug("[Spotify mDNS] Neither 'zeroconf' package nor 'avahi-browse' is available.")
                return []
            try:
                proc = subprocess.run(
                    ["avahi-browse", "-rtpk", "_spotify-connect._tcp"],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
                if proc.returncode != 0 or not proc.stdout:
                    return []
            except Exception as exc:
                logger.debug(f"[Spotify mDNS] avahi-browse failed: {exc}")
                return []

            for line in proc.stdout.splitlines():
                # Avahi parseable resolved line format: =;iface;IPv4;service;_spotify-connect._tcp;domain;host;ip;port;txt
                if not line.startswith("=;"):
                    continue
                parts = line.split(";")
                if len(parts) < 10 or parts[2] != "IPv4":
                    continue
                service_name = parts[3]
                ip = parts[7].strip()
                port_str = parts[8].strip()
                txt_raw = ";".join(parts[9:])
                if not ip or not port_str:
                    continue
                cpath_match = re.search(r"CPath=([^\s\"';]+)", txt_raw, re.IGNORECASE)
                cpath = cpath_match.group(1) if cpath_match else "/spotifyconnect"
                if not cpath.startswith("/"):
                    cpath = "/" + cpath
                raw_endpoints.append((service_name, ip, int(port_str), cpath))
        except Exception as exc:
            logger.debug(f"[Spotify mDNS] zeroconf discovery failed: {exc}")
            return []

        found: List[Dict[str, Any]] = []
        seen_endpoints = set()
        for service_name, ip, port, cpath in raw_endpoints:
            endpoint = (ip, port, cpath)
            if endpoint in seen_endpoints:
                continue
            seen_endpoints.add(endpoint)

            info_json: Dict[str, Any] = {}
            try:
                r = requests.get(f"http://{ip}:{port}{cpath}", params={"action": "getInfo"}, timeout=1.5)
                if r.status_code == 200:
                    info_json = r.json()
            except Exception:
                pass

            found.append({
                "name": info_json.get("remoteName") or service_name,
                "device_id": info_json.get("deviceID", ""),
                "device_type": info_json.get("deviceType", ""),
                "brand": info_json.get("brandDisplayName", ""),
                "active_user": info_json.get("activeUser", ""),
                "ip": ip,
                "port": port,
                "cpath": cpath,
                "public_key": info_json.get("publicKey", ""),
                "has_zeroconf_key": bool(info_json.get("publicKey")),
            })
        return found

    def pair_zeroconf(self, timeout_sec: int = 60) -> Dict[str, Any]:
        """Runs temporary Zeroconf receiver to capture Spotify reusable credentials."""
        from spotify_zeroconf import run_pairing_server
        return run_pairing_server(ZEROCONF_CREDS_FILE, timeout_sec=timeout_sec)

    def _load_zeroconf_creds(self) -> Optional[Dict[str, Any]]:
        if not ZEROCONF_CREDS_FILE.exists():
            return None
        try:
            data = json.loads(ZEROCONF_CREDS_FILE.read_text(encoding="utf-8"))
            if data.get("username") and data.get("auth_data"):
                return data
        except Exception as exc:
            logger.debug(f"[Spotify ZC] Could not read credentials file: {exc}")
        return None

    def inspect_sonos_spotify_accounts(self) -> Dict[str, Any]:
        """
        Inspects discovered Sonos speakers on LAN for configured Spotify account slots (`sn`).
        Checks `/status/accounts` XML and active queue metadata so the user can pin `SONOS_SPOTIFY_SN` in `.env`.
        """
        sonos_list = self.discover_sonos_speakers(force_refresh=True)
        coordinators = [s for s in sonos_list if s.get("is_coordinator", True)] or sonos_list
        if not coordinators:
            return {"ok": False, "message": "No Sonos speakers detected on Wi-Fi LAN.", "accounts": []}

        sp = coordinators[0]
        ip = sp["ip"]
        accounts: List[Dict[str, str]] = []
        try:
            r = requests.get(f"http://{ip}:1400/status/accounts", timeout=2.0)
            if r.status_code == 200:
                root = ET.fromstring(r.text)
                for acc in root.findall(".//Account"):
                    acc_type = acc.attrib.get("Type", "")
                    sn = acc.attrib.get("SerialNum", "")
                    un = (acc.findtext("UN") or "").strip()
                    md = (acc.findtext("MD") or "").strip()
                    nickname = (acc.findtext("Nickname") or "").strip()
                    accounts.append({
                        "type": acc_type,
                        "sn": sn,
                        "username": un,
                        "nickname": nickname,
                        "metadata": md,
                        "is_spotify": acc_type in ("2311", "3079"),
                    })
        except Exception as exc:
            logger.debug(f"[Sonos Accounts] /status/accounts query failed on {ip}: {exc}")

        sid, cur_sn, cur_tok, forced = self._extract_sonos_spotify_service_params(ip)
        return {
            "ok": True,
            "room": sp.get("room_name", "Sonos"),
            "ip": ip,
            "accounts": [a for a in accounts if a.get("is_spotify")] or accounts,
            "active_queue_sid": sid,
            "active_queue_sn": cur_sn,
            "active_queue_token": cur_tok,
            "env_forced_sn": os.getenv("SONOS_SPOTIFY_SN", "").strip(),
            "forced": forced,
        }

    def _extract_sonos_spotify_service_params(self, ip: str) -> Tuple[str, str, str, bool]:
        """
        Resolves Sonos Spotify service parameters (sid, sn, desc token, is_forced).
        Priority:
        1. Explicit `SONOS_SPOTIFY_SN` (+ optional `SONOS_SPOTIFY_TOKEN` / `SONOS_SPOTIFY_SID`) in `.env`
           so A-X-L always locks to the configured household account instead of the last played account.
        2. Existing queue metadata on the Sonos coordinator (`GetPositionInfo` / `GetMediaInfo`).
        3. Standard Sonos Spotify defaults (`sid=9`, `sn=1`).
        """
        env_sn = os.getenv("SONOS_SPOTIFY_SN", "").strip()
        env_sid = os.getenv("SONOS_SPOTIFY_SID", "").strip() or "9"
        env_tok = os.getenv("SONOS_SPOTIFY_TOKEN", "").strip()

        sid, sn, token = env_sid, "1", env_tok or "SA_RINCON2311_X_#Svc2311-0-Token"
        forced = bool(env_sn)
        if forced:
            sn = env_sn

        for action in ("GetPositionInfo", "GetMediaInfo"):
            try:
                env = (
                    '<?xml version="1.0" encoding="utf-8"?>'
                    '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                    's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
                    "<s:Body>"
                    f'<u:{action} xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">'
                    "<InstanceID>0</InstanceID>"
                    f"</u:{action}>"
                    "</s:Body></s:Envelope>"
                )
                r = requests.post(
                    f"http://{ip}:1400/MediaRenderer/AVTransport/Control",
                    data=env.encode("utf-8"),
                    headers={
                        "Content-Type": 'text/xml; charset="utf-8"',
                        "SOAPACTION": f'"urn:schemas-upnp-org:service:AVTransport:1#{action}"',
                    },
                    timeout=1.5,
                )
                if r.status_code == 200:
                    unesc = html.unescape(r.text)
                    m_sid = re.search(r"[?&]sid=(\d+)", unesc)
                    m_sn = re.search(r"[?&]sn=(\d+)", unesc)
                    m_tok = re.search(r"(SA_RINCON\d+_[^<\s]+)", unesc)
                    if m_sid and not os.getenv("SONOS_SPOTIFY_SID", "").strip():
                        sid = m_sid.group(1)
                    if m_sn and not forced:
                        sn = m_sn.group(1)
                    if m_tok and not env_tok:
                        token = m_tok.group(1)
                    if m_sn or m_tok:
                        break
            except Exception:
                pass
        return sid, sn, token, forced

    def play_spotify_item_on_sonos_upnp(
        self,
        sonos_sp: Dict[str, Any],
        item: Dict[str, Any],
        volume: Optional[int] = None,
        override_sn: Optional[str] = None,
    ) -> bool:
        """
        Enqueues and plays a Spotify track/album/playlist URI directly on a Sonos coordinator
        via local UPnP AVTransport (`AddURIToQueue` + `Seek` + `Play`), setting volume first if requested.
        """
        ip = sonos_sp.get("ip")
        uuid = sonos_sp.get("uuid")
        if not ip or not item or not item.get("uri"):
            return False

        # 1. Apply requested volume BEFORE starting audio so it never blasts loud first
        if volume is not None:
            self.control_sonos_upnp(ip, "set_volume", volume=volume)

        uri = item["uri"]  # e.g. spotify:track:4AWyj6hDtrIrXu0REX6gKX
        parts = uri.split(":")
        if len(parts) < 3:
            return False
        kind = parts[1]
        sp_id = parts[2]
        enc_uri = urllib.parse.quote(f"spotify:{kind}:{sp_id}", safe="")

        sid, detected_sn, detected_token, is_forced = self._extract_sonos_spotify_service_params(ip)
        title_esc = html.escape(item.get("name") or "Spotify")

        if override_sn:
            sn_candidates = [str(override_sn).strip()]
        elif is_forced:
            # Lock strictly to the account pinned in SONOS_SPOTIFY_SN
            sn_candidates = [detected_sn]
        else:
            # Try detected sn first, then common Sonos account serial numbers (1..4)
            sn_candidates = [detected_sn] + [str(n) for n in (1, 2, 3, 4) if str(n) != detected_sn]
        for sn in sn_candidates:
            if kind == "track":
                sonos_uri = f"x-sonos-spotify:{enc_uri}?sid={sid}&flags=8224&sn={sn}"
                item_id = f"00032020{enc_uri}"
                upnp_class = "object.item.audioItem.musicTrack"
            elif kind == "album":
                sonos_uri = f"x-rincon-cpcontainer:1004206c{enc_uri}?sid={sid}&flags=8300&sn={sn}"
                item_id = f"1004206c{enc_uri}"
                upnp_class = "object.container.album.musicAlbum"
            elif kind == "playlist":
                sonos_uri = f"x-rincon-cpcontainer:1006206c{enc_uri}?sid={sid}&flags=8300&sn={sn}"
                item_id = f"1006206c{enc_uri}"
                upnp_class = "object.container.playlistContainer"
            else:
                return False

            didl = (
                '<DIDL-Lite xmlns:dc="http://purl.org/dc/elements/1.1/" '
                'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/" '
                'xmlns:r="urn:schemas-rinconnetworks-com:metadata-1-0/" '
                'xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/">'
                f'<item id="{item_id}" parentID="-1" restricted="true">'
                f"<dc:title>{title_esc}</dc:title>"
                f"<upnp:class>{upnp_class}</upnp:class>"
                f'<desc id="cdudn" nameSpace="urn:schemas-rinconnetworks-com:metadata-1-0/">{detected_token}</desc>'
                "</item></DIDL-Lite>"
            )
            didl_esc = html.escape(didl)
            uri_esc = html.escape(sonos_uri)

            add_env = (
                '<?xml version="1.0" encoding="utf-8"?>'
                '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
                "<s:Body>"
                '<u:AddURIToQueue xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">'
                "<InstanceID>0</InstanceID>"
                f"<EnqueuedURI>{uri_esc}</EnqueuedURI>"
                f"<EnqueuedURIMetaData>{didl_esc}</EnqueuedURIMetaData>"
                "<DesiredFirstTrackNumberEnqueued>0</DesiredFirstTrackNumberEnqueued>"
                "<EnqueueAsNext>1</EnqueueAsNext>"
                "</u:AddURIToQueue>"
                "</s:Body></s:Envelope>"
            )
            try:
                resp = requests.post(
                    f"http://{ip}:1400/MediaRenderer/AVTransport/Control",
                    data=add_env.encode("utf-8"),
                    headers={
                        "Content-Type": 'text/xml; charset="utf-8"',
                        "SOAPACTION": '"urn:schemas-upnp-org:service:AVTransport:1#AddURIToQueue"',
                    },
                    timeout=2.5,
                )
                if resp.status_code == 200:
                    m_tr = re.search(r"<FirstTrackNumberEnqueued>(\d+)</FirstTrackNumberEnqueued>", resp.text)
                    track_nr = m_tr.group(1) if m_tr else "1"
                    if uuid:
                        q_env = (
                            '<?xml version="1.0" encoding="utf-8"?>'
                            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
                            "<s:Body>"
                            '<u:SetAVTransportURI xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">'
                            "<InstanceID>0</InstanceID>"
                            f"<CurrentURI>x-rincon-queue:{uuid}#0</CurrentURI>"
                            "<CurrentURIMetaData></CurrentURIMetaData>"
                            "</u:SetAVTransportURI>"
                            "</s:Body></s:Envelope>"
                        )
                        requests.post(
                            f"http://{ip}:1400/MediaRenderer/AVTransport/Control",
                            data=q_env.encode("utf-8"),
                            headers={
                                "Content-Type": 'text/xml; charset="utf-8"',
                                "SOAPACTION": '"urn:schemas-upnp-org:service:AVTransport:1#SetAVTransportURI"',
                            },
                            timeout=2.0,
                        )
                    seek_env = (
                        '<?xml version="1.0" encoding="utf-8"?>'
                        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
                        "<s:Body>"
                        '<u:Seek xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">'
                        "<InstanceID>0</InstanceID>"
                        "<Unit>TRACK_NR</Unit>"
                        f"<Target>{track_nr}</Target>"
                        "</u:Seek>"
                        "</s:Body></s:Envelope>"
                    )
                    requests.post(
                        f"http://{ip}:1400/MediaRenderer/AVTransport/Control",
                        data=seek_env.encode("utf-8"),
                        headers={
                            "Content-Type": 'text/xml; charset="utf-8"',
                            "SOAPACTION": '"urn:schemas-upnp-org:service:AVTransport:1#Seek"',
                        },
                        timeout=2.0,
                    )
                    played = self.control_sonos_upnp(ip, "play")
                    logger.info(
                        f"[Sonos Direct Play] Enqueued '{item.get('name')}' ({uri}) on {ip} (track_nr={track_nr}, sn={sn}, play={played})"
                    )
                    return played
            except Exception as exc:
                logger.debug(f"[Sonos Direct Play] AddURIToQueue sn={sn} failed on {ip}: {exc}")
        return False

    def _wake_sonos_or_mdns_device(
        self,
        target: str,
        sonos_speakers: Optional[List[Dict[str, Any]]] = None,
        allow_upnp_resume: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        Attempts to wake a dormant Sonos/mDNS Spotify Connect speaker via Zeroconf `addUser`
        so it registers with Spotify Cloud (`/me/player/devices`).
        Only calls UPnP `Play` when `allow_upnp_resume=True` (no specific track URI requested)
        so it never resumes a stale track when the user asked for a specific song.
        """
        norm_t = self._normalize_target_text(target)
        sonos_list = sonos_speakers if sonos_speakers is not None else self.discover_sonos_speakers()

        # 1. Try mDNS Zeroconf `addUser` first (wakes Spotify Connect cleanly without resuming old tracks)
        mdns_devs = self.discover_mdns_spotify_devices()
        mdns_match = next(
            (
                d for d in mdns_devs
                if norm_t in (d.get("name") or "").lower()
                or norm_t in (d.get("brand") or "").lower()
                or ("sonos" in norm_t and "sonos" in (d.get("brand") or "").lower())
            ),
            None,
        )
        if mdns_match:
            logger.info(
                f"[Spotify mDNS] Found standby device '{mdns_match['name']}' "
                f"({mdns_match.get('brand') or mdns_match.get('device_type')}) at "
                f"{mdns_match['ip']}:{mdns_match['port']}{mdns_match['cpath']} "
                f"(activeUser='{mdns_match.get('active_user') or 'none'}')"
            )
            creds = self._load_zeroconf_creds()
            if creds and mdns_match.get("device_id") and mdns_match.get("public_key"):
                try:
                    from spotify_zeroconf import send_add_user
                    ok = send_add_user(
                        mdns_match["ip"],
                        mdns_match["port"],
                        mdns_match["cpath"],
                        mdns_match["device_id"],
                        mdns_match["public_key"],
                        creds,
                    )
                    logger.info(f"[Spotify ZC] addUser -> '{mdns_match['name']}' ok={ok}")
                    if ok:
                        for wait_sec in (1.0, 1.2, 1.2):
                            time.sleep(wait_sec)
                            devices = self.get_spotify_devices()
                            matched_dev, _, _ = self.resolve_device(
                                target, devices=devices, sonos_speakers=sonos_list
                            )
                            if matched_dev is not None:
                                return matched_dev
                except Exception as exc:
                    logger.warning(f"[Spotify ZC] Wake via addUser failed: {exc}")

        # 2. Only use bare UPnP Play when no specific song was requested (pure resume/wake)
        if allow_upnp_resume:
            coordinators = [s for s in sonos_list if s.get("is_coordinator", True)] or sonos_list
            lan_match = next(
                (
                    s for s in coordinators
                    if "sonos" in norm_t or norm_t in (s.get("room_name") or "").lower()
                ),
                None,
            )
            if lan_match and lan_match.get("ip"):
                played = self.control_sonos_upnp(lan_match["ip"], "play")
                logger.info(
                    f"[Spotify Wake] Sonos LAN '{lan_match.get('room_name')}' ({lan_match['ip']}) AVTransport Play={played}"
                )
                if played:
                    for wait_sec in (1.0, 1.2, 1.3):
                        time.sleep(wait_sec)
                        devices = self.get_spotify_devices()
                        matched_dev, _, _ = self.resolve_device(target, devices=devices, sonos_speakers=sonos_list)
                        if matched_dev is not None:
                            return matched_dev
        return None

    def list_available_speakers(self) -> Dict[str, Any]:
        """Combines Spotify Connect devices, local Sonos LAN speakers, mDNS standby devices, and Kiosk BT outputs."""
        sonos_lan = self.discover_sonos_speakers()
        mdns_lan = self.discover_mdns_spotify_devices()
        spotify_devices: List[Dict[str, Any]] = []
        spotify_error: Optional[str] = None

        if self.is_configured() and self.is_authenticated():
            try:
                spotify_devices = self.get_spotify_devices()
            except Exception as exc:
                spotify_error = str(exc)
        else:
            spotify_error = "Spotify OAuth not configured/linked yet."

        return {
            "spotify_devices": spotify_devices,
            "sonos_lan": sonos_lan,
            "mdns_lan": mdns_lan,
            "kiosk_audio_outputs": self.get_kiosk_audio_outputs(),
            "spotify_error": spotify_error,
        }

    @staticmethod
    def _normalize_target_text(target: Optional[str]) -> str:
        if not target:
            return ""
        clean = re.sub(r"[^\w\s\+\-]", " ", str(target).lower()).strip()
        tokens = [t for t in clean.split() if t not in _TARGET_FILLER_WORDS]
        return " ".join(tokens).strip()

    def _match_device_score(
        self,
        norm_target: str,
        device: Dict[str, Any],
        sonos_room_names: set,
    ) -> float:
        """Computes a [0.0, 1.0+] match score between a spoken target and a Spotify Connect device."""
        dev_name = (device.get("name") or "").lower().strip()
        dev_type = (device.get("type") or "").lower().strip()
        is_active = bool(device.get("is_active"))

        if not norm_target:
            return 0.0

        # Exact or full substring match on device name
        if norm_target == dev_name:
            return 1.0 + (0.05 if is_active else 0.0)
        if norm_target in dev_name or dev_name in norm_target:
            return 0.90 + (0.05 if is_active else 0.0)

        # Token overlap (e.g. "sonos salotto" vs "Salotto + Sala")
        target_tokens = set(norm_target.split())
        dev_tokens = set(re.split(r"[\s\+\-_/]+", dev_name))
        if target_tokens & dev_tokens:
            overlap = len(target_tokens & dev_tokens) / max(1, len(target_tokens))
            return 0.80 + (0.10 * overlap) + (0.03 if is_active else 0.0)

        # Special rule for "sonos": match discovered Sonos LAN room names or Speaker type
        if "sonos" in target_tokens:
            for rname in sonos_room_names:
                if rname and (rname in dev_name or dev_name in rname):
                    return 0.88 + (0.04 if is_active else 0.0)
            if dev_type == "speaker":
                return 0.78 + (0.04 if is_active else 0.0)

        # Special rule for Kiosk / Android smartphone target
        if target_tokens & _KIOSK_TARGET_HINTS:
            if dev_type == "smartphone" or any(k in dev_name for k in ("galaxy", "a33", "android", "sm-")):
                return 0.82 + (0.04 if is_active else 0.0)

        # Special rule for PC / Slave workstation target
        if target_tokens & _PC_TARGET_HINTS:
            if dev_type == "computer" or any(k in dev_name for k in ("fedora", "thinkpad", "desktop", "laptop", "pc")):
                return 0.82 + (0.04 if is_active else 0.0)

        # Special rule for Bluetooth speakers connected to Kiosk
        if target_tokens & _BLUETOOTH_TARGET_HINTS:
            for bt in self._kiosk_audio_outputs:
                bt_name = str(bt.get("name", "")).lower().strip()
                if bt_name and (bt_name in dev_name or any(tok in norm_target for tok in bt_name.split())):
                    return 0.86
            if dev_type == "smartphone":
                return 0.72

        # Fuzzy similarity fallback
        ratio = difflib.SequenceMatcher(None, norm_target, dev_name).ratio()
        return ratio if ratio >= 0.58 else 0.0

    def resolve_device(
        self,
        target: Optional[str],
        devices: Optional[List[Dict[str, Any]]] = None,
        sonos_speakers: Optional[List[Dict[str, Any]]] = None,
        prefer_speaker_default: bool = False,
    ) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], str]:
        """
        Resolves a requested speaker/device name to a Spotify Connect device dictionary.
        Returns (matched_device_or_None, all_spotify_devices, normalized_target).
        """
        if devices is None:
            devices = self.get_spotify_devices()
        if sonos_speakers is None:
            sonos_speakers = self.discover_sonos_speakers()

        norm_target = self._normalize_target_text(target)
        aliases = self._get_device_aliases()
        if norm_target in aliases:
            norm_target = aliases[norm_target].lower().strip()

        sonos_room_names = set()
        for sp in sonos_speakers:
            rname = (sp.get("room_name") or "").lower().strip()
            if rname:
                sonos_room_names.add(rname)
            for gr in sp.get("group_rooms", []):
                if gr:
                    sonos_room_names.add(gr.lower().strip())

        if not devices:
            return None, devices, norm_target

        # If no specific target was requested, honor SPOTIFY_DEFAULT_DEVICE first,
        # then prefer Sonos/Speaker when starting new playback, otherwise prefer active device.
        if not norm_target or norm_target in ("default", "auto", "qui", "here"):
            env_default = os.getenv("SPOTIFY_DEFAULT_DEVICE", "").strip()
            if env_default and prefer_speaker_default:
                default_norm = self._normalize_target_text(env_default)
                if default_norm:
                    best_env_dev = None
                    best_env_score = 0.0
                    for dev in devices:
                        sc = self._match_device_score(default_norm, dev, sonos_room_names)
                        if sc > best_env_score:
                            best_env_score = sc
                            best_env_dev = dev
                    if best_env_dev and best_env_score >= 0.58:
                        return best_env_dev, devices, norm_target

            speaker = next(
                (
                    d for d in devices
                    if (d.get("type") or "").lower() == "speaker"
                    or any(r in (d.get("name") or "").lower() for r in sonos_room_names)
                ),
                None,
            )
            active = next((d for d in devices if d.get("is_active")), None)

            if prefer_speaker_default and speaker is not None:
                return speaker, devices, norm_target
            if active is not None:
                return active, devices, norm_target
            if speaker is not None:
                return speaker, devices, norm_target
            return devices[0], devices, norm_target

        best_dev = None
        best_score = 0.0
        for dev in devices:
            score = self._match_device_score(norm_target, dev, sonos_room_names)
            if score > best_score:
                best_score = score
                best_dev = dev

        if best_dev and best_score >= 0.58:
            return best_dev, devices, norm_target
        return None, devices, norm_target

    # ------------------------------------------------------------------
    # Search & Playback Execution
    # ------------------------------------------------------------------

    def search_spotify(self, query: str, preferred_kind: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """
        Searches Spotify catalog and chooses the best track, artist, album, or playlist.
        """
        clean_q = (query or "").strip()
        if not clean_q:
            return None

        lower_q = clean_q.lower()
        norm_kind = (preferred_kind or "").lower().strip() or None
        search_q = clean_q

        if norm_kind is None:
            if lower_q.startswith("playlist "):
                norm_kind = "playlist"
                search_q = clean_q[len("playlist "):].strip()
            elif " playlist" in lower_q or "playlist di" in lower_q:
                norm_kind = "playlist"
            elif lower_q.startswith("album "):
                norm_kind = "album"
                search_q = clean_q[len("album "):].strip()
            elif lower_q.startswith("artista ") or lower_q.startswith("artist "):
                norm_kind = "artist"
                search_q = clean_q.split(maxsplit=1)[1].strip()
            elif lower_q.startswith("canzone ") or lower_q.startswith("track ") or lower_q.startswith("brano "):
                norm_kind = "track"
                search_q = clean_q.split(maxsplit=1)[1].strip()

        resp = self._api_request(
            "GET",
            "/search",
            params={
                "q": search_q,
                "type": "track,artist,playlist,album",
                "limit": 5,
                "market": self.market,
            },
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Spotify search failed ({resp.status_code}): {resp.text}")

        data = resp.json()
        tracks = [t for t in data.get("tracks", {}).get("items", []) if t]
        artists = [a for a in data.get("artists", {}).get("items", []) if a]
        playlists = [p for p in data.get("playlists", {}).get("items", []) if p]
        albums = [al for al in data.get("albums", {}).get("items", []) if al]

        if norm_kind == "playlist" and playlists:
            pl = playlists[0]
            return {
                "kind": "playlist",
                "uri": pl["uri"],
                "name": pl.get("name", search_q),
                "subtitle": (pl.get("owner") or {}).get("display_name", "Spotify"),
                "is_context": True,
            }

        if norm_kind == "album" and albums:
            al = albums[0]
            al_artists = ", ".join(a.get("name", "") for a in al.get("artists", []))
            return {
                "kind": "album",
                "uri": al["uri"],
                "name": al.get("name", search_q),
                "subtitle": al_artists,
                "is_context": True,
            }

        if norm_kind == "artist" and artists:
            top_artist = artists[0]
            return {
                "kind": "artist",
                "uri": top_artist["uri"],
                "name": top_artist.get("name", search_q),
                "subtitle": "Artista Spotify",
                "is_context": True,
            }

        # Auto-ranking: choose artist context only when the query matches the artist name
        # and does NOT clash with a matching track title (e.g. "Shut Up and Dance"),
        # unless the artist is clearly more popular than the top track.
        if norm_kind != "track" and artists:
            top_artist = artists[0]
            artist_name_norm = (top_artist.get("name") or "").lower().strip()
            q_norm = search_q.lower().strip()
            artist_matches = (
                artist_name_norm == q_norm
                or difflib.SequenceMatcher(None, artist_name_norm, q_norm).ratio() >= 0.90
            )
            if artist_matches:
                top_track = tracks[0] if tracks else None
                track_name_norm = (top_track.get("name") or "").lower().strip() if top_track else ""
                track_base_norm = re.sub(r"\s*[\(\[].*?[\)\]]|\s*-\s*remaster.*$", "", track_name_norm).strip()
                track_also_matches = bool(
                    top_track and (
                        track_name_norm == q_norm
                        or track_base_norm == q_norm
                        or difflib.SequenceMatcher(None, track_base_norm, q_norm).ratio() >= 0.90
                    )
                )
                artist_pop = int(top_artist.get("popularity") or 0)
                track_pop = int((top_track or {}).get("popularity") or 0)

                if not track_also_matches or (artist_pop > 0 and artist_pop >= track_pop + 10):
                    return {
                        "kind": "artist",
                        "uri": top_artist["uri"],
                        "name": top_artist.get("name", search_q),
                        "subtitle": "Artista Spotify",
                        "is_context": True,
                    }

        if tracks:
            tr = tracks[0]
            tr_artists = ", ".join(a.get("name", "") for a in tr.get("artists", []))
            album_uri = (tr.get("album") or {}).get("uri")
            return {
                "kind": "track",
                "uri": tr["uri"],
                "album_uri": album_uri,
                "name": tr.get("name", search_q),
                "subtitle": tr_artists,
                "is_context": False,
            }

        if playlists:
            pl = playlists[0]
            return {
                "kind": "playlist",
                "uri": pl["uri"],
                "name": pl.get("name", search_q),
                "subtitle": (pl.get("owner") or {}).get("display_name", "Spotify"),
                "is_context": True,
            }

        if albums:
            al = albums[0]
            al_artists = ", ".join(a.get("name", "") for a in al.get("artists", []))
            return {
                "kind": "album",
                "uri": al["uri"],
                "name": al.get("name", search_q),
                "subtitle": al_artists,
                "is_context": True,
            }

        return None

    def _start_playback_on_device_id(
        self,
        device_id: str,
        item: Optional[Dict[str, Any]] = None,
        is_active: bool = True,
    ) -> Tuple[bool, str]:
        """
        Starts or resumes playback on a specific Spotify Connect device_id.
        Transfers playback first if the device is sleeping and verifies that the
        requested track/context actually started instead of just resuming an old queue.
        """
        body: Optional[Dict[str, Any]] = None
        if item:
            if item.get("is_context"):
                if item.get("kind") == "album" or str(item.get("uri", "")).startswith("spotify:album:"):
                    body = {"context_uri": item["uri"], "offset": {"position": 0}, "position_ms": 0}
                else:
                    body = {"context_uri": item["uri"]}
            else:
                body = {"uris": [item["uri"]], "position_ms": 0}

        logger.info(
            f"[Spotify Play] Target device_id={device_id} (active={is_active}) | "
            f"Payload={body}"
        )

        # If an inactive/sleeping device is targeted with a specific URI, wake/transfer first
        # so Spotify Connect does not ignore the payload and resume a stale local queue.
        if body is not None and not is_active:
            tr_pre = self._api_request(
                "PUT",
                "/me/player",
                json_body={"device_ids": [device_id], "play": False},
            )
            logger.debug(f"[Spotify Play] Pre-play transfer status={tr_pre.status_code}")
            if tr_pre.status_code in (200, 202, 204):
                time.sleep(0.45)

        resp = self._api_request(
            "PUT",
            "/me/player/play",
            params={"device_id": device_id},
            json_body=body,
        )
        logger.info(f"[Spotify Play] PUT /me/player/play -> HTTP {resp.status_code}")

        if resp.status_code in (404, 502):
            tr_resp = self._api_request(
                "PUT",
                "/me/player",
                json_body={"device_ids": [device_id], "play": body is None},
            )
            if body is not None and tr_resp.status_code in (200, 202, 204):
                time.sleep(0.55)
                resp = self._api_request(
                    "PUT",
                    "/me/player/play",
                    params={"device_id": device_id},
                    json_body=body,
                )
                logger.info(f"[Spotify Play] Retry PUT /me/player/play -> HTTP {resp.status_code}")
            elif tr_resp.status_code in (200, 202, 204):
                return True, "OK"

        if resp.status_code not in (200, 202, 204):
            return False, f"HTTP {resp.status_code}: {resp.text}"

        # Guard against Spotify Connect mobile quirk: cold-waking or resuming a paused Android client
        # can return HTTP 204 while continuing the old queue instead of loading the requested URI.
        if item and item.get("uri"):
            expected_uri = item["uri"]

            def _fetch_mismatched_uri() -> Optional[str]:
                pb_resp = self._api_request("GET", "/me/player")
                if pb_resp.status_code != 200:
                    return None
                pb_data = pb_resp.json()
                playing_item_uri = (pb_data.get("item") or {}).get("uri", "")
                playing_ctx_uri = (pb_data.get("context") or {}).get("uri", "")
                if not item.get("is_context") and playing_item_uri and playing_item_uri != expected_uri:
                    return playing_item_uri
                if item.get("is_context") and playing_ctx_uri and playing_ctx_uri != expected_uri:
                    return playing_ctx_uri
                return None

            time.sleep(0.55)
            try:
                stale_uri = _fetch_mismatched_uri()
                if stale_uri:
                    logger.warning(
                        f"[Spotify Play] Device resumed stale track ({stale_uri}) "
                        f"instead of {expected_uri}; re-sending play payload."
                    )
                    # Passing parent album context_uri + offset often breaks Android Connect queue desync
                    retry_body = body
                    if not item.get("is_context") and item.get("album_uri"):
                        retry_body = {
                            "context_uri": item["album_uri"],
                            "offset": {"uri": expected_uri},
                        }
                    resp_retry = self._api_request(
                        "PUT",
                        "/me/player/play",
                        params={"device_id": device_id},
                        json_body=retry_body,
                    )
                    logger.info(f"[Spotify Play] Second-pass PUT /me/player/play -> HTTP {resp_retry.status_code}")

                    # Verify second pass; if still stuck on a single track, fall back to queue + next
                    if not item.get("is_context"):
                        time.sleep(0.55)
                        stale_uri_2 = _fetch_mismatched_uri()
                        if stale_uri_2:
                            logger.warning(
                                f"[Spotify Play] Device still on stale track ({stale_uri_2}); "
                                f"trying queue + next fallback for {expected_uri}."
                            )
                            q_resp = self._api_request(
                                "POST",
                                "/me/player/queue",
                                params={"uri": expected_uri, "device_id": device_id},
                            )
                            if q_resp.status_code in (200, 202, 204):
                                time.sleep(0.25)
                                n_resp = self._api_request(
                                    "POST",
                                    "/me/player/next",
                                    params={"device_id": device_id},
                                )
                                logger.info(
                                    f"[Spotify Play] Queue+Next fallback -> queue={q_resp.status_code}, next={n_resp.status_code}"
                                )
                                time.sleep(0.55)
                                stale_uri_3 = _fetch_mismatched_uri()
                                if stale_uri_3:
                                    return (
                                        False,
                                        f"Device resumed previous track ({stale_uri_3}) and ignored '{item.get('name', expected_uri)}'.",
                                    )
            except Exception as exc:
                logger.debug(f"[Spotify Play] Post-play verification skipped: {exc}")

        return True, "OK"

    def play_on_device(
        self,
        query: str = "",
        target: Optional[str] = None,
        dispatch_kiosk_intent: Optional[Callable[[Dict[str, Any]], None]] = None,
        preferred_kind: Optional[str] = None,
        volume: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Searches Spotify (if query is provided) and starts/transfers playback on the resolved speaker.
        """
        sonos_speakers = self.discover_sonos_speakers()
        devices = self.get_spotify_devices()
        matched_dev, all_devs, norm_target = self.resolve_device(
            target,
            devices=devices,
            sonos_speakers=sonos_speakers,
            prefer_speaker_default=True,
        )

        item = self.search_spotify(query, preferred_kind=preferred_kind) if query and query.strip() else None
        if query and query.strip() and not item:
            return {
                "ok": False,
                "reason": "no_results",
                "message": f"No Spotify results found for '{query}'.",
            }

        # If target refers to the Android Kiosk / phone / Bluetooth on phone and no Smartphone is active yet,
        # wake Spotify directly on the Android Kiosk via Intent and retry discovery briefly.
        target_tokens = set(norm_target.split())
        wants_kiosk = bool(target_tokens & (_KIOSK_TARGET_HINTS | _BLUETOOTH_TARGET_HINTS))
        if matched_dev is None and wants_kiosk and dispatch_kiosk_intent is not None:
            intent_payload: Dict[str, Any] = {
                "type": "INTENT",
                "action": "open_spotify",
                "query": query or "",
                "auto_play": True,
            }
            if item and item.get("uri"):
                intent_payload["uri"] = item["uri"]
            dispatch_kiosk_intent(intent_payload)
            return {
                "ok": True,
                "via": "kiosk_intent",
                "device_name": "Galaxy A33 Kiosk",
                "item": item,
                "message": (
                    f"Launched Spotify on Kiosk to play '{item['name']}'."
                    if item else "Opened Spotify on Kiosk."
                ),
            }

        if matched_dev is None and (norm_target or (not all_devs and sonos_speakers)):
            matched_dev = self._wake_sonos_or_mdns_device(
                target or norm_target or "sonos",
                sonos_speakers=sonos_speakers,
                allow_upnp_resume=(item is None),
            )

        # Direct Sonos UPnP queue+play fallback when Sonos is on Wi-Fi LAN but not registered on Spotify Connect cloud
        if matched_dev is None and item and sonos_speakers:
            coordinators = [s for s in sonos_speakers if s.get("is_coordinator", True)] or sonos_speakers
            lan_sonos = next(
                (
                    s for s in coordinators
                    if (not norm_target and not all_devs)
                    or "sonos" in norm_target
                    or norm_target in (s.get("room_name") or "").lower()
                ),
                None,
            )
            if lan_sonos and self.play_spotify_item_on_sonos_upnp(lan_sonos, item, volume=volume):
                room = lan_sonos.get("room_name", "Sonos")
                subtitle = f" by {item['subtitle']}" if item.get("subtitle") else ""
                vol_suffix = f" (volume {int(volume)}%)" if volume is not None else ""
                return {
                    "ok": True,
                    "via": "sonos_upnp",
                    "device_name": room,
                    "item": item,
                    "message": f"Playing '{item['name']}'{subtitle} on {room}{vol_suffix}.",
                }

        if matched_dev is None:
            avail_names = [d.get("name", "?") for d in all_devs]
            sonos_names = [s.get("room_name", "?") for s in sonos_speakers if s.get("visible", True)]
            if norm_target and sonos_names and not all_devs:
                return {
                    "ok": False,
                    "reason": "spotify_devices_sleeping",
                    "sonos_lan": sonos_names,
                    "message": (
                        f"Sonos speaker(s) visible on Wi-Fi ({', '.join(sonos_names)}), "
                        "but Spotify Connect shows no active devices yet. "
                        "Start Spotify once toward the speaker or open Spotify on your phone to wake the link."
                    ),
                }
            if norm_target:
                avail_str = ", ".join(avail_names) if avail_names else "none active"
                return {
                    "ok": False,
                    "reason": "device_not_found",
                    "available_devices": avail_names,
                    "sonos_lan": sonos_names,
                    "message": (
                        f"Speaker '{target}' not found among available Spotify devices "
                        f"(currently available: {avail_str})."
                    ),
                }
            return {
                "ok": False,
                "reason": "no_active_devices",
                "sonos_lan": sonos_names,
                "message": (
                    "No active Spotify Connect device at the moment. "
                    + (f"Sonos speakers visible on Wi-Fi: {', '.join(sonos_names)}." if sonos_names else "")
                ).strip(),
            }

        if volume is not None:
            vol_clamped = max(0, min(100, int(volume)))
            if not self._try_sonos_upnp_fallback(norm_target, sonos_speakers, "set_volume", volume=vol_clamped):
                self._api_request(
                    "PUT",
                    "/me/player/volume",
                    params={"device_id": matched_dev["id"], "volume_percent": vol_clamped},
                )

        ok, err_detail = self._start_playback_on_device_id(
            matched_dev["id"],
            item=item,
            is_active=bool(matched_dev.get("is_active")),
        )
        if not ok:
            return {
                "ok": False,
                "reason": "api_error",
                "device": matched_dev,
                "message": f"Spotify error starting playback on '{matched_dev.get('name')}': {err_detail}",
            }

        dev_name = matched_dev.get("name", "Speaker")
        if item:
            subtitle = f" by {item['subtitle']}" if item.get("subtitle") else ""
            msg = f"Playing '{item['name']}'{subtitle} on {dev_name}."
        else:
            msg = f"Music transferred and started on {dev_name}."

        return {
            "ok": True,
            "via": "spotify_connect",
            "device": matched_dev,
            "device_name": dev_name,
            "item": item,
            "message": msg,
        }

    def transfer_playback(self, target: str, play: bool = True) -> Dict[str, Any]:
        """Transfers currently active Spotify playback to the named speaker."""
        sonos_speakers = self.discover_sonos_speakers()
        devices = self.get_spotify_devices()
        matched_dev, all_devs, _ = self.resolve_device(target, devices=devices, sonos_speakers=sonos_speakers)

        if matched_dev is None:
            matched_dev = self._wake_sonos_or_mdns_device(target, sonos_speakers=sonos_speakers)

        if matched_dev is None:
            avail_str = ", ".join(d.get("name", "?") for d in all_devs) or "none"
            return {
                "ok": False,
                "message": f"Speaker '{target}' not found on Spotify Connect (available: {avail_str}).",
            }

        resp = self._api_request(
            "PUT",
            "/me/player",
            json_body={"device_ids": [matched_dev["id"]], "play": play},
        )
        if resp.status_code in (200, 202, 204):
            return {
                "ok": True,
                "device": matched_dev,
                "device_name": matched_dev.get("name", target),
                "message": f"Playback transferred to {matched_dev.get('name', target)}.",
            }
        return {
            "ok": False,
            "message": f"Unable to transfer playback to {matched_dev.get('name', target)} ({resp.status_code}).",
        }

    @staticmethod
    def _normalize_repeat_mode(mode: Optional[str]) -> str:
        """Normalizes repeat/loop mode aliases into 'track', 'context', 'off', or 'toggle'."""
        m = (mode or "").lower().strip()
        if m in ("track", "song", "canzone", "brano", "traccia", "one", "single", "uno"):
            return "track"
        if m in ("context", "playlist", "album", "all", "tutto", "tutta", "da capo"):
            return "context"
        if m in ("off", "none", "disattiva", "spegni", "spento", "false", "0"):
            return "off"
        return "toggle"

    def control_playback(
        self,
        action: str,
        target: Optional[str] = None,
        volume: Optional[int] = None,
        repeat_mode: Optional[str] = None,
        position_ms: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Controls playback (play, pause, next, previous, restart, seek, loop/repeat, volume) on Spotify Connect or Sonos LAN."""
        act = (action or "").lower().strip()
        fast_transport_acts = (
            "play", "resume", "pause", "stop", "next", "skip",
            "prev", "previous", "back", "restart", "rewind", "seek",
        )
        if not target and act in fast_transport_acts:
            # Fast-path active Spotify Connect transport controls without slow SSDP + /devices lookups
            sonos_speakers: Optional[List[Dict[str, Any]]] = None
            matched_dev = None
            norm_target = ""
            params: Dict[str, Any] = {}
            dev_label = "dispositivo attivo"
        else:
            sonos_speakers = self.discover_sonos_speakers()
            devices = self.get_spotify_devices()
            matched_dev, _, norm_target = self.resolve_device(target, devices=devices, sonos_speakers=sonos_speakers)

            params = {}
            if matched_dev and matched_dev.get("id"):
                params["device_id"] = matched_dev["id"]

            dev_label = matched_dev.get("name") if matched_dev else (target or "dispositivo attivo")

        if act in ("play", "resume"):
            resp = self._api_request("PUT", "/me/player/play", params=params)
        elif act in ("pause", "stop"):
            resp = self._api_request("PUT", "/me/player/pause", params=params)
        elif act in ("next", "skip"):
            resp = self._api_request("POST", "/me/player/next", params=params)
        elif act in ("prev", "previous", "back"):
            resp = self._api_request("POST", "/me/player/previous", params=params)
        elif act in ("restart", "rewind"):
            seek_params = dict(params)
            seek_params["position_ms"] = 0
            resp = self._api_request("PUT", "/me/player/seek", params=seek_params)
            if resp.status_code in (200, 202, 204):
                return {"ok": True, "message": f"Track restarted from beginning on {dev_label}."}
        elif act == "seek" and position_ms is not None:
            seek_params = dict(params)
            seek_params["position_ms"] = max(0, int(position_ms))
            resp = self._api_request("PUT", "/me/player/seek", params=seek_params)
            if resp.status_code in (200, 202, 204):
                return {"ok": True, "message": f"Playback position updated on {dev_label}."}
        elif act in ("loop", "repeat", "loop_track", "loop_context", "loop_playlist", "loop_off"):
            if act == "loop_track":
                resolved_repeat = "track"
            elif act in ("loop_context", "loop_playlist"):
                resolved_repeat = "context"
            elif act == "loop_off":
                resolved_repeat = "off"
            else:
                resolved_repeat = self._normalize_repeat_mode(repeat_mode)

            if resolved_repeat == "toggle":
                cur_state = "off"
                try:
                    cur_pb = self.get_current_playback()
                    cur_state = cur_pb.get("repeat_state", "off")
                except Exception:
                    pass
                cycle_map = {"off": "context", "context": "track", "track": "off"}
                resolved_repeat = cycle_map.get(cur_state, "context")

            rep_params = dict(params)
            rep_params["state"] = resolved_repeat
            resp = self._api_request("PUT", "/me/player/repeat", params=rep_params)
            if resp.status_code in (200, 202, 204):
                labels = {
                    "track": f"Track repeat enabled on {dev_label}.",
                    "context": f"Playlist/album repeat enabled on {dev_label}.",
                    "off": f"Repeat disabled on {dev_label}.",
                }
                return {
                    "ok": True,
                    "repeat_state": resolved_repeat,
                    "device_name": dev_label,
                    "message": labels[resolved_repeat],
                }
            if self._try_sonos_upnp_fallback(norm_target, sonos_speakers, act, repeat_mode=resolved_repeat):
                return {
                    "ok": True,
                    "repeat_state": resolved_repeat,
                    "device_name": dev_label,
                    "message": f"Repeat mode '{resolved_repeat}' set directly on Sonos.",
                }
            return {
                "ok": False,
                "message": f"Spotify error ({resp.status_code}) setting repeat '{resolved_repeat}' on {dev_label}: {resp.text}",
            }
        elif act in ("shuffle", "random", "casuale"):
            # Toggle shuffle state on active playlist/album playback unless explicitly specified
            target_shuffle: Optional[bool] = None
            m_rep = (repeat_mode or "").lower().strip()
            if m_rep in ("on", "true", "1", "attivo"):
                target_shuffle = True
            elif m_rep in ("off", "false", "0", "spento"):
                target_shuffle = False
            else:
                try:
                    cur_pb = self.get_current_playback()
                    target_shuffle = not bool(cur_pb.get("shuffle_state", False))
                except Exception:
                    target_shuffle = True

            shuf_params = dict(params)
            shuf_params["state"] = "true" if target_shuffle else "false"
            resp = self._api_request("PUT", "/me/player/shuffle", params=shuf_params)
            if resp.status_code in (200, 202, 204):
                return {
                    "ok": True,
                    "shuffle_state": target_shuffle,
                    "device_name": dev_label,
                    "message": (
                        f"Shuffle enabled on {dev_label}."
                        if target_shuffle
                        else f"Shuffle disabled on {dev_label}."
                    ),
                }
            return {
                "ok": False,
                "message": f"Shuffle unavailable on {dev_label} ({resp.status_code}).",
            }
        elif act in ("volume_up", "volume_down", "set_volume", "mute"):
            if matched_dev and matched_dev.get("supports_volume") is False:
                # Try direct Sonos UPnP first in case this is a Sonos room, otherwise report device limitation honestly
                if self._try_sonos_upnp_fallback(norm_target, sonos_speakers, "set_volume", volume):
                    return {"ok": True, "device_name": dev_label, "message": "Sonos volume set."}
                return {
                    "ok": False,
                    "volume_unsupported": True,
                    "device_name": dev_label,
                    "message": (
                        f"Spotify Connect does not allow remote volume control on {dev_label} "
                        "(device/app limitation)."
                    ),
                }
            target_vol = volume
            if target_vol is None:
                cur_vol = int((matched_dev or {}).get("volume_percent") or 50)
                if act == "volume_up":
                    target_vol = min(100, cur_vol + 15)
                elif act == "volume_down":
                    target_vol = max(0, cur_vol - 15)
                elif act == "mute":
                    target_vol = 0
                else:
                    target_vol = cur_vol
            target_vol = max(0, min(100, int(target_vol)))
            vol_params = dict(params)
            vol_params["volume_percent"] = target_vol
            resp = self._api_request("PUT", "/me/player/volume", params=vol_params)
            if resp.status_code in (200, 202, 204):
                return {"ok": True, "device_name": dev_label, "message": f"Volume on {dev_label} set to {target_vol}%."}
            # Local Sonos UPnP volume fallback if Spotify Connect volume is restricted
            if self._try_sonos_upnp_fallback(norm_target, sonos_speakers, act, volume=target_vol):
                return {"ok": True, "device_name": dev_label, "message": "Sonos volume adjusted via local LAN."}
            if resp.status_code == 403:
                return {
                    "ok": False,
                    "volume_unsupported": True,
                    "device_name": dev_label,
                    "message": (
                        f"Spotify Connect does not allow remote volume control on {dev_label} "
                        "(403: volume control disabled by device)."
                    ),
                }
            return {"ok": False, "device_name": dev_label, "message": f"Volume adjustment error on {dev_label} ({resp.status_code})."}
        else:
            return {"ok": False, "message": f"Unsupported media action: {action}"}

        if resp.status_code in (200, 202, 204):
            return {"ok": True, "message": f"Command '{act}' executed on {dev_label}."}

        # Fallback to direct Sonos UPnP if Spotify Connect failed for a Sonos speaker
        if sonos_speakers is None:
            sonos_speakers = self.discover_sonos_speakers()
        if self._try_sonos_upnp_fallback(norm_target, sonos_speakers, act, position_ms=position_ms):
            return {"ok": True, "message": f"Command '{act}' executed directly on Sonos."}

        return {
            "ok": False,
            "message": f"Spotify error ({resp.status_code}) executing '{act}' on {dev_label}: {resp.text}",
        }

    def _try_sonos_upnp_fallback(
        self,
        norm_target: str,
        sonos_speakers: List[Dict[str, Any]],
        action: str,
        volume: Optional[int] = None,
        repeat_mode: Optional[str] = None,
        position_ms: Optional[int] = None,
    ) -> bool:
        """Attempts direct local UPnP control if the target refers to a discovered Sonos speaker."""
        if not sonos_speakers:
            return False
        coordinators = [s for s in sonos_speakers if s.get("is_coordinator", True)] or sonos_speakers
        target_sp = None
        if not norm_target or "sonos" in norm_target:
            target_sp = coordinators[0]
        else:
            for sp in coordinators:
                if norm_target in sp.get("room_name", "").lower():
                    target_sp = sp
                    break
        if not target_sp:
            return False
        return self.control_sonos_upnp(
            target_sp["ip"],
            action,
            volume=volume,
            repeat_mode=repeat_mode,
            position_ms=position_ms,
        )

    def get_current_playback(self) -> Dict[str, Any]:
        """Fetches the currently playing track, repeat/shuffle state, and active Spotify Connect device."""
        resp = self._api_request("GET", "/me/player")
        if resp.status_code == 204:
            return {
                "playing": False,
                "track": "",
                "track_uri": "",
                "artists": "",
                "album": "",
                "album_art": "",
                "album_art_small": "",
                "device_id": "",
                "device_name": "",
                "device_type": "",
                "progress_ms": 0,
                "duration_ms": 0,
                "repeat_state": "off",
                "shuffle_state": False,
                "disallows": {},
                "message": "No active Spotify playback at the moment.",
            }
        if resp.status_code != 200:
            raise RuntimeError(f"Spotify playback query failed ({resp.status_code}): {resp.text}")

        data = resp.json()
        item = data.get("item") or {}
        album = item.get("album") or {}
        images = album.get("images") or []
        album_art = images[0].get("url", "") if images else ""
        album_art_small = images[-1].get("url", "") if images else ""
        device = data.get("device") or {}
        actions_obj = data.get("actions") or {}
        disallows = actions_obj.get("disallows") or {}
        artists = ", ".join(a.get("name", "") for a in item.get("artists", []))
        return {
            "playing": bool(data.get("is_playing")),
            "track": item.get("name", ""),
            "track_uri": item.get("uri", ""),
            "artists": artists,
            "album": album.get("name", ""),
            "album_art": album_art,
            "album_art_small": album_art_small,
            "device_id": device.get("id", ""),
            "device_name": device.get("name", ""),
            "device_type": device.get("type", ""),
            "supports_volume": device.get("supports_volume"),
            "volume_percent": device.get("volume_percent"),
            "repeat_state": data.get("repeat_state", "off"),
            "shuffle_state": bool(data.get("shuffle_state", False)),
            "disallows": disallows,
            "progress_ms": data.get("progress_ms", 0),
            "duration_ms": item.get("duration_ms", 0),
            "timestamp": int(time.time() * 1000),
        }

    def is_album_theme_enabled(self) -> bool:
        """Returns True when dynamic album-art gradient theming is enabled via .env."""
        return is_album_theme_enabled()

    def extract_album_theme_colors(self, image_url: str) -> Optional[Dict[str, str]]:
        """Extracts 2 vibrant gradient colors from the given album-art URL."""
        return extract_album_theme_colors(image_url)

    def save_track_to_liked(self, track_uri_or_id: str) -> Dict[str, Any]:
        """Saves a Spotify track to the user's Liked Songs ('Brani che ti piacciono')."""
        raw = urllib.parse.unquote(str(track_uri_or_id or "").strip())
        if not raw:
            return {"ok": False, "message": "Nessun brano attivo da salvare."}
        raw_clean = raw.split("?")[0].strip()
        track_id = raw_clean.split(":")[-1] if ":" in raw_clean else raw_clean
        if not re.fullmatch(r"[A-Za-z0-9]{10,40}", track_id):
            return {"ok": False, "message": f"ID brano Spotify non valido: {raw}"}
        track_uri = f"spotify:track:{track_id}"
        try:
            resp = self._api_request("PUT", "/me/library", params={"uris": track_uri})
        except Exception as exc:
            return {"ok": False, "message": str(exc)}
        if resp.status_code in (200, 201, 204):
            logger.info(f"[SPOTIFY LIKE] Saved track '{track_uri}' to Liked Songs.")
            return {"ok": True, "track_id": track_id, "message": "Aggiunto ai brani che ti piacciono."}
        if resp.status_code == 403:
            logger.warning("[SPOTIFY LIKE] 403 Forbidden: token missing 'user-library-modify' scope or restricted. Re-auth via /spotify/login.")
            return {
                "ok": False,
                "needs_reauth": True,
                "message": "Permesso Spotify mancante (user-library-modify): riautorizza su /spotify/login.",
            }
        return {"ok": False, "message": f"Spotify API error ({resp.status_code}): {resp.text}"}


# Singleton instance shared across commands, FastAPI endpoints, and admin console
spotify_controller = SpotifyController()
