from dataclasses import replace
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from oauthlib.oauth2 import WebApplicationClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import User
from verification.oidc_contract import Binding, CALLBACK, CLIENT, Denied, FixtureAttempt, ISSUER, TTL


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    User.__table__.create(engine)
    with Session(engine) as session:
        session.add(User(id=7, name="Fixture", email="fixture@example.test", password_hash="unused", role="staff"))
        session.commit()
        yield session
    engine.dispose()


def setup_attempt(key, **overrides):
    attempt = FixtureAttempt(key.public_key(), enabled=True)
    now = int(time.time())
    link = Binding(ISSUER, CLIENT, "pairwise-1", "91", 7, True, now)
    claims = dict(iss=ISSUER, aud=CLIENT, sub=link.subject, exp=now + 60, iat=now,
                  nonce=attempt.nonce, auth_time=now, acr="urn:fixture:mfa",
                  email="fixture@example.test", role="owner")
    claims.update(overrides)
    challenge = attempt.challenge

    def exchange(code, callback, verifier):
        if (code != "fixture-code" or callback != CALLBACK
                or WebApplicationClient(CLIENT).create_code_challenge(verifier, "S256") != challenge):
            raise Denied
        return jwt.encode(claims, key, algorithm="RS256")

    return attempt, dict(callback=CALLBACK, browser=attempt.browser, state=attempt.state,
                         code="fixture-code", fixture_exchange=exchange, bindings=(link,),
                         reviewed_scope='{"7":"91"}')


def test_disabled_and_no_session_or_grants(key, db):
    with pytest.raises(Denied):
        FixtureAttempt(key.public_key())
    attempt, args = setup_attempt(key)
    db.connection().exec_driver_sql("PRAGMA query_only=ON")
    assert attempt.check(db, **args) is None
    with pytest.raises(Denied):
        attempt.check(db, **args)
    assert db.get(User, 7).role == "staff"
    assert db.get(User, 7).last_login_at is None


@pytest.mark.parametrize("claim,value", [
    ("iss", ISSUER + "/"), ("aud", "other"), ("aud", [CLIENT, "other"]), ("azp", "other"),
    ("exp", 1), ("iat", 1), ("auth_time", 1), ("acr", "password"), ("nonce", "other"),
    ("sub", "unlinked"), ("sub", None), ("iat", True),
])
def test_signed_claim_denials(key, db, claim, value):
    attempt, args = setup_attempt(key, **{claim: value})
    with pytest.raises(Denied):
        attempt.check(db, **args)


@pytest.mark.parametrize("field,value", [
    ("callback", CALLBACK + "?next=https://other.test"), ("callback", CALLBACK + "/"),
    ("browser", "other"), ("state", "other"), ("code", ""),
])
def test_invalid_attempt_consumed_before_exchange(key, db, field, value):
    attempt, args = setup_attempt(key)
    args["fixture_exchange"] = lambda *_: pytest.fail("unexpected exchange")
    with pytest.raises(Denied):
        attempt.check(db, **{**args, field: value})
    with pytest.raises(Denied):
        attempt.check(db, **args)


def test_wrong_key_expired_attempt_and_pkce(key, db):
    attempt, args = setup_attempt(key)
    attempt._key = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
    with pytest.raises(Denied):
        attempt.check(db, **args)
    attempt, args = setup_attempt(key)
    attempt._started -= TTL
    with pytest.raises(Denied):
        attempt.check(db, **args)
    attempt, args = setup_attempt(key)
    attempt._verifier = "x" * 64
    with pytest.raises(Denied):
        attempt.check(db, **args)


def test_replay_across_browser_attempts(key, db):
    first, args = setup_attempt(key)
    token = args["fixture_exchange"](args["code"], CALLBACK, first._verifier)
    first.check(db, **args)
    second, fresh = setup_attempt(key)
    fresh["fixture_exchange"] = lambda *_: token
    with pytest.raises(Denied):
        second.check(db, **fresh)


def test_ambiguous_revoked_and_stale_links(key, db):
    _, args = setup_attempt(key)
    link, = args["bindings"]
    for links in ((), (link, link), (link, replace(link, subject="other")),
                  (replace(link, active=False),), (replace(link, verified_at=1),),
                  (replace(link, staff_id="92"),), (replace(link, client="other"),)):
        attempt, args = setup_attempt(key)
        with pytest.raises(Denied):
            attempt.check(db, **dict(args, bindings=links))


@pytest.mark.parametrize("field,value", [
    ("is_active", False), ("must_change_password", True), ("role", "owner"), ("password_hash", None),
])
def test_local_account_remains_authoritative(key, db, field, value):
    attempt, args = setup_attempt(key)
    setattr(db.get(User, 7), field, value)
    db.commit()
    with pytest.raises(Denied):
        attempt.check(db, **args)


def test_concurrent_callback_cannot_redeem_twice(key, db):
    from concurrent.futures import ThreadPoolExecutor

    attempt, args = setup_attempt(key)
    original = args["fixture_exchange"]

    def exchange(*params):
        # While the first exchange is in flight, a second browser request must
        # fail before it can reach the provider or touch the local session.
        with ThreadPoolExecutor(max_workers=1) as pool:
            with pytest.raises(Denied):
                pool.submit(attempt.check, None, **dict(args, fixture_exchange=None)).result(timeout=2)
        return original(*params)

    attempt.check(db, **dict(args, fixture_exchange=exchange))


@pytest.mark.parametrize("scope", ['{}', '{"7":"91","8":"91"}', '{"7":"91","7":"92"}', '{"7":"091"}'])
def test_independent_crosswalk_must_be_exact(key, db, scope):
    attempt, args = setup_attempt(key)
    with pytest.raises(Denied):
        attempt.check(db, **dict(args, reviewed_scope=scope))


@pytest.mark.parametrize("change", ["unlink", "revoke", "switch", "deactivate", "role"])
def test_return_after_review_change_requires_fresh_attempt(key, db, change):
    first, original = setup_attempt(key)
    assert first.check(db, **original) is None
    pending, args = setup_attempt(key)
    link, = args["bindings"]
    user = db.get(User, 7)
    if change == "unlink":
        args["bindings"] = ()
    elif change == "revoke":
        args["bindings"] = (replace(link, active=False),)
    elif change == "switch":
        # Same local ID and email, different independently reviewed employee.
        args["reviewed_scope"] = '{"7":"92"}'
    elif change == "deactivate":
        user.is_active = False
    else:
        user.role = "owner"
    db.commit()
    with pytest.raises(Denied):
        pending.check(db, **args)

    # Restoring eligibility cannot revive the denied callback.
    user.is_active, user.role = True, "staff"
    db.commit()
    args.update(bindings=(link,), reviewed_scope=original["reviewed_scope"])
    with pytest.raises(Denied):
        pending.check(db, **args)
    fresh, restored = setup_attempt(key)
    assert fresh.check(db, **restored) is None


@pytest.mark.parametrize("age", [TTL - 1, TTL])
def test_prior_review_age_on_new_callback(key, db, monkeypatch, age):
    now = int(time.time())
    monkeypatch.setattr(time, "time", lambda: now)
    attempt, args = setup_attempt(key)
    link, = args["bindings"]
    args["bindings"] = (replace(link, verified_at=now - age),)
    if age < TTL:
        assert attempt.check(db, **args) is None
    else:
        with pytest.raises(Denied):
            attempt.check(db, **args)


@pytest.mark.parametrize("change", ["role", "deactivate"])
def test_current_session_rechecks_local_account(db, monkeypatch, change):
    import asyncio

    import httpx
    from sqlalchemy.orm import sessionmaker
    from starlette.responses import Response

    from app import authorization_freshness as freshness

    monkeypatch.setattr(freshness, "SessionLocal", sessionmaker(bind=db.get_bind()))

    def fictional_claims(value):
        assert value == "fixture"
        return {"sub": "7", "role": "staff"}

    monkeypatch.setattr(freshness, "_verify_token", fictional_claims)
    reached = []

    async def endpoint(scope, receive, send):
        reached.append(scope["path"])
        await Response(status_code=204)(scope, receive, send)

    async def scenario():
        app = freshness.AuthorizationFreshnessMiddleware(endpoint)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="https://operations.example.test",
            headers={"Cookie": f"{freshness.COOKIE_NAME}=fixture"},
        ) as client:
            assert (await client.get("/api/auth/me")).status_code == 204
            user = db.get(User, 7)
            if change == "role":
                user.role = "owner"
            else:
                user.is_active = False
            db.commit()
            response = await client.get("/api/auth/me")
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"
            cookie = response.headers["set-cookie"]
            assert cookie.startswith(f"{freshness.COOKIE_NAME}=;")
            assert "Max-Age=0" in cookie
            assert reached == ["/api/auth/me"]

    asyncio.run(scenario())
