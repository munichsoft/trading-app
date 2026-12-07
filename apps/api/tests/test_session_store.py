import sqlite3
import time

from trading_gpt.auth.scalable_oauth import OAuthTokens
from trading_gpt.auth.session_store import PendingAuthState, SessionStore


def test_session_store_isolates_users_and_encrypts_tokens_at_rest(tmp_path):
    db_file = tmp_path / "sessions.db"
    store = SessionStore(secret_key="super-secret-key-for-testing", db_path=db_file)

    tokens_a = OAuthTokens(access_token="secret_alice_tok", refresh_token="ref_a", expires_at=9999999999.0)
    tokens_b = OAuthTokens(access_token="secret_bob_tok", refresh_token="ref_b", expires_at=9999999999.0)

    cookie_a = store.create_session(tokens_a)
    cookie_b = store.create_session(tokens_b)

    assert cookie_a != cookie_b
    assert store.get_tokens(cookie_a) == tokens_a
    assert store.get_tokens(cookie_b) == tokens_b

    # Tampered cookie must return None
    assert store.get_tokens(cookie_a + "tamper") is None

    # Raw DB must not store plaintext tokens
    conn = sqlite3.connect(db_file)
    raw_rows = conn.execute("SELECT payload FROM sessions").fetchall()
    conn.close()
    assert all(b"secret_alice_tok" not in row[0] and b"secret_bob_tok" not in row[0] for row in raw_rows)

    # Updating user A does not affect user B
    updated_a = OAuthTokens(access_token="secret_alice_v2", refresh_token="ref_a2", expires_at=9999999999.0)
    store.update_tokens(cookie_a, updated_a)
    assert store.get_tokens(cookie_a) == updated_a
    assert store.get_tokens(cookie_b) == tokens_b

    # Deleting user A does not affect user B
    store.delete_session(cookie_a)
    assert store.get_tokens(cookie_a) is None
    assert store.get_tokens(cookie_b) == tokens_b


def test_pending_auth_state_is_single_use_and_expires(tmp_path):
    store = SessionStore(secret_key="test-secret", db_path=tmp_path / "sessions.db")
    pending = PendingAuthState(
        state="st_1",
        code_verifier="ver_1",
        redirect_uri="http://localhost:3000/api/auth/scalable/callback",
        created_at=time.time(),
    )
    store.save_pending_auth(pending)

    first = store.consume_pending_auth("st_1")
    assert first == pending
    # Single-use: second consume returns None
    assert store.consume_pending_auth("st_1") is None

    # Expired state returns None
    expired = PendingAuthState(
        state="st_old",
        code_verifier="ver_old",
        redirect_uri="http://localhost:3000/api/auth/scalable/callback",
        created_at=time.time() - 700,
    )
    store.save_pending_auth(expired)
    assert store.consume_pending_auth("st_old", max_age_seconds=600) is None


def test_watchlist_persistence_seeds_starter_once_and_isolates_owners(tmp_path):
    store = SessionStore(secret_key="test-secret-watchlist", db_path=tmp_path / "wl.db")
    cookie_a = store.issue_visitor_cookie()
    cookie_b = store.issue_visitor_cookie()
    owner_a = store.resolve_visitor_id(cookie_a)
    owner_b = store.resolve_visitor_id(cookie_b)

    assert owner_a is not None
    assert owner_b is not None
    assert owner_a != owner_b
    assert store.resolve_visitor_id(cookie_a + "tamper") is None

    seeded_a = store.list_watchlist(owner_a, seed_if_new=True)
    assert [item.ticker for item in seeded_a] == ["NVDA", "AVGO", "GOOGL", "MU"]

    # Removing a starter ticker must NOT cause re-seeding on next list call
    assert store.remove_watchlist_item(owner_a, "nvda") is True
    assert store.remove_watchlist_item(owner_a, "UNKNOWN") is False
    after_remove_a = store.list_watchlist(owner_a, seed_if_new=True)
    assert [item.ticker for item in after_remove_a] == ["AVGO", "GOOGL", "MU"]

    # Owner B still receives starter tickers independently, and adding for A doesn't leak to B
    store.add_watchlist_item(owner_a, "asml", name="ASML Holding", exchange="NASDAQ", isin="NL0010273215")
    assert "ASML" in [i.ticker for i in store.list_watchlist(owner_a, seed_if_new=True)]
    seeded_b = store.list_watchlist(owner_b, seed_if_new=True)
    assert [item.ticker for item in seeded_b] == ["NVDA", "AVGO", "GOOGL", "MU"]


def test_session_store_creates_missing_parent_directories(tmp_path):
    nested_db = tmp_path / "nested" / "missing_dir" / "sessions.db"
    assert not nested_db.parent.exists()
    store = SessionStore(secret_key="test-nested-secret", db_path=nested_db)
    assert nested_db.exists()
    owner = store.resolve_visitor_id(store.issue_visitor_cookie())
    assert owner is not None
    assert len(store.list_watchlist(owner, seed_if_new=True)) == 4
