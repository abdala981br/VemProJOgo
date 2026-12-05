"""Testes automatizados de banco de dados, regras de negócio e API REST."""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from backend.db import DBAdapter, DBConfig
from backend.server import create_server


class VemProJogoTestCase(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["VEM_PRO_JOGO_QUIET"] = "1"
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_vem_pro_jogo.db"
        self.server, self.service = create_server(
            host="127.0.0.1",
            port=0,
            db_path=self.db_path,
            database_url="",
        )
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.future_date = (dt.date.today() + dt.timedelta(days=10)).isoformat()
        self.token = None
        st_login, login_data = self._req(
            "POST",
            "/api/auth/login",
            {"login": "secretaria", "senha": "admin123"},
        )
        self.assertEqual(st_login, 200)
        self.token = login_data["token"]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmpdir.cleanup()

    def _req(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        token: str | None = None,
    ) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"}
        auth_token = token if token is not None else getattr(self, "token", None)
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            method=method,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_seed_counts_and_health(self) -> None:
        status, data = self._req("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["tabelas"]["quadra"], 5)
        self.assertEqual(data["tabelas"]["modalidade"], 6)
        self.assertEqual(data["tabelas"]["usuario"], 7)
        self.assertEqual(data["tabelas"]["equipamento"], 17)
        self.assertEqual(data["tabelas"]["reserva"], 8)
        self.assertEqual(data["custo_uso"], 0)

    def test_db_constraints_cascade_and_triggers(self) -> None:
        cfg = DBConfig(db_path=self.db_path, database_url="")
        adapter = DBAdapter(cfg)
        with adapter.connection() as conn:
            # 1. CHECK hora_fim > hora_inicio
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes)
                    VALUES (2, 1, 1, ?, '12:00', '11:00', 'P1', 10)
                    """,
                    (self.future_date,),
                )

            # 2. Trigger: P1 exclusivo para docente
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes)
                    VALUES (1, 1, 1, ?, '12:00', '13:00', 'P1', 10)
                    """,
                    (self.future_date,),
                )

            # 3. Trigger: incompatibilidade física (Basquete=1 na Quadra 03 Areia=3)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes)
                    VALUES (1, 3, 1, ?, '12:00', '13:00', 'P3', 6)
                    """,
                    (self.future_date,),
                )

            # 4. Integridade referencial em CASCADE ao remover usuário #1
            before = conn.execute("SELECT COUNT(*) FROM reserva WHERE id_usuario = 1").fetchone()[0]
            self.assertGreater(before, 0)
            conn.execute("DELETE FROM usuario WHERE id_usuario = 1")
            after = conn.execute("SELECT COUNT(*) FROM reserva WHERE id_usuario = 1").fetchone()[0]
            self.assertEqual(after, 0)

    def test_usuario_creation_and_uniqueness(self) -> None:
        st, data = self._req(
            "POST",
            "/api/usuarios",
            {
                "nome": "Beatriz Souza",
                "email": "beatriz.souza@unesp.br",
                "matricula_ra": "202610999",
                "tipo_vinculo": "aluno",
            },
        )
        self.assertEqual(st, 201)
        self.assertEqual(data["usuario"]["tipo_vinculo"], "aluno")

        st_dup, _ = self._req(
            "POST",
            "/api/usuarios",
            {
                "nome": "Outro Nome",
                "email": "beatriz.souza@unesp.br",
                "matricula_ra": "202611000",
                "tipo_vinculo": "aluno",
            },
        )
        self.assertEqual(st_dup, 409)

    def test_booking_validation_conflict_preemption_and_lifecycle(self) -> None:
        # 1. Rejeita incompatibilidade modalidade x quadra (Basquete=1 na Areia=3)
        st_incomp, err = self._req(
            "POST",
            "/api/reservas",
            {
                "id_usuario": 1,
                "id_quadra": 3,
                "id_modalidade": 1,
                "data_reserva": self.future_date,
                "hora_inicio": "10:00",
                "hora_fim": "11:00",
                "tipo_prioridade": "P3",
                "num_participantes": 8,
            },
        )
        self.assertEqual(st_incomp, 400)
        self.assertIn("Incompatibilidade", err["erro"])

        # 2. Rejeita P1 para aluno
        st_p1, _ = self._req(
            "POST",
            "/api/reservas",
            {
                "id_usuario": 1,
                "id_quadra": 1,
                "id_modalidade": 1,
                "data_reserva": self.future_date,
                "hora_inicio": "10:00",
                "hora_fim": "11:00",
                "tipo_prioridade": "P1",
                "num_participantes": 12,
            },
        )
        self.assertEqual(st_p1, 403)

        # 3. Rejeita equipamento em manutenção (id_equipamento=17 na quadra 5)
        st_manut, err_m = self._req(
            "POST",
            "/api/reservas",
            {
                "id_usuario": 1,
                "id_quadra": 5,
                "id_modalidade": 3,
                "data_reserva": self.future_date,
                "hora_inicio": "10:00",
                "hora_fim": "11:00",
                "tipo_prioridade": "P3",
                "num_participantes": 12,
                "equipamentos": [{"id_equipamento": 17, "quantidade_solicitada": 1}],
            },
        )
        self.assertEqual(st_manut, 400)
        self.assertIn("manutenção", err_m["erro"])

        # 4. Cria reserva P3 válida na Quadra 01 (Madeira) com equipamento #1
        st_p3, res_p3 = self._req(
            "POST",
            "/api/reservas",
            {
                "id_usuario": 1,
                "id_quadra": 1,
                "id_modalidade": 5,
                "data_reserva": self.future_date,
                "hora_inicio": "14:00",
                "hora_fim": "16:00",
                "tipo_prioridade": "P3",
                "num_participantes": 12,
                "equipamentos": [{"id_equipamento": 1, "quantidade_solicitada": 1}],
            },
        )
        self.assertEqual(st_p3, 201)
        p3_id = res_p3["reserva"]["id_reserva"]
        self.assertEqual(res_p3["reserva"]["status_reserva"], "confirmada")

        # 5. Segundo P3 no mesmo horário deve ser bloqueado (409)
        st_conf, _ = self._req(
            "POST",
            "/api/reservas",
            {
                "id_usuario": 4,
                "id_quadra": 1,
                "id_modalidade": 1,
                "data_reserva": self.future_date,
                "hora_inicio": "15:00",
                "hora_fim": "17:00",
                "tipo_prioridade": "P3",
                "num_participantes": 10,
            },
        )
        self.assertEqual(st_conf, 409)

        # 6. Preempção: Docente (id=2) com P1 no mesmo horário substitui a reserva P3
        st_pre, res_pre = self._req(
            "POST",
            "/api/reservas",
            {
                "id_usuario": 2,
                "id_quadra": 1,
                "id_modalidade": 1,
                "data_reserva": self.future_date,
                "hora_inicio": "14:30",
                "hora_fim": "16:30",
                "tipo_prioridade": "P1",
                "num_participantes": 25,
            },
        )
        self.assertEqual(st_pre, 201)
        self.assertIn(p3_id, res_pre["preempted_ids"])

        # Confirma que a P3 foi cancelada e o horário pertence à P1
        _, lista = self._req("GET", f"/api/reservas?data_reserva={self.future_date}")
        by_id = {r["id_reserva"]: r for r in lista["itens"]}
        self.assertEqual(by_id[p3_id]["status_reserva"], "cancelada")
        self.assertEqual(by_id[res_pre["reserva"]["id_reserva"]]["status_reserva"], "confirmada")

        # 7. Cancelamento da P1 libera o horário
        p1_id = res_pre["reserva"]["id_reserva"]
        st_can, _ = self._req("PATCH", f"/api/reservas/{p1_id}/status", {"status_reserva": "cancelada"})
        self.assertEqual(st_can, 200)

        st_free, res_free = self._req(
            "POST",
            "/api/reservas/verificar-conflito",
            {
                "id_usuario": 4,
                "id_quadra": 1,
                "id_modalidade": 1,
                "data_reserva": self.future_date,
                "hora_inicio": "14:30",
                "hora_fim": "16:30",
                "tipo_prioridade": "P3",
                "num_participantes": 10,
            },
        )
        self.assertEqual(st_free, 200)
        self.assertTrue(res_free["disponivel"])

        st_inv, res_inv = self._req(
            "POST",
            "/api/reservas/verificar-conflito",
            {
                "id_usuario": 4,
                "id_quadra": 1,
                "id_modalidade": 1,
                "data_reserva": self.future_date,
                "hora_inicio": "16:30",
                "hora_fim": "14:30",
                "tipo_prioridade": "P3",
                "num_participantes": 10,
            },
        )
        self.assertEqual(st_inv, 200)
        self.assertFalse(res_inv["disponivel"])

    def test_login_profiles_priorities_and_permissions(self) -> None:
        # 1. Endpoint protegido exige sessão
        st_anon, _ = self._req("GET", "/api/usuarios", token="")
        self.assertEqual(st_anon, 401)

        # 2. Login de aluno presetado e prioridade padrão P3
        st_login, login = self._req(
            "POST",
            "/api/auth/login",
            {"login": "lucas", "senha": "aluno123"},
            token="",
        )
        self.assertEqual(st_login, 200)
        self.assertFalse(login["usuario"]["is_admin"])
        self.assertEqual(login["usuario"]["prioridade_padrao"], "P3")
        aluno_token = login["token"]

        # 3. Aluno não pode cadastrar usuários nem acessar o SQL Explorer
        st_user, _ = self._req(
            "POST",
            "/api/usuarios",
            {
                "nome": "Tentativa Indevida",
                "email": "tentativa@unesp.br",
                "matricula_ra": "202619999",
                "tipo_vinculo": "aluno",
            },
            token=aluno_token,
        )
        self.assertEqual(st_user, 403)
        st_sql, _ = self._req("GET", "/api/sql-explorer", token=aluno_token)
        self.assertEqual(st_sql, 403)

        # 4. Mesmo tentando forjar outro usuário/prioridade, o pedido fica com o próprio aluno e P3
        st_res, res = self._req(
            "POST",
            "/api/reservas",
            {
                "id_usuario": 2,
                "id_quadra": 1,
                "id_modalidade": 1,
                "data_reserva": self.future_date,
                "hora_inicio": "07:00",
                "hora_fim": "08:00",
                "tipo_prioridade": "P1",
                "num_participantes": 10,
            },
            token=aluno_token,
        )
        self.assertEqual(st_res, 201)
        self.assertEqual(res["reserva"]["id_usuario"], 1)
        self.assertEqual(res["reserva"]["tipo_prioridade"], "P3")
        # Uso recreativo (P3) de usuário comum nasce pendente para validação da secretaria
        self.assertEqual(res["reserva"]["status_reserva"], "pendente")
        st_aprovar, aprovada = self._req(
            "PATCH",
            f"/api/reservas/{res['reserva']['id_reserva']}/status",
            {"status_reserva": "confirmada"},
        )
        self.assertEqual(st_aprovar, 200)
        self.assertEqual(aprovada["reserva"]["status_reserva"], "confirmada")

        # 5. Admin pode remarcar/editar a reserva; aluno não pode usar a rota de edição
        st_edit_negado, _ = self._req(
            "PATCH",
            f"/api/reservas/{res['reserva']['id_reserva']}",
            {"hora_inicio": "08:00", "hora_fim": "09:00"},
            token=aluno_token,
        )
        self.assertEqual(st_edit_negado, 403)
        st_edit, editado = self._req(
            "PATCH",
            f"/api/reservas/{res['reserva']['id_reserva']}",
            {"hora_inicio": "08:00", "hora_fim": "09:00", "status_reserva": "pendente"},
        )
        self.assertEqual(st_edit, 200)
        self.assertEqual(editado["reserva"]["hora_inicio"], "08:00")
        self.assertEqual(editado["reserva"]["status_reserva"], "pendente")

        # 6. Admin altera perfil, prioridade e ativo de uma credencial
        st_cred, cred = self._req(
            "PATCH",
            "/api/credenciais/4",
            {"perfil": "usuario", "prioridade_padrao": "P3", "ativo": False},
        )
        self.assertEqual(st_cred, 200)
        self.assertEqual(cred["credencial"]["login"], "mariana")
        self.assertFalse(cred["credencial"]["ativo"])

        # 7. Credencial inativa não consegue autenticar
        st_inativo, _ = self._req(
            "POST",
            "/api/auth/login",
            {"login": "mariana", "senha": "aluno123"},
            token="",
        )
        self.assertEqual(st_inativo, 403)

    def test_sql_explorer_readonly_guard(self) -> None:
        st_ok, res = self._req(
            "POST",
            "/api/sql-explorer/run",
            {"sql": "SELECT id_quadra, nome_quadra FROM quadra ORDER BY id_quadra;"},
        )
        self.assertEqual(st_ok, 200)
        self.assertEqual(res["row_count"], 5)

        st_bad, _ = self._req(
            "POST",
            "/api/sql-explorer/run",
            {"sql": "DELETE FROM usuario;"},
        )
        self.assertEqual(st_bad, 400)

        # Executa todas as consultas predefinidas do catálogo
        st_cat, cat = self._req("GET", "/api/sql-explorer")
        self.assertEqual(st_cat, 200)
        for q in cat["preset_queries"]:
            st_q, q_res = self._req("POST", "/api/sql-explorer/run", {"sql": q["sql"]})
            self.assertEqual(st_q, 200, msg=f"Preset falhou: {q['id']}")
            self.assertGreater(len(q_res["columns"]), 0)

    def test_p2_pending_approval_court_toggle_and_equip_stock(self) -> None:
        # 1. P2 por aluno inicia como 'pendente' e depois é aprovada e concluída
        st_p2, res_p2 = self._req(
            "POST",
            "/api/reservas",
            {
                "id_usuario": 1,
                "id_quadra": 3,
                "id_modalidade": 6,
                "data_reserva": self.future_date,
                "hora_inicio": "08:00",
                "hora_fim": "10:00",
                "tipo_prioridade": "P2",
                "num_participantes": 8,
                "equipamentos": [{"id_equipamento": 8, "quantidade_solicitada": 2}],
            },
        )
        self.assertEqual(st_p2, 201)
        self.assertEqual(res_p2["reserva"]["status_reserva"], "pendente")
        rid = res_p2["reserva"]["id_reserva"]

        st_ap, res_ap = self._req("PATCH", f"/api/reservas/{rid}/status", {"status_reserva": "confirmada"})
        self.assertEqual(st_ap, 200)
        self.assertEqual(res_ap["reserva"]["status_reserva"], "confirmada")

        st_conc, res_conc = self._req("PATCH", f"/api/reservas/{rid}/status", {"status_reserva": "concluida"})
        self.assertEqual(st_conc, 200)
        self.assertEqual(res_conc["reserva"]["status_reserva"], "concluida")

        # 2. Equipamento de outra quadra (id_equipamento=1 pertence à Quadra 1, tentando na Quadra 3)
        st_eq_wrong, _ = self._req(
            "POST",
            "/api/reservas",
            {
                "id_usuario": 1,
                "id_quadra": 3,
                "id_modalidade": 6,
                "data_reserva": self.future_date,
                "hora_inicio": "10:30",
                "hora_fim": "12:00",
                "tipo_prioridade": "P3",
                "num_participantes": 6,
                "equipamentos": [{"id_equipamento": 1, "quantidade_solicitada": 1}],
            },
        )
        self.assertEqual(st_eq_wrong, 400)

        # 3. Desativar quadra impede novas reservas
        st_off, _ = self._req("PATCH", "/api/quadras/3", {"status_ativa": False})
        self.assertEqual(st_off, 200)
        st_blk, err_blk = self._req(
            "POST",
            "/api/reservas",
            {
                "id_usuario": 1,
                "id_quadra": 3,
                "id_modalidade": 6,
                "data_reserva": self.future_date,
                "hora_inicio": "11:00",
                "hora_fim": "12:00",
                "tipo_prioridade": "P3",
                "num_participantes": 4,
            },
        )
        self.assertEqual(st_blk, 400)
        self.assertIn("inativa", err_blk["erro"])


if __name__ == "__main__":
    unittest.main()
