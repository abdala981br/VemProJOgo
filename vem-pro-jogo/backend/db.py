"""Camada de acesso a dados para o sistema Vem pro Jogo (UNESP).

Suporta PostgreSQL nativo (quando DATABASE_URL está configurado e psycopg/psycopg2
está instalado) e espelho físico em SQLite 3 (padrão local imediato), mantendo o
mesmo modelo lógico de 7 tabelas, chaves estrangeiras em CASCADE e regras.
"""

from __future__ import annotations

import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from backend.auth import (
    PRESET_ACCOUNTS,
    SENHA_PADRAO,
    hash_password,
    prioridade_por_vinculo,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
SQLITE_INIT_PATH = ROOT_DIR / "database" / "sqlite" / "init.sql"
POSTGRES_DIR = ROOT_DIR / "database" / "postgres"
DEFAULT_DB_PATH = ROOT_DIR / "data" / "vem_pro_jogo.db"


class DatabaseError(Exception):
    """Erro de integridade ou regra de negócio proveniente do banco."""


class ValidationError(Exception):
    """Erro de validação de entrada ou regra de domínio."""

    def __init__(self, message: str, status_code: int = 400, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details or {}


def _load_pg_driver() -> tuple[str, Any] | tuple[None, None]:
    try:
        import psycopg  # type: ignore
        from psycopg.rows import dict_row  # type: ignore

        return "psycopg", (psycopg, dict_row)
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
        import psycopg2.extras  # type: ignore

        return "psycopg2", (psycopg2, psycopg2.extras)
    except ImportError:
        return None, None


class DBConfig:
    """Configuração de conexão selecionada para a execução atual."""

    def __init__(self, db_path: str | Path | None = None, database_url: str | None = None):
        self.database_url = database_url if database_url is not None else os.environ.get("DATABASE_URL")
        self.db_path = Path(
            db_path or os.environ.get("VEM_PRO_JOGO_DB") or DEFAULT_DB_PATH
        )

        if self.database_url:
            driver_name, driver_mod = _load_pg_driver()
            if not driver_name:
                raise RuntimeError(
                    "DATABASE_URL definido, mas nenhum driver PostgreSQL (psycopg ou psycopg2) está instalado."
                )
            self.engine = "postgresql"
            self.driver_name = driver_name
            self.driver_mod = driver_mod
        else:
            self.engine = "sqlite"
            self.driver_name = "sqlite3"
            self.driver_mod = sqlite3


def _adapt_sql(sql: str, engine: str) -> str:
    if engine == "postgresql":
        return sql.replace("?", "%s")
    return sql


def _row_to_dict(row: Any) -> dict[str, Any]:
    if row is None:
        return {}
    if isinstance(row, dict):
        return dict(row)
    return {k: row[k] for k in row.keys()}


class DBAdapter:
    """Adaptador unificado de execução SQL para PostgreSQL e SQLite."""

    def __init__(self, config: DBConfig):
        self.config = config
        self.engine = config.engine

    def ensure_initialized(self) -> None:
        if self.engine == "postgresql":
            self.ensure_auth_schema()
            self.ensure_auth_seed()
            return
        self.config.db_path.parent.mkdir(parents=True, exist_ok=True)
        needs_init = not self.config.db_path.exists()
        if not needs_init:
            with self.connection() as conn:
                rows = self.fetchall(
                    conn,
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='reserva'",
                )
                needs_init = len(rows) == 0
        if needs_init:
            sql_script = SQLITE_INIT_PATH.read_text(encoding="utf-8")
            conn = sqlite3.connect(self.config.db_path)
            try:
                conn.executescript(sql_script)
                conn.commit()
            finally:
                conn.close()
        self.ensure_auth_schema()
        self.ensure_auth_seed()

    def ensure_auth_schema(self) -> None:
        """Cria as tabelas de credenciais e sessões (migração leve/incremental)."""
        if self.engine == "postgresql":
            ddl = [
                """
                CREATE TABLE IF NOT EXISTS usuario_credencial (
                    id_usuario        INTEGER PRIMARY KEY
                                      REFERENCES usuario(id_usuario) ON DELETE CASCADE ON UPDATE CASCADE,
                    login             VARCHAR(40) NOT NULL UNIQUE,
                    senha_hash        TEXT NOT NULL,
                    perfil            VARCHAR(20) NOT NULL DEFAULT 'usuario'
                                      CHECK (perfil IN ('admin', 'usuario')),
                    prioridade_padrao VARCHAR(2) NOT NULL DEFAULT 'P3'
                                      CHECK (prioridade_padrao IN ('P1', 'P2', 'P3')),
                    ativo             BOOLEAN NOT NULL DEFAULT TRUE,
                    criado_em         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS sessao (
                    token      TEXT PRIMARY KEY,
                    id_usuario INTEGER NOT NULL
                               REFERENCES usuario(id_usuario) ON DELETE CASCADE ON UPDATE CASCADE,
                    criado_em  TIMESTAMP NOT NULL,
                    expira_em  TIMESTAMP NOT NULL
                )
                """,
                "CREATE INDEX IF NOT EXISTS idx_sessao_usuario ON sessao (id_usuario)",
                "CREATE INDEX IF NOT EXISTS idx_sessao_expira  ON sessao (expira_em)",
            ]
        else:
            ddl = [
                """
                CREATE TABLE IF NOT EXISTS usuario_credencial (
                    id_usuario        INTEGER PRIMARY KEY
                                      REFERENCES usuario(id_usuario) ON DELETE CASCADE ON UPDATE CASCADE,
                    login             TEXT NOT NULL UNIQUE,
                    senha_hash        TEXT NOT NULL,
                    perfil            TEXT NOT NULL DEFAULT 'usuario'
                                      CHECK (perfil IN ('admin', 'usuario')),
                    prioridade_padrao TEXT NOT NULL DEFAULT 'P3'
                                      CHECK (prioridade_padrao IN ('P1', 'P2', 'P3')),
                    ativo             INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
                    criado_em         TEXT NOT NULL DEFAULT ''
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS sessao (
                    token      TEXT PRIMARY KEY,
                    id_usuario INTEGER NOT NULL
                               REFERENCES usuario(id_usuario) ON DELETE CASCADE ON UPDATE CASCADE,
                    criado_em  TEXT NOT NULL,
                    expira_em  TEXT NOT NULL
                )
                """,
                "CREATE INDEX IF NOT EXISTS idx_sessao_usuario ON sessao (id_usuario)",
                "CREATE INDEX IF NOT EXISTS idx_sessao_expira  ON sessao (expira_em)",
            ]
        with self.connection() as conn:
            for statement in ddl:
                self.execute(conn, statement)

    def _login_unico(self, conn: Any, base: str, id_usuario: int) -> str:
        import re as _re

        candidate = _re.sub(r"[^a-z0-9._-]+", "", (base or "usuario").lower()) or "usuario"
        candidate = candidate[:40]
        attempt = candidate
        suffix = 1
        while True:
            row = self.fetchone(
                conn,
                "SELECT id_usuario FROM usuario_credencial WHERE lower(login) = ?",
                (attempt,),
            )
            if not row or int(row["id_usuario"]) == int(id_usuario):
                return attempt
            suffix += 1
            attempt = f"{candidate}{suffix}"

    def ensure_auth_seed(self) -> None:
        """Garante login para todas as contas, incluindo as presetadas da demonstração."""
        with self.connection() as conn:
            for preset in PRESET_ACCOUNTS:
                user = self.fetchone(
                    conn,
                    "SELECT id_usuario FROM usuario WHERE lower(email) = ?",
                    (preset["email"].lower(),),
                )
                if not user:
                    continue
                id_usuario = int(user["id_usuario"])
                existing = self.fetchone(
                    conn,
                    "SELECT id_usuario FROM usuario_credencial WHERE id_usuario = ?",
                    (id_usuario,),
                )
                if existing:
                    continue
                login = self._login_unico(conn, preset["login"], id_usuario)
                self.db_insert_credencial(
                    conn,
                    id_usuario,
                    login,
                    preset["senha"],
                    preset["perfil"],
                    preset["prioridade_padrao"],
                )

            # Usuários criados antes da camada de autenticação (ou direto no SQL)
            # recebem um acesso padrão para não ficarem bloqueados.
            sem_credencial = self.fetchall(
                conn,
                """
                SELECT u.id_usuario, u.email, u.tipo_vinculo
                  FROM usuario u
                  LEFT JOIN usuario_credencial c ON c.id_usuario = u.id_usuario
                 WHERE c.id_usuario IS NULL
                 ORDER BY u.id_usuario
                """,
            )
            for row in sem_credencial:
                id_usuario = int(row["id_usuario"])
                base_login = (row["email"] or "").split("@")[0] or f"usuario{id_usuario}"
                login = self._login_unico(conn, base_login, id_usuario)
                self.db_insert_credencial(
                    conn,
                    id_usuario,
                    login,
                    SENHA_PADRAO,
                    "usuario",
                    prioridade_por_vinculo(row["tipo_vinculo"]),
                )

    def db_insert_credencial(
        self,
        conn: Any,
        id_usuario: int,
        login: str,
        senha: str,
        perfil: str,
        prioridade_padrao: str,
        ativo: bool = True,
    ) -> None:
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        ativo_db: Any = bool(ativo) if self.engine == "postgresql" else (1 if ativo else 0)
        self.execute(
            conn,
            """
            INSERT INTO usuario_credencial
                (id_usuario, login, senha_hash, perfil, prioridade_padrao, ativo, criado_em)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(id_usuario),
                login,
                hash_password(senha),
                perfil,
                prioridade_padrao,
                ativo_db,
                now,
            ),
        )

    def reset_demo_database(self) -> None:
        """Recria o banco SQLite com o povoamento inicial padrão."""
        if self.engine != "sqlite":
            raise ValidationError(
                "Reinicialização automática disponível apenas no modo SQLite local.",
                status_code=400,
            )
        sql_script = SQLITE_INIT_PATH.read_text(encoding="utf-8")
        self.config.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.config.db_path)
        try:
            conn.executescript(sql_script)
            conn.commit()
        finally:
            conn.close()
        self.ensure_auth_schema()
        self.ensure_auth_seed()

    @contextmanager
    def connection(self) -> Iterator[Any]:
        if self.engine == "postgresql":
            mod, extra = self.config.driver_mod
            if self.config.driver_name == "psycopg":
                conn = mod.connect(self.config.database_url, row_factory=extra)
            else:
                conn = mod.connect(self.config.database_url)
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        else:
            conn = sqlite3.connect(self.config.db_path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def fetchall(self, conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        query = _adapt_sql(sql, self.engine)
        if self.engine == "postgresql" and self.config.driver_name == "psycopg2":
            _, extras = self.config.driver_mod
            with conn.cursor(cursor_factory=extras.RealDictCursor) as cur:
                cur.execute(query, params)
                return [dict(r) for r in cur.fetchall()]
        cur = conn.execute(query, params) if self.engine == "sqlite" else conn.cursor()
        if self.engine == "postgresql":
            cur.execute(query, params)
            rows = cur.fetchall()
            cur.close()
            return [_row_to_dict(r) for r in rows]
        return [_row_to_dict(r) for r in cur.fetchall()]

    def fetchone(self, conn: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        rows = self.fetchall(conn, sql, params)
        return rows[0] if rows else None

    def execute(self, conn: Any, sql: str, params: tuple[Any, ...] = ()) -> int:
        query = _adapt_sql(sql, self.engine)
        if self.engine == "sqlite":
            cur = conn.execute(query, params)
            return cur.rowcount
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.rowcount

    def insert_returning_id(
        self, conn: Any, sql: str, params: tuple[Any, ...], pk_column: str
    ) -> int:
        if self.engine == "postgresql":
            query = _adapt_sql(f"{sql} RETURNING {pk_column}", self.engine)
            with conn.cursor() as cur:
                cur.execute(query, params)
                row = cur.fetchone()
                if isinstance(row, dict):
                    return int(row[pk_column])
                return int(row[0])
        cur = conn.execute(sql, params)
        return int(cur.lastrowid)

    def execute_readonly_select(self, sql: str, limit: int = 200) -> dict[str, Any]:
        """Executa consulta SELECT/WITH somente leitura para demonstração em laboratório."""
        cleaned = sql.strip()
        # Remove comentários iniciais de linha (-- ...) para validar o verbo SQL
        lines = [
            ln for ln in cleaned.splitlines()
            if not ln.strip().startswith("--")
        ]
        stripped_no_comments = "\n".join(lines).strip()
        if not stripped_no_comments:
            raise ValidationError("Informe uma consulta SQL SELECT válida.")

        if stripped_no_comments.endswith(";"):
            stripped_no_comments = stripped_no_comments[:-1].strip()
        if ";" in stripped_no_comments:
            raise ValidationError("Execute apenas uma instrução SQL por vez no explorador.")

        if not re.match(r"^(SELECT|WITH)\b", stripped_no_comments, re.IGNORECASE):
            raise ValidationError("O explorador interativo aceita apenas consultas SELECT ou WITH (somente leitura).")

        if self.engine == "sqlite":
            uri = f"file:{self.config.db_path}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA query_only = ON;")
                cur = conn.execute(stripped_no_comments)
                columns = [desc[0] for desc in (cur.description or [])]
                rows_raw = cur.fetchmany(limit + 1)
                truncated = len(rows_raw) > limit
                rows = [_row_to_dict(r) for r in rows_raw[:limit]]
                return {
                    "columns": columns,
                    "rows": rows,
                    "row_count": len(rows),
                    "truncated": truncated,
                }
            except sqlite3.Error as exc:
                raise ValidationError(f"Erro SQL: {exc}") from exc
            finally:
                conn.close()

        # PostgreSQL read-only transaction
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY;")
                cur.execute(stripped_no_comments)
                columns = [desc[0] for desc in (cur.description or [])]
                rows_raw = cur.fetchmany(limit + 1)
                truncated = len(rows_raw) > limit
                rows = [_row_to_dict(r) for r in rows_raw[:limit]]
                return {
                    "columns": columns,
                    "rows": rows,
                    "row_count": len(rows),
                    "truncated": truncated,
                }
