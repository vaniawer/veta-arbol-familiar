#!/usr/bin/env python3
"""
Servidor local para el prototipo del Árbol Genealógico Interactivo ("Lienzo Familiar").
Ejecutar con: python3 server.py
Puerto por defecto: 8765
"""

import base64
import copy
import csv
import hashlib
import hmac
import html
import io
import json
import math
import mimetypes
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

try:
    from PIL import Image, ImageEnhance, ImageOps
    Image.MAX_IMAGE_PIXELS = 50_000_000
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"
UPLOADS_DIR = PUBLIC_DIR / "uploads"
DATA_FILE = BASE_DIR / "data" / "familia.json"
STATE_FILE = BASE_DIR / "data" / "familia_estado.json"
ENV_FILE = BASE_DIR / ".env"
if ENV_FILE.is_file():
    for _line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        _s = _line.strip()
        if _s and not _s.startswith("#") and "=" in _s:
            _k, _v = _s.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

HOST = (os.environ.get("HOST") or "0.0.0.0").strip()
PORT = int(os.environ.get("PORT", 8765))
MAX_BODY_BYTES = 25 * 1024 * 1024  # 25 MB máximo para peticiones JSON
MAX_VIDEO_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB máximo para carga binaria de video
MAX_AUDIO_DURATION_SECONDS = 600  # 10 minutos máximo por audio
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg", ".opus", ".webm", ".aac", ".flac"}
GITHUB_REPO_URL = "https://github.com/vaniawer/veta-arbol-familiar"
WEB_COMPATIBLE_VIDEO_CODECS = {"h264", "vp8", "vp9", "av1"}
DATA_LOCK = threading.RLock()
_TTS_CACHE = {}
_TTS_CACHE_LOCK = threading.Lock()
_TTS_CACHE_MAX = 64
OLLAMA_URL = (os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
OLLAMA_CONNECT_TIMEOUT = float(os.environ.get("OLLAMA_CONNECT_TIMEOUT") or "2.0")
SESSION_TTL_SECONDS = 30 * 24 * 3600
PIN_RATE_LOCK = threading.Lock()
PIN_ATTEMPTS = {}
PIN_MAX_FAILS = 5
PIN_WINDOW_SECONDS = 600
_SESSION_SECRET_CACHE = {"path": None, "secret": None}
HANDWRITING_OCR_PROMPT = (
    "Transcribí fielmente esta carta manuscrita en español conservando párrafos y puntuación. "
    "No inventes texto; si una palabra es ilegible, escribí [ilegible]. Devolvé únicamente la transcripción."
)
AUDIO_TRANSCRIPTION_PROMPT = (
    "Transcribí fielmente este audio familiar en español conservando puntuación natural y separando en párrafos claros. "
    "No inventes texto; si una parte es inaudible, escribí [inaudible]. Devolvé únicamente la transcripción."
)


def get_gemini_api_key():
    return (os.environ.get("GEMINI_API_KEY") or "").strip()


def get_gemini_model():
    return (os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()


def _format_gemini_http_error(exc, action_label="consultar"):
    if exc.code == 429:
        return "Cuota gratuita por minuto de Google Gemini alcanzada; reintentá en 1 minuto."
    if exc.code == 404:
        return f"El modelo '{get_gemini_model()}' no está disponible en Google Gemini (ajustá GEMINI_MODEL en .env)."
    if exc.code in (400, 401, 403):
        try:
            err_raw = exc.read().decode("utf-8", errors="replace")
            msg = ((json.loads(err_raw).get("error") or {}).get("message") or "").strip()
            if msg and "API key not valid" not in msg:
                return f"Error de Google Gemini ({exc.code}): {msg[:180]}"
        except Exception:
            pass
        return "Clave de Google Gemini inválida o sin permisos en Google AI Studio."
    return f"Error HTTP {exc.code} al {action_label} con Google Gemini."


def _find_edge_tts_bin():
    found = shutil.which("edge-tts")
    if found:
        return found
    candidate = Path.home() / ".local" / "bin" / "edge-tts"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def synthesize_tts_audio(text, voice="es-419+m3", speed=138, pitch=40):
    """Sintetiza voz en español usando edge-tts (neural) con caché RAM y fallback afinado a espeak-ng."""
    is_female = "+f" in str(voice or "").lower()
    cache_key = (text, "f" if is_female else "m")
    with _TTS_CACHE_LOCK:
        cached = _TTS_CACHE.get(cache_key)
        if cached:
            return cached

    edge_bin = _find_edge_tts_bin()
    if edge_bin:
        edge_voice = "es-AR-ElenaNeural" if is_female else "es-AR-TomasNeural"
        tmp_path = None
        try:
            # shortcut: edge-tts usa endpoint público de Microsoft Edge; si falla cae a espeak-ng (migrar a Piper local si deja de funcionar).
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                tmp_path = tmp.name
            proc = subprocess.run(
                [edge_bin, "--voice", edge_voice, "--text", text, "--write-media", tmp_path],
                capture_output=True,
                timeout=12,
            )
            if proc.returncode == 0 and os.path.isfile(tmp_path):
                mp3_bytes = Path(tmp_path).read_bytes()
                if mp3_bytes:
                    result = ("audio/mpeg", mp3_bytes)
                    with _TTS_CACHE_LOCK:
                        if len(_TTS_CACHE) >= _TTS_CACHE_MAX:
                            _TTS_CACHE.pop(next(iter(_TTS_CACHE)))
                        _TTS_CACHE[cache_key] = result
                    return result
        except Exception:
            pass
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    espeak_voice = "es-419+f4" if is_female else "es-419+m3"
    espeak_speed = 142 if is_female else 138
    espeak_pitch = 64 if is_female else 40
    proc = subprocess.run(
        ["espeak-ng", "-v", espeak_voice, "-s", str(espeak_speed), "-p", str(espeak_pitch), "--stdout", text],
        capture_output=True,
        timeout=10,
        check=True,
    )
    result = ("audio/wav", proc.stdout)
    with _TTS_CACHE_LOCK:
        if len(_TTS_CACHE) >= _TTS_CACHE_MAX:
            _TTS_CACHE.pop(next(iter(_TTS_CACHE)))
        _TTS_CACHE[cache_key] = result
    return result


def get_project_contact_url():
    """Devuelve la URL o correo de contacto del propietario del proyecto."""
    val = (os.environ.get("PROJECT_CONTACT_URL") or "").strip()
    if not val:
        return f"{GITHUB_REPO_URL}/issues"
    if "@" in val and "://" not in val and not val.lower().startswith("mailto:"):
        return f"mailto:{val}"
    if val.lower().startswith(("http://", "https://", "mailto:")):
        return val
    return f"{GITHUB_REPO_URL}/issues"


def get_owner_contacts():
    """Devuelve la lista de contactos directos configurados en .env para el panel lateral."""
    contacts = []
    email = (os.environ.get("OWNER_CONTACT_EMAIL") or "").strip()
    if email and "@" in email:
        contacts.append(
            {
                "type": "email",
                "label": "Correo",
                "value": email,
                "href": f"mailto:{email}",
            }
        )
    tg = (os.environ.get("OWNER_TELEGRAM_HANDLE") or "").strip().lstrip("@")
    if tg:
        contacts.append(
            {
                "type": "telegram",
                "label": "Telegram",
                "value": f"@{tg}",
                "href": f"https://t.me/{tg}",
            }
        )
    wa = (os.environ.get("OWNER_WHATSAPP_URL") or "").strip()
    if wa.lower().startswith(("http://", "https://")):
        contacts.append(
            {
                "type": "whatsapp",
                "label": "WhatsApp",
                "value": "WhatsApp",
                "href": wa,
            }
        )
    return contacts


def probe_video_codec(file_path):
    """Detecta el códec de video con ffprobe sin transcodificar. Devuelve (codec, incompatible)."""
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin or not file_path:
        return None, False
    p = Path(file_path)
    if not p.is_file():
        return None, False
    try:
        res = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(p),
            ],
            capture_output=True,
            text=True,
            timeout=4,
        )
        if res.returncode != 0:
            return None, False
        lines = [ln.strip().lower() for ln in (res.stdout or "").splitlines() if ln.strip()]
        if not lines:
            return None, False
        codec = lines[0]
        return codec, (codec not in WEB_COMPATIBLE_VIDEO_CODECS)
    except Exception:
        return None, False


def probe_audio_duration(file_path):
    """Devuelve duración en segundos usando ffprobe, o None si no está disponible."""
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin or not file_path:
        return None
    p = Path(file_path)
    if not p.is_file():
        return None
    try:
        res = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(p),
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode != 0:
            return None
        val = float((res.stdout or "").strip().splitlines()[0])
        return val if (math.isfinite(val) and val > 0) else None
    except Exception:
        return None


def validate_audio_duration_bytes(raw_bytes, ext=".mp3"):
    """Valida que un audio en bytes no supere MAX_AUDIO_DURATION_SECONDS (10 minutos)."""
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext or ".mp3", delete=False) as tmp:
            tmp.write(raw_bytes)
            tmp_path = tmp.name
        dur = probe_audio_duration(tmp_path)
        if dur is not None and dur > MAX_AUDIO_DURATION_SECONDS + 5.0:
            return False, "El audio supera el límite máximo permitido de 10 minutos."
        return True, dur
    except Exception:
        return True, None
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _normalize_audio_mime(mime_type, ext=""):
    m = str(mime_type or "").strip().lower().split(";", 1)[0]
    ext_map = {
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".m4a": "audio/mp4",
        ".ogg": "audio/ogg",
        ".opus": "audio/ogg",
        ".webm": "audio/webm",
        ".aac": "audio/aac",
        ".flac": "audio/flac",
    }
    alias = {
        "audio/x-m4a": "audio/mp4",
        "audio/m4a": "audio/mp4",
        "audio/mp4": "audio/mp4",
        "audio/opus": "audio/ogg",
        "audio/mp3": "audio/mpeg",
        "audio/x-wav": "audio/wav",
    }
    if m in alias:
        return alias[m]
    if m.startswith("audio/"):
        return m
    return ext_map.get(str(ext or "").lower(), "audio/mpeg")


def _transcribe_audio_local_fallback(raw_bytes, ext=".mp3"):
    """Fallback offline interno en servidor (desactivado por defecto; se activa con LOCAL_STT_FALLBACK=1)."""
    if (os.environ.get("LOCAL_STT_FALLBACK") or "").strip() != "1":
        return {"ok": False, "error": "Fallback local de audio no habilitado."}
    custom_cmd = (os.environ.get("LOCAL_STT_CMD") or "").strip()
    whisper_bin = shutil.which("whisper")
    if not custom_cmd and not whisper_bin:
        return {"ok": False, "error": "Sin motor local de transcripción instalado."}
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            in_path = Path(tmpdir) / f"audio{ext or '.mp3'}"
            in_path.write_bytes(raw_bytes)
            if custom_cmd:
                import shlex
                cmd = [part.replace("{input}", str(in_path)) for part in shlex.split(custom_cmd)]
                if "{input}" not in custom_cmd:
                    cmd.append(str(in_path))
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                txt = (res.stdout or "").strip()
                if res.returncode == 0 and txt:
                    return {"ok": True, "text": txt, "engine": "local:stt"}
            elif whisper_bin:
                res = subprocess.run(
                    [whisper_bin, str(in_path), "--language", "es", "--output_format", "txt", "--output_dir", tmpdir],
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                txt_file = in_path.with_suffix(".txt")
                if res.returncode == 0 and txt_file.is_file():
                    txt = txt_file.read_text(encoding="utf-8", errors="replace").strip()
                    if txt:
                        return {"ok": True, "text": txt, "engine": "local:whisper"}
    except Exception as exc:
        return {"ok": False, "error": f"Error en transcripción local: {exc}"}
    return {"ok": False, "error": "El motor local no devolvió texto."}


def transcribe_audio_via_gemini(raw_bytes, mime_type, api_key, engine_tag="gemini:owner", ext=".mp3"):
    """Transcribe un audio familiar (<=10 min) usando Gemini Flash, con fallback local oculto opcional."""
    ok_dur, dur_or_err = validate_audio_duration_bytes(raw_bytes, ext=ext or ".mp3")
    if not ok_dur:
        return {"ok": False, "error": dur_or_err}

    norm_mime = _normalize_audio_mime(mime_type, ext)
    send_bytes = raw_bytes
    if len(send_bytes) > 14 * 1024 * 1024 and shutil.which("ffmpeg"):
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                in_f = Path(tmpdir) / f"in{ext or '.bin'}"
                out_f = Path(tmpdir) / "out.mp3"
                in_f.write_bytes(raw_bytes)
                cp = subprocess.run(
                    [shutil.which("ffmpeg"), "-y", "-i", str(in_f), "-ac", "1", "-b:a", "64k", str(out_f)],
                    capture_output=True,
                    timeout=30,
                )
                if cp.returncode == 0 and out_f.is_file() and out_f.stat().st_size > 0:
                    send_bytes = out_f.read_bytes()
                    norm_mime = "audio/mpeg"
        except Exception:
            pass

    if not api_key:
        local_res = _transcribe_audio_local_fallback(send_bytes, ext=ext)
        if local_res.get("ok"):
            return local_res
        return {
            "ok": False,
            "error": "La transcripción automática de audio requiere Google Gemini (clave del propietario, clave BYOK o solicitud al propietario).",
        }

    b64_audio = base64.b64encode(send_bytes).decode("ascii")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{get_gemini_model()}:generateContent"
    payload = json.dumps(
        {
            "contents": [
                {
                    "parts": [
                        {"text": AUDIO_TRANSCRIPTION_PROMPT},
                        {"inline_data": {"mime_type": norm_mime, "data": b64_audio}},
                    ]
                }
            ]
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        parts = (((body.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
        text = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
        if not text:
            return {"ok": False, "error": "Google Gemini no devolvió texto legible para este audio."}
        return {"ok": True, "text": text, "engine": engine_tag}
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 401, 403, 404, 429):
            return {"ok": False, "error": _format_gemini_http_error(exc, "transcribir")}
        local_res = _transcribe_audio_local_fallback(send_bytes, ext=ext)
        if local_res.get("ok"):
            return local_res
        return {"ok": False, "error": _format_gemini_http_error(exc, "transcribir")}
    except Exception as exc:
        local_res = _transcribe_audio_local_fallback(send_bytes, ext=ext)
        if local_res.get("ok"):
            return local_res
        return {"ok": False, "error": f"No se pudo conectar con Google Gemini: {exc}"}


def get_ollama_model():
    return (os.environ.get("OLLAMA_MODEL") or "gemma3:4b").strip()


def allow_demo_login():
    return os.environ.get("ALLOW_DEMO_LOGIN", "1").strip() == "1"


def trust_tailscale_serve():
    return os.environ.get("TRUST_TAILSCALE_SERVE", "0").strip() == "1"


def get_google_client_id():
    return (os.environ.get("GOOGLE_CLIENT_ID") or "").strip()


def is_clean_start():
    return os.environ.get("CLEAN_START", "0").strip() == "1" or bool(
        (os.environ.get("INITIAL_OWNER_EMAIL") or "").strip()
    )


def default_owner_email():
    init_owner = (os.environ.get("INITIAL_OWNER_EMAIL") or "").strip().lower()
    if init_owner:
        return init_owner
    return "" if is_clean_start() else "martin.alvarez@gmail.com"


def build_clean_initial_data():
    owner = (os.environ.get("INITIAL_OWNER_EMAIL") or "").strip().lower()
    if not is_google_user(owner):
        raise ValueError(
            "CLEAN_START=1 requiere definir INITIAL_OWNER_EMAIL con un correo de Google válido en .env."
        )
    family_name = (os.environ.get("INITIAL_FAMILY_NAME") or "Árbol Familiar").strip()[:80]
    founder_name = (os.environ.get("INITIAL_FOUNDER_NAME") or "Primer Integrante").strip()[:80]
    words = founder_name.split()
    initials = (words[0][0] + words[-1][0]).upper() if len(words) >= 2 else (founder_name[:2].upper() or "PI")
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", family_name).strip("_") or "Arbol_Familiar"
    return {
        "metadata": {
            "treeId": "default",
            "familyName": family_name,
            "ownerEmail": owner,
            "coEditors": [],
            "allowedEmails": [owner],
            "driveRootFolder": f"Mi Unidad / Archivo_{slug}",
            "accessCodes": [],
            "referenceGeneration": 1,
        },
        "members": [
            {
                "id": "fundador-default",
                "name": founder_name,
                "nickname": words[0] if words else founder_name,
                "role": "Fundador/a",
                "generation": 1,
                "branch": "paterna",
                "birthYear": "1950",
                "deathYear": "Presente",
                "birthPlace": "Argentina",
                "occupation": "Integrante inicial del árbol",
                "x": 420,
                "y": 220,
                "spouseId": None,
                "partnerships": [],
                "parentIds": [],
                "siblingIds": [],
                "avatarColor": "#8C4F30",
                "avatarInitials": initials,
                "avatarUrl": None,
                "bioAudioUrl": None,
                "voiceProfile": {
                    "pitch": 1.0,
                    "rate": 0.94,
                    "espeakVoice": "es-419+m1",
                    "espeakSpeed": 140,
                    "espeakPitch": 46,
                    "label": f"Voz en español de {founder_name}",
                    "sampleSource": "Síntesis de voz familiar",
                },
                "bio": "Podés editar esta ficha inicial con el botón ✏️ o agregar nuevos familiares desde el menú.",
                "milestones": [],
                "letters": [],
                "photos": [],
                "videos": [],
            }
        ],
        "historyLog": [
            {
                "id": f"log-{int(time.time() * 1000)}",
                "timestamp": now_str(),
                "actorEmail": owner,
                "actorRole": "Propietario",
                "category": "system",
                "summary": f"Creó el árbol familiar '{family_name}' desde cero",
                "details": f"Propietario inicial: {owner}",
            }
        ],
        "comments": [],
        "pendingApprovals": [],
        "userLayouts": {},
    }


def verify_google_id_token(credential):
    """Verifica el JWT ID Token emitido por Google Identity Services usando el endpoint tokeninfo."""
    client_id = get_google_client_id()
    if not client_id:
        raise ValueError("GOOGLE_CLIENT_ID no configurado en el servidor.")
    token = str(credential or "").strip()
    if not token or len(token) > 8192:
        raise ValueError("Token de Google inválido o vacío.")
    url = f"https://oauth2.googleapis.com/tokeninfo?id_token={quote(token, safe='')}"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            info = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Google rechazó el token ({exc.code}).") from exc
    except Exception as exc:
        raise ValueError(f"No se pudo verificar el token con Google: {exc}") from exc

    if info.get("aud") != client_id:
        raise ValueError("El token de Google no corresponde a esta aplicación (aud).")
    if info.get("iss") not in ("https://accounts.google.com", "accounts.google.com"):
        raise ValueError("Emisor de token inválido.")
    if str(info.get("email_verified", "")).lower() != "true":
        raise ValueError("La cuenta de Google no tiene el correo verificado.")
    try:
        exp = int(info.get("exp") or 0)
    except (TypeError, ValueError):
        exp = 0
    if exp <= int(time.time()):
        raise ValueError("El token de Google expiró. Volvé a iniciar sesión.")
    email = str(info.get("email") or "").strip().lower()
    if not is_google_user(email):
        raise ValueError("Correo de Google inválido.")
    return {
        "email": email,
        "name": str(info.get("name") or "").strip()[:80],
    }


def get_session_secret():
    env_sec = (os.environ.get("SESSION_SECRET") or "").strip()
    if env_sec:
        return env_sec.encode("utf-8")
    sec_path = STATE_FILE.parent / ".session_secret"
    with DATA_LOCK:
        if _SESSION_SECRET_CACHE["path"] == str(sec_path) and _SESSION_SECRET_CACHE["secret"]:
            return _SESSION_SECRET_CACHE["secret"]
        if sec_path.is_file():
            raw = sec_path.read_text(encoding="utf-8").strip()
            if raw:
                secret_bytes = raw.encode("utf-8")
                _SESSION_SECRET_CACHE["path"] = str(sec_path)
                _SESSION_SECRET_CACHE["secret"] = secret_bytes
                return secret_bytes
        sec_path.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_hex(32)
        sec_path.write_text(generated, encoding="utf-8")
        try:
            os.chmod(sec_path, 0o600)
        except OSError:
            pass
        secret_bytes = generated.encode("utf-8")
        _SESSION_SECRET_CACHE["path"] = str(sec_path)
        _SESSION_SECRET_CACHE["secret"] = secret_bytes
        return secret_bytes


def make_session_token(user_id, display_name="", ttl_seconds=SESSION_TTL_SECONDS, pin_tree_id=""):
    exp = int(time.time()) + max(60, int(ttl_seconds))
    payload_obj = {"u": str(user_id or "").strip().lower(), "n": str(display_name or "").strip(), "exp": exp}
    if pin_tree_id:
        payload_obj["t"] = normalize_tree_id(pin_tree_id)
    payload_bytes = json.dumps(payload_obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode("ascii").rstrip("=")
    sig = hmac.new(get_session_secret(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


def verify_session_token(token):
    raw = str(token or "").strip()
    if "." not in raw:
        return None
    payload_b64, sig = raw.split(".", 1)
    if not payload_b64 or len(sig) != 64:
        return None
    expected_sig = hmac.new(get_session_secret(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None
    try:
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        obj = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if not isinstance(obj, dict) or not obj.get("u"):
            return None
        if int(obj.get("exp", 0)) <= int(time.time()):
            return None
        return {
            "u": str(obj["u"]).strip().lower(),
            "n": str(obj.get("n") or "").strip(),
            "exp": int(obj["exp"]),
            "t": str(obj.get("t") or "").strip().lower(),
        }
    except Exception:
        return None


def compute_code_expiry_str(days=30):
    try:
        d = int(days)
    except (TypeError, ValueError):
        d = 30
    d = max(1, min(30, d))
    return (datetime.now() + timedelta(days=d)).strftime("%Y-%m-%d %H:%M")


def code_remaining_seconds(code_obj):
    if not isinstance(code_obj, dict):
        return 0
    exp_str = str(code_obj.get("expiresAt") or "").strip()
    if not exp_str:
        return 0
    try:
        exp_dt = datetime.strptime(exp_str, "%Y-%m-%d %H:%M")
        return (exp_dt - datetime.now()).total_seconds()
    except ValueError:
        return 0


def is_access_code_active(code_obj):
    return code_remaining_seconds(code_obj) > 0


def _check_pin_rate_limit(ip):
    now = time.time()
    cutoff = now - PIN_WINDOW_SECONDS
    with PIN_RATE_LOCK:
        if len(PIN_ATTEMPTS) > 256:
            stale_ips = [k for k, ts_list in PIN_ATTEMPTS.items() if not any(ts > cutoff for ts in ts_list)]
            for k in stale_ips:
                PIN_ATTEMPTS.pop(k, None)
        attempts = [ts for ts in PIN_ATTEMPTS.get(ip, []) if ts > cutoff]
        if attempts:
            PIN_ATTEMPTS[ip] = attempts
        else:
            PIN_ATTEMPTS.pop(ip, None)
        return len(attempts) < PIN_MAX_FAILS


def _record_pin_failure(ip):
    now = time.time()
    cutoff = now - PIN_WINDOW_SECONDS
    with PIN_RATE_LOCK:
        attempts = [ts for ts in PIN_ATTEMPTS.get(ip, []) if ts > cutoff]
        attempts.append(now)
        PIN_ATTEMPTS[ip] = attempts


def _clear_pin_failures(ip):
    with PIN_RATE_LOCK:
        PIN_ATTEMPTS.pop(ip, None)


class PayloadTooLargeError(Exception):
    pass


class BadJsonBodyError(Exception):
    pass


def now_str():
    return datetime.now().strftime("%d/%m/%Y %H:%M")


def default_history():
    return [
        {
            "id": "log-init-2",
            "timestamp": "04/11/2026 19:30",
            "actorEmail": "elena.conti@gmail.com",
            "actorRole": "Co-editor",
            "category": "media_uploaded",
            "summary": "Subió fotografía 'En el mostrador de la Relojería Il Tempo' a Google Drive",
            "details": "Familiar: Vittorio Conti · Optimizada a 15 KB",
        },
        {
            "id": "log-init-1",
            "timestamp": "04/11/2026 18:15",
            "actorEmail": "martin.alvarez@gmail.com",
            "actorRole": "Propietario",
            "category": "permissions_changed",
            "summary": "Creó el lienzo familiar y designó a elena.conti@gmail.com como Co-editora",
            "details": "12 integrantes iniciales cargados en 3 generaciones",
        },
    ]


def _normalize_ascii_initials(name):
    raw = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode("ascii")
    words = [re.sub(r"[^a-z]", "", w.lower()) for w in raw.split()]
    words = [w for w in words if w]
    if len(words) >= 2:
        return f"{words[0][0]}{words[-1][0]}"
    if len(words) == 1:
        return (words[0][:2] or "fm").ljust(2, words[0][0])
    return "fm"


def generate_media_ref_code(data, member, media_kind):
    kind_map = {
        "photo": "foto",
        "foto": "foto",
        "video": "video",
        "letter": "carta",
        "carta": "carta",
        "audio": "voz",
        "bio_audio": "voz",
        "letter_audio": "voz",
        "voz": "voz",
    }
    kind = kind_map.get(str(media_kind or "").lower(), "item")
    initials = _normalize_ascii_initials((member or {}).get("name") or "")
    try:
        gen = int((member or {}).get("generation", 1))
    except (TypeError, ValueError):
        gen = 1
    lvl = f"nivel{gen}" if gen >= 0 else f"nivelm{abs(gen)}"
    meta = data.setdefault("metadata", {})
    seq = int(meta.get("mediaSeq") or 0) + 1
    meta["mediaSeq"] = seq
    return f"{initials}-{lvl}-{kind}-{seq:04d}"


def ensure_data_defaults(data):
    data.setdefault("pendingApprovals", [])
    data.setdefault("historyLog", default_history())
    data.setdefault("readerComments", [])
    data.setdefault("userLayouts", {})
    meta = data.setdefault("metadata", {})
    meta.setdefault("mediaSeq", 0)
    if not isinstance(meta.get("accessCodes"), list):
        meta["accessCodes"] = []
    for code_obj in meta["accessCodes"]:
        if isinstance(code_obj, dict) and not str(code_obj.get("expiresAt") or "").strip():
            created_raw = str(code_obj.get("createdAt") or "").strip()
            migrated_exp = "1970-01-01 00:00"
            if created_raw:
                try:
                    c_dt = datetime.strptime(created_raw, "%d/%m/%Y %H:%M")
                    migrated_exp = (c_dt + timedelta(days=30)).strftime("%Y-%m-%d %H:%M")
                except ValueError:
                    pass
            code_obj["expiresAt"] = migrated_exp

    for member in data.get("members", []):
        if not isinstance(member, dict):
            continue
        for ph in member.get("photos", []):
            if isinstance(ph, dict) and not ph.get("refCode"):
                ph["refCode"] = generate_media_ref_code(data, member, "foto")
        for vid in member.get("videos", []):
            if isinstance(vid, dict) and not vid.get("refCode"):
                vid["refCode"] = generate_media_ref_code(data, member, "video")
        for ltr in member.get("letters", []):
            if isinstance(ltr, dict):
                if not ltr.get("refCode"):
                    ltr["refCode"] = generate_media_ref_code(data, member, "carta")
                if ltr.get("customAudioUrl") and not ltr.get("customAudioRefCode"):
                    ltr["customAudioRefCode"] = generate_media_ref_code(data, member, "voz")
        if member.get("bioAudioUrl") and not member.get("bioAudioRefCode"):
            member["bioAudioRefCode"] = generate_media_ref_code(data, member, "voz")
    return data


def _user_prefs_path():
    return STATE_FILE.parent / "user_prefs.json"


def load_user_prefs():
    with DATA_LOCK:
        p = _user_prefs_path()
        if p.is_file():
            try:
                loaded = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    return loaded
            except Exception:
                pass
        return {}


def save_user_prefs(prefs):
    with DATA_LOCK:
        p = _user_prefs_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = p.with_suffix(".json.tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(prefs, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_file, p)


def get_user_theme(user_email):
    clean = str(user_email or "").strip().lower()
    default_theme = {"mode": "system", "customColor": "#f4efe6"}
    if not clean:
        return default_theme
    prefs = load_user_prefs()
    user_entry = prefs.get(clean)
    if not isinstance(user_entry, dict):
        return default_theme
    t = user_entry.get("theme")
    if not isinstance(t, dict):
        return default_theme
    mode = t.get("mode") if t.get("mode") in ("system", "light", "dark", "custom") else "system"
    color = t.get("customColor") if re.match(r"^#[0-9a-fA-F]{6}$", str(t.get("customColor") or "")) else "#f4efe6"
    return {"mode": mode, "customColor": color.lower()}


def set_user_theme(user_email, mode, custom_color="#f4efe6"):
    clean = str(user_email or "").strip().lower()
    if mode not in ("system", "light", "dark", "custom"):
        raise BadJsonBodyError("Modo de tema inválido. Usá system, light, dark o custom.")
    color = str(custom_color or "#f4efe6").strip().lower()
    if not re.match(r"^#[0-9a-f]{6}$", color):
        raise BadJsonBodyError("Color personalizado inválido. Usá formato hexadecimal #RRGGBB.")
    theme = {"mode": mode, "customColor": color}
    with DATA_LOCK:
        prefs = load_user_prefs()
        entry = prefs.get(clean)
        if not isinstance(entry, dict):
            entry = {}
        entry["theme"] = theme
        prefs[clean] = entry
        save_user_prefs(prefs)
    return theme


def normalize_tree_id(raw_id):
    tid = str(raw_id or "default").strip().lower()
    if not tid or tid == "default":
        return "default"
    if not re.match(r"^[a-z0-9][a-z0-9_-]{0,47}$", tid):
        raise BadJsonBodyError("ID de árbol familiar inválido.")
    return tid


def _trees_index_path():
    return STATE_FILE.parent / "trees_index.json"


def _tree_file_path(tree_id):
    tid = normalize_tree_id(tree_id)
    return STATE_FILE if tid == "default" else STATE_FILE.parent / f"tree_{tid}.json"


def load_trees_index():
    """Catálogo de árboles familiares registrados (retrocompatible con default -> familia_estado.json)."""
    with DATA_LOCK:
        idx_file = _trees_index_path()
        trees = []
        if idx_file.exists():
            try:
                loaded = json.loads(idx_file.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    trees = loaded
            except Exception:
                trees = []
        if not any(t.get("id") == "default" for t in trees):
            default_meta = {}
            try:
                default_data = load_family_data("default")
                default_meta = default_data.get("metadata", {})
            except Exception:
                pass
            trees.insert(
                0,
                {
                    "id": "default",
                    "name": default_meta.get("familyName") or "Árbol Familiar",
                    "ownerEmail": default_meta.get("ownerEmail") or default_owner_email(),
                    "createdAt": "04/11/2026 18:15",
                },
            )
        return trees


_TREES_CACHE = {"sig": None, "trees": None, "upload_map": None}


def _invalidate_trees_cache():
    _TREES_CACHE["sig"] = None
    _TREES_CACHE["trees"] = None
    _TREES_CACHE["upload_map"] = None


def _get_cached_trees_and_uploads():
    """Cachea árboles y su índice de archivos subidos hasta la próxima escritura o cambio de directorio."""
    with DATA_LOCK:
        idx_file = _trees_index_path()
        files = [STATE_FILE, idx_file] + sorted(STATE_FILE.parent.glob("tree_*.json"))
        sig = (
            str(STATE_FILE),
            tuple((p.name, p.stat().st_mtime_ns if p.exists() else 0) for p in files),
        )
        if _TREES_CACHE["sig"] == sig and _TREES_CACHE["trees"] is not None:
            return _TREES_CACHE["trees"], _TREES_CACHE["upload_map"]

        trees_map = _load_all_trees_map()
        upload_map = {}

        def _reg(url, tid, requires_edit=False):
            if not url:
                return
            norm = "/" + str(url).strip().lstrip("./")
            if not norm or norm == "/":
                return
            refs = upload_map.setdefault(norm, set())
            refs.add((tid, bool(requires_edit)))

        for tid, tdata in trees_map.items():
            for m in tdata.get("members", []):
                _reg(m.get("avatarUrl"), tid)
                _reg(m.get("bioAudioUrl"), tid)
                for p in m.get("photos", []):
                    if isinstance(p, dict):
                        _reg(p.get("imageUrl"), tid)
                for v in m.get("videos", []):
                    if isinstance(v, dict):
                        _reg(v.get("videoUrl"), tid, requires_edit=(v.get("approvalStatus") == "pending"))
                for ltr in m.get("letters", []):
                    if isinstance(ltr, dict):
                        for k in ("scanImageUrl", "enhancedScanUrl", "documentUrl", "customAudioUrl"):
                            _reg(ltr.get(k), tid)

        _TREES_CACHE["sig"] = sig
        _TREES_CACHE["trees"] = trees_map
        _TREES_CACHE["upload_map"] = upload_map
        return trees_map, upload_map


def save_trees_index(trees):
    with DATA_LOCK:
        idx_file = _trees_index_path()
        idx_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = idx_file.with_suffix(".json.tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(trees, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_file, idx_file)
        _invalidate_trees_cache()


def load_family_data(tree_id="default"):
    """Carga el archivo de estado del árbol indicado (o el árbol base si es 'default')."""
    tid = normalize_tree_id(tree_id)
    with DATA_LOCK:
        if tid != "default":
            tpath = _tree_file_path(tid)
            if not tpath.exists():
                raise FileNotFoundError(f"Árbol familiar '{tid}' no encontrado.")
            with open(tpath, "r", encoding="utf-8") as f:
                tree_data = json.load(f)
            tree_data.setdefault("metadata", {})["treeId"] = tid
            return ensure_data_defaults(tree_data)

        if is_clean_start():
            if STATE_FILE.exists():
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    state_data = json.load(f)
                state_data.setdefault("metadata", {})["treeId"] = "default"
                return ensure_data_defaults(state_data)
            clean_data = ensure_data_defaults(build_clean_initial_data())
            save_family_data(clean_data, "default")
            return clean_data

        with open(DATA_FILE, "r", encoding="utf-8") as f:
            base_data = json.load(f)

        if STATE_FILE.exists():
            try:
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    state_data = json.load(f)
                meta = base_data.get("metadata", {})
                meta.update(state_data.get("metadata", {}))
                meta["treeId"] = "default"
                state_data["metadata"] = meta
                return ensure_data_defaults(state_data)
            except Exception as exc:
                print(f"[WARN] Estado corrupto en {STATE_FILE}, usando base: {exc}")

        base_data.setdefault("metadata", {})["treeId"] = "default"
        return ensure_data_defaults(base_data)


def save_family_data(data, tree_id="default"):
    """Guarda los cambios de manera atómica (tmp + os.replace) para el árbol indicado."""
    tid = normalize_tree_id(tree_id)
    with DATA_LOCK:
        target_file = _tree_file_path(tid)
        target_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = target_file.with_suffix(".json.tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_file, target_file)
        _invalidate_trees_cache()


def _load_all_trees_map():
    """Carga una sola vez los datos de cada árbol registrado para evitar lecturas O(N²)."""
    trees_map = {}
    for entry in load_trees_index():
        tid = entry.get("id")
        if not tid or tid in trees_map:
            continue
        try:
            trees_map[tid] = load_family_data(tid)
        except Exception:
            continue
    return trees_map


def is_user_directly_authorized(data, user_email):
    clean = str(user_email or "").strip().lower()
    if not clean:
        return False
    meta = data.get("metadata", {})
    owner = (meta.get("ownerEmail") or "").lower()
    if clean == owner:
        return True
    if any(e.lower() == clean for e in meta.get("coEditors", [])):
        return True
    if any(e.lower() == clean for e in meta.get("allowedEmails", [])):
        return True
    if clean.startswith("codigo:"):
        code_val = clean.split("codigo:", 1)[1].strip().upper()
        return any(
            (c.get("code") or "").strip().upper() == code_val and is_access_code_active(c)
            for c in meta.get("accessCodes", [])
        )
    return False


def get_linked_tree_ids(data):
    ids = set()
    for m in data.get("members", []):
        for lnk in m.get("linkedTrees") or []:
            if lnk.get("treeId"):
                ids.add(str(lnk["treeId"]).strip().lower())
    return ids


def has_cross_tree_read_access(target_tree_id, user_email, trees_map=None):
    """Lectura cruzada en Solo Lectura únicamente si el árbol destino vinculó explícitamente el árbol del usuario."""
    if not user_email or str(user_email).strip().lower().startswith("codigo:"):
        return False
    tid = normalize_tree_id(target_tree_id)
    all_trees = trees_map if isinstance(trees_map, dict) else _load_all_trees_map()
    target_data = all_trees.get(tid)
    if not target_data:
        try:
            target_data = load_family_data(tid)
        except Exception:
            return False
    target_links = get_linked_tree_ids(target_data)
    for other_id, other_data in all_trees.items():
        if not other_id or other_id == tid:
            continue
        if other_id not in target_links:
            continue
        if is_user_directly_authorized(other_data, user_email):
            return True
    return False


def get_user_role(data, user_email):
    if not user_email or not str(user_email).strip():
        return "No autorizado"
    meta = data.get("metadata", {})
    owner = (meta.get("ownerEmail") or default_owner_email()).lower()
    co_editors = [e.lower() for e in meta.get("coEditors", [])]
    clean = str(user_email).strip().lower()
    if clean == owner:
        return "Propietario"
    if clean in co_editors:
        return "Co-editor"
    if clean.startswith("codigo:"):
        code_val = clean.split("codigo:", 1)[1].strip().upper()
        for c in meta.get("accessCodes", []):
            if (c.get("code") or "").strip().upper() == code_val and is_access_code_active(c):
                return "Lector"
        return "No autorizado"
    if any(e.lower() == clean for e in meta.get("allowedEmails", [])):
        return "Lector"
    return "No autorizado"


def sanitize_public_family_data(data, requester_email="", cross_tree_readonly=False):
    """Oculta códigos de invitación y layouts privados ajenos, aplica layout personal del usuario y filtra videos pendientes para lectores."""
    clean_data = copy.deepcopy(data)
    meta = clean_data.setdefault("metadata", {})
    meta["cloudOcrEnabled"] = bool(get_gemini_api_key())
    meta["crossTreeReadOnly"] = bool(cross_tree_readonly)

    req_clean = str(requester_email or "").strip().lower()
    raw_rejected = clean_data.pop("rejectedTreeRequests", [])
    if isinstance(raw_rejected, list) and req_clean:
        clean_data["rejectedTreeRequests"] = [
            r for r in raw_rejected if isinstance(r, dict) and str(r.get("email") or "").lower() == req_clean
        ]
    user_layouts = clean_data.pop("userLayouts", {})
    personal_layout = user_layouts.get(req_clean) if isinstance(user_layouts, dict) and req_clean else None
    has_personal = isinstance(personal_layout, dict) and len(personal_layout) > 0
    meta["hasPersonalLayout"] = has_personal

    can_edit = (not cross_tree_readonly) and can_user_edit(data, requester_email)
    if not can_edit:
        meta.pop("accessCodes", None)

    for m in clean_data.get("members", []):
        if has_personal and m.get("id") in personal_layout:
            coords = personal_layout[m["id"]]
            if isinstance(coords, dict) and "x" in coords and "y" in coords:
                m["x"] = coords["x"]
                m["y"] = coords["y"]
        if not can_edit and isinstance(m.get("videos"), list):
            m["videos"] = [v for v in m["videos"] if v.get("approvalStatus") != "pending"]

    return clean_data


def can_user_edit(data, user_email):
    return get_user_role(data, user_email) in ("Propietario", "Co-editor")


def is_google_user(user_email):
    clean = str(user_email or "").strip().lower()
    return bool(clean and "@" in clean and not clean.startswith("codigo:"))


def find_member(data, member_id):
    return next((m for m in data.get("members", []) if m.get("id") == member_id), None)


def is_future_birth_date(raw_val):
    """Devuelve True si la fecha o año de nacimiento es estrictamente posterior a hoy."""
    text = str(raw_val or "").strip()
    if not text:
        return False
    today = date.today()

    # YYYY-MM-DD
    m_iso = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", text)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        try:
            return date(y, mo, d) > today
        except ValueError:
            return y > today.year

    # DD/MM/YYYY
    m_dmy = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$", text)
    if m_dmy:
        d, mo, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        try:
            return date(y, mo, d) > today
        except ValueError:
            return y > today.year

    # MM/YYYY o YYYY-MM
    m_my = re.match(r"^(\d{1,2})[/-](\d{4})$", text)
    if m_my:
        return (int(m_my.group(2)), int(m_my.group(1))) > (today.year, today.month)
    m_ym = re.match(r"^(\d{4})-(\d{1,2})$", text)
    if m_ym:
        return (int(m_ym.group(1)), int(m_ym.group(2))) > (today.year, today.month)

    # Año de 4 dígitos (p.ej. "2028", "c. 2030")
    m_year = re.search(r"\b(\d{4})\b", text)
    if m_year:
        return int(m_year.group(1)) > today.year

    return False


def add_history_entry(data, actor_email, category, summary, details="", role_override=None):
    role = role_override or get_user_role(data, actor_email)
    if role == "No autorizado":
        role = "Lector"
    entry = {
        "id": f"log-{int(time.time() * 1000)}",
        "timestamp": now_str(),
        "actorEmail": actor_email or default_owner_email(),
        "actorRole": role,
        "category": category,
        "summary": summary,
        "details": details,
    }
    history = data.setdefault("historyLog", default_history())
    history.insert(0, entry)
    data["historyLog"] = history[:150]
    return entry


def get_generation_label(gen, ref_gen=1):
    try:
        offset = int(gen) - int(ref_gen) + 1
    except (TypeError, ValueError):
        offset = 1
    labels = {
        -3: "Trastatarabuelos",
        -2: "Tatara-tatarabuelos",
        -1: "Tatarabuelos",
        0: "Bisabuelos",
        1: "Abuelos",
        2: "Padres y Tíos",
        3: "Hermanos y Primos",
        4: "Hijos y Sobrinos",
        5: "Nietos",
        6: "Bisnietos",
        7: "Tataranietos",
    }
    if offset in labels:
        return labels[offset]
    if offset < -3:
        return f"Ancestros ({abs(offset)} niveles arriba)"
    return f"Descendientes ({offset} niveles abajo)"


def get_member_partnerships(member):
    partnerships = member.get("partnerships")
    if isinstance(partnerships, list) and len(partnerships) > 0:
        return partnerships
    sp_id = member.get("spouseId")
    if sp_id:
        return [{"partnerId": sp_id, "order": 1, "status": "current", "period": ""}]
    return []


def are_partners_linked(m1, m2):
    id1, id2 = m1.get("id"), m2.get("id")
    if not id1 or not id2:
        return False
    for p in get_member_partnerships(m1):
        if p.get("partnerId") == id2:
            return True
    for p in get_member_partnerships(m2):
        if p.get("partnerId") == id1:
            return True
    return False


def normalize_canvas_left_margin(members, min_x=1200):
    """Desplaza todo el lienzo hacia la derecha si alguna tarjeta quedó por debajo del umbral izquierdo."""
    if not members:
        return members
    min_val = min(m.get("x", 0) for m in members)
    threshold = 60 if min_x <= 100 else min_x
    if min_val < threshold:
        shift = int(min_x - min_val)
        for m in members:
            m["x"] = m.get("x", 0) + shift
    return members


def _birth_date_sort_key(member_obj):
    """Clave cronológica comparable (año, mes, día) para ordenar de mayor (más antiguo) a menor."""
    raw = str(member_obj.get("birthYear") or "").strip()
    if not raw:
        return (9999, 99, 99)

    # YYYY-MM-DD
    m_iso = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", raw)
    if m_iso:
        return (int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))

    # DD/MM/YYYY o DD-MM-YYYY
    m_dmy = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$", raw)
    if m_dmy:
        return (int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))

    # YYYY-MM o MM/YYYY
    m_ym = re.match(r"^(\d{4})-(\d{1,2})$", raw)
    if m_ym:
        return (int(m_ym.group(1)), int(m_ym.group(2)), 99)
    m_my = re.match(r"^(\d{1,2})[/-](\d{4})$", raw)
    if m_my:
        return (int(m_my.group(2)), int(m_my.group(1)), 99)

    # Solo año de 4 dígitos
    m_year = re.search(r"\b(\d{4})\b", raw)
    if m_year:
        return (int(m_year.group(1)), 99, 99)

    return (9999, 99, 99)


_birth_year_sort_key = _birth_date_sort_key


def parse_bulk_members_csv(csv_text):
    """Parsea líneas estilo CSV (nombre, apellido, fecha/año de nacimiento) aceptando ',' o ';'."""
    entries = []
    if not csv_text or not str(csv_text).strip():
        return entries

    header_tokens = {
        "nombre", "nombres", "name", "first", "firstname", "first_name",
        "apellido", "apellidos", "lastname", "last", "last_name", "surname",
        "nacimiento", "fecha", "fecha_nacimiento", "fechadenacimiento", "anio", "año", "year", "birth", "birthyear", "birthdate",
    }

    for line_idx, raw_line in enumerate(str(csv_text).splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        delimiter = ";" if stripped.count(";") > stripped.count(",") else ","
        row = next(csv.reader(io.StringIO(stripped), delimiter=delimiter), [])
        cells = [c.strip() for c in row]
        if not any(cells):
            continue
        if line_idx == 1 or len(entries) == 0:
            lowered = [re.sub(r"\s+", "_", c.lower()) for c in cells if c]
            if lowered and sum(1 for tok in lowered if tok in header_tokens) >= 2:
                continue
            if len(lowered) == 1 and lowered[0] in ("nombre", "nombres", "name"):
                continue

        first_name = cells[0] if len(cells) >= 1 else ""
        last_name = cells[1] if len(cells) >= 2 else ""
        birth_date = cells[2] if len(cells) >= 3 else ""
        entries.append(
            {
                "firstName": first_name,
                "lastName": last_name,
                "birthDate": birth_date,
            }
        )
    return entries


def tidy_family_layout(members):
    """
    Reordena geométricamente las tarjetas de TODOS los familiares actuales (incluyendo n-nupcias)
    por nivel generacional, rama y pareja:
    - Rama paterna (y sus hermanos) estrictamente a la izquierda.
    - Pareja puente (paterna ♥ materna) y descendientes compartidos al centro.
    - Rama materna (y sus hermanos) estrictamente a la derecha.
    - Ex-parejas / parejas fallecidas a un lado, pareja actual al otro.
    - Margen izquierdo amplio para seguir expandiendo y moviendo tarjetas sin tope.
    """
    if not members:
        return members

    STEP_PARTNER = 295
    STEP_SIBLING = 295
    GAP_GROUP = 355
    ROW_Y_START = 110
    ROW_Y_STEP = 270
    TARGET_LEFT_MARGIN = 1400

    gens = sorted(set(int(m.get("generation", 1)) for m in members))
    by_id = {m["id"]: m for m in members}
    branch_order = {"paterna": 0, "ambas": 1, "ninguna": 1, "materna": 2}

    def _parents_in_tree(member_obj):
        return tuple(sorted(pid for pid in (member_obj.get("parentIds") or []) if pid in by_id))

    def _effective_branch(member_obj, _depth=0):
        br = str(member_obj.get("branch") or "ninguna").strip().lower()
        if br in ("paterna", "materna", "ambas"):
            return br
        if _depth > 2:
            return "ambas"
        pids = _parents_in_tree(member_obj)
        if pids:
            p_branches = {
                str(by_id[pid].get("branch") or "ninguna").strip().lower()
                for pid in pids
                if pid in by_id
            }
            p_branches = {b for b in p_branches if b in ("paterna", "materna", "ambas")}
            if p_branches == {"paterna"}:
                return "paterna"
            if p_branches == {"materna"}:
                return "materna"
            if "paterna" in p_branches and "materna" in p_branches:
                return "ambas"
            if "ambas" in p_branches:
                return "ambas"
        gen = int(member_obj.get("generation", 1))
        for sib_id in (member_obj.get("siblingIds") or []):
            sib = by_id.get(sib_id)
            if sib and int(sib.get("generation", 1)) == gen:
                sbr = str(sib.get("branch") or "").strip().lower()
                if sbr in ("paterna", "materna", "ambas"):
                    return sbr
        parts = get_member_partnerships(member_obj)
        if len(parts) == 1:
            sp = by_id.get(parts[0].get("partnerId"))
            if sp:
                sp_br = str(sp.get("branch") or "").strip().lower()
                if sp_br in ("paterna", "materna", "ambas"):
                    return sp_br
        return "ambas"

    def _member_sort_key(m):
        # Priorizar vínculos de sangre para que ninguna pareja sin padres absorba antes a su cónyuge y rompa el clúster
        kin_priority = 0 if _parents_in_tree(m) else (1 if (m.get("siblingIds") or []) else 2)
        return (
            kin_priority,
            branch_order.get(_effective_branch(m), 1),
            _birth_date_sort_key(m),
            m.get("x", 0),
            m.get("id", ""),
        )

    def _sibling_cluster(start_m, gen_by_id, excluded_ids):
        """Recolecta transitivamente todos los hermanos del mismo nivel (por parentIds o siblingIds)."""
        cluster = []
        seen = set(excluded_ids)
        queue = [start_m]
        seen.add(start_m["id"])
        while queue:
            curr = queue.pop(0)
            cluster.append(curr)
            c_pids = _parents_in_tree(curr)
            neighbors = []
            if c_pids:
                for cand in gen_by_id.values():
                    if cand["id"] not in seen and _parents_in_tree(cand) == c_pids:
                        neighbors.append(cand)
            for sid in (curr.get("siblingIds") or []):
                cand = gen_by_id.get(sid)
                if cand and cand["id"] not in seen:
                    neighbors.append(cand)
            for cand in gen_by_id.values():
                if cand["id"] not in seen and curr["id"] in (cand.get("siblingIds") or []):
                    neighbors.append(cand)
            for cand in neighbors:
                if cand["id"] not in seen:
                    seen.add(cand["id"])
                    queue.append(cand)
        cluster.sort(key=lambda x: (_birth_date_sort_key(x), x.get("x", 0), x.get("id", "")))
        return cluster

    def _expand_member_with_partners(hub, gen, visited, partner_on_left=False):
        m_parts = get_member_partnerships(hub)
        if len(m_parts) == 1:
            other = by_id.get(m_parts[0].get("partnerId"))
            if (
                other
                and int(other.get("generation", 1)) == gen
                and other["id"] not in visited
                and len(get_member_partnerships(other)) > 1
            ):
                hub = other

        hub_parts = sorted(get_member_partnerships(hub), key=lambda p: int(p.get("order", 1)))
        seq = []
        if len(hub_parts) > 1:
            left_partners = [p for p in hub_parts if p.get("status") in ("previous", "deceased")]
            right_partners = [p for p in hub_parts if p.get("status") not in ("previous", "deceased")]
            for p in left_partners:
                pid = p.get("partnerId")
                cand = by_id.get(pid)
                if cand and pid not in visited and int(cand.get("generation", 1)) == gen:
                    visited.add(pid)
                    seq.append(cand)
            if hub["id"] not in visited:
                visited.add(hub["id"])
                seq.append(hub)
            for p in right_partners:
                pid = p.get("partnerId")
                cand = by_id.get(pid)
                if cand and pid not in visited and int(cand.get("generation", 1)) == gen:
                    visited.add(pid)
                    seq.append(cand)
        else:
            sp = None
            if len(hub_parts) == 1:
                cand = by_id.get(hub_parts[0].get("partnerId"))
                if cand and cand["id"] not in visited and int(cand.get("generation", 1)) == gen:
                    sp = cand
            if partner_on_left and sp:
                visited.add(sp["id"])
                seq.append(sp)
            if hub["id"] not in visited:
                visited.add(hub["id"])
                seq.append(hub)
            if not partner_on_left and sp:
                visited.add(sp["id"])
                seq.append(sp)
        return seq

    def _resolve_row_overlaps(row_blocks, min_gap=GAP_GROUP):
        """Evita solapamientos entre bloques empujando el lado izquierdo/paterno hacia la izquierda y el derecho/materno hacia la derecha."""
        if len(row_blocks) <= 1:
            return
        for i in range(len(row_blocks) - 1):
            b_left = row_blocks[i]
            b_right = row_blocks[i + 1]
            left_max = b_left["origin"] + b_left["span"]
            right_min = b_right["origin"]
            min_allowed = left_max + min_gap
            if right_min < min_allowed:
                overlap = min_allowed - right_min
                left_pushes_out = (
                    b_left.get("side") == "left"
                    or (b_left.get("side") is None and b_left["branch"] == "paterna")
                )
                right_stays_or_is_right = (
                    b_right.get("side") in ("right", "center")
                    or b_right["branch"] in ("ambas", "materna", "bridge")
                )
                if left_pushes_out and right_stays_or_is_right:
                    b_left["origin"] -= overlap
                    for j in range(i - 1, -1, -1):
                        prev_b = row_blocks[j]
                        next_b = row_blocks[j + 1]
                        prev_max = prev_b["origin"] + prev_b["span"]
                        if next_b["origin"] < prev_max + min_gap:
                            prev_b["origin"] -= (prev_max + min_gap) - next_b["origin"]
                else:
                    b_right["origin"] += overlap

    def _apply_block_positions(row_blocks, row_y):
        for blk in row_blocks:
            for member_item, rel_x in zip(blk["members"], blk["offsets"]):
                member_item["x"] = round(blk["origin"] + rel_x)
                member_item["y"] = row_y

    def _partner_step(m1, m2):
        if not are_partners_linked(m1, m2):
            return STEP_SIBLING
        pair_ids = {m1["id"], m2["id"]}
        shared_children = sum(
            1 for c in members
            if pair_ids.issubset(set(c.get("parentIds") or []))
        )
        if shared_children <= 1:
            return STEP_PARTNER
        extra = min(140, (shared_children - 1) * 28)
        return STEP_PARTNER + extra

    def _build_block(seq, branch_tag, pids=(), bridge_indices=None, side=None, anchor_idx=0):
        offsets = []
        cur = 0
        for idx, _ in enumerate(seq):
            offsets.append(cur)
            if idx + 1 < len(seq):
                cur += _partner_step(seq[idx], seq[idx + 1])
        span = offsets[-1] if offsets else 0
        return {
            "members": seq,
            "offsets": offsets,
            "span": span,
            "origin": 0,
            "branch": branch_tag,
            "pids": pids,
            "bridge_indices": bridge_indices,
            "side": side,
            "anchor_idx": anchor_idx,
        }

    all_row_blocks = []
    central_axis_x = 0.0

    for row_idx, gen in enumerate(gens):
        row_y = ROW_Y_START + row_idx * ROW_Y_STEP
        row_members = [m for m in members if int(m.get("generation", 1)) == gen]
        row_members.sort(key=_member_sort_key)
        gen_by_id = {m["id"]: m for m in row_members}

        visited = set()
        row_blocks = []

        # 1) Detectar parejas puente paterna ↔ materna para mantener hermanos paternos a la izq y maternos a la der
        bridges = []
        seen_pairs = set()
        for m in row_members:
            if _effective_branch(m) != "paterna":
                continue
            for p in sorted(get_member_partnerships(m), key=lambda x: (0 if x.get("status") == "current" else 1, int(x.get("order", 1)))):
                sp = gen_by_id.get(p.get("partnerId"))
                if not sp or _effective_branch(sp) != "materna":
                    continue
                pair_key = tuple(sorted((m["id"], sp["id"])))
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    bridges.append((m, sp))

        for p_hub, m_hub in bridges:
            if p_hub["id"] in visited or m_hub["id"] in visited:
                continue
            visited.add(p_hub["id"])
            visited.add(m_hub["id"])

            p_cluster = [
                s for s in _sibling_cluster(p_hub, gen_by_id, {m_hub["id"]})
                if s["id"] != p_hub["id"] and s["id"] not in visited
            ]
            m_cluster = [
                s for s in _sibling_cluster(m_hub, gen_by_id, {p_hub["id"]})
                if s["id"] != m_hub["id"] and s["id"] not in visited
            ]

            seq = []
            # Hermanos paternos (con sus parejas a la izquierda) estrictamente a la IZQUIERDA de p_hub
            reserved_ids = {s["id"] for s in p_cluster} | {s["id"] for s in m_cluster}
            for s in p_cluster:
                if s["id"] in visited:
                    continue
                sub_visited = set(visited) | (reserved_ids - {s["id"]})
                sub_seq = _expand_member_with_partners(s, gen, sub_visited, partner_on_left=True)
                for item in sub_seq:
                    visited.add(item["id"])
                seq.extend(sub_seq)

            # Ex-parejas / fallecidas de p_hub inmediatamente a la izquierda de p_hub
            for p in sorted(get_member_partnerships(p_hub), key=lambda x: int(x.get("order", 1))):
                pid = p.get("partnerId")
                cand = gen_by_id.get(pid)
                if cand and pid not in visited and pid not in reserved_ids and p.get("status") in ("previous", "deceased"):
                    visited.add(pid)
                    seq.append(cand)

            p_idx = len(seq)
            seq.append(p_hub)
            m_idx = len(seq)
            seq.append(m_hub)

            # Ex-parejas / fallecidas de m_hub inmediatamente a la derecha de m_hub
            for p in sorted(get_member_partnerships(m_hub), key=lambda x: int(x.get("order", 1))):
                pid = p.get("partnerId")
                cand = gen_by_id.get(pid)
                if cand and pid not in visited and pid not in reserved_ids and p.get("status") in ("previous", "deceased"):
                    visited.add(pid)
                    seq.append(cand)

            # Hermanos maternos (con sus parejas a la derecha) estrictamente a la DERECHA de m_hub
            for s in m_cluster:
                if s["id"] in visited:
                    continue
                sub_visited = set(visited) | (reserved_ids - {s["id"]})
                sub_seq = _expand_member_with_partners(s, gen, sub_visited, partner_on_left=False)
                for item in sub_seq:
                    visited.add(item["id"])
                seq.extend(sub_seq)

            row_blocks.append(_build_block(seq, "bridge", bridge_indices=(p_idx, m_idx), side="center"))

        # 2) Resto de integrantes del nivel, agrupados por rama y clúster de hermanos
        for m in row_members:
            if m["id"] in visited:
                continue
            m_br = _effective_branch(m)
            cluster = [s for s in _sibling_cluster(m, gen_by_id, visited) if s["id"] not in visited]
            if not cluster:
                cluster = [m]

            # Determinar padres del clúster y lado respecto del eje central
            pids = ()
            for item in cluster:
                ip = _parents_in_tree(item)
                if ip:
                    pids = ip
                    break

            blk_side = None
            if row_idx > 0 and pids:
                p_xs = [by_id[pid].get("x", 0) for pid in pids if pid in by_id]
                p_center = sum(p_xs) / len(p_xs)
                if p_center < central_axis_x - 60:
                    blk_side = "left"
                elif p_center > central_axis_x + 60:
                    blk_side = "right"
                else:
                    blk_side = "center"

            reserved_ids = {s["id"] for s in cluster}
            units = []
            for s_idx, s in enumerate(cluster):
                if s["id"] in visited:
                    continue
                if blk_side == "left":
                    p_left = True
                elif blk_side == "right":
                    p_left = False
                elif blk_side == "center" and len(cluster) >= 2:
                    p_left = s_idx < len(cluster) / 2
                else:
                    p_left = m_br == "paterna"
                sub_visited = set(visited) | (reserved_ids - {s["id"]})
                sub_seq = _expand_member_with_partners(s, gen, sub_visited, partner_on_left=p_left)
                for item in sub_seq:
                    visited.add(item["id"])
                units.append((s["id"], sub_seq))

            # Mantener SIEMPRE el orden cronológico izquierda -> derecha (mayor -> menor):
            # - Lado izquierdo: el hijo MENOR queda alineado bajo max(parent_xs) y los mayores se extienden a la izquierda.
            # - Lado derecho: el hijo MAYOR queda alineado bajo min(parent_xs) y los menores se extienden a la derecha.
            anchor_member_id = cluster[-1]["id"] if blk_side == "left" else cluster[0]["id"]

            seq = []
            for _, sub_seq in units:
                seq.extend(sub_seq)

            if seq:
                anchor_idx = next((idx for idx, item in enumerate(seq) if item["id"] == anchor_member_id), 0)
                row_blocks.append(_build_block(seq, m_br, pids=pids, side=blk_side, anchor_idx=anchor_idx))

        # Ordenar bloques de izquierda a derecha:
        # En filas hijas, priorizar el X ideal de los padres para que ramas izq/der nunca se crucen.
        def _block_sort_key(blk):
            if blk["bridge_indices"] is not None:
                p_idx, m_idx = blk["bridge_indices"]
                p_hub = blk["members"][p_idx]
                m_hub = blk["members"][m_idx]
                p_px = [by_id[pid].get("x", 0) for pid in _parents_in_tree(p_hub)]
                m_px = [by_id[pid].get("x", 0) for pid in _parents_in_tree(m_hub)]
                all_px = p_px + m_px
                return (sum(all_px) / len(all_px)) if all_px else central_axis_x
            if row_idx > 0 and blk["pids"]:
                p_px = [by_id[pid].get("x", 0) for pid in blk["pids"] if pid in by_id]
                if p_px:
                    return sum(p_px) / len(p_px)
            if blk["branch"] == "bridge":
                return central_axis_x
            return branch_order.get(blk["branch"], 1) * 10000 + blk["members"][0].get("x", 0)

        row_blocks.sort(key=_block_sort_key)

        # 3) Posicionamiento horizontal inicial SIN recorte max(100, start_x)
        has_parents_in_tree = any(_parents_in_tree(m) for m in row_members)
        if row_idx == 0 or not has_parents_in_tree:
            cur_x = 0
            for blk in row_blocks:
                blk["origin"] = cur_x
                cur_x += blk["span"] + GAP_GROUP
            if row_blocks:
                total_w = row_blocks[-1]["origin"] + row_blocks[-1]["span"]
                shift = round(-total_w / 2)
                for blk in row_blocks:
                    blk["origin"] += shift
        else:
            prev_right = None
            for blk in row_blocks:
                if blk["bridge_indices"] is not None:
                    p_idx, m_idx = blk["bridge_indices"]
                    p_hub = blk["members"][p_idx]
                    m_hub = blk["members"][m_idx]
                    p_px = [by_id[pid].get("x", 0) for pid in _parents_in_tree(p_hub)]
                    m_px = [by_id[pid].get("x", 0) for pid in _parents_in_tree(m_hub)]
                    if p_px and m_px:
                        mid = (sum(p_px) / len(p_px) + sum(m_px) / len(m_px)) / 2
                    elif p_px:
                        mid = sum(p_px) / len(p_px)
                    elif m_px:
                        mid = sum(m_px) / len(m_px)
                    else:
                        mid = 0
                    hub_rel_mid = (blk["offsets"][p_idx] + blk["offsets"][m_idx]) / 2
                    blk["origin"] = round(mid - hub_rel_mid)
                elif blk["pids"]:
                    parent_xs = [by_id[pid].get("x", 0) for pid in blk["pids"] if pid in by_id]
                    if blk.get("side") == "left":
                        inner_parent_x = max(parent_xs)
                        blk["origin"] = round(inner_parent_x - blk["offsets"][blk["anchor_idx"]])
                    elif blk.get("side") == "right":
                        inner_parent_x = min(parent_xs)
                        blk["origin"] = round(inner_parent_x - blk["offsets"][blk["anchor_idx"]])
                    else:
                        center_x = sum(parent_xs) / len(parent_xs)
                        blk["origin"] = round(center_x - blk["span"] / 2)
                elif prev_right is not None:
                    blk["origin"] = prev_right + GAP_GROUP
                else:
                    blk["origin"] = round(-blk["span"] / 2)
                prev_right = blk["origin"] + blk["span"]

            _resolve_row_overlaps(row_blocks, min_gap=STEP_SIBLING)

        _apply_block_positions(row_blocks, row_y)
        for blk in row_blocks:
            if blk["bridge_indices"] is not None:
                p_idx, m_idx = blk["bridge_indices"]
                central_axis_x = (blk["members"][p_idx]["x"] + blk["members"][m_idx]["x"]) / 2
                break
        all_row_blocks.append((row_y, row_blocks))

    # 4) Pasada bottom-up: centrar parejas/bloques sin padres sobre sus hijos directos
    for row_idx in range(len(all_row_blocks) - 2, -1, -1):
        row_y, row_blocks = all_row_blocks[row_idx]
        moved = False
        for blk in row_blocks:
            if any(_parents_in_tree(m) for m in blk["members"]):
                continue
            member_ids = {m["id"] for m in blk["members"]}
            child_xs = [
                m["x"] for m in members
                if any(pid in member_ids for pid in (m.get("parentIds") or []))
            ]
            if child_xs:
                active_pids = {
                    pid for m in members for pid in (m.get("parentIds") or []) if pid in member_ids
                }
                parent_offsets = [
                    rel_x for item, rel_x in zip(blk["members"], blk["offsets"])
                    if item["id"] in active_pids
                ]
                anchor_rel = (min(parent_offsets) + max(parent_offsets)) / 2 if parent_offsets else blk["span"] / 2
                children_center = (min(child_xs) + max(child_xs)) / 2
                blk["origin"] = round(children_center - anchor_rel)
                moved = True
        if moved:
            _resolve_row_overlaps(row_blocks)
            _apply_block_positions(row_blocks, row_y)

    # 5) Normalización final con margen izquierdo amplio (par para preservar redondeo exacto de puntos medios .5)
    min_x = min(m.get("x", 0) for m in members)
    shift_x = round(TARGET_LEFT_MARGIN - min_x)
    if shift_x % 2 != 0:
        shift_x += 1
    if shift_x != 0:
        for m in members:
            m["x"] = round(m.get("x", 0) + shift_x)

    return members


_DERIVED_ROLE_RE = re.compile(
    r"^(pareja|ex-pareja|cónyuge|conyuge|viudo/a|viudo|viuda)\s+(?:\(†\)\s+)?de\s+(.+?)(?:\s*\((\d+)ª[^)]*\))?$",
    re.IGNORECASE,
)


def validate_family_relations(members, updated_member, children_ids=None):
    """Punto 28: Valida cardinalidad (<= 2 padres), no-duplicación, auto-vínculos y ausencia de ciclos ancestrales."""
    member_id = updated_member.get("id")
    if not member_id:
        return "Familiar inválido."

    try:
        updated_member["generation"] = int(updated_member.get("generation", 1))
    except (TypeError, ValueError):
        return "El nivel genealógico debe ser un número entero válido."

    by_id = {m.get("id"): m for m in members if m.get("id")}
    parent_ids = list(dict.fromkeys(str(p).strip() for p in (updated_member.get("parentIds") or []) if str(p).strip()))
    if member_id in parent_ids:
        return "Un familiar no puede ser su propio padre o madre."
    if len(parent_ids) > 2:
        return "Un integrante no puede tener más de 2 padres registrados."
    updated_member["parentIds"] = parent_ids

    clean_children = list(dict.fromkeys(str(c).strip() for c in (children_ids or []) if str(c).strip()))
    if member_id in clean_children:
        return "Un familiar no puede ser su propio hijo/a."

    sibling_ids = list(dict.fromkeys(str(s).strip() for s in (updated_member.get("siblingIds") or []) if str(s).strip()))
    if member_id in sibling_ids:
        return "Un familiar no puede ser hermano/a de sí mismo."

    partner_ids = [
        str(p.get("partnerId") or "").strip()
        for p in get_member_partnerships(updated_member)
        if str(p.get("partnerId") or "").strip()
    ]
    if member_id in partner_ids:
        return "Un familiar no puede ser pareja de sí mismo."

    parent_set = set(parent_ids)
    child_set = set(clean_children)
    existing_child_set = {
        mid
        for mid, m in by_id.items()
        if member_id and member_id in (m.get("parentIds") or [])
    }
    all_child_set = child_set | existing_child_set
    partner_set = set(partner_ids)
    sibling_set = set(sibling_ids)

    if parent_set & all_child_set:
        return "Una misma persona no puede figurar como padre/madre e hijo/a al mismo tiempo."
    if (parent_set | all_child_set) & partner_set:
        return "Una pareja no puede figurar al mismo tiempo como padre/madre o hijo/a."
    if (parent_set | all_child_set) & sibling_set:
        return "Un hermano/a no puede figurar al mismo tiempo como padre/madre o hijo/a."
    if partner_set & sibling_set:
        return "Una misma persona no puede figurar como pareja y hermano/a al mismo tiempo."

    # Tope de 2 padres en cada hijo seleccionado al agregar member_id como progenitor
    for cid in clean_children:
        child = by_id.get(cid)
        if not child:
            continue
        existing_pids = list(dict.fromkeys(str(p).strip() for p in (child.get("parentIds") or []) if str(p).strip()))
        if member_id not in existing_pids and len(existing_pids) >= 2:
            return f"{child.get('name', cid)} ya tiene sus 2 padres cargados. Editá sus padres actuales en lugar de sumar un tercero."

    # Detección de ciclos ancestrales (DFS sobre el grafo propuesto de parentIds)
    proposed_parents = {
        mid: list(dict.fromkeys(str(p).strip() for p in (m.get("parentIds") or []) if str(p).strip()))
        for mid, m in by_id.items()
    }
    proposed_parents[member_id] = list(parent_ids)
    for cid in clean_children:
        if cid in proposed_parents and member_id not in proposed_parents[cid]:
            proposed_parents[cid] = proposed_parents[cid] + [member_id]

    for node_id in [member_id] + clean_children:
        stack = list(proposed_parents.get(node_id, []))
        visited = set()
        while stack:
            anc = stack.pop()
            if anc == node_id:
                return "El vínculo seleccionado genera un ciclo genealógico inválido (un descendiente no puede ser ancestro de sí mismo)."
            if anc in visited:
                continue
            visited.add(anc)
            stack.extend(proposed_parents.get(anc, []))

    return None


def sync_derived_member_roles(members):
    """Punto 27: Recalcula roles derivados de pareja (Pareja/Ex-pareja/Viudo/a de ...) cuando cambia la nupcia o fallecimiento."""
    by_id = {m.get("id"): m for m in members if m.get("id")}
    for m in members:
        role_raw = str(m.get("role") or "").strip()
        match = _DERIVED_ROLE_RE.match(role_raw)
        if not match:
            continue
        ref_name = match.group(2).strip().lower()
        parts = get_member_partnerships(m)
        if not parts:
            continue

        matched_p = None
        for p in parts:
            partner = by_id.get(p.get("partnerId"))
            if not partner:
                continue
            p_full = str(partner.get("name") or "").strip().lower()
            p_first = p_full.split()[0] if p_full else ""
            if ref_name and (p_first == ref_name or p_full == ref_name or p_full.startswith(ref_name)):
                matched_p = (p, partner)
                break
        if not matched_p:
            if len(parts) == 1 and by_id.get(parts[0].get("partnerId")):
                matched_p = (parts[0], by_id[parts[0]["partnerId"]])
            else:
                continue

        p_info, partner = matched_p
        partner_first = (str(partner.get("name") or "").strip().split() or [match.group(2).strip()])[0]
        order = int(p_info.get("order") or 1)
        status = p_info.get("status") or "current"
        ord_suffix = f" ({order}ª ♥)" if (status == "current" and order > 1) else (f" ({order}ª ♡)" if (status == "previous" and order > 1) else (f" ({order}ª †)" if (status == "deceased" and order > 1) else ""))

        if status == "previous":
            m["role"] = f"Ex-pareja de {partner_first}{ord_suffix}"
        elif status == "deceased":
            self_alive = (m.get("deathYear") or "Presente") == "Presente"
            prefix = "Viudo/a de" if self_alive else "Cónyuge (†) de"
            m["role"] = f"{prefix} {partner_first}{ord_suffix}"
        else:
            m["role"] = f"Pareja de {partner_first}{ord_suffix}"


def sync_member_into_tree(members, updated_member, children_ids=None):
    """
    Inserta o actualiza un familiar en la lista `members`, normalizando sus nupcias (`partnerships`),
    hermanos directos (`siblingIds`), padres (máx 2), sincronizando recíprocamente parejas/hermanos
    y recalculando roles derivados.
    Retorna True si el miembro ya existía (edición) o False si es nuevo (alta).
    """
    member_id = updated_member["id"]
    try:
        updated_member["generation"] = int(updated_member.get("generation", 1))
    except (TypeError, ValueError):
        updated_member["generation"] = 1

    updated_member["parentIds"] = list(
        dict.fromkeys(str(p).strip() for p in (updated_member.get("parentIds") or []) if str(p).strip() and str(p).strip() != member_id)
    )[:2]

    has_explicit_siblings = "siblingIds" in updated_member
    replaced = False
    for idx, existing in enumerate(members):
        if existing.get("id") == member_id:
            # Conservar medios y vínculos existentes para evitar borrados por payload parcial o no autorizado
            preserved_media_keys = (
                "letters",
                "photos",
                "videos",
                "linkedTrees",
                "bioAudioUrl",
                "bioAudioTitle",
                "bioAudioSizeKB",
                "bioAudioYear",
                "bioAudioNote",
                "bioAudioRefCode",
            )
            for mkey in preserved_media_keys:
                if mkey in existing:
                    updated_member[mkey] = existing[mkey]
            if not has_explicit_siblings and "siblingIds" in existing:
                updated_member["siblingIds"] = list(existing["siblingIds"])
            for opt_key in ("avatarUrl", "voiceProfile", "portraitStyle"):
                if opt_key in existing and not updated_member.get(opt_key):
                    updated_member[opt_key] = existing[opt_key]
            members[idx] = updated_member
            replaced = True
            break
    if not replaced:
        members.append(updated_member)

    valid_ids = {m.get("id") for m in members if m.get("id")}
    if has_explicit_siblings or "siblingIds" in updated_member:
        clean_sibs = list(
            dict.fromkeys(
                str(s).strip()
                for s in (updated_member.get("siblingIds") or [])
                if str(s).strip() and str(s).strip() != member_id and str(s).strip() in valid_ids
            )
        )
        updated_member["siblingIds"] = clean_sibs
        sib_set = set(clean_sibs)
        for m in members:
            if m.get("id") == member_id:
                continue
            m_sibs = list(dict.fromkeys(str(s).strip() for s in (m.get("siblingIds") or []) if str(s).strip() and str(s).strip() != m.get("id")))
            if m.get("id") in sib_set:
                if member_id not in m_sibs:
                    m_sibs.append(member_id)
            elif has_explicit_siblings and member_id in m_sibs:
                m_sibs = [s for s in m_sibs if s != member_id]
            if m_sibs or "siblingIds" in m:
                m["siblingIds"] = m_sibs

    raw_partnerships = updated_member.get("partnerships")
    if not isinstance(raw_partnerships, list):
        sp_legacy = updated_member.get("spouseId")
        raw_partnerships = (
            [{"partnerId": sp_legacy, "order": 1, "status": "current", "period": ""}]
            if sp_legacy
            else []
        )
    cleaned_partnerships = []
    seen_pids = set()
    for idx_p, p in enumerate(raw_partnerships):
        pid = (p.get("partnerId") or "").strip()
        if not pid or pid == member_id or pid in seen_pids:
            continue
        seen_pids.add(pid)
        cleaned_partnerships.append(
            {
                "partnerId": pid,
                "order": int(p.get("order") or (idx_p + 1)),
                "status": p.get("status") or "current",
                "period": (p.get("period") or "").strip(),
            }
        )

    # Punto 13: Solo puede existir UNA nupcia 'current' (♥); las anteriores pasan automáticamente a 'previous' (♡)
    current_indices = [i for i, p in enumerate(cleaned_partnerships) if p.get("status") == "current"]
    if len(current_indices) > 1:
        keep_idx = max(current_indices, key=lambda i: (cleaned_partnerships[i]["order"], i))
        for i in current_indices:
            if i != keep_idx:
                cleaned_partnerships[i]["status"] = "previous"

    updated_member["partnerships"] = cleaned_partnerships
    current_partner = next(
        (p["partnerId"] for p in cleaned_partnerships if p.get("status") == "current"),
        None,
    )
    updated_member["spouseId"] = current_partner

    partner_map = {p["partnerId"]: p for p in cleaned_partnerships}
    demote_third_parties = []  # lista de (partner_id_que_cambio, ex_pareja_tercero_id)
    for m in members:
        if m["id"] == member_id:
            continue
        m_parts = [dict(mp) for mp in get_member_partnerships(m)]
        if m["id"] in partner_map:
            p_info = partner_map[m["id"]]
            reciprocal = {
                "partnerId": member_id,
                "order": p_info["order"],
                "status": p_info["status"],
                "period": p_info.get("period", ""),
            }
            if p_info["status"] == "current":
                for mp in m_parts:
                    if mp.get("partnerId") != member_id and mp.get("status") == "current":
                        mp["status"] = "previous"
                        demote_third_parties.append((m["id"], mp.get("partnerId")))
            replaced_rec = False
            for i_mp, mp in enumerate(m_parts):
                if mp.get("partnerId") == member_id:
                    m_parts[i_mp] = reciprocal
                    replaced_rec = True
                    break
            if not replaced_rec:
                m_parts.append(reciprocal)
        else:
            m_parts = [mp for mp in m_parts if mp.get("partnerId") != member_id]
        m["partnerships"] = m_parts
        m["spouseId"] = next(
            (mp["partnerId"] for mp in m_parts if mp.get("status") == "current"),
            None,
        )

    # Sincronizar el paso a 'previous' en terceros cónyuges anteriores desplazados por una nueva nupcia
    for changed_partner_id, third_id in demote_third_parties:
        third_member = next((m for m in members if m["id"] == third_id), None)
        if not third_member:
            continue
        t_parts = [dict(tp) for tp in get_member_partnerships(third_member)]
        for tp in t_parts:
            if tp.get("partnerId") == changed_partner_id and tp.get("status") == "current":
                tp["status"] = "previous"
        third_member["partnerships"] = t_parts
        third_member["spouseId"] = next(
            (tp["partnerId"] for tp in t_parts if tp.get("status") == "current"),
            None,
        )

    if isinstance(children_ids, list) and len(children_ids) > 0:
        for m in members:
            if m["id"] in children_ids:
                pids = m.setdefault("parentIds", [])
                if member_id not in pids and len(pids) < 2:
                    pids.append(member_id)

    sync_derived_member_roles(members)
    return replaced


def remove_member_from_tree(data, target_id):
    members = data.get("members", [])
    target = next((m for m in members if m.get("id") == target_id), None)
    if not target:
        return None
    data["members"] = [m for m in members if m.get("id") != target_id]
    for m in data["members"]:
        if m.get("spouseId") == target_id:
            m["spouseId"] = None
        if isinstance(m.get("partnerships"), list):
            m["partnerships"] = [
                p for p in m["partnerships"] if p.get("partnerId") != target_id
            ]
        if "parentIds" in m and target_id in m["parentIds"]:
            m["parentIds"] = [pid for pid in m["parentIds"] if pid != target_id]
        if "siblingIds" in m and target_id in m["siblingIds"]:
            m["siblingIds"] = [sid for sid in m["siblingIds"] if sid != target_id]
    # Limpiar layouts personales asociados a ese miembro
    for layout in (data.get("userLayouts") or {}).values():
        if isinstance(layout, dict):
            layout.pop(target_id, None)
    # Limpiar solicitudes pendientes asociadas a ese miembro
    data["pendingApprovals"] = [
        req for req in data.get("pendingApprovals", []) if req.get("targetMemberId") != target_id
    ]
    # Enviar archivos físicos asociados al miembro a la papelera para evitar huérfanos en disco
    move_upload_to_trash(target.get("avatarUrl"))
    move_upload_to_trash(target.get("bioAudioUrl"))
    for photo in target.get("photos", []):
        move_upload_to_trash(photo.get("imageUrl"))
    for video in target.get("videos", []):
        move_upload_to_trash(video.get("videoUrl"))
    for letter in target.get("letters", []):
        for key in ("scanImageUrl", "enhancedScanUrl", "documentUrl", "customAudioUrl"):
            move_upload_to_trash(letter.get(key))
    return target


def resolve_upload_path(url_path):
    """Valida una URL ./uploads/... o /uploads/... y devuelve un Path seguro (excluyendo carpetas internas '_')."""
    raw = str(url_path or "").strip()
    if not (raw.startswith("./uploads/") or raw.startswith("/uploads/")):
        return None
    rel = raw.lstrip("./")
    uploads_root = UPLOADS_DIR.resolve()
    candidate = (PUBLIC_DIR / rel).resolve()
    if not candidate.is_relative_to(uploads_root) or not candidate.is_file():
        return None
    rel_parts = candidate.relative_to(uploads_root).parts
    if any(part.startswith("_") for part in rel_parts):
        return None
    return candidate


def move_upload_to_trash(url_path):
    """Punto 18: Mueve un archivo físico de public/uploads/ a public/uploads/_papelera/ (espejo Papelera de Drive)."""
    candidate = resolve_upload_path(url_path)
    if not candidate:
        return False
    trash_dir = UPLOADS_DIR / "_papelera"
    trash_dir.mkdir(parents=True, exist_ok=True)
    dest = trash_dir / f"{int(time.time() * 1000)}-{secrets.token_hex(2)}-{candidate.name}"
    shutil.move(str(candidate), str(dest))
    return True


def find_media_item(member, media_type, media_id=""):
    """Busca un ítem multimedia por tipo e ID y devuelve (objeto, etiqueta, preview_url, ref_code)."""
    if not member:
        return None, None, None, ""
    if media_type == "letter":
        target = next((l for l in member.get("letters", []) if l.get("id") == media_id), None)
        if not target:
            return None, None, None, ""
        preview = target.get("scanImageUrl") or target.get("enhancedScanUrl") or target.get("documentUrl") or ""
        return target, (target.get("title") or "Carta"), preview, (target.get("refCode") or "")
    if media_type == "photo":
        target = next((p for p in member.get("photos", []) if p.get("id") == media_id), None)
        if not target:
            return None, None, None, ""
        return target, (target.get("title") or "Fotografía"), (target.get("imageUrl") or ""), (target.get("refCode") or "")
    if media_type == "video":
        target = next((v for v in member.get("videos", []) if v.get("id") == media_id), None)
        if not target:
            return None, None, None, ""
        return target, (target.get("title") or "Video"), (target.get("videoUrl") or ""), (target.get("refCode") or "")
    if media_type == "bio_audio":
        if not member.get("bioAudioUrl"):
            return None, None, None, ""
        return member, (member.get("bioAudioTitle") or "Audio de biografía"), (member.get("bioAudioUrl") or ""), (member.get("bioAudioRefCode") or "")
    if media_type == "letter_audio":
        target = next((l for l in member.get("letters", []) if l.get("id") == media_id and l.get("customAudioUrl")), None)
        if not target:
            return None, None, None, ""
        label = target.get("customAudioTitle") or f"Audio de {target.get('title') or 'carta'}"
        return target, label, (target.get("customAudioUrl") or ""), (target.get("customAudioRefCode") or "")
    return None, None, None, ""


def remove_media_from_member(member, media_type, media_id=""):
    """Punto 18: Quita un contenido multimedia del familiar y envía sus archivos físicos a _papelera/."""
    target, label, _, _ = find_media_item(member, media_type, media_id)
    if not target:
        return None

    if media_type == "letter":
        member["letters"] = [l for l in member.get("letters", []) if l.get("id") != media_id]
        for key in ("scanImageUrl", "enhancedScanUrl", "documentUrl", "customAudioUrl"):
            move_upload_to_trash(target.get(key))
        return label

    if media_type == "photo":
        member["photos"] = [p for p in member.get("photos", []) if p.get("id") != media_id]
        move_upload_to_trash(target.get("imageUrl"))
        return label

    if media_type == "video":
        member["videos"] = [v for v in member.get("videos", []) if v.get("id") != media_id]
        move_upload_to_trash(target.get("videoUrl"))
        return label

    if media_type == "bio_audio":
        move_upload_to_trash(member.get("bioAudioUrl"))
        for key in ("bioAudioUrl", "bioAudioTitle", "bioAudioSizeKB", "bioAudioYear", "bioAudioNote", "bioAudioRefCode"):
            member.pop(key, None)
        return label

    if media_type == "letter_audio":
        move_upload_to_trash(target.get("customAudioUrl"))
        for key in ("customAudioUrl", "customAudioTitle", "customAudioSizeKB", "customAudioDate", "customAudioRefCode"):
            target.pop(key, None)
        return label

    return None


UPLOAD_EXT_MAP = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/aac": ".aac",
    "audio/webm": ".webm",
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/msword": ".doc",
    "application/vnd.oasis.opendocument.text": ".odt",
    "application/rtf": ".rtf",
    "text/rtf": ".rtf",
    "text/plain": ".txt",
}

ALLOWED_FALLBACK_EXTS = (
    ".pdf", ".docx", ".doc", ".odt", ".rtf", ".txt",
    ".jpg", ".jpeg", ".png", ".webp", ".gif",
    ".mp4", ".webm", ".mov", ".mkv",
    ".mp3", ".wav", ".m4a", ".ogg", ".aac",
)


def _resolve_upload_ext(mime_type="", orig_filename=""):
    ext = UPLOAD_EXT_MAP.get(str(mime_type or "").strip().lower())
    if not ext and orig_filename:
        cand = Path(orig_filename).suffix.lower()
        if cand in ALLOWED_FALLBACK_EXTS:
            ext = cand
    return ext


def parse_external_video_url(raw_url, allow_bare_youtube_id=False):
    """Detecta enlaces de YouTube o Google Drive y devuelve (provider, id) o (None, None)."""
    raw = str(raw_url or "").strip()
    if not raw:
        return None, None
    m_yt_watch = re.search(r"(?:youtube\.com/watch\?[^#\s]*v=)([a-zA-Z0-9_-]{6,32})", raw)
    m_yt_short = re.search(r"(?:youtu\.be/|youtube\.com/(?:shorts|embed)/)([a-zA-Z0-9_-]{6,32})", raw)
    if m_yt_watch:
        return "youtube", m_yt_watch.group(1)
    if m_yt_short:
        return "youtube", m_yt_short.group(1)

    m_gd_file = re.search(r"drive\.google\.com/file/d/([a-zA-Z0-9_-]{10,80})", raw)
    m_gd_id = re.search(r"drive\.google\.com/(?:open|uc)\?[^#\s]*id=([a-zA-Z0-9_-]{10,80})", raw)
    if m_gd_file:
        return "gdrive", m_gd_file.group(1)
    if m_gd_id:
        return "gdrive", m_gd_id.group(1)

    if allow_bare_youtube_id and re.match(r"^[a-zA-Z0-9_-]{6,32}$", raw):
        return "youtube", raw
    return None, None


def _format_nominatim_label(item):
    if not isinstance(item, dict):
        return ""
    addr = item.get("address") if isinstance(item.get("address"), dict) else {}
    city = (
        addr.get("city")
        or addr.get("town")
        or addr.get("village")
        or addr.get("municipality")
        or addr.get("hamlet")
        or addr.get("county")
    )
    region = addr.get("state") or addr.get("province") or addr.get("region")
    country = addr.get("country")
    parts = [p for p in (city, region, country) if p]
    if parts:
        return ", ".join(dict.fromkeys(parts))
    return str(item.get("display_name") or "").strip()[:140]


def nominatim_geocode_query(q=None, lat=None, lon=None):
    """Consulta OpenStreetMap Nominatim (búsqueda o geocodificación inversa) sin clave API."""
    headers = {"User-Agent": f"VetaArbolFamiliar/1.0 (+{GITHUB_REPO_URL})"}
    if q is not None:
        url = (
            "https://nominatim.openstreetmap.org/search"
            f"?format=jsonv2&addressdetails=1&limit=6&accept-language=es&q={quote(str(q).strip()[:120])}"
        )
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw_list = json.loads(resp.read().decode("utf-8"))
        results = []
        for it in (raw_list if isinstance(raw_list, list) else []):
            lbl = _format_nominatim_label(it)
            try:
                la = float(it.get("lat"))
                lo = float(it.get("lon"))
            except (TypeError, ValueError):
                continue
            if lbl:
                results.append({"label": lbl, "lat": la, "lon": lo})
        return {"results": results}

    url = (
        "https://nominatim.openstreetmap.org/reverse"
        f"?format=jsonv2&addressdetails=1&accept-language=es&lat={float(lat)}&lon={float(lon)}"
    )
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=8) as resp:
        it = json.loads(resp.read().decode("utf-8"))
    lbl = _format_nominatim_label(it)
    return {"result": {"label": lbl, "lat": float(lat), "lon": float(lon)} if lbl else None}


def save_data_url_file(data_url, subfolder, prefix="archivo", orig_filename=""):
    if not data_url or not data_url.startswith("data:"):
        return None, 0

    match = re.match(r"^data:([^;,]+)(?:;[^,]+)*;base64,(.+)$", data_url, re.DOTALL)
    if not match:
        return None, 0

    mime_type = match.group(1).strip().lower()
    b64_data = match.group(2)
    try:
        raw_bytes = base64.b64decode(b64_data, validate=True)
    except Exception:
        return None, 0

    safe_prefix = re.sub(r"[^a-zA-Z0-9_-]", "", str(prefix or "archivo"))[:48] or "archivo"
    ext = _resolve_upload_ext(mime_type, orig_filename)
    if not ext:
        return None, 0
    target_dir = UPLOADS_DIR / subfolder
    target_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{safe_prefix}-{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}{ext}"
    file_path = target_dir / filename
    with open(file_path, "wb") as f:
        f.write(raw_bytes)

    size_kb = max(1, round(len(raw_bytes) / 1024))
    return f"./uploads/{subfolder}/{filename}", size_kb


def prepare_color_jpeg_for_vlm(raw_bytes, max_dim=1400):
    """Prepara JPEG en color redimensionado para VLMs (Gemini/Gemma leen mejor tinta antigua en color)."""
    if not HAS_PIL:
        return base64.b64encode(raw_bytes).decode("ascii")
    img = Image.open(io.BytesIO(raw_bytes))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _is_ollama_reachable():
    req = urllib.request.Request(f"{OLLAMA_URL}/api/tags", method="GET")
    try:
        with urllib.request.urlopen(req, timeout=OLLAMA_CONNECT_TIMEOUT) as resp:
            return resp.status == 200
    except Exception:
        return False


def _ocr_via_ollama(b64_jpg, model=None):
    if not _is_ollama_reachable():
        return {"ok": False, "error": "Servidor Ollama no disponible"}
    model_name = model or get_ollama_model()
    payload = json.dumps(
        {
            "model": model_name,
            "stream": False,
            "messages": [{"role": "user", "content": HANDWRITING_OCR_PROMPT, "images": [b64_jpg]}],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = ((body.get("message") or {}).get("content") or "").strip()
        return {"ok": bool(text), "text": text, "engine": f"ollama:{model_name}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _ocr_via_gemini(b64_jpg, api_key, engine_tag="gemini:owner"):
    if not api_key:
        return {"ok": False, "error": "Clave de Google Gemini no configurada."}
    # shortcut: sin retry multi-modelo ante 429, avisar para reintentar en 1 minuto
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{get_gemini_model()}:generateContent"
    payload = json.dumps(
        {
            "contents": [
                {
                    "parts": [
                        {"text": HANDWRITING_OCR_PROMPT},
                        {"inline_data": {"mime_type": "image/jpeg", "data": b64_jpg}},
                    ]
                }
            ]
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        parts = (((body.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
        text = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
        if not text:
            return {"ok": False, "error": "Google Gemini no devolvió texto legible para esta imagen."}
        return {"ok": True, "text": text, "engine": engine_tag}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "error": _format_gemini_http_error(exc, "consultar")}
    except Exception as exc:
        return {"ok": False, "error": f"No se pudo conectar con Google Gemini: {exc}"}


def preprocess_image_for_ocr(data_url, use_cloud=False, user_gemini_key=None):
    """
    Preprocesa la fotografía o escaneo de una carta (realce de contraste en papel antiguo)
    e intenta extracción manuscrita con Google Gemini (nube/BYOK) o Ollama local (Gemma 3).
    """
    if not data_url or not data_url.startswith("data:"):
        return {"ok": False, "error": "Imagen inválida para OCR"}

    match = re.match(r"^data:([^;,]+)(?:;[^,]+)*;base64,(.+)$", data_url, re.DOTALL)
    if not match:
        return {"ok": False, "error": "Formato base64 inválido"}

    raw_bytes = base64.b64decode(match.group(2))
    enhanced_data_url = data_url
    width, height = 0, 0
    server_text = ""
    server_ocr_used = False
    ocr_engine = ""
    vlm_b64 = ""

    if HAS_PIL:
        try:
            img = Image.open(io.BytesIO(raw_bytes))
            img = ImageOps.exif_transpose(img)
            width, height = img.size
            vlm_b64 = prepare_color_jpeg_for_vlm(raw_bytes)

            if width < 1000:
                ratio = 1200 / max(1, width)
                img = img.resize((int(width * ratio), int(height * ratio)), Image.Resampling.LANCZOS)
            elif width > 2200:
                ratio = 2000 / width
                img = img.resize((int(width * ratio), int(height * ratio)), Image.Resampling.LANCZOS)

            gray = ImageOps.grayscale(img)
            gray = ImageOps.autocontrast(gray, cutoff=2)
            gray = ImageEnhance.Contrast(gray).enhance(1.55)
            gray = ImageEnhance.Sharpness(gray).enhance(1.7)

            buf = io.BytesIO()
            gray.save(buf, format="JPEG", quality=88)
            enhanced_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            enhanced_data_url = f"data:image/jpeg;base64,{enhanced_b64}"
        except Exception as e:
            return {"ok": False, "error": f"Error procesando imagen: {e}"}
    else:
        vlm_b64 = base64.b64encode(raw_bytes).decode("ascii")

    # 1. Nube explícita (clave BYOK del Co-editor o clave del Propietario)
    if user_gemini_key:
        g_res = _ocr_via_gemini(vlm_b64, user_gemini_key, engine_tag="gemini:byok")
        if not g_res.get("ok"):
            return {"ok": False, "error": g_res.get("error"), "enhancedDataUrl": enhanced_data_url}
        server_text = g_res["text"]
        server_ocr_used = True
        ocr_engine = g_res["engine"]
    elif use_cloud:
        g_res = _ocr_via_gemini(vlm_b64, get_gemini_api_key(), engine_tag="gemini:owner")
        if not g_res.get("ok"):
            return {"ok": False, "error": g_res.get("error"), "enhancedDataUrl": enhanced_data_url}
        server_text = g_res["text"]
        server_ocr_used = True
        ocr_engine = g_res["engine"]
    else:
        # 2. Local gratuito y privado: Ollama (Google Gemma 3 4B) -> fallback Tesseract binario / Tesseract.js
        oll_res = _ocr_via_ollama(vlm_b64)
        if oll_res.get("ok") and oll_res.get("text"):
            server_text = oll_res["text"]
            server_ocr_used = True
            ocr_engine = oll_res["engine"]
        elif HAS_PIL and shutil.which("tesseract"):
            tesseract_bin = shutil.which("tesseract")
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_path = Path(tmpdir) / "ocr.jpg"
                tmp_path.write_bytes(base64.b64decode(enhanced_data_url.split(",", 1)[1]))
                proc = subprocess.run(
                    [tesseract_bin, str(tmp_path), "stdout", "-l", "spa+eng"],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    server_text = proc.stdout.strip()
                    server_ocr_used = True
                    ocr_engine = "tesseract-server"

    return {
        "ok": True,
        "enhancedDataUrl": enhanced_data_url,
        "width": width,
        "height": height,
        "serverOcrUsed": server_ocr_used,
        "serverText": server_text,
        "ocrEngine": ocr_engine,
        "pilEnabled": HAS_PIL,
    }


def _read_safe_zip_xml(raw_bytes, entry_name, max_entry_bytes=10 * 1024 * 1024, max_total_bytes=25 * 1024 * 1024):
    """Lee una entrada XML desde DOCX/ODT verificando el tamaño descomprimido para evitar bombas ZIP."""
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        total_uncompressed = sum(max(0, info.file_size) for info in zf.infolist())
        if total_uncompressed > max_total_bytes:
            raise ValueError("El documento descomprimido excede el límite seguro de memoria.")
        info = zf.getinfo(entry_name)
        if info.file_size > max_entry_bytes:
            raise ValueError("El contenido XML del documento excede el límite seguro de memoria.")
        data = zf.read(info)
        if len(data) > max_entry_bytes:
            raise ValueError("El contenido XML del documento excede el límite seguro de memoria.")
        return data


def extract_document_text(data_url, filename="", use_cloud=False, user_gemini_key=None):
    """
    Extrae texto de documentos (PDF, DOCX, DOC, ODT, TXT) usando únicamente stdlib y
    binarios nativos del sistema. Si el archivo es imagen o PDF escaneado, prepara la
    imagen para OCR con `preprocess_image_for_ocr()`.
    """
    if not data_url or not data_url.startswith("data:"):
        return {"ok": False, "error": "Archivo inválido para procesamiento."}

    match = re.match(r"^data:([^;,]+)(?:;[^,]+)*;base64,(.+)$", data_url, re.DOTALL)
    if not match:
        return {"ok": False, "error": "Formato base64 inválido."}

    mime_type = match.group(1).strip().lower()
    ext = Path(filename or "").suffix.lower()
    if mime_type.startswith("image/") or ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"):
        return preprocess_image_for_ocr(data_url, use_cloud=use_cloud, user_gemini_key=user_gemini_key)

    try:
        raw_bytes = base64.b64decode(match.group(2), validate=True)
    except Exception:
        return {"ok": False, "error": "No se pudo decodificar el documento."}

    if mime_type.startswith("audio/") or ext in AUDIO_EXTENSIONS:
        api_key = user_gemini_key or (get_gemini_api_key() if use_cloud else None)
        engine_tag = "gemini:byok" if user_gemini_key else ("gemini:owner" if use_cloud else "")
        res = transcribe_audio_via_gemini(raw_bytes, mime_type, api_key, engine_tag=engine_tag, ext=ext or ".mp3")
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "No se pudo transcribir el audio."}
        return {
            "ok": True,
            "isDocument": True,
            "isAudio": True,
            "docFormat": (ext.lstrip(".") or "audio"),
            "serverOcrUsed": True,
            "serverText": res["text"],
            "ocrEngine": res.get("engine") or engine_tag or "gemini",
            "enhancedDataUrl": None,
        }

    # TXT plano
    if ext == ".txt" or mime_type == "text/plain":
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = raw_bytes.decode("latin-1", errors="replace")
        return {
            "ok": True,
            "isDocument": True,
            "docFormat": "txt",
            "serverOcrUsed": True,
            "serverText": text.strip(),
            "enhancedDataUrl": None,
        }

    # DOCX (MS Word / Google Docs exportado como .docx)
    if ext == ".docx" or "wordprocessingml" in mime_type:
        try:
            xml_bytes = _read_safe_zip_xml(raw_bytes, "word/document.xml")
            root = ET.fromstring(xml_bytes)
            paragraphs = []
            for p in root.iter():
                if p.tag.endswith("}p") or p.tag == "p":
                    line = "".join(t for t in p.itertext()).strip()
                    if line:
                        paragraphs.append(line)
            return {
                "ok": True,
                "isDocument": True,
                "docFormat": "docx",
                "serverOcrUsed": True,
                "serverText": "\n".join(paragraphs),
                "enhancedDataUrl": None,
            }
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo leer el archivo DOCX: {exc}"}

    # ODT (LibreOffice / OpenOffice / Google Docs exportado como .odt)
    if ext == ".odt" or "opendocument.text" in mime_type:
        try:
            xml_bytes = _read_safe_zip_xml(raw_bytes, "content.xml")
            root = ET.fromstring(xml_bytes)
            paragraphs = []
            for el in root.iter():
                if el.tag.endswith("}p") or el.tag.endswith("}h"):
                    line = "".join(t for t in el.itertext()).strip()
                    if line:
                        paragraphs.append(line)
            return {
                "ok": True,
                "isDocument": True,
                "docFormat": "odt",
                "serverOcrUsed": True,
                "serverText": "\n".join(paragraphs),
                "enhancedDataUrl": None,
            }
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo leer el archivo ODT: {exc}"}

    # PDF (texto nativo con pdftotext, o fallback a imagen página 1 con pdftoppm para PDF escaneado)
    if ext == ".pdf" or mime_type == "application/pdf":
        pdftotext_bin = shutil.which("pdftotext")
        if pdftotext_bin:
            try:
                proc = subprocess.run(
                    [pdftotext_bin, "-", "-"],
                    input=raw_bytes,
                    capture_output=True,
                    timeout=20,
                )
                extracted = proc.stdout.decode("utf-8", errors="replace").strip() if proc.returncode == 0 else ""
                if extracted:
                    return {
                        "ok": True,
                        "isDocument": True,
                        "docFormat": "pdf",
                        "serverOcrUsed": True,
                        "serverText": extracted,
                        "enhancedDataUrl": None,
                    }
            except Exception:
                pass

        pdftoppm_bin = shutil.which("pdftoppm")
        if pdftoppm_bin:
            try:
                with tempfile.TemporaryDirectory() as tmpdir:
                    pdf_path = Path(tmpdir) / "doc.pdf"
                    out_prefix = Path(tmpdir) / "page"
                    pdf_path.write_bytes(raw_bytes)
                    subprocess.run(
                        [pdftoppm_bin, "-jpeg", "-r", "150", "-f", "1", "-l", "1", str(pdf_path), str(out_prefix)],
                        capture_output=True,
                        timeout=25,
                    )
                    jpgs = sorted(Path(tmpdir).glob("page*.jpg"))
                    if jpgs:
                        img_b64 = base64.b64encode(jpgs[0].read_bytes()).decode("ascii")
                        ocr_res = preprocess_image_for_ocr(
                            f"data:image/jpeg;base64,{img_b64}",
                            use_cloud=use_cloud,
                            user_gemini_key=user_gemini_key,
                        )
                        ocr_res["isDocument"] = True
                        ocr_res["docFormat"] = "pdf_scanned"
                        return ocr_res
            except Exception as exc:
                return {"ok": False, "error": f"No se pudo renderizar el PDF escaneado: {exc}"}

        return {
            "ok": True,
            "isDocument": True,
            "docFormat": "pdf",
            "serverOcrUsed": True,
            "serverText": "",
            "enhancedDataUrl": None,
        }

    # DOC clásico (MS Word 97-2003) con antiword o catdoc
    if ext == ".doc" or mime_type == "application/msword":
        tool = shutil.which("antiword") or shutil.which("catdoc")
        if not tool:
            return {"ok": False, "error": "El servidor no tiene extractor para archivos .doc antiguos."}
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                doc_path = Path(tmpdir) / "doc.doc"
                doc_path.write_bytes(raw_bytes)
                proc = subprocess.run([tool, str(doc_path)], capture_output=True, timeout=20)
                text = proc.stdout.decode("utf-8", errors="replace").strip()
                return {
                    "ok": True,
                    "isDocument": True,
                    "docFormat": "doc",
                    "serverOcrUsed": True,
                    "serverText": text,
                    "enhancedDataUrl": None,
                }
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo leer el archivo .doc: {exc}"}

    return {
        "ok": False,
        "error": "Formato no soportado. Usá imágenes, PDF, DOCX, DOC, ODT o TXT.",
    }


class FamilyTreeHandler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 90

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC_DIR), **kwargs)

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError, TimeoutError, socket.timeout):
            self.close_connection = True

    def end_headers(self):
        self.send_header("Connection", "close")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        self.send_header("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
        self.send_header(
            "Content-Security-Policy",
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'",
        )
        self.send_header(
            "Content-Security-Policy-Report-Only",
            (
                "default-src 'self'; "
                "script-src 'self' https://accounts.google.com https://unpkg.com https://cdn.jsdelivr.net 'wasm-unsafe-eval' blob:; "
                "worker-src 'self' blob: https://cdn.jsdelivr.net; "
                "style-src 'self' 'unsafe-inline' https://accounts.google.com https://unpkg.com; "
                "img-src 'self' data: blob: https://*.openstreetmap.org https://unpkg.com https://*.googleusercontent.com; "
                "media-src 'self' data: blob:; "
                "connect-src 'self' https://accounts.google.com https://unpkg.com https://cdn.jsdelivr.net https://tessdata.projectnaptha.com; "
                "frame-src https://accounts.google.com https://www.youtube-nocookie.com https://www.youtube.com https://drive.google.com; "
                "font-src 'self' data:; "
                "object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
            ),
        )
        super().end_headers()

    def list_directory(self, path):
        self._send_json({"ok": False, "error": "Listado deshabilitado"}, 404)
        return None

    def _send_json(self, payload, status=200, extra_headers=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for hdr_name, hdr_val in (extra_headers or []):
                self.send_header(hdr_name, hdr_val)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, TimeoutError, socket.timeout):
            self.close_connection = True

    def _client_ip(self):
        remote = self.client_address[0] if self.client_address else ""
        if remote in ("127.0.0.1", "::1"):
            xff = (self.headers.get("X-Forwarded-For") or "").strip()
            if xff:
                return xff.split(",")[0].strip()
        return remote or "unknown"

    def _session_cookie_headers(self, token, max_age=SESSION_TTL_SECONDS):
        is_https = (
            (self.headers.get("X-Forwarded-Proto") or "").strip().lower() == "https"
            or os.environ.get("COOKIE_SECURE", "").strip() == "1"
        )
        cookie = f"__session={token}; HttpOnly; Path=/; SameSite=Lax; Max-Age={int(max_age)}"
        if is_https:
            cookie += "; Secure"
        return [("Set-Cookie", cookie)]

    def _get_session_info(self):
        cookie_hdr = self.headers.get("Cookie") or ""
        for part in cookie_hdr.split(";"):
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            if k.strip() == "__session":
                parsed = verify_session_token(v.strip())
                if parsed:
                    return parsed["u"], parsed["n"]
        if trust_tailscale_serve() and (self.client_address[0] in ("127.0.0.1", "::1")):
            ts_user = (self.headers.get("Tailscale-User-Login") or "").strip().lower()
            if ts_user:
                ts_name = (self.headers.get("Tailscale-User-Name") or "").strip()
                return ts_user, ts_name
        return "", ""

    def _get_session_pin_tree(self):
        cookie_hdr = self.headers.get("Cookie") or ""
        for part in cookie_hdr.split(";"):
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            if k.strip() == "__session":
                parsed = verify_session_token(v.strip())
                if parsed:
                    return parsed.get("t") or ""
        return ""

    def _require_session(self):
        user_email, _ = self._get_session_info()
        if not user_email:
            self._send_json({"ok": False, "error": "Sesión requerida. Iniciá sesión para continuar."}, 401)
            return ""
        return user_email

    def _check_csrf_origin(self):
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        origin_host = urlparse(origin).netloc.lower()
        allowed_hosts = set()
        xfh = (self.headers.get("X-Forwarded-Host") or "").split(",")[0].strip().lower()
        host = (self.headers.get("Host") or "").strip().lower()
        pub_origin = (os.environ.get("PUBLIC_ORIGIN") or "").strip()
        if xfh:
            allowed_hosts.add(xfh)
        if host:
            allowed_hosts.add(host)
        if pub_origin:
            pub_host = urlparse(pub_origin).netloc.lower()
            if pub_host:
                allowed_hosts.add(pub_host)
        if allowed_hosts and origin_host not in allowed_hosts:
            self._send_json({"ok": False, "error": "Origen de petición inválido (CSRF)."}, 403)
            return False
        return True

    def _check_tree_read_access(self, data, tree_id, user_email, trees_map=None):
        clean_user = str(user_email or "").strip().lower()
        if clean_user.startswith("codigo:"):
            pin_tree = self._get_session_pin_tree()
            if pin_tree and normalize_tree_id(tree_id) != pin_tree:
                return False, False
            return (True, False) if is_user_directly_authorized(data, user_email) else (False, False)
        if is_user_directly_authorized(data, user_email):
            return True, False
        if has_cross_tree_read_access(tree_id, user_email, trees_map=trees_map):
            return True, True
        return False, False

    def _is_session_active_anywhere(self, user_email, trees_map=None):
        clean = str(user_email or "").strip().lower()
        if not clean:
            return False
        if isinstance(trees_map, dict):
            all_trees = trees_map
        else:
            all_trees, _ = _get_cached_trees_and_uploads()
        return any(is_user_directly_authorized(tdata, clean) for tdata in all_trees.values())

    def _can_read_upload_path(self, raw_path, user_email):
        all_trees, upload_map = _get_cached_trees_and_uploads()
        if not self._is_session_active_anywhere(user_email, trees_map=all_trees):
            return False
        norm_req = "/" + str(raw_path or "").strip().lstrip("./")
        refs = upload_map.get(norm_req)
        if not refs:
            clean_user = str(user_email or "").strip().lower()
            fallback_tid = (self._get_session_pin_tree() or "default") if clean_user.startswith("codigo:") else "default"
            return is_user_directly_authorized(all_trees.get(fallback_tid) or {}, user_email)
        for tid, requires_edit in refs:
            tdata = all_trees.get(tid)
            if not tdata:
                continue
            if requires_edit:
                if can_user_edit(tdata, user_email):
                    return True
            elif self._check_tree_read_access(tdata, tid, user_email, trees_map=all_trees)[0]:
                return True
        return False

    def _serve_upload_with_range(self, candidate, head_only=False):
        file_size = candidate.stat().st_size
        ctype = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        range_hdr = (self.headers.get("Range") or "").strip()
        start = 0
        end = max(0, file_size - 1)
        is_partial = False

        if range_hdr and file_size > 0:
            m = re.match(r"^bytes=(\d*)-(\d*)$", range_hdr)
            if not m or (not m.group(1) and not m.group(2)):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else file_size - 1
            else:
                suffix_len = int(m.group(2))
                start = max(0, file_size - suffix_len)
                end = file_size - 1
            if start >= file_size or end < start:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            end = min(end, file_size - 1)
            is_partial = True

        content_len = 0 if file_size == 0 else (end - start + 1)
        try:
            self.send_response(206 if is_partial else 200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            if is_partial:
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
            self.send_header("Content-Length", str(content_len))
            self.send_header("Cache-Control", "private, no-cache")
            self.end_headers()

            if head_only or content_len <= 0:
                return
            with open(candidate, "rb") as f:
                f.seek(start)
                remaining = content_len
                while remaining > 0:
                    chunk = f.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, TimeoutError, socket.timeout):
            self.close_connection = True

    def _is_server_owner(self, user_email, trees_map=None):
        if not is_google_user(user_email):
            return False
        clean = user_email.strip().lower()
        admin_emails = {e.strip().lower() for e in (os.environ.get("ADMIN_EMAILS") or "").split(",") if e.strip()}
        if clean in admin_emails:
            return True
        if isinstance(trees_map, dict) and "default" in trees_map:
            def_data = trees_map["default"]
        else:
            def_data = load_family_data("default")
        def_owner = (def_data.get("metadata", {}).get("ownerEmail") or default_owner_email()).strip().lower()
        return bool(def_owner and clean == def_owner)

    def _can_create_tree(self, user_email):
        return self._is_server_owner(user_email)

    def _read_body_json(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            raise BadJsonBodyError("Content-Length inválido")
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise PayloadTooLargeError(
                f"El archivo supera el límite permitido de {MAX_BODY_BYTES // (1024 * 1024)} MB"
            )
        try:
            raw = self.rfile.read(length).decode("utf-8")
            return json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BadJsonBodyError(f"Cuerpo JSON malformado: {exc}")

    def _require_editor(self, data, user_email, msg="Sin permiso de edición"):
        if not can_user_edit(data, user_email):
            self._send_json({"ok": False, "error": msg}, 403)
            return False
        return True

    def _find_member_or_404(self, data, member_id):
        member = find_member(data, member_id)
        if not member:
            self._send_json({"ok": False, "error": "Familiar no encontrado"}, 404)
        return member

    def _req_tree_id(self, body=None, qs=None):
        raw = ""
        if isinstance(body, dict) and body.get("treeId"):
            raw = body.get("treeId")
        elif isinstance(qs, dict) and qs.get("treeId"):
            raw = qs.get("treeId", [""])[0]
        else:
            raw = self.headers.get("X-Tree-Id") or "default"
        return normalize_tree_id(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path == "/api/session/me":
            try:
                tree_id = self._req_tree_id(qs=qs)
            except BadJsonBodyError:
                tree_id = "default"
            try:
                data = load_family_data(tree_id)
            except FileNotFoundError:
                tree_id = "default"
                data = load_family_data("default")

            user_email, display_name = self._get_session_info()
            pin_tree = self._get_session_pin_tree() if (user_email and user_email.startswith("codigo:")) else ""
            if pin_tree and normalize_tree_id(tree_id) != pin_tree:
                try:
                    data = load_family_data(pin_tree)
                    tree_id = pin_tree
                except FileNotFoundError:
                    user_email = ""
                    display_name = ""
            if user_email and user_email.startswith("codigo:") and not is_user_directly_authorized(data, user_email):
                user_email = ""
                display_name = ""

            role_val = None
            if user_email:
                if is_user_directly_authorized(data, user_email):
                    role_val = get_user_role(data, user_email)
                elif has_cross_tree_read_access(tree_id, user_email):
                    role_val = "Lector"
                else:
                    role_val = "No autorizado"

            demo_enabled = allow_demo_login()
            demo_users = []
            if demo_enabled:
                meta = data.get("metadata", {})
                owner = meta.get("ownerEmail") or default_owner_email()
                co_editors = meta.get("coEditors", [])
                allowed = meta.get("allowedEmails", [])
                seen = set()
                for email in [owner, *co_editors, *allowed]:
                    clean = str(email or "").strip().lower()
                    if not clean or clean in seen:
                        continue
                    seen.add(clean)
                    demo_users.append({"email": clean, "role": get_user_role(data, clean)})

            return self._send_json(
                {
                    "ok": True,
                    "authenticated": bool(user_email),
                    "userEmail": user_email,
                    "displayName": display_name,
                    "role": role_val,
                    "theme": get_user_theme(user_email) if user_email else {"mode": "light", "customColor": "#f4efe6"},
                    "demoLoginEnabled": demo_enabled,
                    "demoUsers": demo_users,
                    "googleClientId": get_google_client_id(),
                    "familyName": data.get("metadata", {}).get("familyName") or "Árbol Familiar",
                    "githubRepoUrl": GITHUB_REPO_URL,
                    "projectContactUrl": get_project_contact_url(),
                    "bugReportUrl": f"{GITHUB_REPO_URL}/issues",
                    "ownerContacts": get_owner_contacts(),
                    "isPinGuest": bool(user_email and user_email.startswith("codigo:")),
                    "pinTreeId": pin_tree if (user_email and user_email.startswith("codigo:")) else "",
                    "treeId": tree_id,
                }
            )

        if parsed.path == "/uploads" or parsed.path.startswith("/uploads/"):
            req_user = self._require_session()
            if not req_user:
                return
            candidate = resolve_upload_path(parsed.path)
            if not candidate:
                return self._send_json({"ok": False, "error": "Archivo no encontrado"}, 404)
            if not self._can_read_upload_path(parsed.path, req_user):
                return self._send_json({"ok": False, "error": "Sin permiso para acceder a este archivo."}, 403)
            self._serve_upload_with_range(candidate)
            return

        if parsed.path == "/api/trees":
            req_user = self._require_session()
            if not req_user:
                return
            trees_map = _load_all_trees_map()
            trees_out = []
            is_pin_session = req_user.strip().lower().startswith("codigo:")
            pin_tree = self._get_session_pin_tree() if is_pin_session else ""
            for entry in load_trees_index():
                tid = entry.get("id", "default")
                tdata = trees_map.get(tid)
                if not tdata:
                    continue
                if is_pin_session:
                    if pin_tree and normalize_tree_id(tid) != pin_tree:
                        continue
                    direct = is_user_directly_authorized(tdata, req_user)
                    if not direct:
                        continue
                    cross = False
                else:
                    direct = is_user_directly_authorized(tdata, req_user)
                    cross = False if direct else has_cross_tree_read_access(tid, req_user, trees_map=trees_map)
                    if not direct and not cross:
                        continue
                role = get_user_role(tdata, req_user) if direct else "Lector"
                trees_out.append(
                    {
                        "id": tid,
                        "name": tdata.get("metadata", {}).get("familyName") or entry.get("name") or tid,
                        "ownerEmail": tdata.get("metadata", {}).get("ownerEmail") or entry.get("ownerEmail") or "",
                        "memberCount": len(tdata.get("members", [])),
                        "role": role,
                        "accessType": "direct" if direct else "cross_tree_readonly",
                    }
                )
            def_data = trees_map.get("default") or {}
            req_clean = req_user.strip().lower()
            pending_tree_reqs = [
                {
                    "id": r.get("id"),
                    "treeName": r.get("treeName"),
                    "createdAt": r.get("createdAt"),
                }
                for r in def_data.get("pendingApprovals", [])
                if r.get("type") == "create_tree" and str(r.get("requestedBy") or "").lower() == req_clean
            ]
            rejected_tree_reqs = [
                r
                for r in def_data.get("rejectedTreeRequests", [])
                if isinstance(r, dict) and str(r.get("email") or "").lower() == req_clean
            ]
            return self._send_json(
                {
                    "ok": True,
                    "trees": trees_out,
                    "canCreateDirectly": self._is_server_owner(req_user, trees_map=trees_map),
                    "isGoogleAccount": is_google_user(req_user),
                    "githubRepoUrl": GITHUB_REPO_URL,
                    "pendingTreeRequests": pending_tree_reqs,
                    "rejectedTreeRequests": rejected_tree_reqs,
                }
            )

        if parsed.path == "/api/family":
            req_user = self._require_session()
            if not req_user:
                return
            try:
                tree_id = self._req_tree_id(qs=qs)
                data = load_family_data(tree_id)
            except BadJsonBodyError as exc:
                return self._send_json({"ok": False, "error": str(exc)}, 400)
            except FileNotFoundError as exc:
                return self._send_json({"ok": False, "error": str(exc)}, 404)

            allowed, cross_ro = self._check_tree_read_access(data, tree_id, req_user)
            if not allowed:
                return self._send_json({"ok": False, "error": "No tienes acceso a este árbol familiar."}, 403)
            return self._send_json(sanitize_public_family_data(data, req_user, cross_tree_readonly=cross_ro))

        if parsed.path == "/api/family/access-codes":
            req_user = self._require_session()
            if not req_user:
                return
            try:
                tree_id = self._req_tree_id(qs=qs)
                data = load_family_data(tree_id)
            except (BadJsonBodyError, FileNotFoundError) as exc:
                return self._send_json({"ok": False, "error": str(exc)}, 400)
            if not self._require_editor(data, req_user, "Sin permisos administrativos."):
                return
            return self._send_json({"ok": True, "accessCodes": data.get("metadata", {}).get("accessCodes", [])})

        if parsed.path == "/api/family/comments":
            req_user = self._require_session()
            if not req_user:
                return
            if not is_google_user(req_user):
                return self._send_json(
                    {"ok": False, "error": "Los invitados con Código/PIN tienen acceso de solo lectura y no pueden acceder a sugerencias."},
                    403,
                )
            try:
                tree_id = self._req_tree_id(qs=qs)
                data = load_family_data(tree_id)
            except (BadJsonBodyError, FileNotFoundError) as exc:
                return self._send_json({"ok": False, "error": str(exc)}, 400)
            allowed, _ = self._check_tree_read_access(data, tree_id, req_user)
            if not allowed:
                return self._send_json({"ok": False, "error": "No tienes acceso a este árbol familiar."}, 403)
            return self._send_json({"ok": True, "comments": data.get("readerComments", [])})

        # Punto 9: Descarga de foto en tamaño original (solo usuarios con cuenta Google) + registro
        if parsed.path == "/api/family/photo-download":
            req_user = self._require_session()
            if not req_user:
                return
            member_id = (qs.get("memberId", [""])[0] or "").strip()
            photo_id = (qs.get("photoId", [""])[0] or "").strip()
            try:
                tree_id = self._req_tree_id(qs=qs)
            except BadJsonBodyError as exc:
                return self._send_json({"ok": False, "error": str(exc)}, 400)

            if not is_google_user(req_user):
                return self._send_json(
                    {
                        "ok": False,
                        "error": "La descarga en tamaño original está disponible solo para usuarios registrados con cuenta de Google.",
                    },
                    403,
                )

            candidate = None
            svg_payload = None
            content_type = "application/octet-stream"
            download_name = "foto.jpg"

            with DATA_LOCK:
                try:
                    data = load_family_data(tree_id)
                except FileNotFoundError as exc:
                    return self._send_json({"ok": False, "error": str(exc)}, 404)
                allowed, _ = self._check_tree_read_access(data, tree_id, req_user)
                if not allowed:
                    return self._send_json({"ok": False, "error": "No tienes acceso a este árbol familiar."}, 403)
                member = self._find_member_or_404(data, member_id)
                if not member:
                    return
                photo = next((p for p in member.get("photos", []) if p.get("id") == photo_id), None)
                if not photo:
                    return self._send_json({"ok": False, "error": "Fotografía no encontrada"}, 404)

                safe_title = re.sub(r"[^a-zA-Z0-9_-]+", "_", photo.get("title") or "foto").strip("_")[:60] or "foto"
                img_url = (photo.get("imageUrl") or "").strip()
                candidate = resolve_upload_path(img_url)
                if candidate:
                    content_type = mimetypes.guess_type(candidate.name)[0] or "image/jpeg"
                    download_name = f"{safe_title}{candidate.suffix or '.jpg'}"
                else:
                    title_esc = html.escape(str(photo.get("title") or "Fotografía familiar"), quote=True)
                    year_esc = html.escape(str(photo.get("year") or ""), quote=True)
                    name_esc = html.escape(str(member.get("name") or ""), quote=True)
                    cap_esc = html.escape(str(photo.get("caption") or "")[:140], quote=True)
                    svg = (
                        f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="900" viewBox="0 0 1200 900">'
                        f'<rect width="1200" height="900" fill="#efe3cd"/>'
                        f'<rect x="40" y="40" width="1120" height="820" rx="20" fill="#dcc5a1" stroke="#7a5c3d" stroke-width="6"/>'
                        f'<text x="600" y="390" text-anchor="middle" font-family="Georgia,serif" font-size="46" fill="#3a2818">{title_esc}</text>'
                        f'<text x="600" y="455" text-anchor="middle" font-family="Georgia,serif" font-size="30" fill="#5e4630">{name_esc} · {year_esc}</text>'
                        f'<text x="600" y="530" text-anchor="middle" font-family="Georgia,serif" font-size="22" fill="#4f3a27">{cap_esc}</text>'
                        f'</svg>'
                    )
                    svg_payload = svg.encode("utf-8")
                    content_type = "image/svg+xml"
                    download_name = f"{safe_title}.svg"

                add_history_entry(
                    data,
                    req_user,
                    "photo_downloaded",
                    f"Descargó fotografía original '{photo.get('title', 'Sin título')}'",
                    f"Familiar: {member.get('name', '')} · Archivo: {download_name}",
                )
                save_family_data(data, tree_id)

            raw_bytes = candidate.read_bytes() if candidate else svg_payload
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"; filename*=UTF-8\'\'{quote(download_name)}')
            self.send_header("Content-Length", str(len(raw_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw_bytes)
            return

        if parsed.path == "/api/tts":
            req_user = self._require_session()
            if not req_user:
                return
            if not self._is_session_active_anywhere(req_user):
                return self._send_json({"ok": False, "error": "Sesión revocada o expirada."}, 403)
            text = (qs.get("text", [""])[0] or "").strip()[:500]
            voice = (qs.get("voice", ["es-419+m3"])[0] or "es-419+m3").strip()
            try:
                speed = int(qs.get("speed", ["138"])[0] or 138)
                pitch = int(qs.get("pitch", ["45"])[0] or 45)
            except ValueError:
                return self._send_json({"ok": False, "error": "Parámetros de velocidad o tono inválidos."}, 400)

            if not text:
                return self._send_json({"ok": False, "error": "Falta texto"}, 400)

            if not voice.startswith("es"):
                voice = "es-419+m3"
            speed = max(100, min(180, speed))
            pitch = max(25, min(75, pitch))

            try:
                ctype, audio_bytes = synthesize_tts_audio(text, voice=voice, speed=speed, pitch=pitch)
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(audio_bytes)))
                self.send_header("Cache-Control", "private, max-age=3600")
                self.end_headers()
                self.wfile.write(audio_bytes)
                return
            except Exception as e:
                return self._send_json({"ok": False, "error": str(e)}, 500)

        if parsed.path == "/api/geocode":
            req_user = self._require_session()
            if not req_user:
                return
            if not self._is_session_active_anywhere(req_user):
                return self._send_json({"ok": False, "error": "Sesión revocada o expirada."}, 403)
            q_val = (qs.get("q", [""])[0] or "").strip()
            lat_raw = (qs.get("lat", [""])[0] or "").strip()
            lon_raw = (qs.get("lon", [""])[0] or "").strip()
            try:
                if q_val:
                    if len(q_val) < 2:
                        return self._send_json({"ok": True, "results": []})
                    res = nominatim_geocode_query(q=q_val)
                    return self._send_json({"ok": True, **res})
                if lat_raw and lon_raw:
                    lat_f = float(lat_raw)
                    lon_f = float(lon_raw)
                    if not (math.isfinite(lat_f) and math.isfinite(lon_f) and -90 <= lat_f <= 90 and -180 <= lon_f <= 180):
                        return self._send_json({"ok": False, "error": "Coordenadas inválidas."}, 400)
                    res = nominatim_geocode_query(lat=lat_f, lon=lon_f)
                    return self._send_json({"ok": True, **res})
                return self._send_json({"ok": False, "error": "Indicá una localidad o coordenadas."}, 400)
            except Exception as exc:
                return self._send_json({"ok": False, "error": f"Error buscando localidad: {exc}"}, 502)

        return super().do_GET()

    def do_HEAD(self):
        parsed = urlparse(self.path)
        if parsed.path == "/uploads" or parsed.path.startswith("/uploads/"):
            req_user = self._require_session()
            if not req_user:
                return
            candidate = resolve_upload_path(parsed.path)
            if not candidate:
                self.send_response(404)
                self.end_headers()
                return
            if not self._can_read_upload_path(parsed.path, req_user):
                self.send_response(403)
                self.end_headers()
                return
            self._serve_upload_with_range(candidate, head_only=True)
            return
        if parsed.path.startswith("/api/"):
            self.send_response(405)
            self.end_headers()
            return
        super().do_HEAD()

    def do_POST(self):
        try:
            if not self._check_csrf_origin():
                return
            parsed = urlparse(self.path)
            if parsed.path == "/api/session/demo":
                return self._handle_post_session_demo()
            if parsed.path == "/api/session/google":
                return self._handle_post_session_google()
            if parsed.path in ("/api/family/auth-code", "/api/session/code"):
                return self._handle_post_auth_code()
            if parsed.path == "/api/session/logout":
                # shortcut: omite "cache" en Clear-Site-Data para no borrar el shell offline PWA en conexiones lentas; agregar si se cachearan datos privados.
                logout_headers = list(self._session_cookie_headers("", max_age=0))
                logout_headers.append(("Clear-Site-Data", '"cookies", "storage"'))
                return self._send_json(
                    {"ok": True},
                    extra_headers=logout_headers,
                )

            user_email = self._require_session()
            if not user_email:
                return

            if parsed.path == "/api/session/theme":
                if not self._is_session_active_anywhere(user_email):
                    return self._send_json({"ok": False, "error": "Sesión revocada o expirada."}, 403)
                body = self._read_body_json()
                saved = set_user_theme(
                    user_email,
                    body.get("mode") or "system",
                    body.get("customColor") or "#f4efe6",
                )
                return self._send_json({"ok": True, "theme": saved})

            if parsed.path == "/api/family/upload-file":
                return self._handle_post_upload_file(parsed.query, user_email)
            # Rutas lentas con llamadas de red/IA corren fuera de DATA_LOCK para no bloquear el servidor
            if parsed.path == "/api/ocr":
                return self._handle_post_ocr(user_email)
            if parsed.path == "/api/family/resolve-approval":
                return self._handle_post_resolve_approval(user_email)
            with DATA_LOCK:
                return self._handle_post(parsed.path, user_email)
        except PayloadTooLargeError as exc:
            return self._send_json({"ok": False, "error": str(exc)}, 413)
        except BadJsonBodyError as exc:
            return self._send_json({"ok": False, "error": str(exc)}, 400)
        except FileNotFoundError as exc:
            return self._send_json({"ok": False, "error": str(exc)}, 404)

    def _handle_post_session_demo(self):
        if not allow_demo_login():
            return self._send_json({"ok": False, "error": "El selector demo está deshabilitado en este servidor."}, 403)
        body = self._read_body_json()
        tree_id = self._req_tree_id(body=body)
        email = (body.get("email") or "").strip().lower()
        if not email or not is_google_user(email):
            return self._send_json({"ok": False, "error": "Correo inválido."}, 400)
        with DATA_LOCK:
            data = load_family_data(tree_id)
            allowed, _ = self._check_tree_read_access(data, tree_id, email)
            if not allowed:
                return self._send_json(
                    {"ok": False, "error": "Esta cuenta no figura en la Lista Blanca familiar."},
                    403,
                )
            role = get_user_role(data, email)
        token = make_session_token(email)
        return self._send_json(
            {"ok": True, "userEmail": email, "role": role, "theme": get_user_theme(email)},
            extra_headers=self._session_cookie_headers(token),
        )

    def _handle_post_session_google(self):
        if not get_google_client_id():
            return self._send_json(
                {"ok": False, "error": "Google Sign-In no está configurado en este servidor."},
                503,
            )
        body = self._read_body_json()
        credential = (body.get("credential") or "").strip()
        if not credential:
            return self._send_json({"ok": False, "error": "Falta credencial de Google."}, 400)
        try:
            g_info = verify_google_id_token(credential)
        except ValueError as exc:
            return self._send_json({"ok": False, "error": str(exc)}, 401)

        email = g_info["email"]
        display_name = g_info["name"]
        req_tree_id = self._req_tree_id(body=body)
        with DATA_LOCK:
            try:
                active_tree_id = req_tree_id
                data = load_family_data(active_tree_id)
            except FileNotFoundError:
                active_tree_id = "default"
                data = load_family_data("default")

            allowed, is_cross = self._check_tree_read_access(data, active_tree_id, email)
            if allowed:
                role = "Lector" if is_cross else get_user_role(data, email)
            else:
                all_trees, _ = _get_cached_trees_and_uploads()
                found_tid = None
                found_role = None
                for tid, tdata in all_trees.items():
                    if is_user_directly_authorized(tdata, email):
                        found_tid = tid
                        found_role = get_user_role(tdata, email)
                        break
                if not found_tid:
                    return self._send_json(
                        {
                            "ok": False,
                            "error": f"La cuenta {email} no figura en la Lista Blanca familiar. Solicitá acceso al propietario.",
                        },
                        403,
                    )
                active_tree_id = found_tid
                role = found_role

        token = make_session_token(email, display_name=display_name)
        return self._send_json(
            {
                "ok": True,
                "userEmail": email,
                "displayName": display_name,
                "role": role,
                "treeId": active_tree_id,
                "theme": get_user_theme(email),
            },
            extra_headers=self._session_cookie_headers(token),
        )

    def _handle_post_auth_code(self):
        ip = self._client_ip()
        if not _check_pin_rate_limit(ip):
            return self._send_json(
                {"ok": False, "error": "Demasiados intentos fallidos. Esperá 10 minutos antes de volver a probar."},
                429,
            )
        body = self._read_body_json()
        tree_id = self._req_tree_id(body=body)
        code = (body.get("code") or "").strip().upper()
        name = (body.get("name") or "").strip()[:80] or "Familiar Invitado"
        if not code:
            return self._send_json({"ok": False, "error": "Ingresá un código familiar o PIN."}, 400)

        with DATA_LOCK:
            data = load_family_data(tree_id)
            codes = data.get("metadata", {}).get("accessCodes", [])
            found = next((c for c in codes if (c.get("code") or "").strip().upper() == code), None)
            if not found:
                _record_pin_failure(ip)
                return self._send_json(
                    {"ok": False, "error": "Código o PIN inválido. Pedí un código al propietario o co-editor."},
                    401,
                )
            if not is_access_code_active(found):
                _record_pin_failure(ip)
                return self._send_json(
                    {"ok": False, "error": "Este código familiar ha vencido. Solicitá uno nuevo."},
                    401,
                )
            rem_sec = max(60, int(code_remaining_seconds(found)))
            ttl = min(SESSION_TTL_SECONDS, rem_sec)
            session_id = f"codigo:{found['code'].strip().lower()}"
            role = "Lector"
            label = found.get("label") or "Código Familiar"
            expires_at = found.get("expiresAt") or ""

        _clear_pin_failures(ip)
        token = make_session_token(session_id, display_name=name, ttl_seconds=ttl, pin_tree_id=tree_id)
        return self._send_json(
            {
                "ok": True,
                "sessionId": session_id,
                "displayName": name,
                "role": role,
                "label": label,
                "expiresAt": expires_at,
                "treeId": tree_id,
                "theme": get_user_theme(session_id),
            },
            extra_headers=self._session_cookie_headers(token, max_age=ttl),
        )

    def _handle_post_ocr(self, user_email):
        body = self._read_body_json()
        tree_id = self._req_tree_id(body=body)
        user_gemini_key = (self.headers.get("X-User-Gemini-Key") or "").strip()
        use_cloud = bool(body.get("useCloud", False))

        with DATA_LOCK:
            data = load_family_data(tree_id)
            allowed, _ = self._check_tree_read_access(data, tree_id, user_email)
            if not allowed:
                return self._send_json({"ok": False, "error": "No tienes acceso a este árbol familiar."}, 403)
            role = get_user_role(data, user_email)

        if role not in ("Propietario", "Co-editor"):
            return self._send_json(
                {"ok": False, "error": "Solo editores y co-editores pueden usar OCR."},
                403,
            )

        if user_gemini_key:
            if role not in ("Propietario", "Co-editor"):
                return self._send_json(
                    {"ok": False, "error": "Solo editores y co-editores pueden usar OCR con IA."},
                    403,
                )
        elif use_cloud:
            if role != "Propietario":
                return self._send_json(
                    {
                        "ok": False,
                        "error": "Solo el propietario puede consumir IA en la nube del sitio. Usá tu propia clave gratuita de Gemini o solicitá autorización al propietario.",
                    },
                    403,
                )
            if not get_gemini_api_key():
                return self._send_json(
                    {"ok": False, "error": "El servidor no tiene configurada GEMINI_API_KEY."},
                    400,
                )

        result = extract_document_text(
            body.get("dataUrl"),
            filename=body.get("filename") or "",
            use_cloud=use_cloud and not user_gemini_key,
            user_gemini_key=user_gemini_key or None,
        )
        return self._send_json(result, 200 if result.get("ok") else 400)

    def _handle_post_resolve_approval(self, user_email):
        body = self._read_body_json()
        tree_id = self._req_tree_id(body=body)
        req_id = body.get("requestId")
        decision = body.get("decision")  # 'approve' | 'reject'

        raw_img_bytes = None
        target_member_id = None
        target_letter_id = None
        candidate = None

        with DATA_LOCK:
            data = load_family_data(tree_id)
            if get_user_role(data, user_email) != "Propietario":
                return self._send_json(
                    {"ok": False, "error": "Solo el propietario puede aprobar o rechazar decisiones."},
                    403,
                )

            pending = data.get("pendingApprovals", [])
            req_obj = next((r for r in pending if r.get("id") == req_id), None)
            if not req_obj:
                return self._send_json({"ok": False, "error": "Solicitud no encontrada"}, 404)

            if req_obj.get("type") != "cloud_ocr" or decision != "approve":
                data["pendingApprovals"] = [r for r in pending if r.get("id") != req_id]
                rtype = req_obj.get("type")
                if decision == "approve":
                    if rtype == "delete_member":
                        remove_member_from_tree(data, req_obj["targetMemberId"])
                    elif rtype == "delete_media":
                        tgt_m = find_member(data, req_obj.get("targetMemberId"))
                        if tgt_m:
                            remove_media_from_member(tgt_m, req_obj.get("mediaType"), req_obj.get("mediaId", ""))
                    elif rtype == "approve_drive_video":
                        tgt_m = find_member(data, req_obj.get("targetMemberId"))
                        if tgt_m:
                            vid = next((v for v in tgt_m.get("videos", []) if v.get("id") == req_obj.get("mediaId")), None)
                            if vid:
                                vid["approvalStatus"] = "approved"
                                vid["approvedBy"] = user_email
                                vid["approvedAt"] = now_str()
                    elif rtype == "create_tree":
                        created_entry, _ = self._create_tree_record(
                            req_obj.get("requestedBy"),
                            req_obj.get("treeName"),
                            req_obj.get("founderName"),
                            req_obj.get("founderRole") or "Fundador/a",
                            req_obj.get("founderBirthYear") or "1950",
                            req_obj.get("founderBirthPlace") or "Argentina",
                        )
                        req_email = str(req_obj.get("requestedBy") or "").strip().lower()
                        data["rejectedTreeRequests"] = [
                            r
                            for r in data.get("rejectedTreeRequests", [])
                            if not (
                                isinstance(r, dict)
                                and str(r.get("email") or "").lower() == req_email
                                and r.get("treeName") == req_obj.get("treeName")
                            )
                        ]
                        save_family_data(data, tree_id)
                        return self._send_json(
                            {
                                "ok": True,
                                "decision": decision,
                                "createdTree": created_entry,
                                "data": sanitize_public_family_data(data, user_email),
                            }
                        )
                elif decision == "reject" and rtype == "approve_drive_video":
                    tgt_m = find_member(data, req_obj.get("targetMemberId"))
                    if tgt_m:
                        remove_media_from_member(tgt_m, "video", req_obj.get("mediaId", ""))
                elif decision == "reject" and rtype == "create_tree":
                    rej_list = [r for r in data.get("rejectedTreeRequests", []) if isinstance(r, dict)]
                    rej_list.insert(
                        0,
                        {
                            "email": str(req_obj.get("requestedBy") or "").strip().lower(),
                            "treeName": req_obj.get("treeName") or "",
                            "rejectedAt": now_str(),
                            "githubRepoUrl": GITHUB_REPO_URL,
                        },
                    )
                    data["rejectedTreeRequests"] = rej_list[:50]
                save_family_data(data, tree_id)
                return self._send_json(
                    {"ok": True, "decision": decision, "data": sanitize_public_family_data(data, user_email)}
                )

            # Aprobación de OCR IA en la nube: validar bajo lock y llamar a Gemini FUERA del lock
            if not get_gemini_api_key():
                return self._send_json(
                    {"ok": False, "error": "Configurá GEMINI_API_KEY en el servidor para autorizar OCR en la nube."},
                    400,
                )
            target_member_id = req_obj.get("targetMemberId")
            target_letter_id = req_obj.get("targetLetterId")
            member = find_member(data, target_member_id)
            letter = next((l for l in (member or {}).get("letters", []) if l.get("id") == target_letter_id), None)
            if not member or not letter:
                data["pendingApprovals"] = [r for r in pending if r.get("id") != req_id]
                save_family_data(data, tree_id)
                return self._send_json({"ok": False, "error": "La carta solicitada ya no existe."}, 404)

            img_url = (letter.get("scanImageUrl") or letter.get("enhancedScanUrl") or "").strip()
            audio_url = (letter.get("customAudioUrl") or "").strip()
            is_audio_req = req_obj.get("mediaKind") == "audio" or (bool(audio_url) and not bool(img_url))
            candidate = resolve_upload_path(audio_url if is_audio_req else img_url)
            if not candidate:
                return self._send_json(
                    {"ok": False, "error": "No se encontró el archivo de este recuerdo en el servidor."},
                    404,
                )

        # Lectura de disco y llamada lenta a Google Gemini FUERA de DATA_LOCK
        raw_media_bytes = candidate.read_bytes()
        if is_audio_req:
            ext_a = candidate.suffix.lower() or ".mp3"
            ocr_res = transcribe_audio_via_gemini(
                raw_media_bytes,
                _normalize_audio_mime("", ext_a),
                get_gemini_api_key(),
                engine_tag="gemini:owner",
                ext=ext_a,
            )
        else:
            vlm_b64 = prepare_color_jpeg_for_vlm(raw_media_bytes)
            ocr_res = _ocr_via_gemini(vlm_b64, get_gemini_api_key(), engine_tag="gemini:owner")
        if not ocr_res.get("ok"):
            return self._send_json({"ok": False, "error": ocr_res.get("error")}, 502)

        with DATA_LOCK:
            data = load_family_data(tree_id)
            data["pendingApprovals"] = [r for r in data.get("pendingApprovals", []) if r.get("id") != req_id]
            member = find_member(data, target_member_id)
            letter = next((l for l in (member or {}).get("letters", []) if l.get("id") == target_letter_id), None)
            if letter:
                text = ocr_res["text"]
                letter["paragraphs"] = [p.strip() for p in text.split("\n") if p.strip()]
                letter["ocrRawText"] = text
                letter["ocrEnabled"] = True
                letter["ocrStatus"] = "pending_review"
                letter["ocrEngine"] = ocr_res.get("engine") or "gemini:owner"
            save_family_data(data, tree_id)
            return self._send_json(
                {
                    "ok": True,
                    "decision": "approve",
                    "ocrEngine": "gemini:owner",
                    "data": sanitize_public_family_data(data, user_email),
                }
            )

    def _handle_post(self, path, user_email):
        body = self._read_body_json()
        tree_id = self._req_tree_id(body=body)
        routes = {
            "/api/trees": self._post_create_tree,
            "/api/family/link-tree": self._post_link_tree,
            "/api/family/delete-media": self._post_delete_media,
            "/api/family/migrate-video-youtube": self._post_migrate_video_youtube,
            "/api/family/permissions": self._post_permissions,
            "/api/family/positions": self._post_positions,
            "/api/family/tidy": self._post_tidy,
            "/api/family/request-cloud-ocr": self._post_request_cloud_ocr,
            "/api/family/upload": self._post_upload,
            "/api/family/update-letter-ocr": self._post_update_letter_ocr,
            "/api/family/update-photo": self._post_update_photo,
            "/api/family/member": self._post_member,
            "/api/family/bulk-members": self._post_bulk_members,
            "/api/family/delete-member": self._post_delete_member,
            "/api/family/comments": self._post_comments_create,
            "/api/family/comments/resolve": self._post_comments_resolve,
            "/api/family/access-codes": self._post_access_codes,
        }
        handler = routes.get(path)
        if not handler:
            return self._send_json({"ok": False, "error": "Ruta no encontrada"}, 404)
        return handler(body, tree_id, user_email)

    def _create_tree_record(self, owner_email, name, founder_name, founder_role, founder_birth, founder_birth_place="Argentina"):
        owner_clean = str(owner_email or "").strip().lower()
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32] or "familia"
        new_id = normalize_tree_id(f"{slug}-{secrets.token_hex(3)}")
        words = founder_name.split()
        initials = (words[0][0] + words[-1][0]).upper() if len(words) >= 2 else (founder_name[:2].upper() or "FI")
        founder_id = f"fundador-{new_id}"
        new_data = {
            "metadata": {
                "treeId": new_id,
                "familyName": name,
                "ownerEmail": owner_clean,
                "coEditors": [],
                "allowedEmails": [owner_clean],
                "driveRootFolder": f"Mi Unidad / Archivo_{re.sub(r'[^a-zA-Z0-9]+', '_', name)}",
                "accessCodes": [
                    {
                        "code": f"FAM-{secrets.token_hex(3).upper()}",
                        "label": f"Acceso {name}",
                        "role": "Lector",
                        "createdBy": owner_clean,
                        "createdAt": now_str(),
                        "expiresAt": compute_code_expiry_str(30),
                        "durationDays": 30,
                    }
                ],
            },
            "members": [
                {
                    "id": founder_id,
                    "name": founder_name,
                    "nickname": words[0] if words else founder_name,
                    "role": founder_role,
                    "generation": 1,
                    "branch": "ambas",
                    "birthYear": founder_birth,
                    "deathYear": "Presente",
                    "birthPlace": str(founder_birth_place or "Argentina").strip(),
                    "occupation": "Integrante fundador",
                    "x": 380,
                    "y": 140,
                    "spouseId": None,
                    "partnerships": [],
                    "parentIds": [],
                    "avatarColor": "#3B6978",
                    "avatarInitials": initials,
                    "bio": f"Integrante inicial del árbol {name}.",
                    "milestones": [{"year": founder_birth, "event": "Inicio del archivo familiar."}],
                    "letters": [],
                    "photos": [],
                    "videos": [],
                }
            ],
            "pendingApprovals": [],
            "historyLog": [
                {
                    "id": f"log-{int(time.time() * 1000)}",
                    "timestamp": now_str(),
                    "actorEmail": owner_clean,
                    "actorRole": "Propietario",
                    "category": "permissions_changed",
                    "summary": f"Creó el árbol familiar '{name}'",
                    "details": f"Integrante inicial: {founder_name}",
                }
            ],
            "readerComments": [],
        }
        save_family_data(new_data, new_id)
        trees = load_trees_index()
        entry = {"id": new_id, "name": name, "ownerEmail": owner_clean, "createdAt": now_str()}
        trees.append(entry)
        save_trees_index(trees)
        return entry, new_data

    def _post_create_tree(self, body, tree_id, user_email):
        owner_email = user_email.strip().lower()
        if not is_google_user(owner_email):
            return self._send_json(
                {
                    "ok": False,
                    "error": "Los invitados con Código/PIN no pueden crear árboles familiares. Iniciá sesión con una cuenta de Google o creá tu propia instancia desde GitHub.",
                    "requiresGoogle": True,
                    "githubRepoUrl": GITHUB_REPO_URL,
                },
                403,
            )

        name = (body.get("name") or "").strip()[:80]
        if not name:
            return self._send_json({"ok": False, "error": "Ingresá un nombre para el nuevo árbol familiar."}, 400)

        founder_name = (body.get("founderName") or f"Fundador/a {name}").strip()[:80]
        founder_role = (body.get("founderRole") or "Fundador/a").strip()[:60]
        founder_birth = (body.get("founderBirthYear") or "1950").strip()[:30]
        founder_birth_place = (body.get("founderBirthPlace") or "Argentina").strip()
        if is_future_birth_date(founder_birth):
            return self._send_json(
                {"ok": False, "error": "La fecha de nacimiento no puede ser posterior a la fecha actual."},
                400,
            )

        if not self._is_server_owner(owner_email):
            if not self._is_session_active_anywhere(owner_email):
                return self._send_json({"ok": False, "error": "Sesión sin acceso autorizado."}, 403)
            def_data = load_family_data("default")
            req_obj = {
                "id": f"req-tree-{int(time.time() * 1000)}",
                "type": "create_tree",
                "treeName": name,
                "founderName": founder_name,
                "founderRole": founder_role,
                "founderBirthYear": founder_birth,
                "founderBirthPlace": founder_birth_place,
                "requestedBy": owner_email,
                "requestedByRole": "Cuenta Google",
                "reason": (body.get("reason") or f"Solicitud para crear el árbol '{name}' en este servidor.").strip()[:200],
                "createdAt": now_str(),
            }
            def_data.setdefault("pendingApprovals", []).insert(0, req_obj)
            save_family_data(def_data, "default")
            return self._send_json(
                {
                    "ok": True,
                    "status": "pending_approval",
                    "request": req_obj,
                    "githubRepoUrl": GITHUB_REPO_URL,
                }
            )

        entry, new_data = self._create_tree_record(
            owner_email, name, founder_name, founder_role, founder_birth, founder_birth_place
        )
        trees = load_trees_index()
        return self._send_json(
            {
                "ok": True,
                "status": "created",
                "tree": entry,
                "trees": trees,
                "data": sanitize_public_family_data(new_data, owner_email),
            }
        )

    def _post_link_tree(self, body, tree_id, user_email):
        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email):
            return
        member = self._find_member_or_404(data, body.get("memberId"))
        if not member:
            return
        action = body.get("action") or "link"  # 'link' | 'unlink'
        target_tree_id = normalize_tree_id(body.get("targetTreeId"))
        if target_tree_id == tree_id:
            return self._send_json({"ok": False, "error": "No podés vincular un árbol consigo mismo."}, 400)

        links = list(member.get("linkedTrees") or [])
        if action == "unlink":
            member["linkedTrees"] = [l for l in links if l.get("treeId") != target_tree_id]
            add_history_entry(
                data,
                user_email,
                "member_edited",
                f"Desvinculó el árbol '{target_tree_id}' de {member['name']}",
            )
            save_family_data(data, tree_id)
            sanitized = sanitize_public_family_data(data, user_email)
            return self._send_json(
                {
                    "ok": True,
                    "member": find_member(sanitized, member["id"]) or member,
                    "members": sanitized.get("members", []),
                    "historyLog": data["historyLog"],
                }
            )

        target_data = load_family_data(target_tree_id)
        can_read_target, _ = self._check_tree_read_access(target_data, target_tree_id, user_email)
        target_name = (
            (target_data.get("metadata", {}).get("familyName") or target_tree_id)
            if can_read_target
            else target_tree_id
        )
        target_member_id = (body.get("targetMemberId") or "").strip()
        relation_note = (body.get("relationNote") or f"Árbol vinculado: {target_name}").strip()[:120]

        link_obj = {
            "treeId": target_tree_id,
            "treeName": target_name,
            "targetMemberId": target_member_id,
            "relationNote": relation_note,
        }
        links = [l for l in links if l.get("treeId") != target_tree_id]
        links.append(link_obj)
        member["linkedTrees"] = links

        if target_member_id and can_user_edit(target_data, user_email):
            tgt_m = find_member(target_data, target_member_id)
            if tgt_m:
                cur_name = data.get("metadata", {}).get("familyName") or tree_id
                rec_links = [l for l in (tgt_m.get("linkedTrees") or []) if l.get("treeId") != tree_id]
                rec_links.append(
                    {
                        "treeId": tree_id,
                        "treeName": cur_name,
                        "targetMemberId": member["id"],
                        "relationNote": f"Árbol vinculado: {cur_name}",
                    }
                )
                tgt_m["linkedTrees"] = rec_links
                save_family_data(target_data, target_tree_id)

        add_history_entry(
            data,
            user_email,
            "member_edited",
            f"Vinculó a {member['name']} con el árbol familiar '{target_name}'",
            relation_note,
        )
        save_family_data(data, tree_id)
        sanitized = sanitize_public_family_data(data, user_email)
        return self._send_json(
            {
                "ok": True,
                "member": find_member(sanitized, member["id"]) or member,
                "members": sanitized.get("members", []),
                "historyLog": data.get("historyLog", []),
            }
        )

    def _post_delete_media(self, body, tree_id, user_email):
        media_type = (body.get("mediaType") or "").strip()
        media_id = (body.get("mediaId") or "").strip()
        reason = (body.get("reason") or "Solicitud de borrado de contenido multimedia").strip()

        data = load_family_data(tree_id)
        role = get_user_role(data, user_email)
        if role not in ("Propietario", "Co-editor"):
            return self._send_json({"ok": False, "error": "Sin permiso"}, 403)

        member = self._find_member_or_404(data, body.get("memberId"))
        if not member:
            return

        media_obj, media_label, preview_url, ref_code = find_media_item(member, media_type, media_id)
        if not media_obj or not media_label:
            return self._send_json({"ok": False, "error": "Contenido multimedia no encontrado"}, 404)

        type_names = {
            "letter": "carta",
            "photo": "fotografía",
            "video": "video",
            "bio_audio": "audio de biografía",
            "letter_audio": "audio de carta",
        }
        type_lbl = type_names.get(media_type, "archivo")

        if role == "Propietario":
            remove_media_from_member(member, media_type, media_id)
            add_history_entry(
                data,
                user_email,
                "media_deleted",
                f"Envió a la papelera {type_lbl} '{media_label}' de {member['name']}",
                f"Motivo: {reason}" + (f" · Ref: {ref_code}" if ref_code else ""),
            )
            save_family_data(data, tree_id)
            return self._send_json(
                {"ok": True, "status": "deleted", "data": sanitize_public_family_data(data, user_email)}
            )

        pending = data.setdefault("pendingApprovals", [])
        already = next(
            (
                r
                for r in pending
                if r.get("type") == "delete_media"
                and r.get("targetMemberId") == member["id"]
                and r.get("mediaType") == media_type
                and r.get("mediaId") == media_id
            ),
            None,
        )
        if not already:
            pending.insert(
                0,
                {
                    "id": f"req-media-{int(time.time() * 1000)}",
                    "type": "delete_media",
                    "targetMemberId": member["id"],
                    "targetMemberName": member["name"],
                    "mediaType": media_type,
                    "mediaTypeLabel": type_lbl,
                    "mediaId": media_id,
                    "mediaTitle": media_label,
                    "refCode": ref_code,
                    "previewUrl": preview_url,
                    "requestedBy": user_email,
                    "requestedByRole": "Co-editor",
                    "reason": reason,
                    "createdAt": now_str(),
                },
            )
            add_history_entry(
                data,
                user_email,
                "approval_requested",
                f"Solicitó al propietario borrar {type_lbl} '{media_label}' de {member['name']}",
                f"Motivo indicado por el co-editor: {reason}",
            )
            save_family_data(data, tree_id)

        return self._send_json(
            {"ok": True, "status": "pending_approval", "data": sanitize_public_family_data(data, user_email)}
        )

    def _post_permissions(self, body, tree_id, user_email):
        requester = user_email.strip().lower()
        action_desc = body.get("actionDesc") or "Actualizó la lista de accesos del lienzo"
        data = load_family_data(tree_id)
        meta = data.setdefault("metadata", {})
        owner = (meta.get("ownerEmail") or default_owner_email()).lower()
        role = get_user_role(data, requester)

        if role not in ("Propietario", "Co-editor"):
            return self._send_json(
                {"ok": False, "error": "No tienes permisos para gestionar usuarios."},
                403,
            )

        email_re = re.compile(r"^[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+$")

        if "coEditors" in body:
            if role != "Propietario":
                return self._send_json(
                    {"ok": False, "error": "Solo el propietario puede añadir, editar o eliminar co-editores."},
                    403,
                )
            co_editors = []
            for raw_e in body["coEditors"]:
                ce = str(raw_e or "").strip().lower()
                if not ce or ce == owner:
                    continue
                if not email_re.match(ce):
                    return self._send_json({"ok": False, "error": f"Correo inválido: {ce}"}, 400)
                co_editors.append(ce)
            meta["coEditors"] = list(dict.fromkeys(co_editors))

        if "allowedEmails" in body:
            incoming = []
            for raw_e in body["allowedEmails"]:
                em = str(raw_e or "").strip().lower()
                if not em:
                    continue
                if not email_re.match(em):
                    return self._send_json({"ok": False, "error": f"Correo inválido: {em}"}, 400)
                incoming.append(em)
            protected = [owner] + [ce.lower() for ce in meta.get("coEditors", [])]
            final_allowed = []
            for p in protected:
                if p not in final_allowed:
                    final_allowed.append(p)
            for email in incoming:
                if email not in final_allowed:
                    final_allowed.append(email)
            meta["allowedEmails"] = final_allowed

        add_history_entry(data, requester, "permissions_changed", action_desc)
        save_family_data(data, tree_id)
        return self._send_json(
            {"ok": True, "metadata": meta, "historyLog": data.get("historyLog", [])}
        )

    def _post_positions(self, body, tree_id, user_email):
        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email, "Modo solo lectura"):
            return
        role = get_user_role(data, user_email)
        user_key = user_email.strip().lower()

        if body.get("resetPersonalLayout"):
            if role == "Co-editor":
                data.setdefault("userLayouts", {}).pop(user_key, None)
                save_family_data(data, tree_id)
            return self._send_json(
                {"ok": True, "reset": True, "data": sanitize_public_family_data(data, user_email)}
            )

        positions = body.get("positions", {})
        if not isinstance(positions, dict):
            return self._send_json({"ok": False, "error": "Formato de posiciones inválido."}, 400)

        valid_ids = {m.get("id") for m in data.get("members", []) if m.get("id")}
        parsed_pos = {}
        for mid, coords in positions.items():
            if mid not in valid_ids or not isinstance(coords, dict):
                continue
            try:
                fx = float(coords["x"])
                fy = float(coords["y"])
            except (KeyError, TypeError, ValueError):
                return self._send_json({"ok": False, "error": "Coordenadas inválidas."}, 400)
            if not (math.isfinite(fx) and math.isfinite(fy)):
                return self._send_json({"ok": False, "error": "Coordenadas no finitas inválidas."}, 400)
            parsed_pos[mid] = {"x": round(fx), "y": round(fy)}

        if role == "Propietario":
            for member in data.get("members", []):
                mid = member.get("id")
                if mid in parsed_pos:
                    member["x"] = parsed_pos[mid]["x"]
                    member["y"] = parsed_pos[mid]["y"]
            scope = "global"
        else:
            layouts = data.setdefault("userLayouts", {})
            user_layout = layouts.setdefault(user_key, {})
            user_layout.update(parsed_pos)
            scope = "personal"

        save_family_data(data, tree_id)
        return self._send_json({"ok": True, "updated": len(parsed_pos), "scope": scope})

    def _post_tidy(self, body, tree_id, user_email):
        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email, "Modo solo lectura"):
            return
        role = get_user_role(data, user_email)
        user_key = user_email.strip().lower()

        if role == "Propietario":
            tidy_family_layout(data.get("members", []))
            add_history_entry(
                data,
                user_email,
                "layout_tidied",
                "Ordenó y alineó automáticamente las tarjetas del lienzo",
                f"Se organizaron los {len(data.get('members', []))} familiares conservando todos los datos.",
            )
            scope = "global"
        else:
            members_copy = copy.deepcopy(data.get("members", []))
            tidy_family_layout(members_copy)
            layouts = data.setdefault("userLayouts", {})
            layouts[user_key] = {
                m["id"]: {"x": m["x"], "y": m["y"]}
                for m in members_copy
                if m.get("id")
            }
            scope = "personal"

        save_family_data(data, tree_id)
        return self._send_json(
            {"ok": True, "scope": scope, "data": sanitize_public_family_data(data, user_email)}
        )

    def _post_request_cloud_ocr(self, body, tree_id, user_email):
        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email):
            return
        member = self._find_member_or_404(data, body.get("memberId"))
        if not member:
            return
        letter_id = body.get("letterId")
        letter = next((l for l in member.get("letters", []) if l.get("id") == letter_id), None)
        if not letter:
            return self._send_json({"ok": False, "error": "Carta no encontrada"}, 404)
        has_img = bool(letter.get("scanImageUrl") or letter.get("enhancedScanUrl"))
        has_audio = bool(letter.get("customAudioUrl"))
        if not has_img and not has_audio:
            return self._send_json(
                {"ok": False, "error": "Este recuerdo no tiene una imagen escaneada ni audio adjunto para procesar con IA."},
                400,
            )
        media_kind = "audio" if (has_audio and not has_img) else "image"
        default_reason = (
            "Transcripción de audio familiar con Google Gemini en la nube"
            if media_kind == "audio"
            else "Transcripción manuscrita con Google Gemini en la nube"
        )
        reason = (body.get("reason") or default_reason).strip()
        pending = data.setdefault("pendingApprovals", [])
        already = next(
            (r for r in pending if r.get("type") == "cloud_ocr" and r.get("targetLetterId") == letter_id),
            None,
        )
        if not already:
            pending.insert(
                0,
                {
                    "id": f"req-ocr-{int(time.time() * 1000)}",
                    "type": "cloud_ocr",
                    "mediaKind": media_kind,
                    "targetMemberId": member["id"],
                    "targetMemberName": member["name"],
                    "targetLetterId": letter_id,
                    "targetLetterTitle": letter.get("title") or "Recuerdo",
                    "requestedBy": user_email,
                    "requestedByRole": get_user_role(data, user_email),
                    "reason": reason,
                    "createdAt": now_str(),
                },
            )
            add_history_entry(
                data,
                user_email,
                "approval_requested",
                f"Solicitó autorización al propietario para transcribir '{letter.get('title')}' con IA en la nube",
                f"Familiar: {member['name']} · {reason}",
            )
            save_family_data(data, tree_id)
        return self._send_json(
            {
                "ok": True,
                "status": "pending_approval",
                "data": sanitize_public_family_data(data, user_email),
            }
        )

    def _record_uploaded_media(
        self,
        data,
        target_member,
        media_type,
        user_email,
        title,
        year_or_date,
        description,
        local_url,
        size_kb,
        file_name="",
        paper_type="aged-cream",
        external_doc_url="",
        enhanced_scan_url=None,
        custom_audio_url=None,
        audio_kb=0,
        ocr_enabled=False,
        ocr_status="manual",
        ocr_raw_text="",
        audio_target="bio",
        target_letter=None,
        youtube_upload=True,
        external_video_provider=None,
        external_video_id=None,
        video_codec=None,
        codec_incompatible=False,
    ):
        drive_root = data.get("metadata", {}).get(
            "driveRootFolder", "Mi Unidad / Archivo_Familiar"
        )
        member_id = target_member["id"]
        if media_type == "photo":
            ref_code = generate_media_ref_code(data, target_member, "foto")
            photo_obj = {
                "id": f"foto-{int(time.time() * 1000)}",
                "refCode": ref_code,
                "title": title,
                "year": year_or_date,
                "caption": description or "Subida al archivo familiar.",
                "imageUrl": local_url,
                "drivePath": f"{drive_root}/Fotos/{target_member['name']}/{title}.webp",
                "sizeKB": size_kb or 16,
                "uploadedBy": user_email,
            }
            target_member.setdefault("photos", []).append(photo_obj)
            add_history_entry(
                data,
                user_email,
                "media_uploaded",
                f"Subió fotografía '{title}' ({year_or_date})",
                f"Familiar: {target_member['name']} · Ref: {ref_code}",
            )
            return "uploaded"

        if media_type == "letter":
            is_image_upload = bool(local_url and Path(local_url).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif"))
            paragraphs = [p.strip() for p in description.split("\n") if p.strip()]
            ref_code = generate_media_ref_code(data, target_member, "carta")
            audio_ref_code = generate_media_ref_code(data, target_member, "voz") if custom_audio_url else None
            letter_obj = {
                "id": f"carta-{int(time.time() * 1000)}",
                "refCode": ref_code,
                "title": title,
                "date": year_or_date,
                "location": "Documento enlazado" if external_doc_url and not local_url else "Archivo familiar",
                "paperType": paper_type,
                "inkColor": "#251e19",
                "scanImageUrl": local_url if is_image_upload else None,
                "documentUrl": local_url if (local_url and not is_image_upload) else None,
                "documentName": file_name or (Path(local_url).name if local_url and not is_image_upload else ""),
                "externalDocUrl": external_doc_url or None,
                "enhancedScanUrl": enhanced_scan_url,
                "customAudioUrl": custom_audio_url,
                "customAudioSizeKB": audio_kb or 0,
                "customAudioRefCode": audio_ref_code,
                "ocrEnabled": ocr_enabled,
                "ocrStatus": ocr_status,
                "ocrRawText": ocr_raw_text,
                "drivePath": f"{drive_root}/Cartas/{target_member['name']}/{file_name or (title + '.jpg')}",
                "driveSizeKB": size_kb or 18,
                "paragraphs": paragraphs,
                "uploadedBy": user_email,
            }
            target_member.setdefault("letters", []).append(letter_obj)
            ocr_tag = (
                " · OCR Aprobado"
                if ocr_status == "approved"
                else " · OCR Pendiente de revisión"
                if ocr_status == "pending_review"
                else ""
            )
            audio_tag = " + Audio original" if custom_audio_url else ""
            doc_tag = " + Enlace externo" if external_doc_url else ""
            add_history_entry(
                data,
                user_email,
                "media_uploaded",
                f"Subió carta/documento '{title}' ({year_or_date}){ocr_tag}{audio_tag}{doc_tag}",
                f"Familiar: {target_member['name']} · Ref: {ref_code} · {len(paragraphs)} párrafo(s)",
            )
            return "uploaded"

        if media_type == "audio":
            audio_ref_code = generate_media_ref_code(data, target_member, "voz")
            if target_letter is not None:
                prev_audio = target_letter.get("customAudioUrl")
                if prev_audio and prev_audio != local_url:
                    move_upload_to_trash(prev_audio)
                target_letter["customAudioUrl"] = local_url
                target_letter["customAudioTitle"] = title
                target_letter["customAudioSizeKB"] = size_kb
                target_letter["customAudioDate"] = year_or_date
                target_letter["customAudioRefCode"] = audio_ref_code
                add_history_entry(
                    data,
                    user_email,
                    "media_uploaded",
                    f"Subió audio '{title}' para la carta '{target_letter.get('title')}'",
                    f"Familiar: {target_member['name']} · Ref: {audio_ref_code} · {size_kb} KB",
                )
            else:
                prev_bio_audio = target_member.get("bioAudioUrl")
                if prev_bio_audio and prev_bio_audio != local_url:
                    move_upload_to_trash(prev_bio_audio)
                target_member["bioAudioUrl"] = local_url
                target_member["bioAudioTitle"] = title
                target_member["bioAudioSizeKB"] = size_kb
                target_member["bioAudioYear"] = year_or_date
                target_member["bioAudioNote"] = description
                target_member["bioAudioRefCode"] = audio_ref_code
                add_history_entry(
                    data,
                    user_email,
                    "media_uploaded",
                    f"Subió audio de biografía '{title}' ({year_or_date})",
                    f"Familiar: {target_member['name']} · Ref: {audio_ref_code} · {size_kb} KB",
                )
            return "uploaded"

        # media_type == "video"
        vid_id = f"vid-{int(time.time() * 1000)}"
        ref_code = generate_media_ref_code(data, target_member, "video")
        role = get_user_role(data, user_email)
        is_ext_gdrive = external_video_provider == "gdrive" and bool(external_video_id)
        is_ext_yt = external_video_provider == "youtube" and bool(external_video_id)
        needs_owner_approval = (not youtube_upload) and (not is_ext_gdrive) and (not is_ext_yt) and (role == "Co-editor")
        video_obj = {
            "id": vid_id,
            "refCode": ref_code,
            "title": title,
            "year": year_or_date,
            "duration": "Enlace externo" if (is_ext_gdrive or is_ext_yt) else "Archivo subido",
            "videoUrl": local_url,
            "videoProvider": external_video_provider or ("youtube" if youtube_upload else "local"),
            "uploadedToYoutube": bool(is_ext_yt or (youtube_upload and not is_ext_gdrive)),
            "youtubeUnlistedId": external_video_id if is_ext_yt else (f"yt-unlisted-{vid_id}" if (youtube_upload and not is_ext_gdrive) else None),
            "driveVideoId": external_video_id if is_ext_gdrive else None,
            "drivePreviewUrl": f"https://drive.google.com/file/d/{external_video_id}/preview" if is_ext_gdrive else None,
            "approvalStatus": "pending" if needs_owner_approval else "approved",
            "drivePath": f"{drive_root}/Videos/{target_member['name']}/{title}.mp4",
            "sizeKB": 0 if (is_ext_gdrive or is_ext_yt) else (size_kb or 420),
            "videoCodec": video_codec or None,
            "codecIncompatible": bool(codec_incompatible),
            "uploadedBy": user_email,
            "description": description
            or (
                "Video enlazado desde Google Drive con selector de calidad."
                if is_ext_gdrive
                else "Video enlazado desde YouTube (Oculto)."
                if is_ext_yt
                else "Subido al servidor familiar."
            ),
        }
        target_member.setdefault("videos", []).append(video_obj)
        if needs_owner_approval:
            data.setdefault("pendingApprovals", []).insert(
                0,
                {
                    "id": f"req-vid-{int(time.time() * 1000)}",
                    "type": "approve_drive_video",
                    "targetMemberId": target_member["id"],
                    "targetMemberName": target_member["name"],
                    "mediaType": "video",
                    "mediaTypeLabel": "video",
                    "mediaId": vid_id,
                    "mediaTitle": title,
                    "refCode": ref_code,
                    "previewUrl": local_url or "",
                    "sizeKB": video_obj["sizeKB"],
                    "requestedBy": user_email,
                    "requestedByRole": "Co-editor",
                    "reason": "Video guardado únicamente en el servidor del propietario (requiere autorización).",
                    "createdAt": now_str(),
                },
            )
        destino_txt = (
            "Google Drive (Enlace)"
            if is_ext_gdrive
            else "YouTube Oculto"
            if is_ext_yt
            else ("Archivo + YouTube Oculto" if youtube_upload else "Solo servidor del Propietario")
        )
        add_history_entry(
            data,
            user_email,
            "media_uploaded",
            f"Subió video '{title}' ({year_or_date}) [{destino_txt}]",
            f"Familiar: {target_member['name']} · Ref: {ref_code}" + (" · Pendiente de aprobación del Propietario" if needs_owner_approval else ""),
        )
        return "pending_approval" if needs_owner_approval else "uploaded"

    def _handle_post_upload_file(self, raw_query, user_email):
        qs = parse_qs(raw_query)
        tree_id = normalize_tree_id((qs.get("treeId", ["default"])[0] or "default"))
        member_id = (qs.get("memberId", [""])[0] or "").strip()
        media_type = (qs.get("mediaType", [""])[0] or "").strip()
        title = (qs.get("title", ["Archivo familiar"])[0] or "Archivo familiar").strip()[:120]
        year_or_date = (qs.get("date", ["Archivo"])[0] or "Archivo").strip()[:60]
        description = (qs.get("description", [""])[0] or "").strip()
        file_name = (qs.get("fileName", [""])[0] or "").strip()
        mime_type = (qs.get("mimeType", [""])[0] or "").strip().lower()
        youtube_upload = (qs.get("youtubeUpload", ["0"])[0] or "0").strip().lower() in ("1", "true", "yes")
        audio_target = (qs.get("audioTarget", ["bio"])[0] or "bio").strip()
        paper_type = (qs.get("paperType", ["aged-cream"])[0] or "aged-cream").strip()

        if media_type not in ("photo", "letter", "audio", "video"):
            return self._send_json({"ok": False, "error": "Tipo de archivo multimedia inválido."}, 400)
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return self._send_json({"ok": False, "error": "Content-Length inválido"}, 400)
        max_allowed = MAX_VIDEO_UPLOAD_BYTES if media_type == "video" else MAX_BODY_BYTES
        if length <= 0:
            return self._send_json({"ok": False, "error": "No se recibió archivo para subir."}, 400)
        if length > max_allowed:
            return self._send_json(
                {"ok": False, "error": f"El archivo supera el límite de {max_allowed // (1024 * 1024)} MB."},
                413,
            )

        ext = _resolve_upload_ext(mime_type, file_name)
        if not ext:
            return self._send_json({"ok": False, "error": "Formato de archivo no permitido."}, 400)

        with DATA_LOCK:
            data = load_family_data(tree_id)
            if not self._require_editor(data, user_email):
                return
            target_member = self._find_member_or_404(data, member_id)
            if not target_member:
                return
            if media_type == "audio" and audio_target.startswith("letter:"):
                letter_id = audio_target.split("letter:", 1)[1]
                if not any(l.get("id") == letter_id for l in target_member.get("letters", [])):
                    return self._send_json({"ok": False, "error": "Carta destino no encontrada"}, 404)

        is_letter_audio_stream = (media_type == "letter" and ext in AUDIO_EXTENSIONS)
        subfolder_map = {
            "photo": "drive_fotos",
            "letter": "drive_audios" if is_letter_audio_stream else "drive_cartas",
            "audio": "drive_audios",
            "video": "youtube_precarga" if youtube_upload else "drive_videos",
        }
        prefix_map = {
            "photo": "foto",
            "letter": "recuerdo-audio" if is_letter_audio_stream else "carta",
            "audio": "audio",
            "video": "video",
        }
        subfolder = subfolder_map[media_type]
        safe_prefix = re.sub(r"[^a-zA-Z0-9_-]", "", f"{prefix_map[media_type]}-{member_id}")[:48] or "archivo"
        target_dir = UPLOADS_DIR / subfolder
        target_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{safe_prefix}-{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}{ext}"
        file_path = target_dir / filename
        tmp_upload_path = target_dir / f".uploading-{filename}"

        received = 0
        try:
            with open(tmp_upload_path, "wb") as f:
                while received < length:
                    chunk = self.rfile.read(min(65536, length - received))
                    if not chunk:
                        raise ConnectionResetError("Conexión interrumpida durante la subida.")
                    f.write(chunk)
                    received += len(chunk)
            os.replace(tmp_upload_path, file_path)
        except Exception as exc:
            for p_clean in (tmp_upload_path, file_path):
                try:
                    p_clean.unlink(missing_ok=True)
                except OSError:
                    pass
            return self._send_json({"ok": False, "error": f"No se pudo completar la subida: {exc}"}, 400)

        if media_type == "audio" or is_letter_audio_stream:
            dur = probe_audio_duration(file_path)
            if dur is not None and dur > MAX_AUDIO_DURATION_SECONDS + 5.0:
                try:
                    file_path.unlink(missing_ok=True)
                except OSError:
                    pass
                return self._send_json({"ok": False, "error": "El audio supera el límite máximo permitido de 10 minutos."}, 400)

        local_url = f"./uploads/{subfolder}/{filename}"
        size_kb = max(1, round(received / 1024))
        v_codec, v_incompat = probe_video_codec(file_path) if media_type == "video" else (None, False)
        with DATA_LOCK:
            data = load_family_data(tree_id)
            target_member = self._find_member_or_404(data, member_id)
            if not target_member:
                file_path.unlink(missing_ok=True)
                return
            target_letter = None
            if media_type == "audio" and audio_target.startswith("letter:"):
                letter_id = audio_target.split("letter:", 1)[1]
                target_letter = next((l for l in target_member.get("letters", []) if l.get("id") == letter_id), None)
            status = self._record_uploaded_media(
                data,
                target_member,
                media_type,
                user_email,
                title,
                year_or_date,
                description,
                None if is_letter_audio_stream else local_url,
                size_kb,
                file_name=file_name,
                paper_type=paper_type,
                custom_audio_url=local_url if is_letter_audio_stream else None,
                audio_kb=size_kb if is_letter_audio_stream else 0,
                audio_target=audio_target,
                target_letter=target_letter,
                youtube_upload=youtube_upload,
                video_codec=v_codec,
                codec_incompatible=v_incompat,
            )
            save_family_data(data, tree_id)
            sanitized = sanitize_public_family_data(data, user_email)
            return self._send_json(
                {
                    "ok": True,
                    "status": status,
                    "member": find_member(sanitized, target_member["id"]) or target_member,
                    "pendingApprovals": data.get("pendingApprovals", []),
                    "historyLog": data.get("historyLog", []),
                    "videoCodec": v_codec,
                    "codecIncompatible": bool(v_incompat),
                    "codecWarning": f"Códec no compatible ({v_codec})" if v_incompat else "",
                }
            )

    def _post_upload(self, body, tree_id, user_email):
        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email):
            return

        member_id = body.get("memberId")
        target_member = self._find_member_or_404(data, member_id)
        if not target_member:
            return

        media_type = body.get("mediaType")
        if media_type not in ("photo", "letter", "audio", "video"):
            return self._send_json({"ok": False, "error": "Tipo de archivo multimedia inválido."}, 400)
        title = (body.get("title") or "Archivo familiar").strip()
        year_or_date = (body.get("date") or "Archivo").strip()
        description = (body.get("description") or "").strip()
        data_url = body.get("dataUrl")
        file_name = (body.get("fileName") or "").strip()
        external_doc_url = (body.get("externalDocUrl") or "").strip()
        audio_data_url = body.get("audioDataUrl")
        youtube_upload = bool(body.get("youtubeUpload", True))
        paper_type = body.get("paperType") or "aged-cream"

        if external_doc_url and not re.match(r"^https?://", external_doc_url, re.IGNORECASE):
            return self._send_json(
                {"ok": False, "error": "El enlace externo debe comenzar con https:// o http://"},
                400,
            )

        ocr_enabled = bool(body.get("ocrEnabled", False))
        ocr_status = body.get("ocrStatus") or ("manual" if description else "image_only")
        ocr_raw_text = (body.get("ocrRawText") or "").strip()
        enhanced_scan_url = None

        drive_root = data.get("metadata", {}).get(
            "driveRootFolder", "Mi Unidad / Archivo_Familiar_Alvarez_Conti"
        )

        if media_type == "photo":
            local_url, size_kb = save_data_url_file(data_url, "drive_fotos", f"foto-{member_id}", file_name)
            if data_url and not local_url:
                return self._send_json({"ok": False, "error": "Formato de imagen no permitido o inválido."}, 400)
            ref_code = generate_media_ref_code(data, target_member, "foto")
            photo_obj = {
                "id": f"foto-{int(time.time() * 1000)}",
                "refCode": ref_code,
                "title": title,
                "year": year_or_date,
                "caption": description or "Subida al Google Drive del propietario.",
                "imageUrl": local_url,
                "drivePath": f"{drive_root}/Fotos/{target_member['name']}/{title}.webp",
                "sizeKB": size_kb or 16,
                "uploadedBy": user_email,
            }
            target_member.setdefault("photos", []).append(photo_obj)
            add_history_entry(
                data,
                user_email,
                "media_uploaded",
                f"Subió fotografía '{title}' ({year_or_date}) a Google Drive",
                f"Familiar: {target_member['name']} · Ref: {ref_code} · Ruta: {photo_obj['drivePath']}",
            )

        elif media_type == "letter":
            is_audio_upload = bool(
                (data_url and data_url.lower().startswith("data:audio/"))
                or (Path(file_name or "").suffix.lower() in AUDIO_EXTENSIONS)
            )
            is_image_upload = bool(not is_audio_upload and data_url and data_url.lower().startswith("data:image/"))
            if is_audio_upload:
                local_url, size_kb = None, 0
                custom_audio_url, audio_kb = save_data_url_file(
                    data_url, "drive_audios", f"recuerdo-audio-{member_id}", file_name
                )
                if data_url and not custom_audio_url:
                    return self._send_json({"ok": False, "error": "Formato de audio no permitido o inválido."}, 400)
            else:
                local_url, size_kb = save_data_url_file(
                    data_url, "drive_cartas", f"carta-{member_id}", file_name
                )
                if data_url and not local_url:
                    return self._send_json({"ok": False, "error": "Formato de carta o documento no permitido."}, 400)
                if body.get("enhancedDataUrl"):
                    enhanced_scan_url, _ = save_data_url_file(
                        body.get("enhancedDataUrl"), "drive_cartas", f"ocr-{member_id}"
                    )
                custom_audio_url, audio_kb = save_data_url_file(
                    audio_data_url, "drive_audios", f"carta-audio-{member_id}"
                )

            if custom_audio_url:
                saved_audio_path = resolve_upload_path(custom_audio_url)
                dur = probe_audio_duration(saved_audio_path) if saved_audio_path else None
                if dur is not None and dur > MAX_AUDIO_DURATION_SECONDS + 5.0:
                    if saved_audio_path:
                        saved_audio_path.unlink(missing_ok=True)
                    if local_url:
                        lp = resolve_upload_path(local_url)
                        if lp:
                            lp.unlink(missing_ok=True)
                    return self._send_json({"ok": False, "error": "El audio supera el límite máximo permitido de 10 minutos."}, 400)

            paragraphs = [p.strip() for p in description.split("\n") if p.strip()]
            if not paragraphs and ocr_status != "image_only":
                paragraphs = []
            if is_audio_upload and not paragraphs and ocr_status == "image_only":
                ocr_status = "audio_only"
            ref_code = generate_media_ref_code(data, target_member, "carta")
            audio_ref_code = generate_media_ref_code(data, target_member, "voz") if custom_audio_url else None

            letter_obj = {
                "id": f"carta-{int(time.time() * 1000)}",
                "refCode": ref_code,
                "title": title,
                "date": year_or_date,
                "location": (
                    "Recuerdo en audio"
                    if is_audio_upload
                    else "Documento enlazado"
                    if external_doc_url and not local_url
                    else "Subida a Google Drive"
                ),
                "paperType": paper_type,
                "inkColor": "#251e19",
                "scanImageUrl": local_url if is_image_upload else None,
                "documentUrl": local_url if (local_url and not is_image_upload) else None,
                "documentName": file_name or (Path(local_url).name if local_url and not is_image_upload else ""),
                "externalDocUrl": external_doc_url or None,
                "enhancedScanUrl": enhanced_scan_url,
                "customAudioUrl": custom_audio_url,
                "customAudioSizeKB": audio_kb or 0,
                "customAudioRefCode": audio_ref_code,
                "ocrEnabled": ocr_enabled,
                "ocrStatus": ocr_status,
                "ocrRawText": ocr_raw_text,
                "drivePath": f"{drive_root}/Cartas/{target_member['name']}/{file_name or (title + '.jpg')}",
                "driveSizeKB": (audio_kb or 18) if is_audio_upload else (size_kb or 18),
                "paragraphs": paragraphs,
                "uploadedBy": user_email,
            }
            target_member.setdefault("letters", []).append(letter_obj)
            if bool(body.get("requestCloudTranscription")) and custom_audio_url and get_user_role(data, user_email) == "Co-editor":
                data.setdefault("pendingApprovals", []).insert(
                    0,
                    {
                        "id": f"req-ocr-{int(time.time() * 1000)}",
                        "type": "cloud_ocr",
                        "mediaKind": "audio",
                        "targetMemberId": target_member["id"],
                        "targetMemberName": target_member["name"],
                        "targetLetterId": letter_obj["id"],
                        "targetLetterTitle": title,
                        "requestedBy": user_email,
                        "requestedByRole": "Co-editor",
                        "reason": "Transcripción de audio familiar con Google Gemini en la nube",
                        "createdAt": now_str(),
                    },
                )
            ocr_tag = (
                " · OCR Aprobado"
                if ocr_status == "approved"
                else " · OCR Pendiente de revisión"
                if ocr_status == "pending_review"
                else ""
            )
            audio_tag = " + Audio original" if custom_audio_url else ""
            doc_tag = " + Enlace externo" if external_doc_url else ""
            add_history_entry(
                data,
                user_email,
                "media_uploaded",
                f"Subió recuerdo '{title}' ({year_or_date}){ocr_tag}{audio_tag}{doc_tag}",
                f"Familiar: {target_member['name']} · Ref: {ref_code} · {len(paragraphs)} párrafo(s)",
            )

        elif media_type == "audio":
            audio_target = body.get("audioTarget") or "bio"
            target_letter = None
            if audio_target.startswith("letter:"):
                letter_id = audio_target.split("letter:", 1)[1]
                target_letter = next(
                    (l for l in target_member.get("letters", []) if l.get("id") == letter_id),
                    None,
                )
                if not target_letter:
                    return self._send_json({"ok": False, "error": "Recuerdo destino no encontrado"}, 404)
            audio_url, audio_kb = save_data_url_file(
                data_url or audio_data_url, "drive_audios", f"audio-{member_id}"
            )
            if not audio_url:
                return self._send_json(
                    {"ok": False, "error": "No se recibió archivo o grabación de audio válida."},
                    400,
                )
            saved_audio_path = resolve_upload_path(audio_url)
            dur = probe_audio_duration(saved_audio_path) if saved_audio_path else None
            if dur is not None and dur > MAX_AUDIO_DURATION_SECONDS + 5.0:
                if saved_audio_path:
                    saved_audio_path.unlink(missing_ok=True)
                return self._send_json({"ok": False, "error": "El audio supera el límite máximo permitido de 10 minutos."}, 400)
            audio_ref_code = generate_media_ref_code(data, target_member, "voz")

            if target_letter is not None:
                prev_audio = target_letter.get("customAudioUrl")
                if prev_audio and prev_audio != audio_url:
                    move_upload_to_trash(prev_audio)
                target_letter["customAudioUrl"] = audio_url
                target_letter["customAudioTitle"] = title
                target_letter["customAudioSizeKB"] = audio_kb
                target_letter["customAudioDate"] = year_or_date
                target_letter["customAudioRefCode"] = audio_ref_code
                add_history_entry(
                    data,
                    user_email,
                    "media_uploaded",
                    f"Subió audio '{title}' para la carta '{target_letter.get('title')}'",
                    f"Familiar: {target_member['name']} · Ref: {audio_ref_code} · {audio_kb} KB",
                )
            else:
                prev_bio_audio = target_member.get("bioAudioUrl")
                if prev_bio_audio and prev_bio_audio != audio_url:
                    move_upload_to_trash(prev_bio_audio)
                target_member["bioAudioUrl"] = audio_url
                target_member["bioAudioTitle"] = title
                target_member["bioAudioSizeKB"] = audio_kb
                target_member["bioAudioYear"] = year_or_date
                target_member["bioAudioNote"] = description
                target_member["bioAudioRefCode"] = audio_ref_code
                add_history_entry(
                    data,
                    user_email,
                    "media_uploaded",
                    f"Subió audio de biografía '{title}' ({year_or_date})",
                    f"Familiar: {target_member['name']} · Ref: {audio_ref_code} · {audio_kb} KB",
                )

        elif media_type == "video":
            raw_ext_vid = (body.get("externalVideoUrl") or "").strip()
            ext_provider, ext_vid_id = (None, None)
            if raw_ext_vid:
                ext_provider, ext_vid_id = parse_external_video_url(raw_ext_vid, allow_bare_youtube_id=False)
                if not ext_provider:
                    return self._send_json(
                        {"ok": False, "error": "Enlace de video inválido. Usá un enlace de YouTube o Google Drive."},
                        400,
                    )
                local_url, size_kb = None, 0
                v_codec, v_incompat = (None, False)
            else:
                subfolder = "youtube_precarga" if youtube_upload else "drive_videos"
                local_url, size_kb = save_data_url_file(data_url, subfolder, f"video-{member_id}")
                if data_url and not local_url:
                    return self._send_json({"ok": False, "error": "Formato de video no permitido o inválido."}, 400)
                saved_path = resolve_upload_path(local_url) if local_url else None
                v_codec, v_incompat = probe_video_codec(saved_path) if saved_path else (None, False)
            status_vid = self._record_uploaded_media(
                data,
                target_member,
                "video",
                user_email,
                title,
                year_or_date,
                description,
                local_url,
                size_kb,
                youtube_upload=youtube_upload,
                external_video_provider=ext_provider,
                external_video_id=ext_vid_id,
                video_codec=v_codec,
                codec_incompatible=v_incompat,
            )
            save_family_data(data, tree_id)
            sanitized = sanitize_public_family_data(data, user_email)
            return self._send_json(
                {
                    "ok": True,
                    "status": status_vid,
                    "member": find_member(sanitized, target_member["id"]) or target_member,
                    "pendingApprovals": data.get("pendingApprovals", []),
                    "historyLog": data.get("historyLog", []),
                    "videoCodec": v_codec,
                    "codecIncompatible": bool(v_incompat),
                    "codecWarning": f"Códec no compatible ({v_codec})" if v_incompat else "",
                }
            )

        save_family_data(data, tree_id)
        sanitized = sanitize_public_family_data(data, user_email)
        return self._send_json(
            {
                "ok": True,
                "status": (
                    "pending_approval"
                    if (
                        (media_type == "video" and not youtube_upload and get_user_role(data, user_email) == "Co-editor")
                        or (
                            media_type == "letter"
                            and bool(body.get("requestCloudTranscription"))
                            and get_user_role(data, user_email) == "Co-editor"
                        )
                    )
                    else "uploaded"
                ),
                "member": find_member(sanitized, target_member["id"]) or target_member,
                "pendingApprovals": data.get("pendingApprovals", []),
                "historyLog": data.get("historyLog", []),
            }
        )

    def _post_migrate_video_youtube(self, body, tree_id, user_email):
        """Punto 26: Migra un video almacenado en Drive hacia YouTube (Oculto) y mueve el archivo local a _papelera/."""
        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email):
            return
        member = self._find_member_or_404(data, body.get("memberId"))
        if not member:
            return
        video_id = (body.get("videoId") or "").strip()
        video_obj, _, _, ref_code = find_media_item(member, "video", video_id)
        if not video_obj:
            return self._send_json({"ok": False, "error": "Video no encontrado"}, 404)
        if video_obj.get("uploadedToYoutube") and not video_obj.get("videoUrl"):
            return self._send_json({"ok": False, "error": "Este video ya fue migrado a YouTube."}, 400)

        raw_yt = str(body.get("youtubeUrlOrId") or "").strip()
        provider = "youtube"
        ext_id = f"yt-unlisted-{video_id}"
        if raw_yt:
            provider, ext_id = parse_external_video_url(raw_yt, allow_bare_youtube_id=True)
            if not provider:
                return self._send_json({"ok": False, "error": "Enlace o ID de YouTube/Drive inválido."}, 400)

        freed_drive = False
        if video_obj.get("videoUrl"):
            freed_drive = move_upload_to_trash(video_obj.get("videoUrl"))
            video_obj["videoUrl"] = None

        video_obj["videoProvider"] = provider
        if provider == "gdrive":
            video_obj["uploadedToYoutube"] = False
            video_obj["youtubeUnlistedId"] = None
            video_obj["driveVideoId"] = ext_id
            video_obj["drivePreviewUrl"] = f"https://drive.google.com/file/d/{ext_id}/preview"
        else:
            video_obj["uploadedToYoutube"] = True
            video_obj["youtubeUnlistedId"] = ext_id
        video_obj["approvalStatus"] = "approved"
        video_obj["migratedToYoutubeBy"] = user_email
        video_obj["migratedToYoutubeAt"] = now_str()
        video_obj["description"] = (
            f"Enlazado en {'Google Drive' if provider == 'gdrive' else 'YouTube Oculto'} ({ext_id})."
            + (" Archivo local enviado a papelera." if freed_drive else "")
        )

        data["pendingApprovals"] = [
            r
            for r in data.get("pendingApprovals", [])
            if not (r.get("type") == "approve_drive_video" and r.get("mediaId") == video_id)
        ]

        add_history_entry(
            data,
            user_email,
            "media_edited",
            f"Migró video '{video_obj.get('title', 'Video')}' a {'Google Drive' if provider == 'gdrive' else 'YouTube (Oculto)'}",
            f"Familiar: {member['name']} · Ref: {ref_code or video_id} · ID: {ext_id}",
        )
        save_family_data(data, tree_id)
        return self._send_json(
            {"ok": True, "video": video_obj, "data": sanitize_public_family_data(data, user_email)}
        )

    def _post_update_letter_ocr(self, body, tree_id, user_email):
        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email):
            return

        target_member = self._find_member_or_404(data, body.get("memberId"))
        if not target_member:
            return

        letter_id = body.get("letterId")
        target_letter = next(
            (l for l in target_member.get("letters", []) if l.get("id") == letter_id), None
        )
        if not target_letter:
            return self._send_json({"ok": False, "error": "Carta no encontrada"}, 404)

        text = (body.get("text") or "").strip()
        ocr_status = body.get("ocrStatus") or "approved"
        paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
        target_letter["paragraphs"] = paragraphs
        target_letter["ocrStatus"] = ocr_status
        target_letter["ocrReviewedBy"] = user_email
        target_letter["ocrReviewedAt"] = now_str()

        estado_lbl = "✅ Aprobó" if ocr_status == "approved" else "📝 Editó borrador OCR de"
        add_history_entry(
            data,
            user_email,
            "media_uploaded",
            f"{estado_lbl} transcripción OCR de la carta '{target_letter.get('title')}'",
            f"Familiar: {target_member['name']} · {len(paragraphs)} párrafo(s)",
        )
        save_family_data(data, tree_id)
        sanitized = sanitize_public_family_data(data, user_email)
        return self._send_json(
            {
                "ok": True,
                "member": find_member(sanitized, target_member["id"]) or target_member,
                "historyLog": data.get("historyLog", []),
            }
        )

    def _post_update_photo(self, body, tree_id, user_email):
        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email):
            return

        target_member = self._find_member_or_404(data, body.get("memberId"))
        if not target_member:
            return

        photo_id = body.get("photoId")
        photo = next((p for p in target_member.get("photos", []) if p.get("id") == photo_id), None)
        if not photo:
            return self._send_json({"ok": False, "error": "Fotografía no encontrada"}, 404)

        new_title = (body.get("title") or "").strip()
        if not new_title:
            return self._send_json({"ok": False, "error": "El título de la fotografía no puede estar vacío."}, 400)
        new_year = (body.get("year") or "").strip()
        new_caption = (body.get("caption") or "").strip()

        photo["title"] = new_title
        if new_year:
            photo["year"] = new_year
        photo["caption"] = new_caption
        photo["updatedBy"] = user_email
        photo["updatedAt"] = now_str()

        add_history_entry(
            data,
            user_email,
            "media_edited",
            f"Actualizó información de la fotografía '{new_title}' ({photo.get('year', '')})",
            f"Familiar: {target_member['name']} · {new_caption[:120]}",
        )
        save_family_data(data, tree_id)
        sanitized = sanitize_public_family_data(data, user_email)
        return self._send_json(
            {
                "ok": True,
                "member": find_member(sanitized, target_member["id"]) or target_member,
                "photo": photo,
                "historyLog": data.get("historyLog", []),
            }
        )

    def _post_member(self, body, tree_id, user_email):
        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email):
            return

        updated_member = body.get("member")
        children_ids = body.get("childrenIds", [])
        avatar_data_url = body.get("avatarDataUrl")
        if not updated_member or not updated_member.get("id"):
            return self._send_json({"ok": False, "error": "Familiar inválido"}, 400)
        updated_member["id"] = re.sub(r"[^a-zA-Z0-9_-]", "", str(updated_member["id"]))[:64]
        if not updated_member["id"]:
            return self._send_json({"ok": False, "error": "ID de familiar inválido"}, 400)

        if is_future_birth_date(updated_member.get("birthYear")):
            return self._send_json(
                {
                    "ok": False,
                    "error": "No se puede agregar ni guardar un familiar con fecha de nacimiento posterior a la fecha actual.",
                },
                400,
            )

        members = data.get("members", [])
        rel_err = validate_family_relations(members, updated_member, children_ids)
        if rel_err:
            return self._send_json({"ok": False, "error": rel_err}, 400)

        for coord_k in ("x", "y"):
            if coord_k in updated_member and updated_member[coord_k] is not None:
                try:
                    val = float(updated_member[coord_k])
                    if not math.isfinite(val):
                        raise ValueError("no finito")
                    updated_member[coord_k] = round(val)
                except (TypeError, ValueError):
                    return self._send_json({"ok": False, "error": "Coordenadas del familiar inválidas."}, 400)

        existing_member = find_member(data, updated_member["id"])
        if get_user_role(data, user_email) == "Co-editor" and existing_member:
            for coord_k in ("x", "y"):
                if existing_member.get(coord_k) is not None:
                    updated_member[coord_k] = existing_member[coord_k]

        if avatar_data_url:
            avatar_url, _ = save_data_url_file(
                avatar_data_url, "drive_retratos", f"retrato-{updated_member['id']}"
            )
            if avatar_url:
                prev_avatar = (
                    existing_member.get("avatarUrl") if existing_member else updated_member.get("avatarUrl")
                )
                if prev_avatar and prev_avatar != avatar_url:
                    move_upload_to_trash(prev_avatar)
                updated_member["avatarUrl"] = avatar_url

        branch_val = str(updated_member.get("branch") or "ninguna").strip().lower()
        if branch_val not in ("paterna", "materna", "ambas", "ninguna"):
            branch_val = "ninguna"
        updated_member["branch"] = branch_val

        replaced = sync_member_into_tree(members, updated_member, children_ids)
        if not replaced and updated_member.get("x", 100) < -4500 and get_user_role(data, user_email) == "Propietario":
            normalize_canvas_left_margin(members, min_x=1200)

        ref_gen = (data.get("metadata") or {}).get("referenceGeneration", 1)
        gen_label = get_generation_label(updated_member.get("generation"), ref_gen)
        action_cat = "member_edited" if replaced else "member_added"
        action_verb = "Editó los datos de" if replaced else "Agregó al árbol a"
        branch_lbl = "Sin rama" if branch_val == "ninguna" else branch_val
        add_history_entry(
            data,
            user_email,
            action_cat,
            f"{action_verb} {updated_member.get('name')} ({updated_member.get('role')} · {gen_label})",
            f"Rama: {branch_lbl} · Origen: {updated_member.get('birthPlace')}",
        )

        save_family_data(data, tree_id)
        sanitized = sanitize_public_family_data(data, user_email)
        sanitized_member = find_member(sanitized, updated_member["id"]) or updated_member
        return self._send_json(
            {
                "ok": True,
                "member": sanitized_member,
                "members": sanitized.get("members", members),
                "historyLog": sanitized.get("historyLog", []),
            }
        )

    def _post_bulk_members(self, body, tree_id, user_email):
        """Carga masiva atómica de parientes de un mismo nivel vinculados a un familiar de referencia."""
        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email):
            return

        ref_id = str(body.get("referenceMemberId") or "").strip()
        relation = str(body.get("relation") or "").strip().lower()
        co_parent_id = str(body.get("coParentId") or "").strip()
        branch_pref = str(body.get("branch") or "auto").strip().lower()

        if relation not in ("children", "siblings", "parents", "partners"):
            return self._send_json(
                {"ok": False, "error": "Parentesco inválido. Usá children, siblings, parents o partners."},
                400,
            )

        members = data.get("members", [])
        ref_member = find_member(data, ref_id)
        if not ref_member:
            return self._send_json({"ok": False, "error": "El pariente de referencia no existe."}, 404)

        if co_parent_id:
            if co_parent_id == ref_id:
                return self._send_json({"ok": False, "error": "El segundo progenitor no puede ser la misma persona."}, 400)
            if not find_member(data, co_parent_id):
                return self._send_json({"ok": False, "error": "El segundo progenitor seleccionado no existe."}, 404)
        if relation != "children":
            co_parent_id = ""

        raw_entries = body.get("entries")
        if raw_entries is None and body.get("csvText"):
            raw_entries = parse_bulk_members_csv(body.get("csvText"))
        if not isinstance(raw_entries, list) or len(raw_entries) == 0:
            return self._send_json(
                {"ok": False, "error": "No se encontraron parientes válidos para cargar."},
                400,
            )
        if len(raw_entries) > 100:
            return self._send_json(
                {"ok": False, "error": "Máximo 100 parientes por lote."},
                400,
            )

        cleaned_entries = []
        for idx, item in enumerate(raw_entries, start=1):
            if not isinstance(item, dict):
                return self._send_json({"ok": False, "error": f"Fila {idx}: formato inválido."}, 400)
            first_name = str(item.get("firstName") or item.get("nombre") or "").strip()
            last_name = str(item.get("lastName") or item.get("apellido") or "").strip()
            full_name = str(item.get("name") or f"{first_name} {last_name}").strip()[:120]
            birth_date = str(item.get("birthDate") or item.get("birthYear") or item.get("nacimiento") or "").strip()[:40]
            if not full_name:
                return self._send_json(
                    {"ok": False, "error": f"Fila {idx}: falta el nombre del familiar."},
                    400,
                )
            if birth_date and is_future_birth_date(birth_date):
                return self._send_json(
                    {"ok": False, "error": f"Fila {idx} ({full_name}): la fecha de nacimiento no puede ser futura."},
                    400,
                )
            cleaned_entries.append({"name": full_name, "birthYear": birth_date})

        if relation == "children":
            cleaned_entries.sort(key=lambda e: _birth_date_sort_key({"birthYear": e["birthYear"]}))

        existing_ref_parents = list(
            dict.fromkeys(str(p).strip() for p in (ref_member.get("parentIds") or []) if str(p).strip())
        )
        if relation == "parents" and len(existing_ref_parents) + len(cleaned_entries) > 2:
            remaining = max(0, 2 - len(existing_ref_parents))
            return self._send_json(
                {
                    "ok": False,
                    "error": f"{ref_member.get('name')} ya tiene {len(existing_ref_parents)} padre(s)/madre(s). Solo podés agregar hasta {remaining} más.",
                },
                400,
            )

        ref_gen = int(ref_member.get("generation", 1))
        if relation == "children":
            target_gen = ref_gen + 1
        elif relation == "parents":
            target_gen = ref_gen - 1
        else:
            target_gen = ref_gen

        ref_branch = str(ref_member.get("branch") or "ninguna").strip().lower()
        if branch_pref in ("paterna", "materna", "ambas", "ninguna"):
            target_branch = branch_pref
        else:
            if relation == "children":
                co_p = find_member(data, co_parent_id) if co_parent_id else None
                co_br = str((co_p or {}).get("branch") or "").strip().lower()
                if co_p and {ref_branch, co_br} == {"paterna", "materna"}:
                    target_branch = "ambas"
                elif ref_branch in ("paterna", "materna", "ambas"):
                    target_branch = ref_branch
                elif co_br in ("paterna", "materna", "ambas"):
                    target_branch = co_br
                else:
                    target_branch = "ninguna"
            elif ref_branch in ("paterna", "materna", "ambas"):
                target_branch = ref_branch
            else:
                target_branch = "ninguna"

        ref_first_name = (str(ref_member.get("name") or "").strip().split() or [ref_id])[0]
        if relation == "children":
            default_role = f"Hijo/a de {ref_first_name}"
        elif relation == "siblings":
            default_role = f"Hermano/a de {ref_first_name}"
        elif relation == "parents":
            default_role = f"Padre/Madre de {ref_first_name}"
        else:
            default_role = f"Pareja de {ref_first_name}"

        palette = ["#8C5A3C", "#4A6FA5", "#6B8E55", "#9B5DE5", "#C46D5E", "#3D7A80", "#B07D3C", "#6E5A7E"]
        working_members = copy.deepcopy(members)
        ts_ms = int(time.time() * 1000)
        created_ids = [f"familiar-{ts_ms}-{idx}-{secrets.token_hex(2)}" for idx in range(len(cleaned_entries))]

        def _is_slot_occupied(cx, cy):
            return any(abs(m.get("x", 0) - cx) < 210 and abs(m.get("y", 0) - cy) < 85 for m in working_members)

        def _find_free_slot(base_x, row_y, direction="right"):
            if not _is_slot_occupied(base_x, row_y):
                return base_x
            for step in range(1, 120):
                if direction == "left":
                    cand = base_x - step * 295
                    if not _is_slot_occupied(cand, row_y):
                        return cand
                elif direction == "right":
                    cand = base_x + step * 295
                    if not _is_slot_occupied(cand, row_y):
                        return cand
                else:
                    cand_r = base_x + step * 295
                    if not _is_slot_occupied(cand_r, row_y):
                        return cand_r
                    cand_l = base_x - step * 295
                    if not _is_slot_occupied(cand_l, row_y):
                        return cand_l
            return base_x

        ref_x = round(float(ref_member.get("x", 1400)))
        ref_y = round(float(ref_member.get("y", 110)))
        count = len(cleaned_entries)
        span = (count - 1) * 295
        step_dir = "right"
        if relation == "children":
            co_p = find_member(data, co_parent_id) if co_parent_id else None
            parent_xs = [ref_x]
            if co_p:
                parent_xs.append(round(float(co_p.get("x", ref_x))))
            p_center = sum(parent_xs) / len(parent_xs)
            by_id_curr = {m["id"]: m for m in members if m.get("id")}
            tree_axis_x = None
            for m_curr in members:
                if str(m_curr.get("branch") or "").strip().lower() != "paterna":
                    continue
                for pr in get_member_partnerships(m_curr):
                    sp = by_id_curr.get(pr.get("partnerId"))
                    if sp and str(sp.get("branch") or "").strip().lower() == "materna":
                        tree_axis_x = (float(m_curr.get("x", 0)) + float(sp.get("x", 0))) / 2
                        break
                if tree_axis_x is not None:
                    break
            if tree_axis_x is None:
                tree_axis_x = (sum(float(m.get("x", 0)) for m in members) / len(members)) if members else ref_x
            base_y = ref_y + 270
            if p_center < tree_axis_x - 60:
                slot_dir = "left"
                step_dir = "right"
                start_x = max(parent_xs) - (count - 1) * 295
            elif p_center > tree_axis_x + 60:
                slot_dir = "right"
                step_dir = "right"
                start_x = min(parent_xs)
            else:
                slot_dir = "left" if target_branch == "paterna" else "right"
                step_dir = "right"
                start_x = round(p_center - span / 2)
        elif relation == "parents":
            base_y = ref_y - 270
            start_x = round(ref_x - span / 2)
            slot_dir = "left" if target_branch == "paterna" else "right"
        elif relation == "siblings":
            base_y = ref_y
            slot_dir = "left" if target_branch == "paterna" else "right"
            step_dir = slot_dir
            start_x = ref_x - 295 if slot_dir == "left" else ref_x + 295
        else:
            base_y = ref_y
            slot_dir = "left" if ref_branch == "paterna" else "right"
            step_dir = slot_dir
            start_x = ref_x - 295 if slot_dir == "left" else ref_x + 295

        existing_ref_sibs = list(dict.fromkeys(str(s).strip() for s in (ref_member.get("siblingIds") or []) if str(s).strip()))
        existing_ref_parts = get_member_partnerships(ref_member)
        next_part_order = max((int(p.get("order") or 1) for p in existing_ref_parts), default=0) + 1

        batch_child_xs = None
        if relation == "children":
            reserved_xs = []

            def _is_batch_slot_free(cx):
                return (not _is_slot_occupied(cx, base_y)) and all(abs(rx - cx) >= 210 for rx in reserved_xs)

            if p_center < tree_axis_x - 60:
                anchor_x = max(parent_xs)
                for step in range(count + 240):
                    cand = anchor_x - step * 295
                    if _is_batch_slot_free(cand):
                        reserved_xs.append(cand)
                        if len(reserved_xs) >= count:
                            break
            else:
                for k in range(count):
                    desired_k = start_x + k * 295
                    chosen_k = desired_k
                    if not _is_batch_slot_free(desired_k):
                        for step in range(1, 120):
                            cand = desired_k - step * 295 if slot_dir == "left" else desired_k + step * 295
                            if _is_batch_slot_free(cand):
                                chosen_k = cand
                                break
                    reserved_xs.append(chosen_k)
            reserved_xs.sort()
            batch_child_xs = reserved_xs

        for idx, entry in enumerate(cleaned_entries):
            new_id = created_ids[idx]
            full_name = entry["name"]
            birth_year = entry["birthYear"]
            words = full_name.split()
            initials = (words[0][0] + words[-1][0]).upper() if len(words) >= 2 else (full_name[:2].upper() or "FF")
            if batch_child_xs is not None and idx < len(batch_child_xs):
                pos_x = batch_child_xs[idx]
            else:
                desired_x = start_x - idx * 295 if step_dir == "left" else start_x + idx * 295
                pos_x = _find_free_slot(desired_x, base_y, slot_dir)

            new_member = {
                "id": new_id,
                "name": full_name,
                "nickname": words[0] if words else full_name,
                "role": default_role,
                "generation": target_gen,
                "branch": target_branch,
                "birthYear": birth_year,
                "deathYear": "Presente",
                "birthPlace": "Argentina",
                "occupation": "Integrante de la familia",
                "x": round(pos_x),
                "y": round(base_y),
                "spouseId": None,
                "partnerships": [],
                "parentIds": [],
                "siblingIds": [],
                "avatarColor": palette[idx % len(palette)],
                "avatarInitials": initials,
                "avatarUrl": None,
                "bioAudioUrl": None,
                "bioAudioTitle": None,
                "bioAudioSizeKB": None,
                "voiceProfile": {
                    "pitch": 1.0,
                    "rate": 0.94,
                    "espeakVoice": "es-419+m1",
                    "espeakSpeed": 140,
                    "espeakPitch": 46,
                    "label": f"Voz en español de {full_name}",
                    "sampleSource": "Síntesis de voz familiar en español",
                },
                "bio": "",
                "milestones": [{"year": birth_year, "event": "Nace en Argentina."}] if birth_year else [],
                "letters": [],
                "photos": [],
                "videos": [],
            }
            children_ids = []
            if relation == "children":
                new_member["parentIds"] = [ref_id] + ([co_parent_id] if co_parent_id else [])
            elif relation == "siblings":
                new_member["parentIds"] = list(existing_ref_parents)[:2]
                new_member["siblingIds"] = [
                    sid for sid in ([ref_id] + existing_ref_sibs + created_ids) if sid != new_id
                ]
            elif relation == "parents":
                children_ids = [ref_id]
            elif relation == "partners":
                new_member["partnerships"] = [
                    {
                        "partnerId": ref_id,
                        "order": next_part_order + idx,
                        "status": "current",
                        "period": "",
                    }
                ]

            rel_err = validate_family_relations(working_members, new_member, children_ids)
            if rel_err:
                return self._send_json(
                    {"ok": False, "error": f"Fila {idx + 1} ({full_name}): {rel_err}"},
                    400,
                )
            sync_member_into_tree(working_members, new_member, children_ids)

        data["members"] = working_members
        rel_labels = {
            "children": "hijos/as",
            "siblings": "hermanos/as",
            "parents": "padres/madres",
            "partners": "parejas",
        }
        ref_gen_val = (data.get("metadata") or {}).get("referenceGeneration", 1)
        gen_label = get_generation_label(target_gen, ref_gen_val)
        add_history_entry(
            data,
            user_email,
            "member_added",
            f"Carga masiva: agregó {len(created_ids)} {rel_labels[relation]} de {ref_member.get('name')} ({gen_label})",
            ", ".join(e["name"] for e in cleaned_entries[:12]) + ("…" if len(cleaned_entries) > 12 else ""),
        )
        save_family_data(data, tree_id)
        sanitized = sanitize_public_family_data(data, user_email)
        return self._send_json(
            {
                "ok": True,
                "count": len(created_ids),
                "createdIds": created_ids,
                "members": sanitized.get("members", working_members),
                "historyLog": sanitized.get("historyLog", []),
            }
        )

    def _post_delete_member(self, body, tree_id, user_email):
        target_id = body.get("memberId")
        reason = (body.get("reason") or "Solicitud de eliminación desde el lienzo").strip()

        data = load_family_data(tree_id)
        role = get_user_role(data, user_email)
        if role not in ("Propietario", "Co-editor"):
            return self._send_json({"ok": False, "error": "Sin permiso"}, 403)

        target_member = self._find_member_or_404(data, target_id)
        if not target_member:
            return

        if role == "Propietario":
            removed = remove_member_from_tree(data, target_id)
            add_history_entry(
                data,
                user_email,
                "approval_resolved",
                f"Eliminó directamente al familiar {removed['name']} ({removed['role']})",
                f"Motivo: {reason}",
            )
            save_family_data(data, tree_id)
            return self._send_json(
                {"ok": True, "status": "deleted", "data": sanitize_public_family_data(data, user_email)}
            )

        pending = data.setdefault("pendingApprovals", [])
        already = next(
            (r for r in pending if r.get("type") == "delete_member" and r.get("targetMemberId") == target_id),
            None,
        )
        if not already:
            req_obj = {
                "id": f"req-{int(time.time() * 1000)}",
                "type": "delete_member",
                "targetMemberId": target_id,
                "targetMemberName": target_member["name"],
                "targetMemberRole": target_member["role"],
                "requestedBy": user_email,
                "requestedByRole": "Co-editor",
                "reason": reason,
                "createdAt": now_str(),
            }
            pending.insert(0, req_obj)
            add_history_entry(
                data,
                user_email,
                "approval_requested",
                f"Solicitó autorización al propietario para eliminar a {target_member['name']} ({target_member['role']})",
                f"Motivo indicado por el co-editor: {reason}",
            )
            save_family_data(data, tree_id)

        return self._send_json(
            {
                "ok": True,
                "status": "pending_approval",
                "data": sanitize_public_family_data(data, user_email),
            }
        )

    def _post_comments_create(self, body, tree_id, user_email):
        data = load_family_data(tree_id)
        allowed, cross_ro = self._check_tree_read_access(data, tree_id, user_email)
        if not allowed:
            return self._send_json({"ok": False, "error": "No tienes acceso a este árbol familiar."}, 403)

        author_name = (body.get("authorName") or "Familiar Lector").strip()[:80]
        member_id = (body.get("memberId") or "").strip()[:64]
        category = (body.get("category") or "Sugerencia").strip()[:60]
        message = (body.get("message") or "").strip()[:1000]

        if not message:
            return self._send_json({"ok": False, "error": "El mensaje no puede estar vacío."}, 400)

        sess_email, sess_display = self._get_session_info()
        real_user = sess_email or user_email
        if not is_google_user(real_user):
            return self._send_json(
                {
                    "ok": False,
                    "error": "Los invitados con Código/PIN tienen acceso de solo lectura y no pueden dejar comentarios ni sugerencias.",
                },
                403,
            )
        author_role = "Lector" if cross_ro else get_user_role(data, real_user)
        if author_role == "No autorizado":
            author_role = "Lector"

        if is_google_user(real_user):
            auth_method = "google"
            session_identity = real_user
            session_code_label = ""
            session_label = f"Cuenta Google: {real_user}"
        else:
            auth_method = "pin"
            code_val = real_user.split("codigo:", 1)[1].strip().upper() if real_user.startswith("codigo:") else real_user.upper()
            codes = (data.get("metadata") or {}).get("accessCodes", [])
            code_obj = next((c for c in codes if (c.get("code") or "").strip().upper() == code_val), None)
            session_code_label = (code_obj or {}).get("label") or "Código Familiar"
            session_identity = code_val
            entered_as = sess_display or author_name
            session_label = f"Código PIN {code_val} ({session_code_label}) · Perfil: {entered_as}"

        member_obj = find_member(data, member_id)
        comment_obj = {
            "id": f"cmt-{int(time.time() * 1000)}",
            "authorName": author_name,
            "authorEmail": real_user,
            "authorRole": author_role,
            "authMethod": auth_method,
            "sessionIdentity": session_identity,
            "sessionCodeLabel": session_code_label,
            "sessionLabel": session_label,
            "memberId": member_id,
            "memberName": member_obj["name"] if member_obj else "General del árbol",
            "category": category,
            "message": message,
            "status": "pending",
            "createdAt": now_str(),
        }
        comments = data.setdefault("readerComments", [])
        comments.insert(0, comment_obj)
        data["readerComments"] = comments[:200]
        add_history_entry(
            data,
            real_user,
            "comment_added",
            f"Dejó sugerencia ({category}) sobre {comment_obj['memberName']}",
            f"{session_label} · {message[:100]}",
            role_override=author_role,
        )
        save_family_data(data, tree_id)
        return self._send_json(
            {"ok": True, "comment": comment_obj, "readerComments": data.get("readerComments", [])}
        )

    def _post_comments_resolve(self, body, tree_id, user_email):
        comment_id = body.get("commentId")
        action = body.get("action") or "resolved"  # 'resolved' | 'dismiss'

        data = load_family_data(tree_id)
        if not self._require_editor(data, user_email, "Solo editores y co-editores pueden gestionar sugerencias."):
            return

        comments = data.get("readerComments", [])
        target_cmt = next((c for c in comments if c.get("id") == comment_id), None)
        if action == "dismiss":
            data["readerComments"] = [c for c in comments if c.get("id") != comment_id]
        else:
            for c in comments:
                if c.get("id") == comment_id:
                    c["status"] = "resolved"
                    c["resolvedBy"] = user_email
                    c["resolvedAt"] = now_str()

        if target_cmt and get_user_role(data, user_email) == "Co-editor":
            author_lbl = target_cmt.get("authorName") or target_cmt.get("authorEmail") or "Lector"
            member_lbl = target_cmt.get("memberName") or "General del árbol"
            cat_lbl = target_cmt.get("category") or "Sugerencia"
            msg_excerpt = (target_cmt.get("message") or "")[:120]
            verb = "🗑️ Eliminó la sugerencia de" if action == "dismiss" else "✅ Marcó como resuelta la sugerencia de"
            add_history_entry(
                data,
                user_email,
                "comment_resolved",
                f"{verb} {author_lbl} sobre {member_lbl}",
                f"({cat_lbl}) {msg_excerpt}",
            )

        save_family_data(data, tree_id)
        return self._send_json(
            {
                "ok": True,
                "readerComments": data.get("readerComments", []),
                "historyLog": data.get("historyLog", []),
            }
        )

    def _post_access_codes(self, body, tree_id, user_email):
        action = body.get("action") or "create"  # 'create' | 'delete'
        data = load_family_data(tree_id)
        role = get_user_role(data, user_email)
        if role not in ("Propietario", "Co-editor"):
            return self._send_json({"ok": False, "error": "Sin permisos administrativos."}, 403)

        meta = data.setdefault("metadata", {})
        codes = meta.setdefault("accessCodes", [])

        if action == "delete":
            target_code = (body.get("code") or "").strip().upper()
            meta["accessCodes"] = [c for c in codes if (c.get("code") or "").strip().upper() != target_code]
        else:
            new_code = (body.get("code") or "").strip().upper()
            label = (body.get("label") or "Familiar sin Google").strip()
            target_role = "Lector"
            try:
                days = max(1, min(30, int(body.get("days", 30))))
            except (TypeError, ValueError):
                days = 30
            if not new_code:
                return self._send_json({"ok": False, "error": "Código vacío."}, 400)
            if not any((c.get("code") or "").strip().upper() == new_code for c in codes):
                codes.append(
                    {
                        "code": new_code,
                        "label": label,
                        "role": target_role,
                        "createdBy": user_email,
                        "createdAt": now_str(),
                        "expiresAt": compute_code_expiry_str(days),
                        "durationDays": days,
                    }
                )

        add_history_entry(
            data,
            user_email,
            "permissions_changed",
            f"{'Eliminó' if action == 'delete' else 'Creó'} código de acceso familiar ({body.get('code', '')})",
        )
        save_family_data(data, tree_id)
        return self._send_json({"ok": True, "accessCodes": meta["accessCodes"], "historyLog": data.get("historyLog", [])})


def get_local_ip():
    try:
        out = subprocess.check_output(["hostname", "-I"], text=True, timeout=2).strip()
        for ip in out.split():
            if not ip.startswith("127.") and ":" not in ip:
                return ip
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def cleanup_stale_temp_files():
    """Limpia archivos temporales residuales (.tmp / .uploading-*) y cachés en memoria al arrancar."""
    data_dir = STATE_FILE.parent
    if data_dir.is_dir():
        for tmp_f in data_dir.glob("*.tmp"):
            try:
                tmp_f.unlink(missing_ok=True)
            except OSError:
                pass
    if UPLOADS_DIR.is_dir():
        for up_f in UPLOADS_DIR.rglob(".uploading-*"):
            try:
                if up_f.is_file():
                    up_f.unlink(missing_ok=True)
            except OSError:
                pass
    with _TTS_CACHE_LOCK:
        _TTS_CACHE.clear()
    with DATA_LOCK:
        _invalidate_trees_cache()
    with PIN_RATE_LOCK:
        PIN_ATTEMPTS.clear()


def sd_notify(message):
    """Envía notificaciones a systemd (READY=1, WATCHDOG=1, STOPPING=1) si NOTIFY_SOCKET está activo."""
    addr = (os.environ.get("NOTIFY_SOCKET") or "").strip()
    if not addr:
        return False
    sock_addr = ("\0" + addr[1:]) if addr.startswith("@") else addr
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.settimeout(2.0)
            s.sendto(str(message).encode("utf-8"), sock_addr)
        return True
    except Exception:
        return False


def start_systemd_watchdog(host, port, stop_event):
    """Hilo daemon que verifica DATA_LOCK y socket HTTP antes de reportar WATCHDOG=1 a systemd."""
    raw_usec = (os.environ.get("WATCHDOG_USEC") or "").strip()
    if not raw_usec:
        return None
    try:
        usec = int(raw_usec)
    except ValueError:
        return None
    if usec <= 0:
        return None

    interval = max(3.0, (usec / 1_000_000.0) / 3.0)
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host

    def _loop():
        while not stop_event.wait(interval):
            lock_ok = DATA_LOCK.acquire(timeout=2.0)
            if lock_ok:
                DATA_LOCK.release()
            else:
                continue
            try:
                with socket.create_connection((probe_host, port), timeout=2.0):
                    pass
            except OSError:
                continue
            sd_notify("WATCHDOG=1")

    th = threading.Thread(target=_loop, daemon=True)
    th.start()
    return th


if __name__ == "__main__":
    cleanup_stale_temp_files()
    if is_clean_start():
        load_family_data("default")
    local_ip = get_local_ip()
    ThreadingHTTPServer.allow_reuse_address = True
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer.request_queue_size = 64
    server = ThreadingHTTPServer((HOST, PORT), FamilyTreeHandler)

    def _on_sigterm(_signum, _frame):
        sd_notify("STOPPING=1")
        threading.Thread(target=server.shutdown, daemon=True).start()

    try:
        signal.signal(signal.SIGTERM, _on_sigterm)
    except Exception:
        pass

    wd_stop = threading.Event()
    start_systemd_watchdog(HOST, PORT, wd_stop)
    sd_notify("READY=1")

    print("=" * 64)
    print("🌳 ÁRBOL GENEALÓGICO INTERACTIVO - SERVIDOR LOCAL ACTIVO")
    print("=" * 64)
    print(f"👉 Escuchando en:         http://{HOST}:{PORT}")
    print(f"👉 En esta computadora:   http://localhost:{PORT}")
    print(f"📱 En tu celular (Wi-Fi): http://{local_ip}:{PORT}")
    print("=" * 64)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
    finally:
        wd_stop.set()
        sd_notify("STOPPING=1")
        server.server_close()
