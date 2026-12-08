"""Phase 4+: Local SQLite persistence for multi-user Vocal Profiles & per-song settings."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scaletoyou.config import DEFAULT_CACHE_ROOT

DEFAULT_SETTINGS: dict[str, Any] = {
    "delta_s": 0.0,
    "tuning_id": "standard_e",
    "chords_csv": "",
    "loop_a": None,
    "loop_b": None,
    "tempo": 1.0,
    "rms_gate_db": -45.0,
}


class SettingsStore:
    """Lightweight SQLite store for Vocal Profiles and per-(profile, song) practice settings."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (DEFAULT_CACHE_ROOT / "scaletoyou.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS song_settings (
                    song_hash TEXT PRIMARY KEY,
                    delta_s REAL NOT NULL DEFAULT 0.0,
                    tuning_id TEXT NOT NULL DEFAULT 'standard_e',
                    chords_csv TEXT NOT NULL DEFAULT '',
                    loop_a REAL,
                    loop_b REAL,
                    tempo REAL NOT NULL DEFAULT 1.0,
                    rms_gate_db REAL NOT NULL DEFAULT -45.0,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vocal_profiles (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    median_midi REAL NOT NULL,
                    p10_midi REAL NOT NULL,
                    p90_midi REAL NOT NULL,
                    low_midi REAL NOT NULL,
                    high_midi REAL NOT NULL,
                    preferred_tuning_id TEXT NOT NULL DEFAULT 'standard_e',
                    is_active INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS profile_song_overrides (
                    profile_id TEXT NOT NULL,
                    song_hash TEXT NOT NULL,
                    delta_s REAL NOT NULL,
                    tuning_id TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (profile_id, song_hash)
                )
                """
            )

    # ---- Per-song settings ----
    def get(self, song_hash: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM song_settings WHERE song_hash = ?",
                (song_hash,),
            ).fetchone()
        if row is None:
            return {"song_hash": song_hash, **DEFAULT_SETTINGS, "updated_at": None}
        return dict(row)

    def upsert(self, song_hash: str, updates: dict[str, Any]) -> dict[str, Any]:
        current = self.get(song_hash)
        merged = {
            "delta_s": float(updates.get("delta_s", current["delta_s"])),
            "tuning_id": str(updates.get("tuning_id", current["tuning_id"])),
            "chords_csv": str(updates.get("chords_csv", current["chords_csv"])),
            "loop_a": updates["loop_a"] if "loop_a" in updates else current["loop_a"],
            "loop_b": updates["loop_b"] if "loop_b" in updates else current["loop_b"],
            "tempo": float(updates.get("tempo", current["tempo"])),
            "rms_gate_db": float(updates.get("rms_gate_db", current["rms_gate_db"])),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO song_settings (
                    song_hash, delta_s, tuning_id, chords_csv,
                    loop_a, loop_b, tempo, rms_gate_db, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(song_hash) DO UPDATE SET
                    delta_s = excluded.delta_s,
                    tuning_id = excluded.tuning_id,
                    chords_csv = excluded.chords_csv,
                    loop_a = excluded.loop_a,
                    loop_b = excluded.loop_b,
                    tempo = excluded.tempo,
                    rms_gate_db = excluded.rms_gate_db,
                    updated_at = excluded.updated_at
                """,
                (
                    song_hash,
                    merged["delta_s"],
                    merged["tuning_id"],
                    merged["chords_csv"],
                    merged["loop_a"],
                    merged["loop_b"],
                    merged["tempo"],
                    merged["rms_gate_db"],
                    merged["updated_at"],
                ),
            )
        return {"song_hash": song_hash, **merged}

    # ---- Multi-user Vocal Range Profiles ----
    def list_profiles(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM vocal_profiles ORDER BY created_at ASC"
            ).fetchall()
        return [
            {**dict(r), "is_active": bool(r["is_active"])}
            for r in rows
        ]

    def get_profile(self, profile_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM vocal_profiles WHERE id = ?",
                (profile_id,),
            ).fetchone()
        if row is None:
            return None
        return {**dict(row), "is_active": bool(row["is_active"])}

    def get_active_profile(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM vocal_profiles WHERE is_active = 1 LIMIT 1"
            ).fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT * FROM vocal_profiles ORDER BY created_at ASC LIMIT 1"
                ).fetchone()
        if row is None:
            return None
        return {**dict(row), "is_active": bool(row["is_active"])}

    def create_profile(
        self,
        *,
        name: str,
        median_midi: float,
        p10_midi: float,
        p90_midi: float,
        low_midi: float | None = None,
        high_midi: float | None = None,
        preferred_tuning_id: str = "standard_e",
        set_active: bool = True,
    ) -> dict[str, Any]:
        profile_id = uuid.uuid4().hex[:10]
        now = datetime.now(timezone.utc).isoformat()
        low = float(low_midi) if low_midi is not None else float(p10_midi) - 2.0
        high = float(high_midi) if high_midi is not None else float(p90_midi) + 2.0

        with self._connect() as conn:
            if set_active:
                conn.execute("UPDATE vocal_profiles SET is_active = 0")
            conn.execute(
                """
                INSERT INTO vocal_profiles (
                    id, name, median_midi, p10_midi, p90_midi,
                    low_midi, high_midi, preferred_tuning_id,
                    is_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profile_id,
                    name.strip() or "Singer",
                    round(float(median_midi), 3),
                    round(float(p10_midi), 3),
                    round(float(p90_midi), 3),
                    round(low, 3),
                    round(high, 3),
                    preferred_tuning_id,
                    1 if set_active else 0,
                    now,
                    now,
                ),
            )
        return self.get_profile(profile_id)  # type: ignore[return-value]

    def update_profile(self, profile_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_profile(profile_id)
        if existing is None:
            return None
        now = datetime.now(timezone.utc).isoformat()
        merged = {
            "name": str(updates.get("name", existing["name"])).strip() or existing["name"],
            "median_midi": round(float(updates.get("median_midi", existing["median_midi"])), 3),
            "p10_midi": round(float(updates.get("p10_midi", existing["p10_midi"])), 3),
            "p90_midi": round(float(updates.get("p90_midi", existing["p90_midi"])), 3),
            "low_midi": round(float(updates.get("low_midi", existing["low_midi"])), 3),
            "high_midi": round(float(updates.get("high_midi", existing["high_midi"])), 3),
            "preferred_tuning_id": str(
                updates.get("preferred_tuning_id", existing["preferred_tuning_id"])
            ),
            "updated_at": now,
        }
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE vocal_profiles SET
                    name = ?, median_midi = ?, p10_midi = ?, p90_midi = ?,
                    low_midi = ?, high_midi = ?, preferred_tuning_id = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    merged["name"],
                    merged["median_midi"],
                    merged["p10_midi"],
                    merged["p90_midi"],
                    merged["low_midi"],
                    merged["high_midi"],
                    merged["preferred_tuning_id"],
                    merged["updated_at"],
                    profile_id,
                ),
            )
        return self.get_profile(profile_id)

    def set_active_profile(self, profile_id: str) -> dict[str, Any] | None:
        if self.get_profile(profile_id) is None:
            return None
        with self._connect() as conn:
            conn.execute("UPDATE vocal_profiles SET is_active = 0")
            conn.execute(
                "UPDATE vocal_profiles SET is_active = 1 WHERE id = ?",
                (profile_id,),
            )
        return self.get_profile(profile_id)

    def delete_profile(self, profile_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM vocal_profiles WHERE id = ?", (profile_id,))
            conn.execute(
                "DELETE FROM profile_song_overrides WHERE profile_id = ?",
                (profile_id,),
            )
            deleted = cur.rowcount > 0
            if deleted:
                # Ensure another profile becomes active if any remain
                active = conn.execute(
                    "SELECT id FROM vocal_profiles WHERE is_active = 1 LIMIT 1"
                ).fetchone()
                if active is None:
                    first = conn.execute(
                        "SELECT id FROM vocal_profiles ORDER BY created_at ASC LIMIT 1"
                    ).fetchone()
                    if first is not None:
                        conn.execute(
                            "UPDATE vocal_profiles SET is_active = 1 WHERE id = ?",
                            (first["id"],),
                        )
        return deleted

    def get_profile_song_override(
        self, profile_id: str, song_hash: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM profile_song_overrides WHERE profile_id = ? AND song_hash = ?",
                (profile_id, song_hash),
            ).fetchone()
        return dict(row) if row is not None else None

    def set_profile_song_override(
        self,
        profile_id: str,
        song_hash: str,
        delta_s: float,
        tuning_id: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO profile_song_overrides (profile_id, song_hash, delta_s, tuning_id, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(profile_id, song_hash) DO UPDATE SET
                    delta_s = excluded.delta_s,
                    tuning_id = COALESCE(excluded.tuning_id, profile_song_overrides.tuning_id),
                    updated_at = excluded.updated_at
                """,
                (profile_id, song_hash, float(delta_s), tuning_id, now),
            )
        return self.get_profile_song_override(profile_id, song_hash)  # type: ignore[return-value]
