"""Servidor HTTP e API REST para o sistema Vem pro Jogo (UNESP)."""

from __future__ import annotations

import json
import mimetypes
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from backend.db import DBAdapter, DBConfig, ROOT_DIR, ValidationError
from backend.services import VemProJogoService

FRONTEND_DIR = ROOT_DIR / "frontend"


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length") or 0)
    if length <= 0:
        return {}
    raw = handler.rfile.read(length)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationError("Corpo da requisição JSON inválido.") from exc
    if not isinstance(data, dict):
        raise ValidationError("O corpo JSON deve ser um objeto.")
    return data


def make_handler(service: VemProJogoService) -> type[BaseHTTPRequestHandler]:
    """Cria a classe manipuladora HTTP com referência ao serviço."""

    class AppHandler(BaseHTTPRequestHandler):
        server_version = "VemProJogoHTTP/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            if os.environ.get("VEM_PRO_JOGO_QUIET") == "1":
                return
            super().log_message(format, *args)

        def _handle_api_error(self, exc: Exception) -> None:
            if isinstance(exc, ValidationError):
                _json_response(
                    self,
                    exc.status_code,
                    {"erro": exc.message, "detalhes": exc.details},
                )
            else:
                _json_response(self, 500, {"erro": f"Erro interno: {exc}"})

        def _bearer_token(self) -> str | None:
            header = self.headers.get("Authorization") or ""
            if header.lower().startswith("bearer "):
                token = header[7:].strip()
                return token or None
            return None

        def _session(self, required: bool = True) -> tuple[str | None, dict[str, Any] | None]:
            token = self._bearer_token()
            actor = service.get_session_user(token)
            if required and not actor:
                raise ValidationError(
                    "Sessão inválida ou expirada. Faça login novamente.",
                    status_code=401,
                )
            return token, actor

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = {k: v[0] for k, v in parse_qs(parsed.query).items() if v}

            if path.startswith("/api/"):
                try:
                    actor = None
                    if path not in ("/api/health", "/api/auth/preset-users"):
                        _, actor = self._session(required=True)
                    self._dispatch_get_api(path, qs, actor)
                except Exception as exc:
                    self._handle_api_error(exc)
                return

            self._serve_static(path)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if not path.startswith("/api/"):
                _json_response(self, 404, {"erro": "Rota não encontrada."})
                return
            try:
                body = _read_json_body(self)
                actor = None
                token = None
                if path not in ("/api/auth/login",):
                    token, actor = self._session(required=True)
                self._dispatch_post_api(path, body, actor, token)
            except Exception as exc:
                self._handle_api_error(exc)

        def do_PATCH(self) -> None:
            path = urlparse(self.path).path
            if not path.startswith("/api/"):
                _json_response(self, 404, {"erro": "Rota não encontrada."})
                return
            try:
                body = _read_json_body(self)
                _, actor = self._session(required=True)
                self._dispatch_patch_api(path, body, actor)
            except Exception as exc:
                self._handle_api_error(exc)

        def _dispatch_get_api(
            self,
            path: str,
            qs: dict[str, str],
            actor: dict[str, Any] | None,
        ) -> None:
            if path == "/api/health":
                _json_response(self, 200, service.get_health())
            elif path == "/api/auth/preset-users":
                _json_response(self, 200, {"itens": service.list_preset_accounts()})
            elif path == "/api/auth/me":
                _json_response(self, 200, {"usuario": actor})
            elif path == "/api/dashboard":
                _json_response(self, 200, service.get_dashboard(qs.get("data")))
            elif path == "/api/quadras":
                _json_response(self, 200, {"itens": service.list_quadras()})
            elif path == "/api/modalidades":
                _json_response(self, 200, {"itens": service.list_modalidades()})
            elif path == "/api/equipamentos":
                qid = int(qs["id_quadra"]) if qs.get("id_quadra") else None
                _json_response(self, 200, {"itens": service.list_equipamentos(qid)})
            elif path == "/api/usuarios":
                _json_response(self, 200, {"itens": service.list_usuarios(qs.get("tipo_vinculo"))})
            elif path == "/api/credenciais":
                service.require_admin(actor)
                _json_response(self, 200, {"itens": service.list_credenciais()})
            elif path == "/api/reservas":
                _json_response(self, 200, {"itens": service.list_reservas(qs, actor)})
            elif path == "/api/sql-explorer":
                service.require_admin(actor)
                _json_response(self, 200, service.get_sql_catalog())
            else:
                _json_response(self, 404, {"erro": "Endpoint GET não encontrado."})

        def _dispatch_post_api(
            self,
            path: str,
            body: dict[str, Any],
            actor: dict[str, Any] | None,
            token: str | None,
        ) -> None:
            if path == "/api/auth/login":
                result = service.authenticate(
                    str(body.get("login") or ""),
                    str(body.get("senha") or ""),
                )
                _json_response(self, 200, result)
            elif path == "/api/auth/logout":
                service.logout(token)
                _json_response(self, 200, {"ok": True})
            elif path == "/api/usuarios":
                service.require_admin(actor)
                created = service.create_usuario(body)
                _json_response(self, 201, {"usuario": created})
            elif path == "/api/equipamentos":
                service.require_admin(actor)
                created = service.create_equipamento(body)
                _json_response(self, 201, {"equipamento": created})
            elif path == "/api/reservas/verificar-conflito":
                _json_response(self, 200, service.check_conflict(body))
            elif path == "/api/reservas":
                result = service.create_reserva(body, actor)
                _json_response(self, 201, result)
            elif path == "/api/sql-explorer/run":
                service.require_admin(actor)
                sql = str(body.get("sql") or "")
                _json_response(self, 200, service.run_sql_query(sql))
            elif path == "/api/demo/reset":
                service.require_admin(actor)
                service.db.reset_demo_database()
                _json_response(self, 200, {"ok": True, "mensagem": "Base de demonstração reinicializada com sucesso."})
            else:
                _json_response(self, 404, {"erro": "Endpoint POST não encontrado."})

        def _dispatch_patch_api(
            self,
            path: str,
            body: dict[str, Any],
            actor: dict[str, Any] | None,
        ) -> None:
            m_res = re.fullmatch(r"/api/reservas/(\d+)/status", path)
            if m_res:
                updated = service.update_reserva_status(
                    int(m_res.group(1)), str(body.get("status_reserva", "")), actor
                )
                _json_response(self, 200, {"reserva": updated})
                return

            m_res_edit = re.fullmatch(r"/api/reservas/(\d+)", path)
            if m_res_edit:
                service.require_admin(actor)
                updated = service.update_reserva(int(m_res_edit.group(1)), body, actor)
                _json_response(self, 200, {"reserva": updated})
                return

            m_usr = re.fullmatch(r"/api/usuarios/(\d+)", path)
            if m_usr:
                service.require_admin(actor)
                updated = service.update_usuario(int(m_usr.group(1)), body)
                _json_response(self, 200, {"usuario": updated})
                return

            m_cred = re.fullmatch(r"/api/credenciais/(\d+)", path)
            if m_cred:
                service.require_admin(actor)
                updated = service.update_credencial(int(m_cred.group(1)), body, actor)
                _json_response(self, 200, {"credencial": updated})
                return

            m_quad = re.fullmatch(r"/api/quadras/(\d+)", path)
            if m_quad:
                service.require_admin(actor)
                updated = service.update_quadra(int(m_quad.group(1)), body)
                _json_response(self, 200, {"quadra": updated})
                return

            m_eq = re.fullmatch(r"/api/equipamentos/(\d+)", path)
            if m_eq:
                service.require_admin(actor)
                updated = service.update_equipamento(int(m_eq.group(1)), body)
                _json_response(self, 200, {"equipamento": updated})
                return

            _json_response(self, 404, {"erro": "Endpoint PATCH não encontrado."})

        def _serve_static(self, req_path: str) -> None:
            rel = "index.html" if req_path in ("/", "") else req_path.lstrip("/")
            target = (FRONTEND_DIR / rel).resolve()
            if not str(target).startswith(str(FRONTEND_DIR.resolve())) or not target.is_file():
                # Fallback para SPA
                target = FRONTEND_DIR / "index.html"

            if not target.is_file():
                self.send_error(404, "Arquivo não encontrado")
                return

            mime, _ = mimetypes.guess_type(str(target))
            content_type = mime or "application/octet-stream"
            if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
                content_type = f"{content_type}; charset=utf-8"

            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

    return AppHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    db_path: str | Path | None = None,
    database_url: str | None = None,
) -> tuple[ThreadingHTTPServer, VemProJogoService]:
    config = DBConfig(db_path=db_path, database_url=database_url)
    adapter = DBAdapter(config)
    adapter.ensure_initialized()
    service = VemProJogoService(adapter)
    server = ThreadingHTTPServer((host, port), make_handler(service))
    return server, service
