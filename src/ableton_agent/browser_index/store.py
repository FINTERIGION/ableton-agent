"""SQLite FTS5 local browser index with bilingual EN/ZH music search expansion."""

from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

BILINGUAL_SYNONYMS: dict[str, tuple[str, ...]] = {
    "电钢": ("electric", "rhodes", "wurlitzer", "e-piano", "epiano"),
    "钢琴": ("piano", "grand", "upright", "felt"),
    "底鼓": ("kick", "bd", "bass drum"),
    "军鼓": ("snare", "sd", "rim"),
    "踩镲": ("hihat", "hi-hat", "hat", "chh", "ohh"),
    "鼓组": ("drum", "kit", "rack", "boom bap"),
    "贝斯": ("bass", "sub", "808"),
    "合成器": ("synth", "wavetable", "drift", "analog", "meld", "operator"),
    "铺底": ("pad", "ambient", "drone", "strings"),
    "主音": ("lead", "pluck"),
    "混响": ("reverb", "hybrid reverb"),
    "延迟": ("delay", "echo"),
    "压缩": ("compressor", "glue"),
    "均衡": ("eq eight", "eq"),
    "饱和": ("saturator", "overdrive", "roar", "vinyl"),
    "黑胶": ("vinyl", "dust", "tape", "lofi", "lo-fi"),
    "吉他": ("guitar", "nylon", "jazz guitar"),
    "rhodes": ("rhodes", "electric", "tine", "e-piano"),
    "lofi": ("lofi", "lo-fi", "dusty", "vinyl", "tape", "chill", "boom bap"),
    "lo-fi": ("lofi", "lo-fi", "dusty", "vinyl", "tape", "chill", "boom bap"),
    "超锯齿": ("supersaw", "saw", "unison", "wavetable", "drift", "meld", "polysynth"),
    "锯齿": ("supersaw", "saw", "unison", "wavetable", "drift", "meld", "polysynth"),
    "supersaw": ("supersaw", "saw", "unison", "wavetable", "drift", "meld", "polysynth"),
    "摇摆贝斯": ("wobble", "dubstep", "reese", "wavetable", "operator", "bass"),
    "wobble": ("wobble", "dubstep", "reese", "wavetable", "operator", "bass"),
    "里斯": ("reese", "sub", "detuned", "bass", "dnb"),
    "reese": ("reese", "sub", "detuned", "bass", "dnb"),
    "琶音": ("arp", "arpeggio", "pluck", "synth", "seq"),
    "arp": ("arp", "arpeggio", "pluck", "synth", "seq"),
    "白噪": ("riser", "sweep", "noise", "uplifter", "fx", "transition"),
    "扫频": ("riser", "sweep", "noise", "uplifter", "fx", "transition"),
    "riser": ("riser", "sweep", "noise", "uplifter", "fx", "transition"),
    "多段压缩": ("ott", "multiband dynamics", "multiband"),
    "ott": ("ott", "multiband dynamics", "multiband"),
    "人声切片": ("vocal", "vox", "choir", "voice", "chop"),
    "人声": ("vocal", "vox", "choir", "voice", "chop"),
    "vocal": ("vocal", "vox", "choir", "voice", "chop"),
    "chillstep": ("chillstep", "ambient", "ethereal", "pad", "sub", "pluck", "reverb"),
    "氛围电音": ("chillstep", "ambient", "ethereal", "pad", "sub", "pluck", "reverb"),
    "dubstep": ("dubstep", "wobble", "growl", "sub", "heavy", "bass"),
    "future": ("future", "supersaw", "lush", "808", "trap", "pluck"),
    "未来贝斯": ("future", "supersaw", "lush", "808", "trap", "pluck"),
    "synthwave": ("synthwave", "retro", "80s", "analog", "707", "polysynth", "brass"),
    "合成波": ("synthwave", "retro", "80s", "analog", "707", "polysynth", "brass"),
    "techno": ("techno", "909", "acid", "dark", "rumble", "driving", "meld"),
    "工业": ("techno", "909", "acid", "dark", "rumble", "driving", "meld"),
    "ukg": ("garage", "2-step", "ukg", "organ", "rim", "house"),
    "garage": ("garage", "2-step", "ukg", "organ", "rim", "house"),
    "2step": ("garage", "2-step", "ukg", "organ", "rim", "house"),
    "dnb": ("dnb", "drum & bass", "break", "amen", "liquid", "reese", "sub"),
    "碎拍": ("dnb", "drum & bass", "break", "amen", "liquid", "reese", "sub"),
}

_TOKEN_RE = re.compile(r"[A-Za-z0-9_#-]+|[\u4e00-\u9fff]+")
_HAS_ALNUM_OR_CJK_RE = re.compile(r"[A-Za-z0-9\u4e00-\u9fff]")
_ZH_SYNONYM_KEYS: tuple[str, ...] = tuple(
    sorted(
        (k for k in BILINGUAL_SYNONYMS if any("\u4e00" <= ch <= "\u9fff" for ch in k)),
        key=len,
        reverse=True,
    )
)


def _split_zh_compound(token: str) -> list[str]:
    """Segment an unspaced Chinese query into known music synonym terms (longest-match greedy)."""
    parts: list[str] = []
    pos = 0
    n = len(token)
    unknown_buf: list[str] = []
    while pos < n:
        matched = None
        for key in _ZH_SYNONYM_KEYS:
            if token.startswith(key, pos):
                matched = key
                break
        if matched is not None:
            if unknown_buf:
                parts.append("".join(unknown_buf))
                unknown_buf.clear()
            parts.append(matched)
            pos += len(matched)
        else:
            unknown_buf.append(token[pos])
            pos += 1
    if unknown_buf:
        parts.append("".join(unknown_buf))
    return parts


def _expand_query_terms(query: str) -> list[list[str]]:
    """Return list of token OR-groups for FTS5 query expansion (supports unspaced Chinese compounds)."""
    raw_tokens = _TOKEN_RE.findall(query.strip())
    groups: list[list[str]] = []
    for tok in raw_tokens:
        if not _HAS_ALNUM_OR_CJK_RE.search(tok):
            continue
        lower = tok.lower()
        if lower in BILINGUAL_SYNONYMS:
            groups.append(list(BILINGUAL_SYNONYMS[lower]))
        elif any("\u4e00" <= ch <= "\u9fff" for ch in tok):
            for sub in _split_zh_compound(tok):
                if sub in BILINGUAL_SYNONYMS:
                    groups.append(list(BILINGUAL_SYNONYMS[sub]))
                elif _HAS_ALNUM_OR_CJK_RE.search(sub):
                    groups.append([sub])
        else:
            groups.append([tok])
    return groups


def _quote_fts_term(term: str) -> str:
    escaped = term.replace('"', '""')
    return f'"{escaped}"*'


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class BrowserIndexStore:
    """Fast local SQLite FTS5 index of Ableton Live 12 browser items."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout=5000")
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uri TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    name_lower TEXT NOT NULL,
                    category TEXT NOT NULL,
                    path TEXT NOT NULL,
                    depth INTEGER NOT NULL DEFAULT 1,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_items_category ON items(category);
                CREATE INDEX IF NOT EXISTS idx_items_name_lower ON items(name_lower);

                CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
                    name,
                    path,
                    category,
                    content='items',
                    content_rowid='id',
                    tokenize='unicode61 remove_diacritics 2'
                );

                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def clear_categories(self, categories: list[str] | None = None) -> None:
        with self._connect() as conn:
            if categories:
                placeholders = ",".join("?" for _ in categories)
                conn.execute(f"DELETE FROM items WHERE category IN ({placeholders})", categories)
            else:
                conn.execute("DELETE FROM items")
            self._rebuild_fts_locked(conn)

    def _rebuild_fts_locked(self, conn: sqlite3.Connection) -> None:
        conn.execute("INSERT INTO items_fts(items_fts) VALUES('rebuild')")

    def rebuild_fts(self) -> None:
        with self._connect() as conn:
            self._rebuild_fts_locked(conn)

    def replace_categories(
        self,
        categories: list[str] | None,
        items: list[dict[str, Any]],
    ) -> int:
        """Atomically clear `categories`, upsert `items`, and rebuild FTS5 in one SQLite transaction."""
        now = time.time()
        rows = []
        for item in items:
            uri = str(item["uri"])
            name = str(item["name"])
            category = str(item.get("category", "unknown"))
            path = str(item.get("path", name))
            depth = path.count("/") + 1
            rows.append((uri, name, name.lower(), category, path, depth, now))

        with self._connect() as conn:
            if categories:
                placeholders = ",".join("?" for _ in categories)
                conn.execute(f"DELETE FROM items WHERE category IN ({placeholders})", categories)
            else:
                conn.execute("DELETE FROM items")
            if rows:
                conn.executemany(
                    """
                    INSERT INTO items (uri, name, name_lower, category, path, depth, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(uri) DO UPDATE SET
                        name=excluded.name,
                        name_lower=excluded.name_lower,
                        category=excluded.category,
                        path=excluded.path,
                        depth=excluded.depth,
                        updated_at=excluded.updated_at
                    """,
                    rows,
                )
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('last_sync_ts', ?)",
                (str(now),),
            )
            self._rebuild_fts_locked(conn)
        return len(rows)

    def upsert_items(self, items: list[dict[str, Any]], *, rebuild_fts: bool = True) -> int:
        if not items:
            return 0
        now = time.time()
        rows = []
        for item in items:
            uri = str(item["uri"])
            name = str(item["name"])
            category = str(item.get("category", "unknown"))
            path = str(item.get("path", name))
            depth = path.count("/") + 1
            rows.append((uri, name, name.lower(), category, path, depth, now))

        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO items (uri, name, name_lower, category, path, depth, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(uri) DO UPDATE SET
                    name=excluded.name,
                    name_lower=excluded.name_lower,
                    category=excluded.category,
                    path=excluded.path,
                    depth=excluded.depth,
                    updated_at=excluded.updated_at
                """,
                rows,
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('last_sync_ts', ?)",
                (str(now),),
            )
            if rebuild_fts:
                self._rebuild_fts_locked(conn)
        return len(rows)

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
            by_cat = {
                row["category"]: row["cnt"]
                for row in conn.execute(
                    "SELECT category, COUNT(*) AS cnt FROM items GROUP BY category ORDER BY cnt DESC"
                ).fetchall()
            }
            ts_row = conn.execute("SELECT value FROM meta WHERE key='last_sync_ts'").fetchone()
            return {
                "total_items": int(total),
                "by_category": by_cat,
                "last_sync_ts": float(ts_row["value"]) if ts_row else None,
                "db_path": str(self.db_path),
            }

    def get_item_by_uri(self, uri: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT uri, name, category, path, depth FROM items WHERE uri = ? LIMIT 1",
                (str(uri),),
            ).fetchone()
            return dict(row) if row else None

    def find_exact_device_uri(self, name: str, category: str | None = None) -> str | None:
        """Find best exact match (preferring shallow native devices and .adg/.adv presets)."""
        target = name.strip().lower()
        if not target:
            return None
        target_adg = f"{target}.adg"
        target_adv = f"{target}.adv"
        with self._connect() as conn:
            params: list[Any] = [target, target_adg, target_adv]
            cat_clause = ""
            if category:
                cat_clause = " AND category = ?"
                params.append(category)
            row = conn.execute(
                f"""
                SELECT uri FROM items
                WHERE (name_lower = ? OR name_lower = ? OR name_lower = ?){cat_clause}
                ORDER BY depth ASC, LENGTH(path) ASC
                LIMIT 1
                """,
                params,
            ).fetchone()
            if row:
                return str(row["uri"])

            # Fallback prefix/contains match ordered by shallowest path (wildcards escaped)
            escaped_target = _escape_like(target)
            params2: list[Any] = [f"%{escaped_target}%"]
            cat_clause2 = ""
            if category:
                cat_clause2 = " AND category = ?"
                params2.append(category)
            row2 = conn.execute(
                f"""
                SELECT uri FROM items
                WHERE name_lower LIKE ? ESCAPE '\\'{cat_clause2}
                ORDER BY depth ASC, LENGTH(name) ASC
                LIMIT 1
                """,
                params2,
            ).fetchone()
            return str(row2["uri"]) if row2 else None

    def search(
        self,
        query: str,
        *,
        category: str | None = None,
        limit: int = 15,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(100, int(limit)))
        cleaned = query.strip()
        if not cleaned:
            return []

        groups = _expand_query_terms(cleaned)
        if not groups:
            return []

        fts_expr = " AND ".join(
            "(" + " OR ".join(_quote_fts_term(t) for t in grp) + ")" for grp in groups
        )
        lower_q = cleaned.lower()

        with self._connect() as conn:
            escaped_q = _escape_like(lower_q)
            params: list[Any] = [fts_expr]
            cat_clause = ""
            if category:
                cat_clause = " AND i.category = ?"
                params.append(category)
            params.extend([lower_q, f"{escaped_q}%", limit])

            try:
                rows = conn.execute(
                    f"""
                    SELECT i.uri, i.name, i.category, i.path, i.depth, bm25(items_fts) AS rank
                    FROM items_fts
                    JOIN items i ON i.id = items_fts.rowid
                    WHERE items_fts MATCH ?{cat_clause}
                    ORDER BY
                        CASE WHEN i.name_lower = ? THEN 0
                             WHEN i.name_lower LIKE ? ESCAPE '\\' THEN 1
                             ELSE 2 END ASC,
                        i.depth ASC,
                        rank ASC
                    LIMIT ?
                    """,
                    params,
                ).fetchall()

                if not rows and len(groups) > 1:
                    # Relax AND -> OR if combined query had zero hits
                    or_expr = " OR ".join(
                        _quote_fts_term(t) for grp in groups for t in grp
                    )
                    params_or: list[Any] = [or_expr]
                    if category:
                        params_or.append(category)
                    params_or.append(limit)
                    rows = conn.execute(
                        f"""
                        SELECT i.uri, i.name, i.category, i.path, i.depth, bm25(items_fts) AS rank
                        FROM items_fts
                        JOIN items i ON i.id = items_fts.rowid
                        WHERE items_fts MATCH ?{cat_clause}
                        ORDER BY rank ASC, i.depth ASC
                        LIMIT ?
                        """,
                        params_or,
                    ).fetchall()
            except sqlite3.OperationalError:
                like_params: list[Any] = [f"%{escaped_q}%", f"%{escaped_q}%"]
                like_cat = ""
                if category:
                    like_cat = " AND category = ?"
                    like_params.append(category)
                like_params.append(limit)
                rows = conn.execute(
                    f"""
                    SELECT uri, name, category, path, depth
                    FROM items
                    WHERE (name_lower LIKE ? ESCAPE '\\' OR LOWER(path) LIKE ? ESCAPE '\\'){like_cat}
                    ORDER BY depth ASC, LENGTH(name) ASC
                    LIMIT ?
                    """,
                    like_params,
                ).fetchall()

            return [
                {
                    "uri": r["uri"],
                    "name": r["name"],
                    "category": r["category"],
                    "path": r["path"],
                }
                for r in rows
            ]
