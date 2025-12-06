
import sqlite3
import re
from datetime import datetime

DB_PATH = "./data/db.sqlite3"

class SQLiteHelper:
    """Handles all SQLite operations for the AI Job Assistant."""

    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self.init_db()

    # ==============================
    # INITIALIZE DATABASE
    # ==============================
    def init_db(self):
        """Create tables if they don’t exist."""
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        # Main applications table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT,
                position TEXT,
                date_applied TEXT,
                source TEXT,
                status TEXT DEFAULT 'Applied',
                email_link TEXT,
                description TEXT
            )
        """)
        
        # Add description column if it doesn't exist (for existing databases)
        try:
            cur.execute("ALTER TABLE applications ADD COLUMN description TEXT")
        except sqlite3.OperationalError:
            pass  # Column already exists

        # Email event log (for deduplication + analytics)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS application_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                app_id INTEGER,
                message_id TEXT UNIQUE,
                thread_id TEXT,
                source TEXT,
                subject TEXT,
                snippet TEXT,
                received_at TEXT DEFAULT (DATE('now')),
                FOREIGN KEY (app_id) REFERENCES applications(id)
            )
        """)

        conn.commit()
        conn.close()

    # ==============================
    # INTERNAL UTILITIES
    # ==============================
    def _normalize(self, text):
        if not text:
            return ""
        text = text.lower()
        text = re.sub(r"\b(inc|llc|corp|co|ltd|company)\b\.?", "", text)
        return re.sub(r"[^a-z0-9]+", "", text).strip()

    def _merge_sources(self, src_a, src_b):
        """Merge two source strings (e.g., 'LinkedIn' + 'Company')."""
        parts = {p.strip() for p in ((src_a or "") + "+" + (src_b or "")).split("+") if p.strip()}
        return "+".join(sorted(parts)) or "Company"

    # ==============================
    # CORE INSERT / MERGE LOGIC
    # ==============================
    def insert_or_merge_application(self, app: dict):
        """Insert or merge a single application intelligently."""
        company = app.get("company") or "Unknown"
        position = app.get("position") or "Unknown"
        source = app.get("source") or "Company"
        status = app.get("status") or "Applied"  # Auto-detected or default
        snippet = app.get("snippet") or ""
        subject = app.get("subject") or ""
        msg_id = app.get("message_id")
        thread_id = app.get("thread_id")

        n_company = self._normalize(company)
        n_position = self._normalize(position)
        
        # Initialize variables for tracking existing application
        app_id = None
        existing_src = None
        existing_pos = None

        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        # 1️⃣ Check if this exact message is already logged
        if msg_id:
            cur.execute("SELECT 1 FROM application_events WHERE message_id = ?", (msg_id,))
            if cur.fetchone():
                conn.close()
                return  # already stored

        # 2️⃣ Try to find similar application in the last 30 days (extended window)
        # Check by message_id first (most reliable)
        if msg_id:
            cur.execute("SELECT app_id FROM application_events WHERE message_id = ?", (msg_id,))
            result = cur.fetchone()
            if result:
                app_id = result[0]
                cur.execute("SELECT company, position, source FROM applications WHERE id = ?", (app_id,))
                result = cur.fetchone()
                if result:
                    existing_src = result[2]
                    existing_pos = result[1]
        
        # If not found by message_id, check by company + position match
        if app_id is None:
            cur.execute("SELECT id, company, position, source FROM applications WHERE date_applied >= DATE('now','-30 day')")
            rows = cur.fetchall()
            
            for rid, comp, pos, src in rows:
                nc = self._normalize(comp)
                np = self._normalize(pos)
                # Match if company matches AND (position matches OR both positions are unknown/empty)
                if nc == n_company:
                    # If both positions are known and match
                    if n_position not in ("", "unknown") and np not in ("", "unknown"):
                        if np == n_position:
                            app_id = rid
                            existing_src = src
                            existing_pos = pos
                            break
                    # If one position is unknown, still match (likely same application)
                    elif n_position in ("", "unknown") or np in ("", "unknown"):
                        app_id = rid
                        existing_src = src
                        existing_pos = pos
                        break

        # 3️⃣ Create or update
        if app_id is None:
            description = app.get("description") or snippet or ""
            # Use provided date_applied (from email) or current date as fallback
            date_applied = app.get("date_applied") or "DATE('now')"
            if date_applied == "DATE('now')":
                cur.execute("""
                    INSERT INTO applications (company, position, date_applied, source, status, email_link, description)
                    VALUES (?, ?, DATE('now'), ?, ?, ?, ?)
                """, (company, position, source, status, snippet, description))
            else:
                cur.execute("""
                    INSERT INTO applications (company, position, date_applied, source, status, email_link, description)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (company, position, date_applied, source, status, snippet, description))
            app_id = cur.lastrowid
        else:
            merged_src = self._merge_sources(existing_src, source)
            cur.execute("UPDATE applications SET source = ? WHERE id = ?", (merged_src, app_id))
            if (existing_pos in (None, "", "Unknown")) and position not in (None, "", "Unknown"):
                cur.execute("UPDATE applications SET position = ? WHERE id = ?", (position, app_id))
            # Update description if missing
            description = app.get("description") or snippet or ""
            if description:
                cur.execute("UPDATE applications SET description = ? WHERE id = ? AND (description IS NULL OR description = '')", (description, app_id))
            # Update status: always update to Rejected if detected, otherwise keep existing or set to Applied
            cur.execute("SELECT status FROM applications WHERE id = ?", (app_id,))
            result = cur.fetchone()
            existing_status = result[0] if result else "Applied"
            # Always update to Rejected if new status is Rejected (higher priority)
            # Otherwise, keep existing status (don't downgrade from Rejected to Applied)
            if status == "Rejected":
                cur.execute("UPDATE applications SET status = ? WHERE id = ?", (status, app_id))
            elif existing_status == "Rejected":
                # Don't change from Rejected to Applied
                pass
            else:
                # Update to new status (likely Applied)
                cur.execute("UPDATE applications SET status = ? WHERE id = ?", (status, app_id))

        # 4️⃣ Log event
        cur.execute("""
            INSERT OR IGNORE INTO application_events
            (app_id, message_id, thread_id, source, subject, snippet)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (app_id, msg_id, thread_id, source, subject, snippet))

        conn.commit()
        conn.close()

    # ==============================
    # BULK INSERTION
    # ==============================
    def insert_bulk_applications(self, applications: list[dict]):
        """Bulk insert/merge multiple fetched Gmail applications."""
        if not applications:
            print("⚠️ No applications to insert.")
            return

        before = self.count_applications()
        for app in applications:
            self.insert_or_merge_application(app)
        after = self.count_applications()

        created = max(0, after - before)
        print(f"✅ Saved {created} new applications (duplicates merged)")

    # ==============================
    # DATABASE HELPERS
    # ==============================
    def count_applications(self) -> int:
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM applications")
        count = cur.fetchone()[0]
        conn.close()
        return count

    def fetch_all(self):
        """Return all applications as a list of dicts."""
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            SELECT id, company, position, date_applied, source, status, email_link, description
            FROM applications
            ORDER BY date_applied DESC
        """)
        cols = [desc[0] for desc in cur.description]
        rows = cur.fetchall()
        conn.close()
        return [dict(zip(cols, row)) for row in rows]

    def update_status(self, app_id: int, new_status: str):
        """Update the status of a specific job application."""
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute(
            "UPDATE applications SET status = ? WHERE id = ?",
            (new_status, app_id),
        )
        conn.commit()
        conn.close()
        print(f"✅ Updated status for ID {app_id} → {new_status}")

    def delete_applications(self, app_ids: list[int]):
        """Delete one or more applications and their associated events."""
        if not app_ids:
            return 0
        
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        
        # Delete associated events first (foreign key constraint)
        placeholders = ",".join("?" * len(app_ids))
        cur.execute(
            f"DELETE FROM application_events WHERE app_id IN ({placeholders})",
            app_ids
        )
        
        # Delete applications
        cur.execute(
            f"DELETE FROM applications WHERE id IN ({placeholders})",
            app_ids
        )
        
        deleted_count = cur.rowcount
        conn.commit()
        conn.close()
        
        print(f"🗑️ Deleted {deleted_count} application(s) with IDs: {app_ids}")
        return deleted_count

    def delete_all_applications(self):
        """Delete ALL applications and their associated events. Use with caution!"""
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        
        # Get count before deletion
        cur.execute("SELECT COUNT(*) FROM applications")
        count = cur.fetchone()[0]
        
        # Delete associated events first (foreign key constraint)
        cur.execute("DELETE FROM application_events")
        
        # Delete all applications
        cur.execute("DELETE FROM applications")
        
        conn.commit()
        conn.close()
        
        print(f"🗑️ Deleted ALL {count} application(s) from database")
        return count