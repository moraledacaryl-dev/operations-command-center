"""Offline #345 conformance check only. No network, routes, session or grants."""
from dataclasses import dataclass
from secrets import compare_digest, token_urlsafe
from threading import Lock
import time

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from oauthlib.oauth2 import WebApplicationClient
from sqlalchemy import select

from app.models import User
from app.services.reception_source_identity import verified_employee_scope

# Reserved fixture names. No environment-driven activation or dynamic discovery.
ISSUER = "https://issuer.example.test"
CLIENT = "operations-test"
CALLBACK = "https://operations.example.test/api/auth/oidc/callback"
TTL = 120


class Denied(ValueError):
    pass


@dataclass(frozen=True)
class Binding:
    issuer: str
    client: str
    subject: str
    staff_id: str
    user_id: int
    active: bool
    verified_at: int


def _check_binding(db, subject, bindings, reviewed_scope, now):
    # Independent, explicitly supplied Staff crosswalk. Never use legacy login IDs.
    scope = verified_employee_scope(reviewed_scope)
    matches = [b for b in bindings if b.subject == subject]
    if len(matches) != 1:
        raise Denied
    link = matches[0]
    if (link.issuer != ISSUER or link.client != CLIENT or link.active is not True
            or type(link.verified_at) is not int or not 0 <= now - link.verified_at < TTL
            or type(link.user_id) is not int or not isinstance(link.staff_id, str)
            or scope.get(str(link.user_id)) != link.staff_id
            or any(b is not link and (b.staff_id == link.staff_id or b.user_id == link.user_id)
                   for b in bindings)):
        raise Denied
    # Fresh scalar read only. Keep privileged and private viewer accounts out.
    with db.no_autoflush:
        eligible = db.scalar(select(User.id).where(
            User.id == link.user_id, User.is_active.is_(True), User.role == "staff",
            User.must_change_password.is_(False), User.password_hash.is_not(None), User.password_hash != "",
        ))
    if eligible is None:
        raise Denied


class FixtureAttempt:
    """One server-side attempt in one process. A pass is never an app credential."""

    def __init__(self, pinned_key, *, enabled=False):
        if enabled is not True or not isinstance(pinned_key, RSAPublicKey) or pinned_key.key_size < 2048:
            raise Denied
        self._key = pinned_key
        self._lock = Lock()
        self._used = False
        self._started = int(time.time())
        self.state, self.nonce, self.browser = (token_urlsafe(32) for _ in range(3))
        client = WebApplicationClient(CLIENT)
        self._verifier = client.create_code_verifier(64)
        self.challenge = client.create_code_challenge(self._verifier, "S256")

    def check(self, db, *, callback, browser, state, code, fixture_exchange, bindings, reviewed_scope):
        with self._lock:
            if self._used:
                raise Denied
            self._used = True
        if (callback != CALLBACK or not isinstance(code, str) or not code.strip()
                or not 0 <= time.time() - self._started < TTL):
            raise Denied
        for actual, expected in ((browser, self.browser), (state, self.state)):
            if not isinstance(actual, str) or not actual.isascii() or not compare_digest(actual, expected):
                raise Denied

        # The fixture provider must check the verifier against its original challenge.
        token = fixture_exchange(code, CALLBACK, self._verifier)
        try:
            claims = jwt.decode(
                token, self._key, algorithms=["RS256"], issuer=ISSUER, audience=CLIENT,
                options={"strict_aud": True, "require": [
                    "iss", "aud", "sub", "exp", "iat", "auth_time", "nonce", "acr",
                ]},
            )
        except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
            raise Denied from None
        now = int(time.time())
        if (any(type(claims[k]) is not int for k in ("iat", "exp", "auth_time"))
                or not self._started <= claims["iat"] <= now < self._started + TTL
                or not now - TTL < claims["auth_time"] <= claims["iat"] < claims["exp"]
                or claims.get("azp", CLIENT) != CLIENT or claims["acr"] != "urn:fixture:mfa"
                or claims["nonce"] != self.nonce or not claims["sub"].isascii()
                or not claims["sub"].strip() or len(claims["sub"]) > 255):
            raise Denied
        _check_binding(db, claims["sub"], tuple(bindings), reviewed_scope, now)
