"""Argon2 password hashing, HMAC session tokens, and E2EE key/cipher utilities."""

from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import os
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from backend.config import settings

_password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)

_PRIVKEY_AAD = b"intrasocial-privkey-v1"
_DM_INFO = b"intrasocial-dm-v2"


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Return True if password hash parameters should be upgraded."""
    return _password_hasher.check_needs_rehash(password_hash)


def hash_session_token(raw_token: str) -> str:
    """Compute keyed HMAC-SHA256 digest of a raw session token."""
    return hmac.new(
        settings.secret_key.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_session_token() -> tuple[str, str, str]:
    """Generate a new (raw_token, token_hash, expires_at_iso) tuple."""
    raw_token = secrets.token_urlsafe(48)
    token_hash = hash_session_token(raw_token)
    expires_at = (
        datetime.datetime.now(datetime.timezone.utc)
        + datetime.timedelta(hours=settings.session_ttl_hours)
    ).isoformat()
    return raw_token, token_hash, expires_at


def _derive_key_wrapping_key(password: str, salt: bytes) -> bytes:
    """Derive a 256-bit wrapping key from password and salt using Argon2id."""
    return hash_secret_raw(
        secret=password.encode("utf-8"),
        salt=salt,
        time_cost=2,
        memory_cost=65536,
        parallelism=2,
        hash_len=32,
        type=Type.ID,
    )


def generate_encrypted_keypair(password: str) -> dict[str, str]:
    """Create an X25519 keypair and encrypt the private key with password-derived Argon2id+AESGCM."""
    private_key = x25519.X25519PrivateKey.generate()
    raw_priv = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    raw_pub = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    salt = os.urandom(16)
    nonce = os.urandom(12)
    wrapping_key = _derive_key_wrapping_key(password, salt)
    encrypted_priv = AESGCM(wrapping_key).encrypt(nonce, raw_priv, _PRIVKEY_AAD)
    return {
        "public_key": base64.b64encode(raw_pub).decode("ascii"),
        "encrypted_private_key": base64.b64encode(encrypted_priv).decode("ascii"),
        "key_salt": base64.b64encode(salt).decode("ascii"),
        "key_nonce": base64.b64encode(nonce).decode("ascii"),
    }


def unlock_private_key(
    password: str, encrypted_private_key_b64: str, key_salt_b64: str, key_nonce_b64: str
) -> str:
    """Decrypt a user's X25519 private key in memory using their login password."""
    salt = base64.b64decode(key_salt_b64)
    nonce = base64.b64decode(key_nonce_b64)
    encrypted_priv = base64.b64decode(encrypted_private_key_b64)
    wrapping_key = _derive_key_wrapping_key(password, salt)
    raw_priv = AESGCM(wrapping_key).decrypt(nonce, encrypted_priv, _PRIVKEY_AAD)
    return base64.b64encode(raw_priv).decode("ascii")


def encrypt_for_public_key(recipient_public_key_b64: str, plaintext: str) -> tuple[str, str]:
    """Encrypt plaintext for a recipient X25519 public key using ephemeral-static ECDH + AES-256-GCM."""
    recipient_pub = x25519.X25519PublicKey.from_public_bytes(
        base64.b64decode(recipient_public_key_b64)
    )
    eph_priv = x25519.X25519PrivateKey.generate()
    eph_pub_bytes = eph_priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    shared = eph_priv.exchange(recipient_pub)
    aes_key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=_DM_INFO,
    ).derive(shared)
    nonce = os.urandom(12)
    ct = AESGCM(aes_key).encrypt(nonce, plaintext.encode("utf-8"), eph_pub_bytes)
    payload = eph_pub_bytes + ct
    return base64.b64encode(payload).decode("ascii"), base64.b64encode(nonce).decode("ascii")


def decrypt_with_private_key(
    private_key_b64: str, ciphertext_b64: str, nonce_b64: str
) -> str:
    """Decrypt an ephemeral-static ECDH + AES-256-GCM payload using the user's X25519 private key."""
    raw_priv = base64.b64decode(private_key_b64)
    priv = x25519.X25519PrivateKey.from_private_bytes(raw_priv)
    payload = base64.b64decode(ciphertext_b64)
    if len(payload) < 33:
        raise ValueError("Invalid encrypted message payload")
    eph_pub_bytes = payload[:32]
    ct = payload[32:]
    eph_pub = x25519.X25519PublicKey.from_public_bytes(eph_pub_bytes)
    shared = priv.exchange(eph_pub)
    aes_key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=_DM_INFO,
    ).derive(shared)
    nonce = base64.b64decode(nonce_b64)
    plaintext_bytes = AESGCM(aes_key).decrypt(nonce, ct, eph_pub_bytes)
    return plaintext_bytes.decode("utf-8")
