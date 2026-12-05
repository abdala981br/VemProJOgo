# Vem pro Jogo — Sistema de Agendamento das Quadras da UNESP

Projeto completo da disciplina **Laboratório de Banco de Dados (UNESP)**, desenvolvido a partir da modelagem de **Lucas Abdala Martins**.

## Estrutura do Projeto

- `database/postgres/`
  - `01_schema.sql`: DDL completo das 7 tabelas de domínio (`usuario`, `quadra`, `modalidade`, `quadra_modalidade`, `equipamento`, `reserva`, `reserva_equipamento`), chaves primárias, estrangeiras em `CASCADE`, `CHECK` constraints e índices. As tabelas de autenticação (`usuario_credencial` e `sessao`) são criadas de forma incremental pelo backend (e também no espelho SQLite).
  - `02_regras_negocio.sql`: Triggers PL/pgSQL (compatibilidade quadra × modalidade, capacidade, `P1` exclusivo para docentes, detecção de conflitos e preempção institucional P1 > P2 > P3, controle de equipamentos da quadra), funções auxiliares e views.
  - `03_seed.sql`: Povoamento inicial com 5 quadras (`Madeira`, `Cimento`, `Areia`, `Saibro`, `Epóxi`), 6 modalidades (`Basquete`, `Futebol`, `Handebol`, `Tênis`, `Vôlei`, `Vôlei de Areia`), 17 equipamentos de apoio, 7 usuários e 8 reservas cobrindo os 4 status (`confirmada`, `pendente`, `cancelada`, `concluida`).
  - `04_consultas_demonstracao.sql`: 8 consultas SQL analíticas e operacionais.
- `database/sqlite/init.sql`: Espelho físico em SQLite 3 (com as mesmas 7 tabelas, `FOREIGN KEY ... ON DELETE CASCADE`, `CHECK`s, triggers e views) para execução imediata sem necessidade de servidor PostgreSQL externo.
- `backend/`: Servidor HTTP e API REST em Python 3 (sem dependências obrigatórias no modo local; compatível também com PostgreSQL via `DATABASE_URL`), com autenticação por sessão, perfis e prioridade de pedidos.
- `frontend/`: Interface web completa com tela de login, Agenda, Agendamento Inteligente com diagnóstico em tempo real, Gestão de Reservas, Quadras & Equipamentos, Usuários, Explorador SQL/PostgreSQL e Painel Administrativo da Secretaria.
- `tests/test_vem_pro_jogo.py`: Testes automatizados de banco de dados, triggers, autenticação/permissões e endpoints REST.
- `docs/relatorio_final.md`: Relatório técnico completo com as seções 1 a 7 finalizadas.

## Login, Perfis e Prioridades

A tela de login é a porta de entrada do sistema. Cada conta tem um **perfil de acesso** e uma **prioridade padrão** aplicada automaticamente aos pedidos. Usuários comuns só podem solicitar/cancelar os próprios pedidos; a **secretaria (admin)** aprova, remarca, agenda em nome de qualquer usuário e gerencia acessos.

Pedidos de **uso recreativo (P3)** feitos por usuários comuns entram como **pendentes** e só passam a valer após aprovação da secretaria. O mesmo vale para projetos de extensão (P2) solicitados por alunos. A administração, ao agendar diretamente, já registra a reserva como confirmada.

| Login | Senha | Perfil | Prioridade | Vínculo |
| --- | --- | --- | --- | --- |
| `secretaria` | `admin123` | **Admin / Secretaria** | P2 | Servidor |
| `ricardo` | `docente123` | Usuário | P1 | Docente |
| `camila` | `docente123` | Usuário | P1 | Docente |
| `fernanda` | `servidor123` | Usuário | P2 | Servidor |
| `lucas` | `aluno123` | Usuário | P3 | Aluno |
| `mariana` | `aluno123` | Usuário | P3 | Aluno |
| `gabriel` | `aluno123` | Usuário | P3 | Aluno |

Também é possível entrar com o **e-mail institucional** ou **RA/matrícula**. As contas acima aparecem na própria tela de login para facilitar a demonstração.

### O que o Painel Admin permite

- Aprovar, concluir, cancelar e **remarcar/editar** qualquer reserva (quadra, modalidade, data, horário, prioridade e status).
- Agendar em nome de qualquer usuário usando a aba **Nova Reserva**.
- Alterar **perfil** (admin/usuário), **prioridade dos pedidos** (P1/P2/P3) e status **ativo** de cada conta.
- Redefinir senhas e cadastrar novos usuários já com login, senha, perfil e prioridade.
- Visualizar a fila de pedidos pendentes e os indicadores da secretaria.

As senhas são armazenadas no banco apenas como hash **PBKDF2-HMAC-SHA256** com salt; as sessões usam tokens opacos com expiração de 12 horas. Em instalações novas ou bases já existentes, o servidor cria automaticamente as tabelas `usuario_credencial` e `sessao` e garante o acesso inicial das contas presetadas.

## Como Executar Localmente (Modo Imediato)

```bash
cd /home/abdala/.gemini/antigravity/scratch/vem-pro-jogo
python3 run.py --port 8080
```

Acesse no navegador: `http://127.0.0.1:8080`

## Como Executar com PostgreSQL (Opcional / Docker)

```bash
docker compose up -d
# Com psycopg ou psycopg2 instalado no ambiente Python:
DATABASE_URL=postgresql://unesp_admin:unesp_password@localhost:5432/vem_pro_jogo python3 run.py --port 8080
```

## Executar Testes Automatizados

```bash
python3 -m unittest discover -s tests -v
```
