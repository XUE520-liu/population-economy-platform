# -*- coding: utf-8 -*-
"""Database configuration for the auth module.

Provides SQLAlchemy engine, session factory, and Base declarative base.
Uses SQLite file-based database stored in the backend/data directory.
On init_db(): creates tables, seeds admin account and admin secret key.
"""

import os
import logging

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import DATA_DIR, ADMIN_EMAIL, ADMIN_PASSWORD, ADMIN_USERNAME

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Engine & Session
# --------------------------------------------------------------------------- #
AUTH_DB_PATH = os.path.join(DATA_DIR, "auth.db")

connect_args = {"check_same_thread": False}

engine = create_engine(
    f"sqlite:///{AUTH_DB_PATH}",
    connect_args=connect_args,
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI dependency that yields a database session and closes it after use."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Create all tables and seed initial data.

    Seeds:
        1. Admin account (email/password from config) with role=1 if none exists.
        2. One enabled admin secret key if none exists.
        3. Cleans up expired captcha records.
    """
    # Import models so they register on Base.metadata
    import app.models.auth  # noqa: F401
    import app.models.download  # noqa: F401
    import app.models.community  # noqa: F401
    import app.models.user_content  # noqa: F401
    Base.metadata.create_all(bind=engine)

    # --- Lightweight column migrations for existing SQLite tables ---
    # create_all() never ALTERs an existing table, so new columns added to
    # models must be backfilled here.
    with engine.connect() as conn:
        from sqlalchemy import text
        existing_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(users)"))}

        new_columns = {
            "last_password_change_at": "DATETIME",
            "reputation_score": "INTEGER NOT NULL DEFAULT 100",
            "jury_eligible": "SMALLINT NOT NULL DEFAULT 0",
            "last_penalty_time": "DATETIME",
            "failed_login_count": "INTEGER NOT NULL DEFAULT 0",
            "locked_until": "DATETIME",
            "wechat_openid": "VARCHAR(64)",
        }
        for col, ddl in new_columns.items():
            if col not in existing_cols:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN {col} {ddl}"))
                logger.info("Migrated users table: added column %s", col)

        # Unique index for the wechat openid column (ALTER cannot add UNIQUE)
        conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_wechat_openid "
            "ON users (wechat_openid)"
        ))
        conn.commit()

    from app.models.auth import User, AdminSecretKey, EmailCaptcha, ROLE_ADMIN, CREDIT_HIGH, STATUS_ACTIVE
    from app.utils.security import hash_password, generate_admin_secret_key
    from datetime import datetime

    # --- UID starts at 10000000 (8-digit UIDs) ---
    # SQLite without AUTOINCREMENT uses max(rowid)+1 for the next insert.
    # We explicitly set the admin's uid to 10000000; subsequent users
    # auto-increment from there (10000001, 10000002, ...).

    db = SessionLocal()
    try:
        # --- Seed admin account ---
        admin = db.query(User).filter(User.role == ROLE_ADMIN).first()
        if admin is None:
            admin = db.query(User).filter(User.email == ADMIN_EMAIL).first()
            if admin is None:
                admin = User(
                    uid=10000000,  # 8-digit UID starting point
                    email=ADMIN_EMAIL,
                    username=ADMIN_USERNAME,
                    password_hash=hash_password(ADMIN_PASSWORD),
                    role=ROLE_ADMIN,
                    credit_level=CREDIT_HIGH,
                    status=STATUS_ACTIVE,
                )
                db.add(admin)
                db.commit()
                db.refresh(admin)
                logger.info("Seeded admin account: %s (uid=%s)", ADMIN_EMAIL, admin.uid)
            else:
                # Existing user — promote to admin
                admin.role = ROLE_ADMIN
                admin.credit_level = CREDIT_HIGH
                db.commit()
                logger.info("Promoted existing user %s to admin", admin.email)
        else:
            logger.info("Admin account already exists: %s", admin.email)

        # --- Seed admin secret key ---
        key_count = db.query(AdminSecretKey).filter(AdminSecretKey.enable == 1).count()
        if key_count == 0:
            secret_key = generate_admin_secret_key()
            key_record = AdminSecretKey(
                secret_key=secret_key,
                remark="初始管理员升级密钥",
                enable=1,
            )
            db.add(key_record)
            db.commit()
            logger.info("Seeded admin secret key (id=%s). Key: %s", key_record.id, secret_key)
            print(f"\n{'='*60}")
            print(f"  管理员升级密钥已生成: {secret_key}")
            print(f"  普通用户登录后，在个人中心输入此密钥可升级为管理员")
            print(f"{'='*60}\n")
        else:
            logger.info("Admin secret keys already exist (%d enabled)", key_count)

        # --- Cleanup expired captcha ---
        now = datetime.utcnow()
        expired = db.query(EmailCaptcha).filter(EmailCaptcha.expire_at < now).all()
        for rec in expired:
            db.delete(rec)
        if expired:
            db.commit()
            logger.info("Cleaned up %d expired captcha records", len(expired))

    finally:
        db.close()
