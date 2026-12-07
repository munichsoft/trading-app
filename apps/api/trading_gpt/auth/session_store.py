"""Encrypted per-user session and PKCE pending-auth storage."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from itsdangerous import BadSignature, URLSafeSerializer

from .scalable_oauth import OAuthTokens


@dataclass(frozen=True, slots=True)
class PendingAuthState:
    """Short-lived OAuth PKCE state tied to a browser auth attempt."""

    state: str
    code_verifier: str
    redirect_uri: str
    created_at: float


def _derive_fernet_key(secret_key: str) -> bytes:
    digest = hashlib.sha256(secret_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


class SessionStore:
    """SQLite-backed encrypted session store isolating Scalable tokens per user."""

    def __init__(self, secret_key: str, db_path: Path | None = None) -> None:
        self._fernet = Fernet(_derive_fernet_key(secret_key))
        self._signer = URLSafeSerializer(secret_key, salt="trading-gpt-session")
        self._db_path = str(db_path) if db_path is not None else ":memory:"
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    payload BLOB NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pending_auth (
                    state TEXT PRIMARY KEY,
                    payload BLOB NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )

    def _encrypt(self, data: dict[str, object]) -> bytes:
        raw = json.dumps(data).encode("utf-8")
        return self._fernet.encrypt(raw)

    def _decrypt(self, token: bytes) -> dict[str, object] | None:
        try:
            raw = self._fernet.decrypt(token)
            parsed = json.loads(raw.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else None
        except (InvalidToken, json.JSONDecodeError):
            return None

    def _unsign(self, cookie_value: str) -> str | None:
        if not cookie_value:
            return None
        try:
            sid = self._signer.loads(cookie_value)
            return str(sid) if sid else None
        except BadSignature:
            return None

    def save_pending_auth(self, pending: PendingAuthState) -> None:
        payload = self._encrypt(asdict(pending))
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO pending_auth (state, payload, created_at) VALUES (?, ?, ?)",
                (pending.state, payload, pending.created_at),
            )

    def consume_pending_auth(
        self,
        state: str,
        max_age_seconds: int = 600,
    ) -> PendingAuthState | None:
        with self._conn:
            row = self._conn.execute(
                "SELECT payload, created_at FROM pending_auth WHERE state = ?",
                (state,),
            ).fetchone()
            self._conn.execute("DELETE FROM pending_auth WHERE state = ?", (state,))
        if row is None:
            return None
        payload_blob, created_at = row
        if time.time() - float(created_at) > max_age_seconds:
            return None
        data = self._decrypt(bytes(payload_blob))
        if data is None:
            return None
        return PendingAuthState(
            state=str(data["state"]),
            code_verifier=str(data["code_verifier"]),
            redirect_uri=str(data["redirect_uri"]),
            created_at=float(str(data["created_at"])),
        )

    def create_session(self, tokens: OAuthTokens) -> str:
        session_id = secrets.token_urlsafe(32)
        payload = self._encrypt(asdict(tokens))
        with self._conn:
            self._conn.execute(
                "INSERT INTO sessions (session_id, payload, updated_at) VALUES (?, ?, ?)",
                (session_id, payload, time.time()),
            )
        return str(self._signer.dumps(session_id))

    def get_tokens(self, cookie_value: str) -> OAuthTokens | None:
        session_id = self._unsign(cookie_value)
        if session_id is None:
            return None
        row = self._conn.execute(
            "SELECT payload FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            return None
        data = self._decrypt(bytes(row[0]))
        if data is None:
            return None
        return OAuthTokens(
            access_token=str(data["access_token"]),
            refresh_token=str(data["refresh_token"]) if data.get("refresh_token") else None,
            expires_at=float(str(data["expires_at"])),
            token_type=str(data.get("token_type") or "Bearer"),
            scope=str(data.get("scope") or ""),
            client_id=str(data["client_id"]) if data.get("client_id") else None,
        )

    def update_tokens(self, cookie_value: str, tokens: OAuthTokens) -> None:
        session_id = self._unsign(cookie_value)
        if session_id is None:
            return
        payload = self._encrypt(asdict(tokens))
        with self._conn:
            self._conn.execute(
                "UPDATE sessions SET payload = ?, updated_at = ? WHERE session_id = ?",
                (payload, time.time(), session_id),
            )

    def delete_session(self, cookie_value: str) -> None:
        session_id = self._unsign(cookie_value)
        if session_id is None:
            return
        with self._conn:
            self._conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
