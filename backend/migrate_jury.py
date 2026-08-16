# -*- coding: utf-8 -*-
"""Add jury_applications table without destroying existing data."""
import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "auth.db")

conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# Check if table already exists
cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='jury_applications'")
if cursor.fetchone():
    print("jury_applications table already exists, skipping")
else:
    cursor.execute("""
        CREATE TABLE jury_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            applicant_uid INTEGER NOT NULL,
            reason VARCHAR(500) NOT NULL,
            qualification VARCHAR(500),
            status SMALLINT NOT NULL DEFAULT 0,
            reviewed_by INTEGER,
            review_note VARCHAR(500),
            reviewed_at DATETIME,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX idx_jury_applications_applicant ON jury_applications(applicant_uid)")
    cursor.execute("CREATE INDEX idx_jury_applications_status ON jury_applications(status)")
    print("Created jury_applications table")

conn.commit()
conn.close()
print("Done!")