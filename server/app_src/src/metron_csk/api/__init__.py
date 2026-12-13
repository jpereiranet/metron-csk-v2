"""HTTP API and authentication package for Metron CSK v2 (M6, M8)."""

from metron_csk.api.auth import (
    AuthenticatedIdentity,
    AuthenticationError,
    AuthManager,
    LocalClientRecord,
    LocalUserRecord,
)
from metron_csk.api.http_app import create_http_app
from metron_csk.api.rate_limit import RateLimiter, RateLimitExceeded

__all__ = [
    "AuthManager",
    "AuthenticatedIdentity",
    "AuthenticationError",
    "LocalClientRecord",
    "LocalUserRecord",
    "RateLimitExceeded",
    "RateLimiter",
    "create_http_app",
]
