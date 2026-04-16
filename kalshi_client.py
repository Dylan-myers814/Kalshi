"""
Kalshi API client with RSA-signed authentication.
"""
import os
import time
import base64
import requests
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.backends import default_backend


def load_env():
    """Load env from .env in project folder."""
    env_path = Path(__file__).resolve().parent / ".env"
    env = {}
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def get_base_url(env):
    base = (env.get("KALSHI_BASE_URL") or "https://demo-api.kalshi.co").rstrip("/")
    if "/trade-api/v2" not in base:
        base = f"{base}/trade-api/v2"
    return base


def load_private_key(env):
    key_path = env.get("KALSHI_PRIVATE_KEY_PATH")
    if not key_path:
        raise ValueError("KALSHI_PRIVATE_KEY_PATH not set in .env")
    path = Path(__file__).resolve().parent / key_path
    if not path.exists():
        raise FileNotFoundError(f"Private key file not found: {path}")
    pem = path.read_text(encoding="utf-8")
    return serialization.load_pem_private_key(
        pem.encode("utf-8"), password=None, backend=default_backend()
    )


def sign_message(private_key, message: str) -> str:
    signature = private_key.sign(
        message.encode("utf-8"),
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=padding.PSS.DIGEST_LENGTH,
        ),
        hashes.SHA256(),
    )
    return base64.b64encode(signature).decode("utf-8")


def kalshi_request(method: str, path: str, params=None, env=None):
    """
    path: e.g. /historical/cutoff or /historical/markets (no query string in path for signing).
    params: optional dict for query string (appended to URL but not included in signature).
    """
    if env is None:
        env = load_env()
    base_url = get_base_url(env)
    key_id = env.get("KALSHI_API_KEY_ID")
    if not key_id:
        raise ValueError("KALSHI_API_KEY_ID not set in .env")
    private_key = load_private_key(env)

    # Path for signing: no query string
    path_for_sign = path if "?" not in path else path.split("?")[0]
    timestamp_ms = str(int(time.time() * 1000))
    message = timestamp_ms + method.upper() + path_for_sign
    signature = sign_message(private_key, message)

    url = base_url + path_for_sign
    headers = {
        "KALSHI-ACCESS-KEY": key_id,
        "KALSHI-ACCESS-TIMESTAMP": timestamp_ms,
        "KALSHI-ACCESS-SIGNATURE": signature,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    r = requests.request(method, url, params=params, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()
