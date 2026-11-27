from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from backend.database.migrations import apply_migration
from backend.domain.models import BotConfig


SCHEMA = """
CREATE TABLE IF NOT EXISTS bots (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    qq TEXT NOT NULL UNIQUE,
    port INTEGER NOT NULL UNIQUE,
    framework TEXT NOT NULL DEFAULT 'nonebot',
    napcat_port INTEGER NOT NULL DEFAULT 6099,
    script TEXT NOT NULL,
    password_secret TEXT NOT NULL DEFAULT '',
    groups INTEGER NOT NULL DEFAULT 0,
    plugins INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class BotRepository:
    """SQLite repository with a one-time migration from the old bots.json file."""

    def __init__(self, database_file: Path, legacy_file: Path) -> None:
        self.database_file = database_file
        self.legacy_file = legacy_file
        self.database_file.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()
        self._migrate_legacy_json()
        self._repair_relocated_scripts()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_file)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            apply_migration(connection, self.database_file, "0001-bot-schema-v1", self._migrate_schema)
            connection.commit()
            apply_migration(connection, self.database_file, "0003-shared-fllbot-port", self._migrate_shared_port)

    @staticmethod
    def _migrate_schema(connection: sqlite3.Connection) -> None:
        connection.executescript(SCHEMA)
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(bots)").fetchall()}
        if "password_secret" not in columns:
            connection.execute("ALTER TABLE bots ADD COLUMN password_secret TEXT NOT NULL DEFAULT ''")
        if "napcat_port" not in columns:
            connection.execute("ALTER TABLE bots ADD COLUMN napcat_port INTEGER NOT NULL DEFAULT 6099")
        if "framework" not in columns:
            connection.execute("ALTER TABLE bots ADD COLUMN framework TEXT NOT NULL DEFAULT 'nonebot'")
        rows = connection.execute("SELECT id, napcat_port FROM bots ORDER BY created_at, id").fetchall()
        used: set[int] = set()
        next_port = 6099
        for row in rows:
            port = int(row["napcat_port"] or 0)
            if port < 1024 or port in used:
                while next_port in used:
                    next_port += 1
                port = next_port
                connection.execute("UPDATE bots SET napcat_port = ? WHERE id = ?", (port, row["id"]))
            used.add(port)
            next_port = max(next_port, port + 1)

    @staticmethod
    def _migrate_shared_port(connection: sqlite3.Connection) -> None:
        # Keep table replacement and the migration ledger in one transaction.
        connection.execute("BEGIN IMMEDIATE")
        # Rebuild the old inline UNIQUE constraint, preserving every account field.
        connection.execute(SCHEMA.replace("IF NOT EXISTS bots", "bots_shared").replace("port INTEGER NOT NULL UNIQUE", "port INTEGER NOT NULL"))
        columns = "id, name, qq, port, framework, napcat_port, script, password_secret, groups, plugins, created_at"
        connection.execute(f"INSERT INTO bots_shared ({columns}) SELECT {columns} FROM bots")
        connection.execute("DROP TABLE bots")
        connection.execute("ALTER TABLE bots_shared RENAME TO bots")
        for event in ("INSERT", "UPDATE OF port, framework"):
            name = "bots_port_" + ("insert" if event == "INSERT" else "update")
            connection.execute(f"""CREATE TRIGGER {name} BEFORE {event} ON bots
                WHEN EXISTS (SELECT 1 FROM bots WHERE id != NEW.id AND port = NEW.port
                    AND (framework != 'fllbot' OR NEW.framework != 'fllbot'))
                BEGIN SELECT RAISE(ABORT, 'OneBot port conflicts with another framework'); END""")

    def _migrate_legacy_json(self) -> None:
        with self._connection() as connection:
            has_rows = connection.execute("SELECT 1 FROM bots LIMIT 1").fetchone() is not None
            if has_rows or not self.legacy_file.exists():
                return
            try:
                raw = json.loads(self.legacy_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return
            if not isinstance(raw, dict):
                return
            for bot_id, config in raw.items():
                if not isinstance(config, dict):
                    continue
                try:
                    connection.execute(
                        "INSERT OR IGNORE INTO bots (id, name, qq, port, framework, napcat_port, script, password_secret, groups, plugins) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (bot_id, config["name"], str(config["qq"]), int(config["port"]), str(config.get("framework", "nonebot")), int(config.get("napcat_port", 6099)), config.get("script", ""), config.get("password_secret", ""), int(config.get("groups", 0)), int(config.get("plugins", 0))),
                    )
                except (KeyError, TypeError, ValueError, sqlite3.IntegrityError):
                    continue

    def _repair_relocated_scripts(self) -> None:
        """Point managed scripts at the current project's scripts directory.

        Bot records historically stored absolute paths.  A moved project can
        leave the old directory in place, so checking only ``exists()`` is not
        enough: prefer the same generated script under the current data root
        whenever it is available.
        """
        scripts_dir = self.legacy_file.parent / "scripts"
        if not scripts_dir.is_dir():
            return

        with self._connection() as connection:
            rows = connection.execute("SELECT id, script FROM bots").fetchall()
            for row in rows:
                configured = Path(str(row["script"] or "")).expanduser()
                if not configured.name:
                    continue
                relocated = scripts_dir / configured.name
                if not relocated.is_file():
                    continue
                try:
                    unchanged = configured.resolve() == relocated.resolve()
                except OSError:
                    unchanged = str(configured) == str(relocated)
                if not unchanged:
                    connection.execute(
                        "UPDATE bots SET script = ? WHERE id = ?",
                        (str(relocated.resolve()), row["id"]),
                    )

    def list(self) -> list[BotConfig]:
        with self._connection() as connection:
            rows = connection.execute("SELECT * FROM bots ORDER BY created_at, id").fetchall()
        return [BotConfig.from_row(row) for row in rows]

    def get(self, bot_id: str) -> BotConfig | None:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM bots WHERE id = ?", (bot_id,)).fetchone()
        return BotConfig.from_row(row) if row else None

    def exists_port(self, port: int, exclude_bot_id: str | None = None, *, framework: str = "") -> bool:
        with self._connection() as connection:
            return connection.execute(
                "SELECT 1 FROM bots WHERE port = ? AND id != ? AND (? != 'fllbot' OR framework != 'fllbot')",
                (port, exclude_bot_id or "", framework),
            ).fetchone() is not None

    def exists_qq(self, qq: str) -> bool:
        with self._connection() as connection:
            return connection.execute("SELECT 1 FROM bots WHERE qq = ?", (qq,)).fetchone() is not None

    def exists_napcat_port(self, port: int, exclude_bot_id: str | None = None) -> bool:
        with self._connection() as connection:
            if exclude_bot_id:
                return connection.execute("SELECT 1 FROM bots WHERE napcat_port = ? AND id != ?", (port, exclude_bot_id)).fetchone() is not None
            return connection.execute("SELECT 1 FROM bots WHERE napcat_port = ?", (port,)).fetchone() is not None

    def create(self, bot: BotConfig) -> BotConfig:
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO bots (id, name, qq, port, framework, napcat_port, script, password_secret, groups, plugins) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (bot.id, bot.name, bot.qq, bot.port, bot.framework, bot.napcat_port, bot.script, bot.password_secret, bot.groups, bot.plugins),
            )
        return bot

    def update_password(self, bot_id: str, password_secret: str) -> None:
        with self._connection() as connection:
            connection.execute("UPDATE bots SET password_secret = ? WHERE id = ?", (password_secret, bot_id))

    def update_port(self, bot_id: str, port: int) -> None:
        with self._connection() as connection:
            connection.execute("UPDATE bots SET port = ? WHERE id = ?", (port, bot_id))

    def update_framework(self, bot_id: str, framework: str) -> None:
        with self._connection() as connection:
            connection.execute("UPDATE bots SET framework = ? WHERE id = ?", (framework, bot_id))

    def update_framework_port(self, bot_id: str, framework: str, port: int) -> None:
        with self._connection() as connection:
            connection.execute("UPDATE bots SET framework = ?, port = ? WHERE id = ?", (framework, port, bot_id))

    def update_napcat_port(self, bot_id: str, port: int) -> None:
        with self._connection() as connection:
            connection.execute("UPDATE bots SET napcat_port = ? WHERE id = ?", (port, bot_id))

    def delete(self, bot_id: str) -> None:
        with self._connection() as connection:
            connection.execute("DELETE FROM bots WHERE id = ?", (bot_id,))
