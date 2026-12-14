"""
Auth service: create or get user by email; password hash for email/password auth.

Usamos el paquete `bcrypt` directamente (no passlib): bcrypt 4.x rechaza secretos >72 bytes
y hay incompatibilidades con passlib; así controlamos bytes UTF-8 antes de hashear.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

import bcrypt
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.auth.models import User
from app.plans import PLAN_ADMIN, PLAN_PRUEBA, TRIAL_DAYS, is_platform_admin


def apply_new_user_plan_and_trial(user: User) -> None:
    """Nuevas cuentas: prueba 14 días (1 marca, 2 prompts); admins de plataforma → plan admin sin trial."""
    if is_platform_admin(user):
        user.plan = PLAN_ADMIN
        user.trial_ends_at = None
    else:
        user.plan = PLAN_PRUEBA
        user.trial_ends_at = datetime.now(timezone.utc) + timedelta(days=TRIAL_DAYS)

# bcrypt solo usa los primeros 72 bytes (UTF-8).
_BCRYPT_MAX_BYTES = 72
_BCRYPT_ROUNDS = 12


def normalize_password_for_bcrypt(password: str) -> str:
    """Primeros 72 bytes UTF-8, sin cortar en medio de un carácter."""
    if not password:
        return password
    b = password.encode("utf-8")
    if len(b) <= _BCRYPT_MAX_BYTES:
        return password
    b = b[:_BCRYPT_MAX_BYTES]
    while b:
        try:
            return b.decode("utf-8")
        except UnicodeDecodeError:
            b = b[:-1]
    return ""


def _password_bytes_for_bcrypt(password: str) -> bytes:
    """Bytes listos para bcrypt.hashpw / checkpw (nunca más de 72 bytes)."""
    b = normalize_password_for_bcrypt(password).encode("utf-8")
    if len(b) > _BCRYPT_MAX_BYTES:
        b = b[:_BCRYPT_MAX_BYTES]
    return b


def hash_password(password: str) -> str:
    pw = _password_bytes_for_bcrypt(password)
    salt = bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)
    return bcrypt.hashpw(pw, salt).decode("ascii")


def verify_password(plain: str, hashed: str) -> bool:
    if not hashed:
        return False
    pw = _password_bytes_for_bcrypt(plain)
    try:
        return bcrypt.checkpw(pw, hashed.encode("ascii"))
    except (ValueError, TypeError):
        return False


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(User.email == email.lower().strip()).first()


def _clip_oauth_str(value: Optional[object], max_len: int) -> Optional[str]:
    """Google (y otros) pueden enviar strings largos; el modelo tiene límites en name/email."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    return s if len(s) <= max_len else s[:max_len]


# Tope defensivo para avatar en TEXT (evita payloads enormes)
_AVATAR_URL_MAX = 8192


def get_or_create_user(
    db: Session,
    email: str,
    name: Optional[str] = None,
    avatar_url: Optional[str] = None,
) -> Tuple[User, bool]:
    """
    Devuelve (user, created). created=True solo si se insertó una cuenta nueva.
    """
    email = (email or "").lower().strip()
    email = _clip_oauth_str(email, 255) or ""
    if not email:
        raise ValueError("Email OAuth vacío o inválido")
    name = _clip_oauth_str(name, 255)
    avatar_url = _clip_oauth_str(avatar_url, _AVATAR_URL_MAX)

    user = db.query(User).filter(func.lower(User.email) == email).first()
    if user:
        if user.email != email:
            user.email = email
        if name is not None:
            user.name = name
        if avatar_url is not None:
            user.avatar_url = avatar_url
        try:
            db.commit()
        except IntegrityError:
            # Postgres: unique en email es case-sensitive; podían coexistir Foo@x.com y foo@x.com.
            # Normalizar a minúsculas choca con la fila canónica → usamos esa cuenta.
            db.rollback()
            canonical = db.query(User).filter(User.email == email).first()
            if canonical:
                if name is not None:
                    canonical.name = name
                if avatar_url is not None:
                    canonical.avatar_url = avatar_url
                db.commit()
                db.refresh(canonical)
                return canonical, False
            raise
        db.refresh(user)
        return user, False
    user = User(email=email, name=name, avatar_url=avatar_url)
    db.add(user)
    try:
        db.flush()
        apply_new_user_plan_and_trial(user)
        db.commit()
    except IntegrityError:
        db.rollback()
        user = db.query(User).filter(func.lower(User.email) == email).first()
        if user:
            if name is not None:
                user.name = name
            if avatar_url is not None:
                user.avatar_url = avatar_url
            db.commit()
            db.refresh(user)
            return user, False
        raise
    db.refresh(user)
    from app.integrations.mailerlite import schedule_mailerlite_sync_for_user

    schedule_mailerlite_sync_for_user(user)
    return user, True


def get_user_by_id(db: Session, user_id: str) -> Optional[User]:
    return db.query(User).filter(User.id == user_id).first()


def register_user(
    db: Session,
    email: str,
    password: str,
    name: Optional[str] = None,
    signup_utm_source: Optional[str] = None,
    signup_attribution: Optional[dict] = None,
    referral_code: Optional[str] = None,
) -> User:
    email = email.lower().strip()
    if get_user_by_email(db, email):
        raise ValueError("Ya existe un usuario con ese email")
    user = User(
        email=email,
        name=name or email.split("@")[0],
        password_hash=hash_password(password),
        signup_utm_source=(signup_utm_source or "").strip()[:120] or None,
    )
    if signup_attribution:
        from app.auth.signup_attribution import apply_user_attribution

        apply_user_attribution(user, signup_attribution)
    db.add(user)
    db.flush()
    apply_new_user_plan_and_trial(user)
    if referral_code:
        try:
            from app.referrals.service import attribute_new_user

            attribute_new_user(db, user, referral_code)
        except Exception:
            import logging

            logging.getLogger(__name__).warning("No se pudo atribuir el referido en el alta por correo", exc_info=True)
    db.commit()
    db.refresh(user)
    from app.integrations.mailerlite import schedule_mailerlite_sync_for_user

    schedule_mailerlite_sync_for_user(user)
    return user


def user_has_any_completed_scan(db: Session, user_id: str) -> bool:
    """True si hay al menos un análisis terminado en una marca propia o compartida (invitación)."""
    row = db.execute(
        text(
            """
            SELECT 1 FROM scans s
            INNER JOIN brands b ON s.brand_id = b.id
            WHERE s.finished_at IS NOT NULL
              AND (
                b.user_id = :uid
                OR EXISTS (
                  SELECT 1 FROM brand_members bm
                  WHERE bm.brand_id = b.id AND bm.user_id = :uid
                )
              )
            LIMIT 1
            """
        ),
        {"uid": user_id},
    ).first()
    return row is not None


def user_has_visible_scan(db: Session, user_id: str) -> bool:
    """Completed scan o fast_scan en curso (dashboard antes de finished_at)."""
    if user_has_any_completed_scan(db, user_id):
        return True
    row = db.execute(
        text(
            """
            SELECT 1 FROM scans s
            INNER JOIN brands b ON s.brand_id = b.id
            WHERE s.finished_at IS NULL
              AND COALESCE(s.fast_scan, false) = true
              AND s.execution_status IN ('queued', 'running', 'finalizing')
              AND (
                b.user_id = :uid
                OR EXISTS (
                  SELECT 1 FROM brand_members bm
                  WHERE bm.brand_id = b.id AND bm.user_id = :uid
                )
              )
            LIMIT 1
            """
        ),
        {"uid": user_id},
    ).first()
    return row is not None


def user_owns_any_brand(db: Session, user_id: str) -> bool:
    row = db.execute(
        text("SELECT 1 FROM brands WHERE user_id = :uid LIMIT 1"),
        {"uid": user_id},
    ).first()
    return row is not None


def user_post_registration_onboarding_done(db: Session, user: User) -> bool:
    """True si el onboarding post-registro ya no debe mostrarse."""
    if user.post_registration_onboarding_completed_at is not None:
        return True
    if user_has_any_completed_scan(db, user.id):
        return True
    return user_owns_any_brand(db, user.id)


def mark_post_registration_onboarding_seen(db: Session, user: User) -> None:
    if user.post_registration_onboarding_completed_at is not None:
        return
    user.post_registration_onboarding_completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)


def user_has_any_completed_scan_owned(db: Session, user_id: str) -> bool:
    """Solo marcas creadas por el usuario (p. ej. límite de un scan en plan Prueba propio)."""
    row = db.execute(
        text(
            """
            SELECT 1 FROM scans s
            INNER JOIN brands b ON s.brand_id = b.id
            WHERE b.user_id = :uid AND s.finished_at IS NOT NULL
            LIMIT 1
            """
        ),
        {"uid": user_id},
    ).first()
    return row is not None


def user_has_completed_successful_scan(db: Session, user_id: str) -> bool:
    """True si hay al menos un análisis con execution_status=completed."""
    row = db.execute(
        text(
            """
            SELECT 1 FROM scans s
            INNER JOIN brands b ON s.brand_id = b.id
            WHERE b.user_id = :uid
              AND s.finished_at IS NOT NULL
              AND s.execution_status = 'completed'
            LIMIT 1
            """
        ),
        {"uid": user_id},
    ).first()
    return row is not None
