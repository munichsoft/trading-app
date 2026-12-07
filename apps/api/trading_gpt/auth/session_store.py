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


@dataclass(frozen=True, slots=True)
class WatchlistItemRecord:
    """Persisted watchlist ticker entry scoped to a visitor/session owner."""

    ticker: str
    name: str
    exchange: str
    isin: str
    created_at: float


STARTER_WATCHLIST: tuple[tuple[str, str, str], ...] = (
    ("NVDA", "NVIDIA Corporation", "NASDAQ"),
    ("AVGO", "Broadcom Inc.", "NASDAQ"),
    ("GOOGL", "Alphabet Inc.", "NASDAQ"),
    ("MU", "Micron Technology, Inc.", "NASDAQ"),
)


def _derive_fernet_key(secret_key: str) -> bytes:
    digest = hashlib.sha256(secret_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


class SessionStore:
    """SQLite-backed encrypted session store isolating Scalable tokens per user."""

    def __init__(self, secret_key: str, db_path: Path | None = None) -> None:
        self._fernet = Fernet(_derive_fernet_key(secret_key))
        self._signer = URLSafeSerializer(secret_key, salt="trading-gpt-session")
        self._visitor_signer = URLSafeSerializer(secret_key, salt="trading-gpt-visitor")
        if db_path is not None:
            db_path.parent.mkdir(parents=True, exist_ok=True)
            self._db_path = str(db_path)
        else:
            self._db_path = ":memory:"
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
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS watchlist_owners (
                    owner_id TEXT PRIMARY KEY,
                    seeded INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS watchlist_items (
                    owner_id TEXT NOT NULL,
                    ticker TEXT NOT NULL,
                    name TEXT NOT NULL DEFAULT '',
                    exchange TEXT NOT NULL DEFAULT '',
                    isin TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    PRIMARY KEY (owner_id, ticker)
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

    def issue_visitor_cookie(self) -> str:
        """Issue a signed HttpOnly visitor token for persistent per-browser watchlists."""
        visitor_id = secrets.token_urlsafe(24)
        return str(self._visitor_signer.dumps(visitor_id))

    def resolve_visitor_id(self, cookie_value: str | None) -> str | None:
        """Verify signed visitor cookie and return stable owner_id or None."""
        if not cookie_value:
            return None
        try:
            vid = self._visitor_signer.loads(cookie_value)
            return str(vid) if vid else None
        except BadSignature:
            return None

    def ensure_watchlist_seeded(self, owner_id: str) -> None:
        """Populate starter tickers once for a newly seen owner_id."""
        clean_owner = owner_id.strip()
        if not clean_owner:
            return
        row = self._conn.execute(
            "SELECT seeded FROM watchlist_owners WHERE owner_id = ?",
            (clean_owner,),
        ).fetchone()
        if row is not None:
            return
        now = time.time()
        with self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO watchlist_owners (owner_id, seeded, created_at) VALUES (?, 1, ?)",
                (clean_owner, now),
            )
            for idx, (ticker, name, exchange) in enumerate(STARTER_WATCHLIST):
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO watchlist_items (owner_id, ticker, name, exchange, isin, created_at)
                    VALUES (?, ?, ?, ?, '', ?)
                    """,
                    (clean_owner, ticker, name, exchange, now + (idx * 0.001)),
                )

    def list_watchlist(self, owner_id: str, seed_if_new: bool = False) -> list[WatchlistItemRecord]:
        if seed_if_new:
            self.ensure_watchlist_seeded(owner_id)
        rows = self._conn.execute(
            """
            SELECT ticker, name, exchange, isin, created_at
            FROM watchlist_items
            WHERE owner_id = ?
            ORDER BY created_at ASC, ticker ASC
            """,
            (owner_id,),
        ).fetchall()
        return [
            WatchlistItemRecord(
                ticker=str(r[0]),
                name=str(r[1]),
                exchange=str(r[2]),
                isin=str(r[3]),
                created_at=float(r[4]),
            )
            for r in rows
        ]

    def add_watchlist_item(
        self,
        owner_id: str,
        ticker: str,
        name: str = "",
        exchange: str = "",
        isin: str = "",
    ) -> WatchlistItemRecord:
        self.ensure_watchlist_seeded(owner_id)
        clean_ticker = ticker.upper().strip()
        if not clean_ticker:
            raise ValueError("Ticker must be a non-empty string.")
        now = time.time()
        existing = self._conn.execute(
            "SELECT name, exchange, isin, created_at FROM watchlist_items WHERE owner_id = ? AND ticker = ?",
            (owner_id, clean_ticker),
        ).fetchone()
        final_name = name.strip() or (str(existing[0]) if existing else clean_ticker)
        final_exchange = exchange.strip() or (str(existing[1]) if existing else "")
        final_isin = isin.strip() or (str(existing[2]) if existing else "")
        created_at = float(existing[3]) if existing else now
        with self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO watchlist_items (owner_id, ticker, name, exchange, isin, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (owner_id, clean_ticker, final_name, final_exchange, final_isin, created_at),
            )
        return WatchlistItemRecord(
            ticker=clean_ticker,
            name=final_name,
            exchange=final_exchange,
            isin=final_isin,
            created_at=created_at,
        )

    def remove_watchlist_item(self, owner_id: str, ticker: str) -> bool:
        self.ensure_watchlist_seeded(owner_id)
        clean_ticker = ticker.upper().strip()
        with self._conn:
            cur = self._conn.execute(
                "DELETE FROM watchlist_items WHERE owner_id = ? AND ticker = ?",
                (owner_id, clean_ticker),
            )
        return cur.rowcount > 0
