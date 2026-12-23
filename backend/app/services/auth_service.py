"""Authentication and Identity Service for NEXUS Multi-Tenant SaaS (Phase 15B).

Provides:
- Cryptographic password hashing & constant-time verification (PBKDF2-HMAC-SHA256)
- Production-grade JWT token signing & verification (PyJWT)
- User signup with automatic Organization, Owner Membership, and Business provisioning
- User login and session credential issuance
- Multi-organization membership resolution
"""

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import jwt
from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.models.tenant import (
    AuthRecoveryAuditEvent,
    Business,
    Organization,
    OrganizationMembership,
    PasswordResetToken,
    UserIdentity,
)

logger = get_logger(__name__)


# Prefix for revoked-JTI keys in the shared cache
_REVOKE_PREFIX = "jwt:revoked:"


class AuthService:
    """Service handling identity lifecycle, password hashing, and JWT tokens."""

    SALT_BYTES = 16
    PBKDF2_ITERATIONS = 100_000
    MAX_PASSWORD_LENGTH = 128
    # Local in-process fallback store for revoked JTIs (development / no Redis)
    _local_revoked_tokens: set[str] = set()
    _dummy_hash: str = "00" * 16 + "$" + "00" * 32

    @classmethod
    def hash_password(cls, password: str) -> str:
        """Hash a plaintext password using salted PBKDF2-HMAC-SHA256."""
        if not password or len(password) < 8:
            raise ValueError("Password must be at least 8 characters long.")
        if len(password) > cls.MAX_PASSWORD_LENGTH:
            raise ValueError(f"Password exceeds maximum allowable length of {cls.MAX_PASSWORD_LENGTH} characters.")
        if not password.strip():
            raise ValueError("Password cannot consist entirely of whitespace.")
        salt = os.urandom(cls.SALT_BYTES)
        derived = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            cls.PBKDF2_ITERATIONS,
        )
        return f"{salt.hex()}${derived.hex()}"

    @classmethod
    def verify_password(cls, plain_password: str, hashed_password: str) -> bool:
        """Verify a password against stored salt and hash in constant time."""
        if not plain_password or not hashed_password or "$" not in hashed_password:
            return False
        parts = hashed_password.split("$", 1)
        if len(parts) != 2:
            return False
        salt_hex, expected_hash_hex = parts
        try:
            salt = bytes.fromhex(salt_hex)
            expected_hash = bytes.fromhex(expected_hash_hex)
        except ValueError:
            return False

        actual_hash = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            salt,
            cls.PBKDF2_ITERATIONS,
        )
        return hmac.compare_digest(actual_hash, expected_hash)

    @classmethod
    def revoke_token(cls, token_or_jti: str) -> None:
        """Revoke a token by its JTI or raw JWT string.

        The JTI is stored in the shared cache (Redis when available) with a TTL
        equal to the token's remaining lifetime so it auto-purges on expiry.
        Falls back to the local in-process store for development.

        SECURITY: raw token strings are NEVER logged.
        """
        from app.core.cache import get_cache

        jti: str | None = None
        ttl_seconds: int = settings.AUTH_ACCESS_TOKEN_EXPIRE_MINUTES * 60

        if "." in token_or_jti:
            # Raw JWT — decode without verification to extract jti and exp
            try:
                unverified = jwt.decode(token_or_jti, options={"verify_signature": False})
                jti = unverified.get("jti")
                exp = unverified.get("exp")
                if exp:
                    import time as _time
                    remaining = int(exp - _time.time())
                    ttl_seconds = max(60, remaining)  # keep at least 60s
            except Exception:
                pass  # malformed token — nothing to revoke
        else:
            jti = token_or_jti

        if not jti:
            return

        cache = get_cache()
        cache_key = f"{_REVOKE_PREFIX}{jti}"
        fail_closed = (
            getattr(settings, "REDIS_FAIL_CLOSED", False)
            or getattr(settings, "APP_ENV", "").lower() == "production"
        )

        if cache.is_shared_backend:
            try:
                cache.set(cache_key, "1", ttl_seconds=ttl_seconds)
                cls._local_revoked_tokens.add(jti)
                logger.info("SECURITY: token JTI revoked in shared cache (ttl=%ds).", ttl_seconds)
                return
            except Exception as exc:
                logger.warning(
                    "SECURITY: Failed to revoke JTI in shared cache (%s).",
                    type(exc).__name__,
                )
                if fail_closed:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Authentication service temporarily unavailable. Token revocation could not be persisted.",
                    ) from exc
                # Fall through to local fallback when fail_closed is False

        # Shared backend is unavailable (startup outage, cooldown, or offline)
        if fail_closed:
            logger.error(
                "SECURITY: Cannot revoke token — shared Redis cache is unavailable and fail_closed=True."
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service temporarily unavailable. Token revocation could not be persisted.",
            )

        # Local fallback only when fail_closed is False (development / testing only)
        cls._local_revoked_tokens.add(jti)
        logger.info("SECURITY: token JTI revoked in local fallback store.")

    @classmethod
    def is_token_revoked(cls, jti: str | None) -> bool:
        """Return True if the token JTI has been revoked.

        Checks the shared cache first. In production or when ``REDIS_FAIL_CLOSED=True``,
        the process-local store is NOT treated as authoritative shared state:
        if shared Redis is unavailable or errors, raises ``HTTP 503`` so callers fail closed.
        """
        if not jti:
            return False

        from app.core.cache import get_cache

        cache = get_cache()
        cache_key = f"{_REVOKE_PREFIX}{jti}"
        fail_closed = (
            getattr(settings, "REDIS_FAIL_CLOSED", False)
            or getattr(settings, "APP_ENV", "").lower() == "production"
        )

        if cache.is_shared_backend:
            try:
                return cache.exists(cache_key)
            except Exception as exc:
                logger.warning(
                    "SECURITY: Redis error checking JTI revocation (%s).",
                    type(exc).__name__,
                )
                if fail_closed:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Authentication service temporarily unavailable.",
                    ) from exc
                # Fall through to local fallback when fail_closed is False

        # Shared backend is unavailable (startup outage, cooldown, offline)
        if fail_closed:
            logger.error(
                "SECURITY: Cannot verify token revocation — shared Redis cache is unavailable and fail_closed=True."
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service temporarily unavailable.",
            )

        # Local fallback check only in dev/test mode when fail_closed is False
        return jti in cls._local_revoked_tokens

    @classmethod
    def create_access_token(
        cls,
        user_id: str,
        email: str,
        full_name: str | None = None,
        organization_id: str | None = None,
        business_id: str | None = None,
        expires_delta: timedelta | None = None,
        token_version: int = 0,
    ) -> str:
        """Issue a signed JWT access token for an authenticated user."""
        now = datetime.now(timezone.utc)
        delta = expires_delta or timedelta(minutes=settings.AUTH_ACCESS_TOKEN_EXPIRE_MINUTES)
        payload = {
            "sub": user_id,
            "email": email.lower().strip(),
            "full_name": full_name or "",
            "org_id": organization_id,
            "biz_id": business_id,
            "tv": int(token_version),
            "iat": now,
            "exp": now + delta,
            "iss": "nexus-saas",
            "jti": str(uuid4()),
        }
        return jwt.encode(
            payload,
            settings.AUTH_JWT_SECRET,
            algorithm=settings.AUTH_JWT_ALGORITHM,
        )

    @classmethod
    def decode_access_token(cls, token: str) -> dict[str, Any]:
        """Decode and verify a JWT access token, enforcing expiration and signature."""
        try:
            payload = jwt.decode(
                token,
                settings.AUTH_JWT_SECRET,
                algorithms=[settings.AUTH_JWT_ALGORITHM],
                options={"verify_exp": True, "require": ["sub", "exp", "iat"]},
                issuer="nexus-saas",
            )
            if cls.is_token_revoked(payload.get("jti")):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Authentication token has been revoked. Please log in again.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            return payload
        except HTTPException:
            raise
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication token has expired. Please log in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        except jwt.InvalidTokenError as exc:
            logger.warning("SECURITY: Invalid JWT access token attempt: %s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

    @classmethod
    def signup(
        cls,
        email: str,
        password: str,
        full_name: str | None = None,
        organization_name: str | None = None,
        business_name: str | None = None,
        session: Session | None = None,
        db: Session | None = None,
        operator_approved: bool = False,
    ) -> tuple[UserIdentity, Organization, Business]:
        """
        Register a new user, create their root Organization, grant Owner role,
        and provision an initial Business workspace.
        """
        s = session or db
        if not s:
            raise ValueError("Database session must be provided.")

        # Controlled Live Merchant Pilot Governance: enforce operator-controlled
        # provisioning and hard maximum of LIVE_PILOT_MAX_ORGANIZATIONS (default 2).
        if settings.LIVE_PILOT_MODE:
            if not settings.LIVE_PILOT_ALLOW_SELF_SIGNUP and not operator_approved:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "Public self-signup is disabled in LIVE_PILOT_MODE. "
                        "Merchant organizations must be provisioned by an authorized operator "
                        "after legal agreement, DPA, and written authorization verification."
                    ),
                )
            from sqlalchemy import func as sa_func
            active_org_count = s.execute(
                select(sa_func.count(Organization.id)).where(
                    Organization.status == "active",
                    Organization.id != "org_system_service",
                )
            ).scalar() or 0
            max_orgs = max(1, min(int(settings.LIVE_PILOT_MAX_ORGANIZATIONS), 2))
            if active_org_count >= max_orgs:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        f"Live pilot organization capacity reached ({active_org_count}/{max_orgs} active organizations). "
                        "Onboarding additional organizations is blocked during the controlled 2-organization pilot."
                    ),
                )
        clean_email = email.lower().strip()
        name = full_name.strip() if full_name and full_name.strip() else "User"
        if not re.match(r"^[^@]+@[^@]+\.[^@]+$", clean_email):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid email format.",
            )

        # Check existing user
        existing_user = s.execute(
            select(UserIdentity).where(UserIdentity.email == clean_email)
        ).scalar_one_or_none()
        if existing_user:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        # 1. Create User
        pwd_hash = cls.hash_password(password)
        user = UserIdentity(
            id=str(uuid4()),
            email=clean_email,
            password_hash=pwd_hash,
            full_name=name,
            is_active=True,
            is_verified=True,
        )
        s.add(user)
        s.flush()

        # 2. Create Organization
        org_name = organization_name.strip() if organization_name and organization_name.strip() else f"{name}'s Org"
        slug_base = re.sub(r"[^a-z0-9]+", "-", org_name.lower()).strip("-") or "org"
        slug = f"{slug_base}-{str(uuid4())[:8]}"

        org = Organization(
            id=str(uuid4()),
            name=org_name,
            slug=slug,
            status="active",
        )
        s.add(org)
        s.flush()

        # 3. Create Owner Membership
        membership = OrganizationMembership(
            organization_id=org.id,
            user_id=user.id,
            role="owner",
        )
        s.add(membership)
        s.flush()

        # 4. Create Default Business Workspace
        primary_biz_name = business_name.strip() if business_name and business_name.strip() else f"{org_name} Primary"
        biz = Business(
            id=str(uuid4()),
            organization_id=org.id,
            name=primary_biz_name,
            industry="Retail & Distribution",
            country="US",
            currency="USD",
            timezone="UTC",
            business_type="B2C",
            fiscal_year_start=1,
            status="active",
            onboarding_step="completed",
            data_readiness_status="ready",
        )
        s.add(biz)
        s.commit()
        s.refresh(user)
        s.refresh(org)
        s.refresh(biz)

        return user, org, biz

    @classmethod
    def authenticate(
        cls,
        email: str,
        password: str,
        session: Session | None = None,
        db: Session | None = None,
    ) -> UserIdentity | None:
        """Verify user credentials and return UserIdentity if valid, else None."""
        s = session or db
        if not s:
            raise ValueError("Database session must be provided.")
        clean_email = email.lower().strip()
        user = s.execute(
            select(UserIdentity).where(UserIdentity.email == clean_email)
        ).scalar_one_or_none()

        if not user:
            # Perform dummy PBKDF2 calculation to prevent timing-based account enumeration
            cls.verify_password(password, cls._dummy_hash)
            logger.warning("SECURITY: Failed authentication - user not found for email='%s'", clean_email)
            return None

        if not cls.verify_password(password, user.password_hash):
            logger.warning("SECURITY: Failed authentication - invalid password for email='%s'", clean_email)
            return None

        if not user.is_active:
            logger.warning("SECURITY: Failed authentication - account deactivated for email='%s'", clean_email)
            return None

        return user

    @classmethod
    def login(
        cls,
        email: str,
        password: str,
        session: Session | None = None,
        db: Session | None = None,
    ) -> tuple[UserIdentity, str]:
        """Authenticate user credentials and issue an access token."""
        user = cls.authenticate(email=email, password=password, session=session, db=db)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect email or password.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        token = cls.create_access_token(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            token_version=getattr(user, "token_version", 0) or 0,
        )
        return user, token

    RESET_TOKEN_TTL_MINUTES = 30
    # Injectable in-memory sink used only in automated tests (never logs raw tokens)
    _recovery_email_sink: list[dict[str, str]] | None = None

    @staticmethod
    def hash_reset_token(raw_token: str) -> str:
        """Return hex SHA-256 digest of a raw password reset token."""
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    @classmethod
    def _record_recovery_audit(
        cls,
        db: Session,
        event_type: str,
        user_id: str | None = None,
        ip_address: str | None = None,
        reason: str | None = None,
    ) -> None:
        db.add(
            AuthRecoveryAuditEvent(
                user_id=user_id,
                event_type=event_type,
                ip_address=(ip_address or "")[:64] or None,
                reason=(reason or "")[:255] or None,
            )
        )

    @classmethod
    def _send_recovery_email(cls, recipient_email: str, reset_url: str) -> None:
        """Dispatch password reset email via existing provider-independent EmailNotificationAdapter."""
        if cls._recovery_email_sink is not None:
            cls._recovery_email_sink.append(
                {
                    "to": recipient_email,
                    "subject": "Reset your NEXUS password",
                    "reset_url": reset_url,
                }
            )
            return

        from app.analytics.pulse.notifications.base import NotificationPayload
        from app.analytics.pulse.notifications.email import EmailNotificationAdapter

        from_email = os.environ.get("RECOVERY_FROM_EMAIL", "no-reply@nexus.internal")
        try:
            adapter = EmailNotificationAdapter(from_email=from_email)
            result = adapter.send_notification(
                NotificationPayload(
                    report_id=f"pwd_reset_{uuid4().hex[:12]}",
                    business_id="account_recovery",
                    business_name="NEXUS",
                    report_title="Password Reset Request",
                    period_label=f"Expires in {cls.RESET_TOKEN_TTL_MINUTES} minutes",
                    messaging_summary=(
                        "We received a request to reset your NEXUS password. "
                        f"This link expires in {cls.RESET_TOKEN_TTL_MINUTES} minutes."
                    ),
                    executive_summary=(
                        "We received a request to reset your NEXUS password.\n\n"
                        f"Use the button below within {cls.RESET_TOKEN_TTL_MINUTES} minutes to set a new password. "
                        "If you did not request this, you can safely ignore this email."
                    ),
                    report_url=reset_url,
                    recipient_name="NEXUS User",
                    recipient_destination=recipient_email,
                    is_test=False,
                    metadata={"purpose": "password_reset"},
                )
            )
            if getattr(result, "status", None) and str(result.status).endswith("FAILED"):
                logger.warning("SECURITY: Password reset email dispatch reported FAILED status.")
        except Exception as exc:  # noqa: BLE001
            # Never disclose account existence or leak token/URL on delivery failure
            logger.warning(
                "SECURITY: Password reset email dispatch error (%s).",
                type(exc).__name__,
            )

    @classmethod
    def request_password_reset(
        cls,
        db: Session,
        email: str,
        ip_address: str | None = None,
        app_public_url: str | None = None,
    ) -> None:
        """Create a single-use hashed password reset token if account exists and is active.

        Always performs constant dummy hashing when the account is unknown/inactive
        to prevent timing-based account enumeration. Raw tokens are never stored or logged.
        """
        normalized = email.strip().lower()
        now = datetime.now(timezone.utc)
        user = db.execute(
            select(UserIdentity).where(UserIdentity.email == normalized)
        ).scalar_one_or_none()

        if not user or not user.is_active:
            # Dummy work to equalize response timing
            cls.hash_reset_token(secrets.token_urlsafe(32))
            cls._record_recovery_audit(
                db,
                event_type="PASSWORD_RESET_REQUESTED",
                user_id=user.id if user else None,
                ip_address=ip_address,
                reason="ignored_unknown_or_inactive",
            )
            db.commit()
            return

        # Invalidate any prior unused tokens for this user
        prior_tokens = db.execute(
            select(PasswordResetToken).where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
        ).scalars().all()
        for pt in prior_tokens:
            pt.used_at = now

        raw_token = secrets.token_urlsafe(32)
        token_hash = cls.hash_reset_token(raw_token)
        expires_at = now + timedelta(minutes=cls.RESET_TOKEN_TTL_MINUTES)

        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=expires_at,
                requested_ip=(ip_address or "")[:64] or None,
            )
        )
        cls._record_recovery_audit(
            db,
            event_type="PASSWORD_RESET_REQUESTED",
            user_id=user.id,
            ip_address=ip_address,
            reason="token_issued",
        )
        db.commit()

        base_url = (
            app_public_url
            or os.environ.get("APP_PUBLIC_URL")
            or "http://127.0.0.1:3001"
        ).rstrip("/")
        cls._send_recovery_email(
            recipient_email=user.email,
            reset_url=f"{base_url}/reset-password?token={raw_token}",
        )

    @classmethod
    def confirm_password_reset(
        cls,
        db: Session,
        raw_token: str,
        new_password: str,
        ip_address: str | None = None,
    ) -> UserIdentity:
        """Atomically consume a valid reset token, update password, and invalidate prior sessions."""
        if not raw_token or not raw_token.strip():
            cls._record_recovery_audit(
                db,
                event_type="PASSWORD_RESET_REJECTED_INVALID",
                ip_address=ip_address,
                reason="blank_token",
            )
            db.commit()
            raise ValueError("Invalid or expired password reset link.")

        # Validate password policy before touching token state
        new_hash = cls.hash_password(new_password)
        token_hash = cls.hash_reset_token(raw_token.strip())
        now = datetime.now(timezone.utc)

        stmt = select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
        if db.bind and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        reset_row = db.execute(stmt).scalar_one_or_none()

        if not reset_row:
            cls._record_recovery_audit(
                db,
                event_type="PASSWORD_RESET_REJECTED_INVALID",
                ip_address=ip_address,
                reason="token_not_found",
            )
            db.commit()
            raise ValueError("Invalid or expired password reset link.")

        if reset_row.used_at is not None:
            cls._record_recovery_audit(
                db,
                event_type="PASSWORD_RESET_REJECTED_REUSED",
                user_id=reset_row.user_id,
                ip_address=ip_address,
                reason="token_already_used",
            )
            db.commit()
            raise ValueError("Invalid or expired password reset link.")

        exp = reset_row.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now:
            cls._record_recovery_audit(
                db,
                event_type="PASSWORD_RESET_REJECTED_EXPIRED",
                user_id=reset_row.user_id,
                ip_address=ip_address,
                reason="token_expired",
            )
            db.commit()
            raise ValueError("Invalid or expired password reset link.")

        user = db.execute(
            select(UserIdentity).where(UserIdentity.id == reset_row.user_id)
        ).scalar_one_or_none()
        if not user or not user.is_active:
            cls._record_recovery_audit(
                db,
                event_type="PASSWORD_RESET_REJECTED_INVALID",
                user_id=reset_row.user_id,
                ip_address=ip_address,
                reason="user_missing_or_inactive",
            )
            db.commit()
            raise ValueError("Invalid or expired password reset link.")

        # Atomically claim the token so concurrent reuse can never succeed twice
        claim = db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.id == reset_row.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        if claim.rowcount != 1:
            cls._record_recovery_audit(
                db,
                event_type="PASSWORD_RESET_REJECTED_REUSED",
                user_id=reset_row.user_id,
                ip_address=ip_address,
                reason="token_concurrently_consumed",
            )
            db.commit()
            raise ValueError("Invalid or expired password reset link.")

        user.password_hash = new_hash
        user.token_version = (getattr(user, "token_version", 0) or 0) + 1

        # Mark any remaining unused tokens for this user as used
        other_tokens = db.execute(
            select(PasswordResetToken).where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
        ).scalars().all()
        for ot in other_tokens:
            ot.used_at = now

        cls._record_recovery_audit(
            db,
            event_type="PASSWORD_RESET_COMPLETED",
            user_id=user.id,
            ip_address=ip_address,
            reason="password_updated_sessions_revoked",
        )
        db.commit()
        return user

    @classmethod
    def get_user_tenants(
        cls,
        user_id: str,
        session: Session | None = None,
        db: Session | None = None,
    ) -> list[dict[str, Any]]:
        """Return list of organizations and businesses accessible to user."""
        s = session or db
        if not s:
            raise ValueError("Database session must be provided.")
        memberships = s.execute(
            select(OrganizationMembership).where(OrganizationMembership.user_id == user_id)
        ).scalars().all()

        tenants = []
        for m in memberships:
            org = m.organization
            businesses = s.execute(
                select(Business).where(Business.organization_id == org.id)
            ).scalars().all()

            tenants.append({
                "organization_id": org.id,
                "organization_name": org.name,
                "organization_slug": org.slug,
                "role": m.role,
                "businesses": [
                    {
                        "id": b.id,
                        "name": b.name,
                        "industry": b.industry,
                        "currency": b.currency,
                        "status": b.status,
                        "data_readiness_status": b.data_readiness_status,
                        "onboarding_step": b.onboarding_step,
                    }
                    for b in businesses
                ],
            })
        return tenants
