"""Authentication, client entitlement resolution, and ExposureContext mapping (M6, AGENTS §9)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

import psycopg

from metron_csk.store.exposure import ExposureContext

_VALID_ROLES = frozenset({"agent", "curator", "publisher", "admin"})


class AuthenticationError(PermissionError):
    """Raised when credentials or bearer tokens are missing, invalid, or expired."""


@dataclass(frozen=True, slots=True)
class AuthenticatedIdentity:
    user_id: str
    user_subject: str
    client_id: str
    role: str
    allowed_visibilities: tuple[str, ...]
    allowed_modules: tuple[str, ...]
    channel: str = "production"

    def to_exposure_context(self) -> ExposureContext:
        return ExposureContext(
            channel=self.channel,
            allowed_visibilities=self.allowed_visibilities,
            allowed_modules=self.allowed_modules,
            include_drafts=False,
        )


@dataclass(frozen=True, slots=True)
class LocalUserRecord:
    user_id: str
    user_subject: str
    password_sha256: str
    role: str
    active: bool = True


@dataclass(frozen=True, slots=True)
class LocalClientRecord:
    client_id: str
    allowed_visibilities: tuple[str, ...]
    allowed_modules: tuple[str, ...]
    active: bool = True


_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


def hash_password(password: str) -> str:
    """Return a salted scrypt hash suitable for ``csk_gov.users.password_hash``."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    """Constant-time check of ``password`` against a stored hash; a missing hash never matches."""
    if not stored:
        return False
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
        salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
    return hmac.compare_digest(actual, expected)


class AuthManager:
    """Issues and verifies HMAC-SHA256 tokens and resolves real user/client entitlements."""

    def __init__(
        self,
        *,
        secret_key: str | None = None,
        secret_keys: Sequence[str] | None = None,
        database_url: str | None = None,
        token_ttl_seconds: int = 3600,
        channel: str | None = None,
        users: dict[str, LocalUserRecord] | None = None,
        clients: dict[str, LocalClientRecord] | None = None,
    ) -> None:
        if secret_keys:
            self._keys: list[bytes] = [k.encode("utf-8") for k in secret_keys]
        else:
            primary = (
                secret_key
                or os.environ.get("METRON_CSK_AUTH_SECRET")
                or secrets.token_urlsafe(32)
            )
            self._keys = [primary.encode("utf-8")]
        self._dsn = database_url
        # When set, the deployment decides the channel; a client cannot choose another one.
        self._channel = channel
        self._ttl = token_ttl_seconds
        self._users = dict(users or {})
        self._clients = dict(clients or {})

    @property
    def token_ttl_seconds(self) -> int:
        """Lifetime of newly issued tokens, reported to clients as ``expires_in``."""
        return self._ttl

    def rotate_key(self, new_secret: str) -> None:
        """Promote ``new_secret`` to primary signing key while keeping previous keys valid."""
        self._keys.insert(0, new_secret.encode("utf-8"))

    def retire_old_keys(self) -> None:
        """Drop all previously rotated keys, leaving only the active primary signing key."""
        self._keys = [self._keys[0]]

    @staticmethod
    def hash_password(password: str) -> str:
        return hashlib.sha256(password.encode("utf-8")).hexdigest()

    def register_local_account(
        self,
        *,
        user_subject: str,
        password: str,
        role: str,
        client_id: str,
        allowed_visibilities: tuple[str, ...] = ("public", "licensed"),
        allowed_modules: tuple[str, ...] = ("core_science", "pro_calibration", "heritage_compliance_kaas"),
        user_id: str | None = None,
    ) -> AuthenticatedIdentity:
        if role not in _VALID_ROLES:
            raise ValueError(f"Invalid role {role!r}")
        uid = user_id or str(uuid.uuid5(uuid.NAMESPACE_URL, f"user:{user_subject}"))
        self._users[user_subject] = LocalUserRecord(
            user_id=uid,
            user_subject=user_subject,
            password_sha256=self.hash_password(password),
            role=role,
        )
        self._clients[client_id] = LocalClientRecord(
            client_id=client_id,
            allowed_visibilities=allowed_visibilities,
            allowed_modules=allowed_modules,
        )
        return AuthenticatedIdentity(
            user_id=uid,
            user_subject=user_subject,
            client_id=client_id,
            role=role,
            allowed_visibilities=allowed_visibilities,
            allowed_modules=allowed_modules,
        )

    def authenticate(
        self,
        *,
        user_subject: str,
        password: str,
        client_id: str,
        channel: str = "production",
    ) -> tuple[str, AuthenticatedIdentity]:
        identity = self._resolve_and_verify_credentials(
            user_subject=user_subject,
            password=password,
            client_id=client_id,
            channel=self._channel or channel,
        )
        token = self.issue_token(identity)
        return token, identity

    def _resolve_and_verify_credentials(
        self,
        *,
        user_subject: str,
        password: str,
        client_id: str,
        channel: str,
    ) -> AuthenticatedIdentity:
        if user_subject in self._users:
            u = self._users[user_subject]
            if not u.active or not hmac.compare_digest(
                u.password_sha256, self.hash_password(password)
            ):
                raise AuthenticationError("Invalid user credentials")
            c = self._clients.get(client_id)
            if c is None or not c.active:
                raise AuthenticationError(f"Unknown or inactive client {client_id!r}")
            return AuthenticatedIdentity(
                user_id=u.user_id,
                user_subject=u.user_subject,
                client_id=c.client_id,
                role=u.role,
                allowed_visibilities=c.allowed_visibilities,
                allowed_modules=c.allowed_modules,
                channel=channel,
            )

        if self._dsn:
            with psycopg.connect(self._dsn) as conn, conn.cursor() as cur:
                u_row = cur.execute(
                    "SELECT user_id::text, role, active, password_hash FROM csk_gov.users WHERE subject = %s",
                    (user_subject,),
                ).fetchone()
                c_row = cur.execute(
                    "SELECT allowed_visibility, active FROM csk_gov.clients WHERE client_id = %s",
                    (client_id,),
                ).fetchone()
                if u_row is None or not u_row[2] or not verify_password(password, u_row[3]):
                    raise AuthenticationError("Invalid user credentials")
                if c_row is None or not c_row[1]:
                    raise AuthenticationError("Unknown or inactive client")
                mods = [
                    r[0]
                    for r in cur.execute(
                        "SELECT product_module FROM csk_gov.entitlements WHERE client_id = %s",
                        (client_id,),
                    ).fetchall()
                ]
                return AuthenticatedIdentity(
                    user_id=str(u_row[0]),
                    user_subject=user_subject,
                    client_id=client_id,
                    role=str(u_row[1]),
                    allowed_visibilities=tuple(str(v) for v in c_row[0]),
                    allowed_modules=tuple(str(m) for m in mods),
                    channel=channel,
                )

        raise AuthenticationError("Invalid credentials or unknown user")

    def issue_token(self, identity: AuthenticatedIdentity) -> str:
        payload = {
            "uid": identity.user_id,
            "sub": identity.user_subject,
            "cid": identity.client_id,
            "role": identity.role,
            "vis": list(identity.allowed_visibilities),
            "mods": list(identity.allowed_modules),
            "ch": identity.channel,
            "exp": int(time.time()) + self._ttl,
        }
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig = hmac.new(self._keys[0], b64.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{b64}.{sig}"

    def verify_token(self, token: str) -> AuthenticatedIdentity:
        if not token or "." not in token:
            raise AuthenticationError("Malformed bearer token")
        b64, sig = token.rsplit(".", 1)
        valid_sig = any(
            hmac.compare_digest(
                sig,
                hmac.new(k, b64.encode("ascii"), hashlib.sha256).hexdigest(),
            )
            for k in self._keys
        )
        if not valid_sig:
            raise AuthenticationError("Invalid token signature")
        padded = b64 + "=" * (-len(b64) % 4)
        try:
            payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        except Exception as exc:
            raise AuthenticationError("Corrupt token payload") from exc
        if int(payload.get("exp", 0)) < int(time.time()):
            raise AuthenticationError("Bearer token expired")
        return AuthenticatedIdentity(
            user_id=str(payload["uid"]),
            user_subject=str(payload["sub"]),
            client_id=str(payload["cid"]),
            role=str(payload["role"]),
            allowed_visibilities=tuple(str(v) for v in payload.get("vis", [])),
            allowed_modules=tuple(str(m) for m in payload.get("mods", [])),
            channel=self._channel or str(payload.get("ch", "production")),
        )
