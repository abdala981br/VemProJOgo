"""Autenticação e credenciais do sistema Vem pro Jogo (UNESP).

Implementação baseada apenas na biblioteca padrão do Python:
- hash de senha com PBKDF2-HMAC-SHA256 + salt aleatório;
- tokens de sessão opacos gerados por `secrets.token_urlsafe`;
- contas presetadas para demonstração (secretaria/admin, docentes, alunos e servidores).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Any

PBKDF2_ITERATIONS = 180_000
SESSION_HOURS = 12
SENHA_PADRAO = "unesp123"


def hash_password(senha: str) -> str:
    """Gera um hash PBKDF2 no formato ``pbkdf2_sha256$iteracoes$salt$hash``."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        senha.encode("utf-8"),
        salt.encode("ascii"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(senha: str, senha_hash: str) -> bool:
    """Confere a senha informada contra o hash armazenado."""
    try:
        algorithm, iterations, salt, expected = (senha_hash or "").split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            (senha or "").encode("utf-8"),
            salt.encode("ascii"),
            int(iterations),
        ).hex()
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def prioridade_por_vinculo(tipo_vinculo: str) -> str:
    return {
        "docente": "P1",
        "servidor": "P2",
        "aluno": "P3",
    }.get((tipo_vinculo or "").lower(), "P3")


# Contas de demonstração. A senha fica em texto apenas neste arquivo de seed;
# no banco é armazenado somente o hash PBKDF2.
PRESET_ACCOUNTS: list[dict[str, Any]] = [
    {
        "email": "carlos.nogueira@unesp.br",
        "login": "secretaria",
        "senha": "admin123",
        "perfil": "admin",
        "prioridade_padrao": "P2",
        "descricao": "Secretaria / Administração (acesso total)",
    },
    {
        "email": "ricardo.mendes@unesp.br",
        "login": "ricardo",
        "senha": "docente123",
        "perfil": "usuario",
        "prioridade_padrao": "P1",
        "descricao": "Docente — aulas e disciplinas (P1)",
    },
    {
        "email": "camila.duarte@unesp.br",
        "login": "camila",
        "senha": "docente123",
        "perfil": "usuario",
        "prioridade_padrao": "P1",
        "descricao": "Docente — aulas e disciplinas (P1)",
    },
    {
        "email": "fernanda.prado@unesp.br",
        "login": "fernanda",
        "senha": "servidor123",
        "perfil": "usuario",
        "prioridade_padrao": "P2",
        "descricao": "Servidora — projetos e treinos institucionais (P2)",
    },
    {
        "email": "lucas.abdala@unesp.br",
        "login": "lucas",
        "senha": "aluno123",
        "perfil": "usuario",
        "prioridade_padrao": "P3",
        "descricao": "Aluno — uso recreativo (P3)",
    },
    {
        "email": "mariana.costa@unesp.br",
        "login": "mariana",
        "senha": "aluno123",
        "perfil": "usuario",
        "prioridade_padrao": "P3",
        "descricao": "Aluna — uso recreativo (P3)",
    },
    {
        "email": "gabriel.silva@unesp.br",
        "login": "gabriel",
        "senha": "aluno123",
        "perfil": "usuario",
        "prioridade_padrao": "P3",
        "descricao": "Aluno — uso recreativo (P3)",
    },
]
