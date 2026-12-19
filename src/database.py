from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from src.config import settings


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS content_packages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    folder_path TEXT NOT NULL,
    video_path TEXT,
    image_path TEXT,
    markdown_path TEXT,
    official_url TEXT,
    video_duration_sec REAL,
    video_width INTEGER,
    video_height INTEGER,
    metadata_json TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    discovered_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    package_id INTEGER NOT NULL,
    platform TEXT NOT NULL,
    format TEXT NOT NULL DEFAULT 'video',
    status TEXT NOT NULL DEFAULT 'pending',
    scheduled_at TEXT,
    published_at TEXT,
    external_id TEXT,
    external_url TEXT,
    utm_url TEXT,
    caption TEXT,
    title TEXT,
    error_message TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    is_dry_run INTEGER NOT NULL DEFAULT 0,
    metrics_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(package_id, platform, format),
    FOREIGN KEY(package_id) REFERENCES content_packages(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS trends (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    keyword TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'tech',
    score REAL NOT NULL DEFAULT 0.0,
    intent TEXT NOT NULL DEFAULT 'discovery',
    related_queries_json TEXT DEFAULT '[]',
    raw_url TEXT,
    collected_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS editorial_briefs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    topic_type TEXT NOT NULL,
    target_url TEXT NOT NULL,
    priority_score REAL NOT NULL DEFAULT 0.0,
    hook TEXT NOT NULL,
    angle TEXT NOT NULL,
    suggested_hashtags TEXT NOT NULL,
    source_keywords_json TEXT DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'new',
    brief_md_path TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    level TEXT NOT NULL,
    component TEXT NOT NULL,
    message TEXT NOT NULL,
    details_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agency_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    # --- Activity Logs ---
    def log(
        self,
        component: str,
        message: str,
        level: str = "INFO",
        details: dict[str, Any] | None = None,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO activity_logs (level, component, message, details_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (level, component, message, json.dumps(details or {}, ensure_ascii=False), now_iso()),
            )

    def get_recent_logs(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM activity_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Persistent Key-Value Settings (e.g. 2FA, Session Secret) ---
    def get_setting(self, key: str, default: str = "") -> str:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value FROM agency_settings WHERE key = ?", (key,)
            ).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO agency_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, now_iso()),
            )

    # --- Content Packages ---
    def upsert_package(self, pkg: dict[str, Any]) -> tuple[int, bool]:
        """Insert or update a package. Returns (package_id, is_new)."""
        ts = now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id, content_hash FROM content_packages WHERE slug = ?",
                (pkg["slug"],),
            ).fetchone()

            if existing is None:
                cur = conn.execute(
                    """
                    INSERT INTO content_packages (
                        slug, title, folder_path, video_path, image_path, markdown_path,
                        official_url, video_duration_sec, video_width, video_height,
                        metadata_json, content_hash, discovered_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pkg["slug"],
                        pkg["title"],
                        pkg["folder_path"],
                        pkg.get("video_path"),
                        pkg.get("image_path"),
                        pkg.get("markdown_path"),
                        pkg.get("official_url"),
                        pkg.get("video_duration_sec"),
                        pkg.get("video_width"),
                        pkg.get("video_height"),
                        json.dumps(pkg["metadata"], ensure_ascii=False),
                        pkg["content_hash"],
                        ts,
                        ts,
                    ),
                )
                return int(cur.lastrowid), True

            if existing["content_hash"] != pkg["content_hash"]:
                conn.execute(
                    """
                    UPDATE content_packages SET
                        title = ?, folder_path = ?, video_path = ?, image_path = ?,
                        markdown_path = ?, official_url = ?, video_duration_sec = ?,
                        video_width = ?, video_height = ?, metadata_json = ?,
                        content_hash = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        pkg["title"],
                        pkg["folder_path"],
                        pkg.get("video_path"),
                        pkg.get("image_path"),
                        pkg.get("markdown_path"),
                        pkg.get("official_url"),
                        pkg.get("video_duration_sec"),
                        pkg.get("video_width"),
                        pkg.get("video_height"),
                        json.dumps(pkg["metadata"], ensure_ascii=False),
                        pkg["content_hash"],
                        ts,
                        existing["id"],
                    ),
                )
            return int(existing["id"]), False

    def list_packages(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            pkgs = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM content_packages ORDER BY discovered_at DESC"
                ).fetchall()
            ]
            for p in pkgs:
                p["metadata"] = json.loads(p["metadata_json"])
                pubs = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT * FROM publications WHERE package_id = ? ORDER BY platform, format",
                        (p["id"],),
                    ).fetchall()
                ]
                for pub in pubs:
                    pub["metrics"] = json.loads(pub.get("metrics_json") or "{}")
                p["publications"] = pubs
            return pkgs

    def get_package_by_slug(self, slug: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM content_packages WHERE slug = ?", (slug,)
            ).fetchone()
            if not row:
                return None
            p = dict(row)
            p["metadata"] = json.loads(p["metadata_json"])
            return p

    # --- Publications ---
    def ensure_publication(
        self,
        package_id: int,
        platform: str,
        fmt: str,
        title: str,
        caption: str,
        utm_url: str,
        scheduled_at: str | None = None,
    ) -> int:
        ts = now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                """
                SELECT id FROM publications
                WHERE package_id = ? AND platform = ? AND format = ?
                """,
                (package_id, platform, fmt),
            ).fetchone()
            if existing:
                return int(existing["id"])
            status = "scheduled" if scheduled_at else "pending"
            cur = conn.execute(
                """
                INSERT INTO publications (
                    package_id, platform, format, status, scheduled_at,
                    utm_url, caption, title, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    package_id,
                    platform,
                    fmt,
                    status,
                    scheduled_at,
                    utm_url,
                    caption,
                    title,
                    ts,
                    ts,
                ),
            )
            return int(cur.lastrowid)

    def get_due_publications(self, reference_iso: str | None = None) -> list[dict[str, Any]]:
        ref = reference_iso or now_iso()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT pub.*, pkg.slug, pkg.title AS package_title, pkg.video_path,
                       pkg.image_path, pkg.official_url, pkg.metadata_json
                FROM publications pub
                JOIN content_packages pkg ON pkg.id = pub.package_id
                WHERE pub.status IN ('scheduled', 'pending')
                  AND (pub.scheduled_at IS NULL OR pub.scheduled_at <= ?)
                  AND pub.attempts < 5
                ORDER BY pub.scheduled_at ASC, pub.id ASC
                """,
                (ref,),
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["metadata"] = json.loads(d["metadata_json"])
                result.append(d)
            return result

    def get_publication(self, pub_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT pub.*, pkg.slug, pkg.title AS package_title, pkg.video_path,
                       pkg.image_path, pkg.official_url, pkg.metadata_json
                FROM publications pub
                JOIN content_packages pkg ON pkg.id = pub.package_id
                WHERE pub.id = ?
                """,
                (pub_id,),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["metadata"] = json.loads(d["metadata_json"])
            return d

    def update_publication_status(
        self,
        pub_id: int,
        status: str,
        external_id: str | None = None,
        external_url: str | None = None,
        error_message: str | None = None,
        is_dry_run: bool = False,
        increment_attempts: bool = False,
    ) -> None:
        ts = now_iso()
        published_at = ts if status in ("published", "dry_run") else None
        with self.connect() as conn:
            if increment_attempts:
                conn.execute(
                    """
                    UPDATE publications SET
                        status = ?, external_id = COALESCE(?, external_id),
                        external_url = COALESCE(?, external_url),
                        error_message = ?, is_dry_run = ?,
                        published_at = COALESCE(?, published_at),
                        attempts = attempts + 1, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        status,
                        external_id,
                        external_url,
                        error_message,
                        1 if is_dry_run else 0,
                        published_at,
                        ts,
                        pub_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE publications SET
                        status = ?, external_id = COALESCE(?, external_id),
                        external_url = COALESCE(?, external_url),
                        error_message = ?, is_dry_run = ?,
                        published_at = COALESCE(?, published_at),
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        status,
                        external_id,
                        external_url,
                        error_message,
                        1 if is_dry_run else 0,
                        published_at,
                        ts,
                        pub_id,
                    ),
                )

    def update_publication_metrics(self, pub_id: int, metrics: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE publications SET metrics_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(metrics, ensure_ascii=False), now_iso(), pub_id),
            )

    # --- Trends & Briefs ---
    def save_trends(self, items: list[dict[str, Any]]) -> int:
        ts = now_iso()
        with self.connect() as conn:
            for item in items:
                conn.execute(
                    """
                    INSERT INTO trends (
                        source, keyword, category, score, intent,
                        related_queries_json, raw_url, collected_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["source"],
                        item["keyword"],
                        item.get("category", "tech"),
                        float(item.get("score", 0.0)),
                        item.get("intent", "discovery"),
                        json.dumps(item.get("related_queries", []), ensure_ascii=False),
                        item.get("raw_url"),
                        ts,
                    ),
                )
        return len(items)

    def get_latest_trends(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM trends ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["related_queries"] = json.loads(d.get("related_queries_json") or "[]")
                out.append(d)
            return out

    def upsert_editorial_brief(self, brief: dict[str, Any]) -> None:
        ts = now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO editorial_briefs (
                    slug, title, topic_type, target_url, priority_score,
                    hook, angle, suggested_hashtags, source_keywords_json,
                    status, brief_md_path, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    priority_score = excluded.priority_score,
                    hook = excluded.hook,
                    angle = excluded.angle,
                    suggested_hashtags = excluded.suggested_hashtags,
                    source_keywords_json = excluded.source_keywords_json,
                    brief_md_path = excluded.brief_md_path
                """,
                (
                    brief["slug"],
                    brief["title"],
                    brief["topic_type"],
                    brief["target_url"],
                    float(brief["priority_score"]),
                    brief["hook"],
                    brief["angle"],
                    brief["suggested_hashtags"],
                    json.dumps(brief.get("source_keywords", []), ensure_ascii=False),
                    brief.get("brief_md_path"),
                    ts,
                ),
            )

    def list_editorial_briefs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM editorial_briefs
                ORDER BY id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["source_keywords"] = json.loads(d.get("source_keywords_json") or "[]")
                out.append(d)
            return out

    def get_summary_stats(self) -> dict[str, Any]:
        with self.connect() as conn:
            total_pkgs = conn.execute("SELECT COUNT(*) FROM content_packages").fetchone()[0]
            pub_rows = conn.execute(
                "SELECT status, COUNT(*) as cnt FROM publications GROUP BY status"
            ).fetchall()
            pub_counts = {r["status"]: r["cnt"] for r in pub_rows}
            total_trends = conn.execute("SELECT COUNT(*) FROM trends").fetchone()[0]
            total_briefs = conn.execute("SELECT COUNT(*) FROM editorial_briefs").fetchone()[0]
            return {
                "packages": total_pkgs,
                "publications_by_status": pub_counts,
                "published_total": pub_counts.get("published", 0),
                "dry_run_total": pub_counts.get("dry_run", 0),
                "scheduled_total": pub_counts.get("scheduled", 0) + pub_counts.get("pending", 0),
                "failed_total": pub_counts.get("failed", 0),
                "trends_collected": total_trends,
                "editorial_briefs": total_briefs,
            }


db = Database()
