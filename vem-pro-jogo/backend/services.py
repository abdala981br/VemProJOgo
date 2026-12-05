"""Regras de negócio e serviços da aplicação Vem pro Jogo (UNESP)."""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from typing import Any

from backend.auth import (
    PRESET_ACCOUNTS,
    SENHA_PADRAO,
    SESSION_HOURS,
    hash_password,
    new_session_token,
    prioridade_por_vinculo,
    verify_password,
)
from backend.db import DBAdapter, POSTGRES_DIR, ValidationError

VALID_VINCULOS = ("aluno", "docente", "servidor")
VALID_PRIORIDADES = ("P1", "P2", "P3")
VALID_STATUS = ("confirmada", "pendente", "cancelada", "concluida")
VALID_ESTADOS_EQUIP = ("novo", "bom", "regular", "manutencao")
VALID_PERFIS = ("admin", "usuario")
LOGIN_RE = re.compile(r"^[a-z0-9._-]{3,40}$")

PRIORIDADE_LABELS = {
    "P1": "P1 • Alta (Aulas e Disciplinas)",
    "P2": "P2 • Média (Projetos de Extensão)",
    "P3": "P3 • Livre (Uso Recreativo)",
}

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def serialize_value(val: Any) -> Any:
    if isinstance(val, dt.datetime):
        return val.isoformat(sep=" ", timespec="seconds")
    if isinstance(val, dt.date):
        return val.isoformat()
    if isinstance(val, dt.time):
        return val.strftime("%H:%M")
    if isinstance(val, Decimal):
        return float(val)
    return val


def serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: serialize_value(v) for k, v in row.items()}


def normalize_time(raw: str, field_name: str) -> str:
    val = (raw or "").strip()
    m = TIME_RE.match(val)
    if not m:
        raise ValidationError(f"Horário inválido para '{field_name}'. Use o formato HH:MM.")
    return f"{m.group(1)}:{m.group(2)}"


def normalize_date(raw: str) -> str:
    val = (raw or "").strip()
    if not DATE_RE.match(val):
        raise ValidationError("Data inválida. Use o formato YYYY-MM-DD.")
    try:
        dt.date.fromisoformat(val)
    except ValueError as exc:
        raise ValidationError("Data inexistente no calendário.") from exc
    return val


def _to_bool(val: Any) -> bool:
    return bool(int(val)) if isinstance(val, (int, str)) and str(val).isdigit() else bool(val)


def _bool_db(val: bool, engine: str) -> Any:
    return bool(val) if engine == "postgresql" else (1 if val else 0)


class VemProJogoService:
    """Serviço principal encapsulando CRUD e regras do domínio."""

    def __init__(self, db: DBAdapter):
        self.db = db

    # ------------------------------------------------------------------
    # Autenticação / sessões / credenciais
    # ------------------------------------------------------------------
    @staticmethod
    def _agora() -> dt.datetime:
        return dt.datetime.now(dt.timezone.utc)

    @staticmethod
    def _session_payload(row: dict[str, Any]) -> dict[str, Any]:
        perfil = str(row.get("perfil") or "usuario")
        prioridade = str(row.get("prioridade_padrao") or "P3")
        return {
            "id_usuario": int(row["id_usuario"]),
            "nome": row["nome"],
            "email": row["email"],
            "matricula_ra": row["matricula_ra"],
            "tipo_vinculo": row["tipo_vinculo"],
            "login": row["login"],
            "perfil": perfil,
            "is_admin": perfil == "admin",
            "prioridade_padrao": prioridade,
            "prioridade_label": PRIORIDADE_LABELS.get(prioridade, prioridade),
            "ativo": _to_bool(row.get("ativo", 1)),
        }

    def _credencial_row(self, conn: Any, id_usuario: int) -> dict[str, Any] | None:
        return self.db.fetchone(
            conn,
            """
            SELECT c.*, u.nome, u.email, u.matricula_ra, u.tipo_vinculo
              FROM usuario_credencial c
              JOIN usuario u ON u.id_usuario = c.id_usuario
             WHERE c.id_usuario = ?
            """,
            (int(id_usuario),),
        )

    def list_preset_accounts(self) -> list[dict[str, Any]]:
        """Lista as contas de demonstração exibidas na tela de login."""
        result: list[dict[str, Any]] = []
        with self.db.connection() as conn:
            for preset in PRESET_ACCOUNTS:
                user = self.db.fetchone(
                    conn,
                    "SELECT nome FROM usuario WHERE lower(email) = ?",
                    (preset["email"].lower(),),
                )
                result.append(
                    {
                        "nome": user["nome"] if user else preset["login"].title(),
                        "email": preset["email"],
                        "login": preset["login"],
                        "senha": preset["senha"],
                        "perfil": preset["perfil"],
                        "prioridade_padrao": preset["prioridade_padrao"],
                        "descricao": preset["descricao"],
                    }
                )
        return result

    def authenticate(self, login: str, senha: str) -> dict[str, Any]:
        ident = (login or "").strip()
        if not ident or not senha:
            raise ValidationError("Informe login/e-mail e senha.", status_code=400)

        with self.db.connection() as conn:
            row = self.db.fetchone(
                conn,
                """
                SELECT c.*, u.nome, u.email, u.matricula_ra, u.tipo_vinculo
                  FROM usuario_credencial c
                  JOIN usuario u ON u.id_usuario = c.id_usuario
                 WHERE lower(c.login) = ?
                    OR lower(u.email) = ?
                    OR lower(u.matricula_ra) = ?
                """,
                (ident.lower(), ident.lower(), ident.lower()),
            )
            if not row or not verify_password(senha, row["senha_hash"]):
                raise ValidationError("Login ou senha inválidos.", status_code=401)
            if not _to_bool(row["ativo"]):
                raise ValidationError(
                    "Este acesso está inativo. Procure a secretaria para reativação.",
                    status_code=403,
                )

            agora = self._agora()
            expira = agora + dt.timedelta(hours=SESSION_HOURS)
            self.db.execute(conn, "DELETE FROM sessao WHERE expira_em < ?", (agora.isoformat(timespec="seconds"),))
            token = new_session_token()
            self.db.execute(
                conn,
                "INSERT INTO sessao (token, id_usuario, criado_em, expira_em) VALUES (?, ?, ?, ?)",
                (
                    token,
                    int(row["id_usuario"]),
                    agora.isoformat(timespec="seconds"),
                    expira.isoformat(timespec="seconds"),
                ),
            )
            usuario = self._session_payload(row)

        return {
            "token": token,
            "expira_em": expira.isoformat(timespec="seconds"),
            "usuario": usuario,
        }

    def get_session_user(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        with self.db.connection() as conn:
            row = self.db.fetchone(
                conn,
                """
                SELECT s.token, s.expira_em,
                       c.id_usuario, c.login, c.perfil, c.prioridade_padrao, c.ativo,
                       u.nome, u.email, u.matricula_ra, u.tipo_vinculo
                  FROM sessao s
                  JOIN usuario_credencial c ON c.id_usuario = s.id_usuario
                  JOIN usuario u           ON u.id_usuario = s.id_usuario
                 WHERE s.token = ?
                """,
                (token,),
            )
            if not row:
                return None
            try:
                expira = dt.datetime.fromisoformat(str(row["expira_em"]))
            except ValueError:
                expira = self._agora() - dt.timedelta(seconds=1)
            if expira <= self._agora():
                self.db.execute(conn, "DELETE FROM sessao WHERE token = ?", (token,))
                return None
            if not _to_bool(row["ativo"]):
                return None
            payload = self._session_payload(row)
            payload["token_expira_em"] = row["expira_em"]
            return payload

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self.db.connection() as conn:
            self.db.execute(conn, "DELETE FROM sessao WHERE token = ?", (token,))

    @staticmethod
    def require_admin(actor: dict[str, Any] | None) -> None:
        if not actor or not actor.get("is_admin"):
            raise ValidationError("Ação permitida apenas para administradores/secretaria.", status_code=403)

    def list_credenciais(self) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            rows = self.db.fetchall(
                conn,
                """
                SELECT c.id_usuario, c.login, c.perfil, c.prioridade_padrao, c.ativo, c.criado_em,
                       u.nome, u.email, u.matricula_ra, u.tipo_vinculo
                  FROM usuario_credencial c
                  JOIN usuario u ON u.id_usuario = c.id_usuario
                 ORDER BY u.nome
                """,
            )
        result = []
        for r in rows:
            item = serialize_row(r)
            item["ativo"] = _to_bool(r["ativo"])
            item["prioridade_label"] = PRIORIDADE_LABELS.get(r["prioridade_padrao"], r["prioridade_padrao"])
            result.append(item)
        return result

    def update_credencial(
        self,
        id_usuario: int,
        payload: dict[str, Any],
        actor: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self.db.connection() as conn:
            row = self._credencial_row(conn, id_usuario)
            if not row:
                raise ValidationError("Credencial não encontrada.", status_code=404)

            perfil = str(payload.get("perfil", row["perfil"])).strip().lower()
            if perfil not in VALID_PERFIS:
                raise ValidationError("Perfil inválido. Use 'admin' ou 'usuario'.")

            prioridade = str(payload.get("prioridade_padrao", row["prioridade_padrao"])).strip().upper()
            if prioridade not in VALID_PRIORIDADES:
                raise ValidationError("Prioridade inválida. Use P1, P2 ou P3.")
            if prioridade == "P1" and row["tipo_vinculo"] != "docente":
                raise ValidationError(
                    "Prioridade P1 é exclusiva para docentes. Altere o vínculo do usuário antes."
                )

            ativo = _to_bool(payload.get("ativo", row["ativo"]))
            if actor and int(actor["id_usuario"]) == int(id_usuario):
                if not ativo:
                    raise ValidationError("Você não pode desativar o próprio acesso.", status_code=400)
                if perfil != "admin":
                    raise ValidationError("Você não pode remover o próprio perfil de administrador.", status_code=400)

            login = str(payload.get("login", row["login"])).strip().lower()
            if not LOGIN_RE.match(login):
                raise ValidationError(
                    "Login inválido: use de 3 a 40 caracteres (letras, números, ponto, hífen ou sublinhado)."
                )
            dup = self.db.fetchone(
                conn,
                "SELECT id_usuario FROM usuario_credencial WHERE lower(login) = ? AND id_usuario <> ?",
                (login, int(id_usuario)),
            )
            if dup:
                raise ValidationError("Já existe outro acesso com este login.", status_code=409)

            senha = payload.get("senha")
            if senha is not None and str(senha).strip():
                if len(str(senha)) < 4:
                    raise ValidationError("A senha deve possuir ao menos 4 caracteres.")
                self.db.execute(
                    conn,
                    "UPDATE usuario_credencial SET senha_hash = ? WHERE id_usuario = ?",
                    (hash_password(str(senha)), int(id_usuario)),
                )

            ativo_db: Any = bool(ativo) if self.db.engine == "postgresql" else (1 if ativo else 0)
            self.db.execute(
                conn,
                """
                UPDATE usuario_credencial
                   SET login = ?, perfil = ?, prioridade_padrao = ?, ativo = ?
                 WHERE id_usuario = ?
                """,
                (login, perfil, prioridade, ativo_db, int(id_usuario)),
            )
            updated = self._credencial_row(conn, id_usuario)

        item = serialize_row(updated or {})
        item["ativo"] = _to_bool((updated or {}).get("ativo", 0))
        item["prioridade_label"] = PRIORIDADE_LABELS.get(item.get("prioridade_padrao"), item.get("prioridade_padrao"))
        return item

    def update_usuario(self, id_usuario: int, payload: dict[str, Any]) -> dict[str, Any]:
        with self.db.connection() as conn:
            user = self.db.fetchone(conn, "SELECT * FROM usuario WHERE id_usuario = ?", (id_usuario,))
            if not user:
                raise ValidationError("Usuário não encontrado.", status_code=404)

            nome = (payload.get("nome") or user["nome"]).strip()
            email = (payload.get("email") or user["email"]).strip().lower()
            matricula_ra = (payload.get("matricula_ra") or user["matricula_ra"]).strip()
            tipo_vinculo = (payload.get("tipo_vinculo") or user["tipo_vinculo"]).strip().lower()

            if len(nome) < 3:
                raise ValidationError("Nome completo deve possuir ao menos 3 caracteres.")
            if not EMAIL_RE.match(email):
                raise ValidationError("Informe um e-mail institucional válido.")
            if len(matricula_ra) < 4:
                raise ValidationError("Matrícula / RA deve possuir ao menos 4 caracteres.")
            if tipo_vinculo not in VALID_VINCULOS:
                raise ValidationError(f"Vínculo inválido. Utilize: {', '.join(VALID_VINCULOS)}.")

            dup_email = self.db.fetchone(
                conn, "SELECT id_usuario FROM usuario WHERE lower(email) = ? AND id_usuario <> ?", (email, id_usuario)
            )
            if dup_email:
                raise ValidationError("Já existe um usuário com este e-mail.", status_code=409)
            dup_ra = self.db.fetchone(
                conn, "SELECT id_usuario FROM usuario WHERE matricula_ra = ? AND id_usuario <> ?", (matricula_ra, id_usuario)
            )
            if dup_ra:
                raise ValidationError("Já existe um usuário com este RA / Matrícula.", status_code=409)

            self.db.execute(
                conn,
                "UPDATE usuario SET nome = ?, email = ?, matricula_ra = ?, tipo_vinculo = ? WHERE id_usuario = ?",
                (nome, email, matricula_ra, tipo_vinculo, id_usuario),
            )
            cred = self.db.fetchone(
                conn, "SELECT prioridade_padrao FROM usuario_credencial WHERE id_usuario = ?", (id_usuario,)
            )
            if cred and cred["prioridade_padrao"] == "P1" and tipo_vinculo != "docente":
                self.db.execute(
                    conn,
                    "UPDATE usuario_credencial SET prioridade_padrao = ? WHERE id_usuario = ?",
                    (prioridade_por_vinculo(tipo_vinculo), id_usuario),
                )
            row = self.db.fetchone(
                conn,
                """
                SELECT u.*, c.login, c.perfil, c.prioridade_padrao, c.ativo
                  FROM usuario u
                  LEFT JOIN usuario_credencial c ON c.id_usuario = u.id_usuario
                 WHERE u.id_usuario = ?
                """,
                (id_usuario,),
            )
        item = serialize_row(row or {})
        if "ativo" in item:
            item["ativo"] = _to_bool(item["ativo"])
        return item

    def get_health(self) -> dict[str, Any]:
        with self.db.connection() as conn:
            counts = {}
            for table in (
                "usuario",
                "quadra",
                "modalidade",
                "quadra_modalidade",
                "equipamento",
                "reserva",
                "reserva_equipamento",
            ):
                row = self.db.fetchone(conn, f"SELECT COUNT(*) AS total FROM {table}")
                counts[table] = int(row["total"]) if row else 0
        return {
            "status": "ok",
            "engine": self.db.engine,
            "engine_label": (
                "PostgreSQL"
                if self.db.engine == "postgresql"
                else "SQLite 3 (Espelho Físico PostgreSQL)"
            ),
            "tabelas": counts,
            "custo_uso": 0,
        }

    def get_dashboard(self, data_ref: str | None = None) -> dict[str, Any]:
        target_date = normalize_date(data_ref) if data_ref else dt.date.today().isoformat()
        with self.db.connection() as conn:
            quadras = self.db.fetchall(conn, "SELECT * FROM quadra ORDER BY id_quadra")
            total_modalidades = self.db.fetchone(conn, "SELECT COUNT(*) AS c FROM modalidade")["c"]
            total_usuarios = self.db.fetchone(conn, "SELECT COUNT(*) AS c FROM usuario")["c"]
            total_equip = self.db.fetchone(
                conn, "SELECT COALESCE(SUM(quantidade_disponivel), 0) AS c FROM equipamento"
            )["c"]

            status_rows = self.db.fetchall(
                conn,
                "SELECT status_reserva, COUNT(*) AS total FROM reserva GROUP BY status_reserva",
            )
            status_map = {s: 0 for s in VALID_STATUS}
            for r in status_rows:
                status_map[r["status_reserva"]] = int(r["total"])

            prio_rows = self.db.fetchall(
                conn,
                """
                SELECT tipo_prioridade, COUNT(*) AS total
                  FROM reserva
                 WHERE status_reserva <> 'cancelada'
                 GROUP BY tipo_prioridade
                """,
            )
            prio_map = {p: 0 for p in VALID_PRIORIDADES}
            for r in prio_rows:
                prio_map[r["tipo_prioridade"]] = int(r["total"])

            stats_quadras = [
                serialize_row(r)
                for r in self.db.fetchall(conn, "SELECT * FROM vw_estatisticas_uso")
            ]

            agenda_dia = self._fetch_reservas(conn, data_reserva=target_date)

        return {
            "data_referencia": target_date,
            "kpis": {
                "total_quadras": len(quadras),
                "quadras_ativas": sum(1 for q in quadras if _to_bool(q["status_ativa"])),
                "total_modalidades": int(total_modalidades),
                "total_usuarios": int(total_usuarios),
                "total_itens_equipamento": int(total_equip),
                "reservas_ativas": status_map["confirmada"] + status_map["pendente"],
                "reservas_hoje": sum(1 for r in agenda_dia if r["status_reserva"] != "cancelada"),
                "reservas_pendentes": status_map["pendente"],
                "reservas_concluidas": status_map["concluida"],
                "custo_uso": 0,
            },
            "distribuicao_status": status_map,
            "distribuicao_prioridade": prio_map,
            "estatisticas_quadras": stats_quadras,
            "agenda_dia": agenda_dia,
        }

    # ------------------------------------------------------------------
    # Quadras, Modalidades e Equipamentos
    # ------------------------------------------------------------------
    def list_quadras(self) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            quadras = self.db.fetchall(conn, "SELECT * FROM quadra ORDER BY id_quadra")
            mods = self.db.fetchall(
                conn,
                """
                SELECT qm.id_quadra, m.id_modalidade, m.nome_modalidade
                  FROM quadra_modalidade qm
                  JOIN modalidade m ON m.id_modalidade = qm.id_modalidade
                 ORDER BY m.nome_modalidade
                """,
            )
            equips = self.db.fetchall(
                conn,
                "SELECT * FROM equipamento ORDER BY id_quadra, nome_equipamento",
            )

        mods_by_q: dict[int, list[dict[str, Any]]] = {}
        for m in mods:
            mods_by_q.setdefault(int(m["id_quadra"]), []).append(
                {"id_modalidade": int(m["id_modalidade"]), "nome_modalidade": m["nome_modalidade"]}
            )

        equips_by_q: dict[int, list[dict[str, Any]]] = {}
        for e in equips:
            equips_by_q.setdefault(int(e["id_quadra"]), []).append(serialize_row(e))

        result = []
        for q in quadras:
            qid = int(q["id_quadra"])
            result.append(
                {
                    "id_quadra": qid,
                    "nome_quadra": q["nome_quadra"],
                    "coberta": _to_bool(q["coberta"]),
                    "capacidade_pessoas": int(q["capacidade_pessoas"]),
                    "status_ativa": _to_bool(q["status_ativa"]),
                    "modalidades": mods_by_q.get(qid, []),
                    "equipamentos": equips_by_q.get(qid, []),
                }
            )
        return result

    def update_quadra(self, id_quadra: int, payload: dict[str, Any]) -> dict[str, Any]:
        with self.db.connection() as conn:
            quadra = self.db.fetchone(conn, "SELECT * FROM quadra WHERE id_quadra = ?", (id_quadra,))
            if not quadra:
                raise ValidationError("Quadra não encontrada.", status_code=404)

            nome = (payload.get("nome_quadra") or quadra["nome_quadra"]).strip()
            if len(nome) < 3:
                raise ValidationError("Nome da quadra deve ter ao menos 3 caracteres.")

            capacidade = int(payload.get("capacidade_pessoas", quadra["capacidade_pessoas"]))
            if capacidade <= 0:
                raise ValidationError("Capacidade de pessoas deve ser maior que zero.")

            coberta = _to_bool(payload.get("coberta", quadra["coberta"]))
            status_ativa = _to_bool(payload.get("status_ativa", quadra["status_ativa"]))

            try:
                self.db.execute(
                    conn,
                    """
                    UPDATE quadra
                       SET nome_quadra = ?, coberta = ?, capacidade_pessoas = ?, status_ativa = ?
                     WHERE id_quadra = ?
                    """,
                    (
                        nome,
                        _bool_db(coberta, self.db.engine),
                        capacidade,
                        _bool_db(status_ativa, self.db.engine),
                        id_quadra,
                    ),
                )
            except Exception as exc:
                raise ValidationError(f"Não foi possível atualizar a quadra: {exc}") from exc

            if "modalidades_ids" in payload and isinstance(payload["modalidades_ids"], list):
                mod_ids = sorted({int(mid) for mid in payload["modalidades_ids"]})
                self.db.execute(conn, "DELETE FROM quadra_modalidade WHERE id_quadra = ?", (id_quadra,))
                for mid in mod_ids:
                    self.db.execute(
                        conn,
                        "INSERT INTO quadra_modalidade (id_quadra, id_modalidade) VALUES (?, ?)",
                        (id_quadra, mid),
                    )

        return next(q for q in self.list_quadras() if q["id_quadra"] == id_quadra)

    def list_modalidades(self) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            mods = self.db.fetchall(conn, "SELECT * FROM modalidade ORDER BY nome_modalidade")
            links = self.db.fetchall(
                conn,
                """
                SELECT qm.id_modalidade, q.id_quadra, q.nome_quadra, q.status_ativa, q.coberta
                  FROM quadra_modalidade qm
                  JOIN quadra q ON q.id_quadra = qm.id_quadra
                 ORDER BY q.id_quadra
                """,
            )
        by_m: dict[int, list[dict[str, Any]]] = {}
        for lk in links:
            by_m.setdefault(int(lk["id_modalidade"]), []).append(
                {
                    "id_quadra": int(lk["id_quadra"]),
                    "nome_quadra": lk["nome_quadra"],
                    "status_ativa": _to_bool(lk["status_ativa"]),
                    "coberta": _to_bool(lk["coberta"]),
                }
            )
        return [
            {
                "id_modalidade": int(m["id_modalidade"]),
                "nome_modalidade": m["nome_modalidade"],
                "quadras_compativeis": by_m.get(int(m["id_modalidade"]), []),
            }
            for m in mods
        ]

    def list_equipamentos(self, id_quadra: int | None = None) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            sql = """
                SELECT e.*, q.nome_quadra
                  FROM equipamento e
                  JOIN quadra q ON q.id_quadra = e.id_quadra
            """
            params: tuple[Any, ...] = ()
            if id_quadra is not None:
                sql += " WHERE e.id_quadra = ?"
                params = (int(id_quadra),)
            sql += " ORDER BY e.id_quadra, e.nome_equipamento"
            rows = self.db.fetchall(conn, sql, params)
        return [serialize_row(r) for r in rows]

    def create_equipamento(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            id_quadra = int(payload["id_quadra"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationError("Selecione uma quadra válida para o equipamento.") from exc

        nome = (payload.get("nome_equipamento") or "").strip()
        if len(nome) < 2:
            raise ValidationError("Nome do equipamento deve ter ao menos 2 caracteres.")

        try:
            qtd = int(payload.get("quantidade_disponivel", 1))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Quantidade disponível inválida.") from exc
        if qtd < 0:
            raise ValidationError("Quantidade disponível não pode ser negativa.")

        estado = (payload.get("estado_conservacao") or "bom").strip().lower()
        if estado not in VALID_ESTADOS_EQUIP:
            raise ValidationError(f"Estado de conservação inválido. Valores aceitos: {', '.join(VALID_ESTADOS_EQUIP)}.")

        with self.db.connection() as conn:
            q = self.db.fetchone(conn, "SELECT id_quadra FROM quadra WHERE id_quadra = ?", (id_quadra,))
            if not q:
                raise ValidationError("Quadra informada não existe.", status_code=404)
            try:
                new_id = self.db.insert_returning_id(
                    conn,
                    """
                    INSERT INTO equipamento (id_quadra, nome_equipamento, quantidade_disponivel, estado_conservacao)
                    VALUES (?, ?, ?, ?)
                    """,
                    (id_quadra, nome, qtd, estado),
                    "id_equipamento",
                )
            except Exception as exc:
                raise ValidationError(f"Erro ao cadastrar equipamento (verifique duplicidade na quadra): {exc}") from exc

            row = self.db.fetchone(
                conn,
                """
                SELECT e.*, q.nome_quadra
                  FROM equipamento e
                  JOIN quadra q ON q.id_quadra = e.id_quadra
                 WHERE e.id_equipamento = ?
                """,
                (new_id,),
            )
        return serialize_row(row or {})

    def update_equipamento(self, id_equipamento: int, payload: dict[str, Any]) -> dict[str, Any]:
        with self.db.connection() as conn:
            eq = self.db.fetchone(conn, "SELECT * FROM equipamento WHERE id_equipamento = ?", (id_equipamento,))
            if not eq:
                raise ValidationError("Equipamento não encontrado.", status_code=404)

            qtd = int(payload.get("quantidade_disponivel", eq["quantidade_disponivel"]))
            if qtd < 0:
                raise ValidationError("Quantidade disponível não pode ser negativa.")

            estado = (payload.get("estado_conservacao") or eq["estado_conservacao"]).strip().lower()
            if estado not in VALID_ESTADOS_EQUIP:
                raise ValidationError("Estado de conservação inválido.")

            self.db.execute(
                conn,
                """
                UPDATE equipamento
                   SET quantidade_disponivel = ?, estado_conservacao = ?
                 WHERE id_equipamento = ?
                """,
                (qtd, estado, id_equipamento),
            )
            row = self.db.fetchone(
                conn,
                """
                SELECT e.*, q.nome_quadra
                  FROM equipamento e
                  JOIN quadra q ON q.id_quadra = e.id_quadra
                 WHERE e.id_equipamento = ?
                """,
                (id_equipamento,),
            )
        return serialize_row(row or {})

    # ------------------------------------------------------------------
    # Usuários
    # ------------------------------------------------------------------
    def list_usuarios(self, tipo_vinculo: str | None = None) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            sql = """
                SELECT u.*,
                       c.login, c.perfil, c.prioridade_padrao, c.ativo AS credencial_ativa,
                       COUNT(r.id_reserva) AS total_reservas,
                       SUM(CASE WHEN r.status_reserva IN ('confirmada', 'pendente') THEN 1 ELSE 0 END) AS reservas_ativas
                  FROM usuario u
                  LEFT JOIN usuario_credencial c ON c.id_usuario = u.id_usuario
                  LEFT JOIN reserva r ON r.id_usuario = u.id_usuario
            """
            params: tuple[Any, ...] = ()
            if tipo_vinculo:
                if tipo_vinculo not in VALID_VINCULOS:
                    raise ValidationError("Tipo de vínculo inválido.")
                sql += " WHERE u.tipo_vinculo = ?"
                params = (tipo_vinculo,)
            sql += " GROUP BY u.id_usuario, c.id_usuario ORDER BY u.nome"
            rows = self.db.fetchall(conn, sql, params)
        result = []
        for r in rows:
            item = serialize_row(r)
            item["credencial_ativa"] = _to_bool(r["credencial_ativa"]) if r.get("credencial_ativa") is not None else False
            item["prioridade_label"] = PRIORIDADE_LABELS.get(
                item.get("prioridade_padrao"), item.get("prioridade_padrao")
            )
            result.append(item)
        return result

    def create_usuario(self, payload: dict[str, Any]) -> dict[str, Any]:
        nome = (payload.get("nome") or "").strip()
        email = (payload.get("email") or "").strip().lower()
        matricula_ra = (payload.get("matricula_ra") or "").strip()
        tipo_vinculo = (payload.get("tipo_vinculo") or "").strip().lower()

        if len(nome) < 3:
            raise ValidationError("Nome completo deve possuir ao menos 3 caracteres.")
        if not EMAIL_RE.match(email):
            raise ValidationError("Informe um e-mail institucional válido (ex: nome@unesp.br).")
        if len(matricula_ra) < 4:
            raise ValidationError("Matrícula / RA deve possuir ao menos 4 caracteres.")
        if tipo_vinculo not in VALID_VINCULOS:
            raise ValidationError(f"Vínculo inválido. Utilize: {', '.join(VALID_VINCULOS)}.")

        perfil = str(payload.get("perfil") or "usuario").strip().lower()
        if perfil not in VALID_PERFIS:
            raise ValidationError("Perfil inválido. Use 'admin' ou 'usuario'.")

        prioridade = str(payload.get("prioridade_padrao") or prioridade_por_vinculo(tipo_vinculo)).strip().upper()
        if prioridade not in VALID_PRIORIDADES:
            raise ValidationError("Prioridade inválida. Use P1, P2 ou P3.")
        if prioridade == "P1" and tipo_vinculo != "docente":
            raise ValidationError("Prioridade P1 é exclusiva para docentes.")

        login = str(payload.get("login") or email.split("@")[0]).strip().lower()
        if not LOGIN_RE.match(login):
            raise ValidationError(
                "Login inválido: use de 3 a 40 caracteres (letras, números, ponto, hífen ou sublinhado)."
            )
        senha = str(payload.get("senha") or SENHA_PADRAO)
        if len(senha) < 4:
            raise ValidationError("A senha deve possuir ao menos 4 caracteres.")
        ativo = _to_bool(payload.get("ativo", True))

        with self.db.connection() as conn:
            dup_email = self.db.fetchone(conn, "SELECT id_usuario FROM usuario WHERE lower(email) = ?", (email,))
            if dup_email:
                raise ValidationError("Já existe um usuário cadastrado com este e-mail.", status_code=409)
            dup_ra = self.db.fetchone(conn, "SELECT id_usuario FROM usuario WHERE matricula_ra = ?", (matricula_ra,))
            if dup_ra:
                raise ValidationError("Já existe um usuário cadastrado com este RA / Matrícula.", status_code=409)
            dup_login = self.db.fetchone(
                conn, "SELECT id_usuario FROM usuario_credencial WHERE lower(login) = ?", (login,)
            )
            if dup_login:
                raise ValidationError("Já existe um acesso com este login.", status_code=409)

            new_id = self.db.insert_returning_id(
                conn,
                """
                INSERT INTO usuario (nome, email, matricula_ra, tipo_vinculo)
                VALUES (?, ?, ?, ?)
                """,
                (nome, email, matricula_ra, tipo_vinculo),
                "id_usuario",
            )
            self.db.db_insert_credencial(conn, new_id, login, senha, perfil, prioridade, ativo)
            row = self.db.fetchone(
                conn,
                """
                SELECT u.*, c.login, c.perfil, c.prioridade_padrao, c.ativo
                  FROM usuario u
                  LEFT JOIN usuario_credencial c ON c.id_usuario = u.id_usuario
                 WHERE u.id_usuario = ?
                """,
                (new_id,),
            )
        res = serialize_row(row or {})
        res["ativo"] = _to_bool((row or {}).get("ativo", 0))
        res["total_reservas"] = 0
        res["reservas_ativas"] = 0
        res["prioridade_label"] = PRIORIDADE_LABELS.get(res.get("prioridade_padrao"), res.get("prioridade_padrao"))
        return res

    # ------------------------------------------------------------------
    # Reservas e Validações de Negócio
    # ------------------------------------------------------------------
    def _fetch_reservas(
        self,
        conn: Any,
        data_reserva: str | None = None,
        id_quadra: int | None = None,
        id_modalidade: int | None = None,
        status_reserva: str | None = None,
        tipo_prioridade: str | None = None,
        id_usuario: int | None = None,
    ) -> list[dict[str, Any]]:
        where_clauses: list[str] = []
        params: list[Any] = []

        if data_reserva:
            where_clauses.append("r.data_reserva = ?")
            params.append(normalize_date(data_reserva))
        if id_quadra is not None:
            where_clauses.append("r.id_quadra = ?")
            params.append(int(id_quadra))
        if id_modalidade is not None:
            where_clauses.append("r.id_modalidade = ?")
            params.append(int(id_modalidade))
        if status_reserva:
            if status_reserva not in VALID_STATUS:
                raise ValidationError("Filtro de status inválido.")
            where_clauses.append("r.status_reserva = ?")
            params.append(status_reserva)
        if tipo_prioridade:
            if tipo_prioridade not in VALID_PRIORIDADES:
                raise ValidationError("Filtro de prioridade inválido.")
            where_clauses.append("r.tipo_prioridade = ?")
            params.append(tipo_prioridade)
        if id_usuario is not None:
            where_clauses.append("r.id_usuario = ?")
            params.append(int(id_usuario))

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        sql = f"""
            SELECT r.*,
                   u.nome AS nome_usuario,
                   u.email AS email_usuario,
                   u.matricula_ra,
                   u.tipo_vinculo,
                   q.nome_quadra,
                   q.coberta,
                   q.capacidade_pessoas,
                   m.nome_modalidade
              FROM reserva r
              JOIN usuario u    ON u.id_usuario = r.id_usuario
              JOIN quadra q     ON q.id_quadra = r.id_quadra
              JOIN modalidade m ON m.id_modalidade = r.id_modalidade
              {where_sql}
             ORDER BY r.data_reserva DESC, r.hora_inicio ASC, r.id_reserva DESC
        """
        reservas = [serialize_row(r) for r in self.db.fetchall(conn, sql, tuple(params))]
        if not reservas:
            return []

        res_ids = [int(r["id_reserva"]) for r in reservas]
        placeholders = ", ".join("?" for _ in res_ids)
        equip_rows = self.db.fetchall(
            conn,
            f"""
            SELECT re.id_reserva, re.id_equipamento, re.quantidade_solicitada,
                   e.nome_equipamento, e.estado_conservacao
              FROM reserva_equipamento re
              JOIN equipamento e ON e.id_equipamento = re.id_equipamento
             WHERE re.id_reserva IN ({placeholders})
             ORDER BY e.nome_equipamento
            """,
            tuple(res_ids),
        )
        equip_map: dict[int, list[dict[str, Any]]] = {}
        for er in equip_rows:
            equip_map.setdefault(int(er["id_reserva"]), []).append(serialize_row(er))

        for r in reservas:
            rid = int(r["id_reserva"])
            r["coberta"] = _to_bool(r["coberta"])
            r["descricao_prioridade"] = PRIORIDADE_LABELS.get(r["tipo_prioridade"], r["tipo_prioridade"])
            r["equipamentos"] = equip_map.get(rid, [])
        return reservas

    def list_reservas(
        self,
        filters: dict[str, Any] | None = None,
        actor: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        f = filters or {}
        id_usuario = int(f["id_usuario"]) if f.get("id_usuario") else None
        if actor and not actor.get("is_admin"):
            id_usuario = int(actor["id_usuario"])
        with self.db.connection() as conn:
            return self._fetch_reservas(
                conn,
                data_reserva=f.get("data_reserva") or None,
                id_quadra=int(f["id_quadra"]) if f.get("id_quadra") else None,
                id_modalidade=int(f["id_modalidade"]) if f.get("id_modalidade") else None,
                status_reserva=f.get("status_reserva") or None,
                tipo_prioridade=f.get("tipo_prioridade") or None,
                id_usuario=id_usuario,
            )

    def _validate_and_analyze_reserva(
        self,
        conn: Any,
        payload: dict[str, Any],
        ignore_reserva_id: int | None = None,
    ) -> dict[str, Any]:
        try:
            id_usuario = int(payload["id_usuario"])
            id_quadra = int(payload["id_quadra"])
            id_modalidade = int(payload["id_modalidade"])
            num_participantes = int(payload["num_participantes"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationError("Preencha usuário, quadra, modalidade e número de participantes válidos.") from exc

        data_reserva = normalize_date(str(payload.get("data_reserva", "")))
        hora_inicio = normalize_time(str(payload.get("hora_inicio", "")), "hora_inicio")
        hora_fim = normalize_time(str(payload.get("hora_fim", "")), "hora_fim")
        if hora_fim <= hora_inicio:
            raise ValidationError("O horário de término (hora_fim) deve ser maior que o horário de início (hora_inicio).")

        tipo_prioridade = (payload.get("tipo_prioridade") or "P3").strip().upper()
        if tipo_prioridade not in VALID_PRIORIDADES:
            raise ValidationError("Prioridade inválida. Escolha P1, P2 ou P3.")

        if num_participantes <= 0:
            raise ValidationError("O número de participantes deve ser maior que zero.")

        usuario = self.db.fetchone(conn, "SELECT * FROM usuario WHERE id_usuario = ?", (id_usuario,))
        if not usuario:
            raise ValidationError("Usuário selecionado não encontrado.", status_code=404)

        if tipo_prioridade == "P1" and usuario["tipo_vinculo"] != "docente":
            raise ValidationError(
                f"Prioridade P1 (Aulas e Disciplinas) é exclusiva para docentes. "
                f"{usuario['nome']} possui vínculo '{usuario['tipo_vinculo']}'.",
                status_code=403,
            )

        quadra = self.db.fetchone(conn, "SELECT * FROM quadra WHERE id_quadra = ?", (id_quadra,))
        if not quadra:
            raise ValidationError("Quadra selecionada não encontrada.", status_code=404)
        if not _to_bool(quadra["status_ativa"]):
            raise ValidationError(f"A quadra '{quadra['nome_quadra']}' está inativa no momento.")
        if num_participantes > int(quadra["capacidade_pessoas"]):
            raise ValidationError(
                f"Número de participantes ({num_participantes}) excede a capacidade máxima da quadra "
                f"'{quadra['nome_quadra']}' ({quadra['capacidade_pessoas']} pessoas)."
            )

        modalidade = self.db.fetchone(conn, "SELECT * FROM modalidade WHERE id_modalidade = ?", (id_modalidade,))
        if not modalidade:
            raise ValidationError("Modalidade selecionada não encontrada.", status_code=404)

        comp = self.db.fetchone(
            conn,
            "SELECT 1 AS ok FROM quadra_modalidade WHERE id_quadra = ? AND id_modalidade = ?",
            (id_quadra, id_modalidade),
        )
        if not comp:
            raise ValidationError(
                f"Incompatibilidade física: a quadra '{quadra['nome_quadra']}' não possui suporte estrutural "
                f"para '{modalidade['nome_modalidade']}'."
            )

        # Busca conflitos de horário
        conflict_sql = """
            SELECT r.id_reserva, r.tipo_prioridade, r.hora_inicio, r.hora_fim, r.status_reserva,
                   u.nome AS nome_usuario, u.tipo_vinculo, m.nome_modalidade
              FROM reserva r
              JOIN usuario u    ON u.id_usuario = r.id_usuario
              JOIN modalidade m ON m.id_modalidade = r.id_modalidade
             WHERE r.id_quadra = ?
               AND r.data_reserva = ?
               AND r.status_reserva IN ('confirmada', 'pendente')
               AND ? < r.hora_fim
               AND ? > r.hora_inicio
        """
        conflict_params: list[Any] = [id_quadra, data_reserva, hora_inicio, hora_fim]
        if ignore_reserva_id is not None:
            conflict_sql += " AND r.id_reserva <> ?"
            conflict_params.append(int(ignore_reserva_id))

        overlaps = [serialize_row(r) for r in self.db.fetchall(conn, conflict_sql, tuple(conflict_params))]
        blocking: list[dict[str, Any]] = []
        preemptable: list[dict[str, Any]] = []
        for ov in overlaps:
            if tipo_prioridade >= ov["tipo_prioridade"]:
                blocking.append(ov)
            else:
                preemptable.append(ov)

        # Valida equipamentos solicitados
        raw_equips = payload.get("equipamentos") or []
        if not isinstance(raw_equips, list):
            raise ValidationError("O campo 'equipamentos' deve ser uma lista.")

        merged_equips: dict[int, int] = {}
        for item in raw_equips:
            if not isinstance(item, dict):
                raise ValidationError("Formato de equipamento inválido.")
            eid = int(item["id_equipamento"])
            qtd = int(item.get("quantidade_solicitada", 1))
            if qtd <= 0:
                raise ValidationError("A quantidade solicitada de cada equipamento deve ser maior que zero.")
            merged_equips[eid] = merged_equips.get(eid, 0) + qtd

        preempt_ids = {int(p["id_reserva"]) for p in preemptable}
        equipamentos_validados: list[dict[str, Any]] = []
        for eid, qtd_req in merged_equips.items():
            eq = self.db.fetchone(conn, "SELECT * FROM equipamento WHERE id_equipamento = ?", (eid,))
            if not eq:
                raise ValidationError(f"Equipamento #{eid} não encontrado.", status_code=404)
            if int(eq["id_quadra"]) != id_quadra:
                raise ValidationError(
                    f"Equipamento '{eq['nome_equipamento']}' pertence a outra quadra e não pode ser vinculado a esta reserva."
                )
            if eq["estado_conservacao"] == "manutencao":
                raise ValidationError(
                    f"O equipamento '{eq['nome_equipamento']}' está em manutenção e indisponível para uso."
                )

            # Verifica estoque já alocado em reservas ativas concorrentes que não serão preemptadas
            aloc_rows = self.db.fetchall(
                conn,
                """
                SELECT re.id_reserva, re.quantidade_solicitada
                  FROM reserva_equipamento re
                  JOIN reserva r ON r.id_reserva = re.id_reserva
                 WHERE re.id_equipamento = ?
                   AND r.data_reserva = ?
                   AND r.status_reserva IN ('confirmada', 'pendente')
                   AND ? < r.hora_fim
                   AND ? > r.hora_inicio
                """,
                (eid, data_reserva, hora_inicio, hora_fim),
            )
            alocada = sum(
                int(ar["quantidade_solicitada"])
                for ar in aloc_rows
                if int(ar["id_reserva"]) not in preempt_ids
                and (ignore_reserva_id is None or int(ar["id_reserva"]) != int(ignore_reserva_id))
            )
            disponivel = int(eq["quantidade_disponivel"])
            if alocada + qtd_req > disponivel:
                raise ValidationError(
                    f"Quantidade indisponível para '{eq['nome_equipamento']}': "
                    f"solicitado {qtd_req}, já alocado {alocada}, total disponível {disponivel}."
                )
            equipamentos_validados.append(
                {
                    "id_equipamento": eid,
                    "nome_equipamento": eq["nome_equipamento"],
                    "quantidade_solicitada": qtd_req,
                }
            )

        return {
            "usuario": serialize_row(usuario),
            "quadra": serialize_row(quadra),
            "modalidade": serialize_row(modalidade),
            "data_reserva": data_reserva,
            "hora_inicio": hora_inicio,
            "hora_fim": hora_fim,
            "tipo_prioridade": tipo_prioridade,
            "num_participantes": num_participantes,
            "blocking_conflicts": blocking,
            "preemptable_conflicts": preemptable,
            "equipamentos": equipamentos_validados,
        }

    def check_conflict(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            with self.db.connection() as conn:
                info = self._validate_and_analyze_reserva(conn, payload)
        except ValidationError as exc:
            return {
                "disponivel": False,
                "preempcao": False,
                "erro_validacao": True,
                "mensagem": exc.message,
                "conflitos_bloqueantes": [],
                "conflitos_substituiveis": [],
            }
        if info["blocking_conflicts"]:
            c = info["blocking_conflicts"][0]
            return {
                "disponivel": False,
                "preempcao": False,
                "mensagem": (
                    f"Conflito bloqueante: a quadra já possui reserva #{c['id_reserva']} "
                    f"({c['nome_usuario']} — {c['hora_inicio']} às {c['hora_fim']}) com prioridade {c['tipo_prioridade']}."
                ),
                "conflitos_bloqueantes": info["blocking_conflicts"],
                "conflitos_substituiveis": info["preemptable_conflicts"],
            }
        if info["preemptable_conflicts"]:
            nomes = ", ".join(
                f"#{c['id_reserva']} ({c['tipo_prioridade']} • {c['nome_usuario']})"
                for c in info["preemptable_conflicts"]
            )
            return {
                "disponivel": True,
                "preempcao": True,
                "mensagem": (
                    f"Prioridade institucional aplicada: confirmar esta reserva ({info['tipo_prioridade']}) "
                    f"cancelará automaticamente a(s) reserva(s) de menor prioridade: {nomes}."
                ),
                "conflitos_bloqueantes": [],
                "conflitos_substituiveis": info["preemptable_conflicts"],
            }
        return {
            "disponivel": True,
            "preempcao": False,
            "mensagem": "Horário livre e compatível com a quadra e equipamentos selecionados.",
            "conflitos_bloqueantes": [],
            "conflitos_substituiveis": [],
        }

    def create_reserva(
        self,
        payload: dict[str, Any],
        actor: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if actor and not actor.get("is_admin"):
            payload = dict(payload)
            payload["id_usuario"] = int(actor["id_usuario"])
            payload["tipo_prioridade"] = actor["prioridade_padrao"]
            payload.pop("status_reserva", None)
        with self.db.connection() as conn:
            info = self._validate_and_analyze_reserva(conn, payload)
            if info["blocking_conflicts"]:
                c = info["blocking_conflicts"][0]
                raise ValidationError(
                    f"Conflito de horário: a quadra '{info['quadra']['nome_quadra']}' já possui reserva "
                    f"#{c['id_reserva']} ({c['nome_usuario']} • {c['hora_inicio']}–{c['hora_fim']}, "
                    f"prioridade {c['tipo_prioridade']}).",
                    status_code=409,
                    details={"conflitos": info["blocking_conflicts"]},
                )

            explicit_status = payload.get("status_reserva")
            if explicit_status is not None:
                status_reserva = str(explicit_status).strip().lower()
                if status_reserva not in ("confirmada", "pendente"):
                    raise ValidationError("Nova reserva deve iniciar como 'confirmada' ou 'pendente'.")
            else:
                actor_is_admin = actor is None or bool(actor.get("is_admin"))
                # Uso recreativo (P3) solicitado por usuário comum fica pendente até a
                # validação da secretaria. Projetos de extensão (P2) de alunos seguem a
                # mesma regra. Ao agendar diretamente, a administração já confirma.
                if info["tipo_prioridade"] == "P3":
                    status_reserva = "confirmada" if actor_is_admin else "pendente"
                elif (
                    info["tipo_prioridade"] == "P2"
                    and info["usuario"]["tipo_vinculo"] == "aluno"
                ):
                    status_reserva = "pendente"
                else:
                    status_reserva = "confirmada"

            # Preempção: cancela reservas ativas de menor prioridade no mesmo horário
            preempted_ids: list[int] = []
            for p in info["preemptable_conflicts"]:
                pid = int(p["id_reserva"])
                self.db.execute(
                    conn,
                    "UPDATE reserva SET status_reserva = 'cancelada' WHERE id_reserva = ?",
                    (pid,),
                )
                preempted_ids.append(pid)

            new_id = self.db.insert_returning_id(
                conn,
                """
                INSERT INTO reserva (
                    id_usuario, id_quadra, id_modalidade,
                    data_reserva, hora_inicio, hora_fim,
                    tipo_prioridade, num_participantes, status_reserva
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(info["usuario"]["id_usuario"]),
                    int(info["quadra"]["id_quadra"]),
                    int(info["modalidade"]["id_modalidade"]),
                    info["data_reserva"],
                    info["hora_inicio"],
                    info["hora_fim"],
                    info["tipo_prioridade"],
                    info["num_participantes"],
                    status_reserva,
                ),
                "id_reserva",
            )

            for eq in info["equipamentos"]:
                self.db.execute(
                    conn,
                    """
                    INSERT INTO reserva_equipamento (id_reserva, id_equipamento, quantidade_solicitada)
                    VALUES (?, ?, ?)
                    """,
                    (new_id, eq["id_equipamento"], eq["quantidade_solicitada"]),
                )

            created = self._fetch_reservas(conn)
            reserva_obj = next(r for r in created if int(r["id_reserva"]) == new_id)

        return {
            "reserva": reserva_obj,
            "preempted_ids": preempted_ids,
            "preempted_details": info["preemptable_conflicts"],
        }

    def update_reserva_status(
        self,
        id_reserva: int,
        novo_status: str,
        actor: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        status = (novo_status or "").strip().lower()
        if status not in VALID_STATUS:
            raise ValidationError(f"Status inválido. Valores aceitos: {', '.join(VALID_STATUS)}.")

        with self.db.connection() as conn:
            current = self.db.fetchone(conn, "SELECT * FROM reserva WHERE id_reserva = ?", (id_reserva,))
            if not current:
                raise ValidationError("Reserva não encontrada.", status_code=404)

            if actor and not actor.get("is_admin"):
                if int(current["id_usuario"]) != int(actor["id_usuario"]):
                    raise ValidationError("Você só pode alterar os seus próprios pedidos.", status_code=403)
                if status != "cancelada":
                    raise ValidationError(
                        "Usuários comuns só podem cancelar os próprios pedidos. "
                        "Aprovação/conclusão é feita pela secretaria.",
                        status_code=403,
                    )

            if current["status_reserva"] == status:
                reservas = self._fetch_reservas(conn)
                return next(r for r in reservas if int(r["id_reserva"]) == id_reserva)

            # Se está reativando uma reserva cancelada/concluída ou confirmando pendente, revalida regras e conflitos
            if status in ("confirmada", "pendente"):
                eqs = self.db.fetchall(
                    conn,
                    "SELECT id_equipamento, quantidade_solicitada FROM reserva_equipamento WHERE id_reserva = ?",
                    (id_reserva,),
                )
                payload = {
                    "id_usuario": current["id_usuario"],
                    "id_quadra": current["id_quadra"],
                    "id_modalidade": current["id_modalidade"],
                    "data_reserva": serialize_value(current["data_reserva"]),
                    "hora_inicio": serialize_value(current["hora_inicio"]),
                    "hora_fim": serialize_value(current["hora_fim"]),
                    "tipo_prioridade": current["tipo_prioridade"],
                    "num_participantes": current["num_participantes"],
                    "equipamentos": eqs,
                }
                info = self._validate_and_analyze_reserva(conn, payload, ignore_reserva_id=id_reserva)
                if info["blocking_conflicts"]:
                    c = info["blocking_conflicts"][0]
                    raise ValidationError(
                        f"Não é possível alterar status para '{status}': há conflito com a reserva "
                        f"#{c['id_reserva']} ({c['nome_usuario']} • {c['tipo_prioridade']}).",
                        status_code=409,
                    )
                for p in info["preemptable_conflicts"]:
                    self.db.execute(
                        conn,
                        "UPDATE reserva SET status_reserva = 'cancelada' WHERE id_reserva = ?",
                        (int(p["id_reserva"]),),
                    )

            self.db.execute(
                conn,
                "UPDATE reserva SET status_reserva = ? WHERE id_reserva = ?",
                (status, id_reserva),
            )
            reservas = self._fetch_reservas(conn)
            return next(r for r in reservas if int(r["id_reserva"]) == id_reserva)

    def update_reserva(
        self,
        id_reserva: int,
        payload: dict[str, Any],
        actor: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Edição completa de uma reserva (agendar/remarcar) — exclusiva da administração."""
        self.require_admin(actor)
        with self.db.connection() as conn:
            current = self.db.fetchone(conn, "SELECT * FROM reserva WHERE id_reserva = ?", (id_reserva,))
            if not current:
                raise ValidationError("Reserva não encontrada.", status_code=404)

            if "equipamentos" in payload:
                raw_equips = payload.get("equipamentos") or []
                if not isinstance(raw_equips, list):
                    raise ValidationError("O campo 'equipamentos' deve ser uma lista.")
            else:
                raw_equips = self.db.fetchall(
                    conn,
                    "SELECT id_equipamento, quantidade_solicitada FROM reserva_equipamento WHERE id_reserva = ?",
                    (id_reserva,),
                )

            novo_status = str(payload.get("status_reserva", current["status_reserva"])).strip().lower()
            if novo_status not in VALID_STATUS:
                raise ValidationError(f"Status inválido. Valores aceitos: {', '.join(VALID_STATUS)}.")

            combined = {
                "id_usuario": int(payload.get("id_usuario", current["id_usuario"])),
                "id_quadra": int(payload.get("id_quadra", current["id_quadra"])),
                "id_modalidade": int(payload.get("id_modalidade", current["id_modalidade"])),
                "data_reserva": str(payload.get("data_reserva") or serialize_value(current["data_reserva"])),
                "hora_inicio": str(payload.get("hora_inicio") or serialize_value(current["hora_inicio"])),
                "hora_fim": str(payload.get("hora_fim") or serialize_value(current["hora_fim"])),
                "tipo_prioridade": str(payload.get("tipo_prioridade") or current["tipo_prioridade"]),
                "num_participantes": int(payload.get("num_participantes", current["num_participantes"])),
                "equipamentos": raw_equips,
            }

            if novo_status in ("confirmada", "pendente"):
                info = self._validate_and_analyze_reserva(conn, combined, ignore_reserva_id=id_reserva)
                if info["blocking_conflicts"]:
                    c = info["blocking_conflicts"][0]
                    raise ValidationError(
                        f"Conflito de horário com a reserva #{c['id_reserva']} "
                        f"({c['nome_usuario']} • {c['hora_inicio']}–{c['hora_fim']} • {c['tipo_prioridade']}).",
                        status_code=409,
                    )
                for p in info["preemptable_conflicts"]:
                    self.db.execute(
                        conn,
                        "UPDATE reserva SET status_reserva = 'cancelada' WHERE id_reserva = ?",
                        (int(p["id_reserva"]),),
                    )
                usuario_id = int(info["usuario"]["id_usuario"])
                quadra_id = int(info["quadra"]["id_quadra"])
                modalidade_id = int(info["modalidade"]["id_modalidade"])
                data_final = info["data_reserva"]
                inicio_final = info["hora_inicio"]
                fim_final = info["hora_fim"]
                prioridade_final = info["tipo_prioridade"]
                participantes_final = int(info["num_participantes"])
                equipamentos_final = info["equipamentos"]
            else:
                # Para cancelar/concluir não é necessário revalidar conflitos de agenda,
                # mas os campos básicos continuam sendo normalizados.
                usuario_id = combined["id_usuario"]
                quadra_id = combined["id_quadra"]
                modalidade_id = combined["id_modalidade"]
                data_final = normalize_date(combined["data_reserva"])
                inicio_final = normalize_time(combined["hora_inicio"], "hora_inicio")
                fim_final = normalize_time(combined["hora_fim"], "hora_fim")
                if fim_final <= inicio_final:
                    raise ValidationError("O horário de término deve ser maior que o de início.")
                prioridade_final = combined["tipo_prioridade"].upper()
                if prioridade_final not in VALID_PRIORIDADES:
                    raise ValidationError("Prioridade inválida.")
                participantes_final = combined["num_participantes"]
                if participantes_final <= 0:
                    raise ValidationError("O número de participantes deve ser maior que zero.")
                equipamentos_final = raw_equips

            self.db.execute(
                conn,
                """
                UPDATE reserva
                   SET id_usuario = ?, id_quadra = ?, id_modalidade = ?,
                       data_reserva = ?, hora_inicio = ?, hora_fim = ?,
                       tipo_prioridade = ?, num_participantes = ?, status_reserva = ?
                 WHERE id_reserva = ?
                """,
                (
                    usuario_id,
                    quadra_id,
                    modalidade_id,
                    data_final,
                    inicio_final,
                    fim_final,
                    prioridade_final,
                    participantes_final,
                    novo_status,
                    id_reserva,
                ),
            )

            if "equipamentos" in payload:
                self.db.execute(conn, "DELETE FROM reserva_equipamento WHERE id_reserva = ?", (id_reserva,))
                for eq in equipamentos_final:
                    self.db.execute(
                        conn,
                        """
                        INSERT INTO reserva_equipamento (id_reserva, id_equipamento, quantidade_solicitada)
                        VALUES (?, ?, ?)
                        """,
                        (id_reserva, int(eq["id_equipamento"]), int(eq["quantidade_solicitada"])),
                    )

            reservas = self._fetch_reservas(conn)
            return next(r for r in reservas if int(r["id_reserva"]) == id_reserva)

    # ------------------------------------------------------------------
    # SQL Explorer & Scripts PostgreSQL
    # ------------------------------------------------------------------
    def get_sql_catalog(self) -> dict[str, Any]:
        scripts = {}
        for fname in (
            "01_schema.sql",
            "02_regras_negocio.sql",
            "03_seed.sql",
            "04_consultas_demonstracao.sql",
        ):
            path = POSTGRES_DIR / fname
            scripts[fname] = path.read_text(encoding="utf-8") if path.exists() else ""

        preset_queries = [
            {
                "id": "q1_agenda",
                "titulo": "Q1 • Agenda Detalhada (JOIN 5 tabelas + equipamentos)",
                "descricao": "Exibe todas as reservas com usuário, quadra, modalidade e equipamentos vinculados.",
                "sql": "SELECT id_reserva, data_reserva, hora_inicio, hora_fim, tipo_prioridade, status_reserva, nome_usuario, tipo_vinculo, nome_quadra, nome_modalidade, equipamentos_solicitados FROM vw_agenda_detalhada ORDER BY data_reserva DESC, hora_inicio ASC;",
            },
            {
                "id": "q2_compatibilidade",
                "titulo": "Q2 • Compatibilidade Quadra × Modalidade (N:N)",
                "descricao": "Lista todas as quadras ativas, suas modalidades suportadas e total de equipamentos.",
                "sql": "SELECT id_quadra, nome_quadra, coberta, capacidade_pessoas, status_ativa, modalidades_suportadas, total_modalidades, total_itens_equipamento FROM vw_quadras_compatibilidade ORDER BY id_quadra;",
            },
            {
                "id": "q3_ocupacao",
                "titulo": "Q3 • Estatísticas de Ocupação por Prioridade (P1/P2/P3)",
                "descricao": "Consolida agendamentos por quadra discriminando aulas (P1), extensão (P2) e uso recreativo (P3).",
                "sql": "SELECT * FROM vw_estatisticas_uso;",
            },
            {
                "id": "q4_usuarios",
                "titulo": "Q4 • Ranking de Usuários e Vínculos",
                "descricao": "Mostra os usuários cadastrados, matrícula/RA e total de reservas realizadas.",
                "sql": "SELECT u.id_usuario, u.nome, u.tipo_vinculo, u.matricula_ra, COUNT(r.id_reserva) AS total_reservas, SUM(CASE WHEN r.status_reserva = 'cancelada' THEN 1 ELSE 0 END) AS cancelamentos FROM usuario u LEFT JOIN reserva r ON r.id_usuario = u.id_usuario GROUP BY u.id_usuario ORDER BY total_reservas DESC, u.nome;",
            },
            {
                "id": "q5_equipamentos",
                "titulo": "Q5 • Auditoria de Equipamentos de Apoio",
                "descricao": "Lista os equipamentos fixos/móveis por quadra, estado de conservação e quantidade emprestada.",
                "sql": "SELECT q.nome_quadra, e.nome_equipamento, e.quantidade_disponivel, e.estado_conservacao, COALESCE(SUM(re.quantidade_solicitada), 0) AS total_emprestimos FROM equipamento e JOIN quadra q ON q.id_quadra = e.id_quadra LEFT JOIN reserva_equipamento re ON re.id_equipamento = e.id_equipamento GROUP BY e.id_equipamento, q.nome_quadra ORDER BY q.id_quadra, e.nome_equipamento;",
            },
            {
                "id": "q6_modalidades",
                "titulo": "Q6 • Demanda por Modalidade Esportiva",
                "descricao": "Agrupa reservas e média de participantes por modalidade.",
                "sql": "SELECT m.nome_modalidade, COUNT(r.id_reserva) AS total_reservas, ROUND(AVG(r.num_participantes), 1) AS media_participantes FROM modalidade m LEFT JOIN reserva r ON r.id_modalidade = m.id_modalidade GROUP BY m.id_modalidade ORDER BY total_reservas DESC;",
            },
        ]
        return {
            "engine": self.db.engine,
            "scripts_postgres": scripts,
            "preset_queries": preset_queries,
        }

    def run_sql_query(self, sql: str) -> dict[str, Any]:
        res = self.db.execute_readonly_select(sql)
        res["rows"] = [serialize_row(r) for r in res["rows"]]
        return res
