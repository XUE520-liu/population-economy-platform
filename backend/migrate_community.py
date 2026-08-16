# -*- coding: utf-8 -*-
"""Migration script to add community tables and new user columns."""
import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "auth.db")

conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# 1. Add new columns to users table if they don't exist
columns_to_add = [
    ("reputation_score", "INTEGER DEFAULT 100"),
    ("last_penalty_time", "DATETIME NULL"),
    ("jury_eligible", "SMALLINT DEFAULT 0"),
]

for col_name, col_def in columns_to_add:
    cursor.execute("PRAGMA table_info(users)")
    existing_cols = [row[1] for row in cursor.fetchall()]
    if col_name not in existing_cols:
        cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")
        print(f"Added column {col_name} to users table")
    else:
        print(f"Column {col_name} already exists in users table")

# 2. Drop and recreate community tables (fresh start)
tables_to_drop = [
    "jury_votes", "reports", "likes", "bookmarks", "comments",
    "post_images", "posts", "reputation_logs", "audit_logs",
    "blocked_users", "notifications", "system_configs"
]

for table in tables_to_drop:
    cursor.execute(f"DROP TABLE IF EXISTS {table}")
    print(f"Dropped table {table}")

# 3. Create community tables with full schema (matching SQLAlchemy models exactly)
community_tables = [
    """
    CREATE TABLE posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author_uid INTEGER NOT NULL,
        title VARCHAR(200) NOT NULL,
        content TEXT NOT NULL,
        visibility SMALLINT NOT NULL DEFAULT 1,
        status SMALLINT NOT NULL DEFAULT 1,
        like_count INTEGER NOT NULL DEFAULT 0,
        bookmark_count INTEGER NOT NULL DEFAULT 0,
        comment_count INTEGER NOT NULL DEFAULT 0,
        view_count INTEGER NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE post_images (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        image_url VARCHAR(500) NOT NULL,
        sort_order INTEGER NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        author_uid INTEGER NOT NULL,
        parent_id INTEGER NULL,
        reply_to_user_uid INTEGER NULL,
        content TEXT NOT NULL,
        depth SMALLINT NOT NULL DEFAULT 0,
        status SMALLINT NOT NULL DEFAULT 1,
        like_count INTEGER NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE likes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_uid INTEGER NOT NULL,
        target_type VARCHAR(20) NOT NULL,
        target_id INTEGER NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (user_uid, target_type, target_id)
    )
    """,
    """
    CREATE TABLE bookmarks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_uid INTEGER NOT NULL,
        post_id INTEGER NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (user_uid, post_id)
    )
    """,
    """
    CREATE TABLE reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        reporter_uid INTEGER NOT NULL,
        target_type VARCHAR(20) NOT NULL,
        target_id INTEGER NOT NULL,
        reason VARCHAR(500) NOT NULL,
        reason_type VARCHAR(50) NULL,
        severity SMALLINT NOT NULL DEFAULT 0,
        status SMALLINT NOT NULL DEFAULT 0,
        jury_yes_count INTEGER NOT NULL DEFAULT 0,
        jury_no_count INTEGER NOT NULL DEFAULT 0,
        jury_required_count INTEGER NULL,
        jury_quorum INTEGER NULL,
        jury_deadline DATETIME NULL,
        admin_decision SMALLINT NULL,
        admin_penalty VARCHAR(500) NULL,
        admin_note VARCHAR(500) NULL,
        resolved_at DATETIME NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE jury_votes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_id INTEGER NOT NULL,
        juror_uid INTEGER NOT NULL,
        vote SMALLINT NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (report_id, juror_uid)
    )
    """,
    """
    CREATE TABLE reputation_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_uid INTEGER NOT NULL,
        change_type VARCHAR(30) NOT NULL,
        change_amount INTEGER NOT NULL,
        reason VARCHAR(500) NULL,
        related_type VARCHAR(30) NULL,
        related_id INTEGER NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        operator_uid INTEGER NOT NULL,
        action VARCHAR(50) NOT NULL,
        target_type VARCHAR(30) NOT NULL,
        target_id INTEGER NOT NULL,
        before_value TEXT NULL,
        after_value TEXT NULL,
        ip_address VARCHAR(50) NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE blocked_users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_uid INTEGER NOT NULL,
        blocked_uid INTEGER NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (user_uid, blocked_uid)
    )
    """,
    """
    CREATE TABLE notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_uid INTEGER NOT NULL,
        type VARCHAR(30) NOT NULL,
        content VARCHAR(500) NOT NULL,
        related_type VARCHAR(30) NULL,
        related_id INTEGER NULL,
        is_read SMALLINT NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE system_configs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key VARCHAR(100) UNIQUE NOT NULL,
        value VARCHAR(1000) NOT NULL,
        description VARCHAR(500) NULL,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
]

for table_sql in community_tables:
    cursor.execute(table_sql)

print("Community tables created successfully")

# 4. Create indexes (matching SQLAlchemy model index=True definitions)
indexes = [
    ("idx_posts_author", "posts", "author_uid"),
    ("idx_posts_status", "posts", "status"),
    ("idx_posts_created", "posts", "created_at"),
    ("idx_post_images_post", "post_images", "post_id"),
    ("idx_comments_post", "comments", "post_id"),
    ("idx_comments_parent", "comments", "parent_id"),
    ("idx_likes_user", "likes", "user_uid"),
    ("idx_likes_target", "likes(target_type, target_id)"),
    ("idx_bookmarks_user", "bookmarks", "user_uid"),
    ("idx_bookmarks_post", "bookmarks", "post_id"),
    ("idx_reports_status", "reports", "status"),
    ("idx_reports_target", "reports(target_type, target_id)"),
    ("idx_reports_reporter", "reports", "reporter_uid"),
    ("idx_jury_votes_report", "jury_votes", "report_id"),
    ("idx_jury_votes_juror", "jury_votes", "juror_uid"),
    ("idx_reputation_logs_user", "reputation_logs", "user_uid"),
    ("idx_audit_logs_operator", "audit_logs", "operator_uid"),
    ("idx_audit_logs_target", "audit_logs(target_type, target_id)"),
    ("idx_blocked_users_user", "blocked_users", "user_uid"),
    ("idx_blocked_users_blocked", "blocked_users", "blocked_uid"),
    ("idx_notifications_user", "notifications", "user_uid"),
    ("idx_system_configs_key", "system_configs", "key"),
]

for idx_info in indexes:
    idx_name = idx_info[0]
    cursor.execute(f"DROP INDEX IF EXISTS {idx_name}")
    if len(idx_info) == 3:
        table, col = idx_info[1], idx_info[2]
        cursor.execute(f"CREATE INDEX {idx_name} ON {table}({col})")
    else:
        cursor.execute(f"CREATE INDEX {idx_name} ON {idx_info[1]}")

print("Indexes created successfully")

# 5. Seed default system configs
default_configs = [
    ("reputation_initial", "100", "初始信誉分"),
    ("reputation_min", "0", "信誉分下限"),
    ("reputation_max", "100", "信誉分上限"),
    ("reputation_per_day_recovery", "1", "每日自动恢复分（无违规）"),
    ("post_create_reputation_min", "60", "发帖所需最低信誉分"),
    ("comment_create_reputation_min", "40", "评论所需最低信誉分"),
    ("like_reputation_min", "30", "点赞所需最低信誉分"),
    ("bookmark_reputation_min", "30", "收藏所需最低信誉分"),
    ("jury_min_score", "80", "成为评审员所需信誉分"),
    ("jury_min_account_age_days", "30", "成为评审员所需注册天数"),
    ("jury_vote_quorum", "5", "评审团法定人数"),
    ("jury_vote_pass_ratio", "0.6", "评审团通过比例"),
    ("report_auto_escalate_days", "7", "超时未处理自动升级天数"),
    ("sensitive_mask_char", "*", "敏感词替换字符"),
    ("post_max_images", "9", "单帖最大图片数"),
    ("post_max_content_length", "5000", "帖子内容最大长度"),
    ("comment_max_content_length", "1000", "评论内容最大长度"),
]

for key, value, desc in default_configs:
    cursor.execute(
        "INSERT OR IGNORE INTO system_configs (key, value, description) VALUES (?, ?, ?)",
        (key, value, desc)
    )

print(f"Seeded {len(default_configs)} default system configs")

conn.commit()
conn.close()
print("\nMigration completed successfully!")