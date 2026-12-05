# Projeto Final - Laboratório de Banco de Dados (Completo)

**Sistema:** Vem pro Jogo – Agendamento das Quadras da UNESP  
**Autor:** Lucas Abdala Martins

---

## 1. Descrição e Proposta do Projeto

### Contexto e Justificativa

No campus da UNESP, a utilização das quadras esportivas e de areia atende a comunidade acadêmica, aulas de graduação e projetos de extensão. Atualmente, o controle de horários e reservas é feito de forma informal ou descentralizada. Essa falta de organização gera alguns problemas recorrentes:

- Conflitos de horários entre estudantes jogando no tempo livre e docentes com turmas de aulas ou projetos de extensão;
- Tentativas de agendamento de modalidades incompatíveis com a estrutura da quadra;
- Falta de controle dos equipamentos de suporte fixos ou móveis da quadra, como redes e postes de tênis e vôlei.

### Objetivo

O objetivo deste trabalho é projetar e implementar o banco de dados e a aplicação web para a plataforma **Vem pro Jogo**, permitindo gerenciar o agendamento das quadras do campus de forma simples, transparente e sem custos.

### Regras de Negócio e Escopo

1. **Cadastro de Usuários:** Os usuários são alunos, docentes ou servidores técnicos da universidade, identificados por e-mail institucional e RA/matrícula.
2. **Níveis de Prioridade:**
   - **Prioridade 1 (Alta — P1):** Aulas e disciplinas de graduação/pós (solicitadas exclusivamente por docentes).
   - **Prioridade 2 (Média — P2):** Projetos de extensão universitária registrados e treinos institucionais.
   - **Prioridade 3 (Livre — P3):** Uso recreativo por alunos, servidores e docentes (por ordem de pedido).
3. **Compatibilidade de Modalidade:** O sistema só permite reservar uma modalidade em uma quadra que tenha suporte físico para ela (tênis, vôlei de areia, basquete, futebol, handebol e vôlei).
4. **Equipamentos de Apoio:** Apenas itens de suporte da quadra (como redes e postes) são vinculados ao agendamento, sempre pertencendo fixamente à quadra escolhida. O uso de quadras e equipamentos é gratuito.
5. **Cancelamento e Ciclo de Status:** Permite o cancelamento prévio da reserva para liberar o horário para outros usuários, contemplando o ciclo completo (`confirmada`, `pendente`, `cancelada` e `concluida`).

---

## 2. Modelagem Conceitual

O modelo conceitual foi desenvolvido na ferramenta **brModelo** e mapeia as entidades essenciais do sistema, seus atributos identificadores e simples, e as cardinalidades de seus relacionamentos.

### Entidades e Atributos Mapeados

- **Usuário:** `id_usuario` (PK), `nome`, `email`, `matricula_ra`, `tipo_vinculo`
- **Reserva:** `id_reserva` (PK), `data_reserva`, `hora_inicio`, `hora_fim`, `tipo_prioridade`, `num_participantes`, `status_reserva`
- **Quadra:** `id_quadra` (PK), `nome_quadra`, `coberta`, `capacidade_pessoas`, `status_ativa`
- **Modalidade:** `id_modalidade` (PK), `nome_modalidade`
- **Equipamento:** `id_equipamento` (PK), `nome_equipamento`, `quantidade_disponivel`, `estado_conservacao`

### Relacionamentos e Cardinalidades

1. **Usuário (0, n) — Realiza — (1, 1) Reserva:** Um usuário pode realizar várias reservas (ou nenhuma), enquanto cada reserva pertence obrigatoriamente a exatamente um usuário.
2. **Reserva (1, 1) — Especifica — (0, n) Modalidade:** Toda reserva especifica uma modalidade esportiva, e uma modalidade pode estar associada a várias reservas.
3. **Reserva (1, 1) — Recebe — (0, n) Quadra:** Toda reserva ocorre em uma quadra específica, enquanto uma quadra pode receber múltiplos agendamentos ao longo do tempo.
4. **Reserva (0, n) — Solicita — (0, n) Equipamento:** Uma reserva pode solicitar vários equipamentos de apoio e um equipamento pode ser solicitado em diferentes reservas (Relação N:N com atributo `quantidade_solicitada`).
5. **Quadra (1, 1) — Possuí — (0, n) Equipamento:** Cada equipamento pertence fixamente a uma quadra, e uma quadra pode possuir diversos equipamentos cadastrados.
6. **Quadra (1, n) — Suporta — (1, n) Modalidade:** Uma quadra suporta uma ou mais modalidades esportivas, e cada modalidade pode ser praticada em uma ou mais quadras compatíveis (Relação N:N).

---

## 3. Modelagem Lógica (Modelo Relacional)

Abaixo está o modelo relacional mapeado a partir do diagrama conceitual, explicitando as chaves primárias (**PK**) e chaves estrangeiras (**FK**):

- `usuario` (`id_usuario` **PK**, `nome`, `email`, `matricula_ra`, `tipo_vinculo`)
- `quadra` (`id_quadra` **PK**, `nome_quadra`, `coberta`, `capacidade_pessoas`, `status_ativa`)
- `modalidade` (`id_modalidade` **PK**, `nome_modalidade`)
- `quadra_modalidade` (`id_quadra` **PK/FK**, `id_modalidade` **PK/FK**) — *PK Composta da relação Suporta*
- `equipamento` (`id_equipamento` **PK**, `id_quadra` **FK**, `nome_equipamento`, `quantidade_disponivel`, `estado_conservacao`)
- `reserva` (`id_reserva` **PK**, `id_usuario` **FK**, `id_quadra` **FK**, `id_modalidade` **FK**, `data_reserva`, `hora_inicio`, `hora_fim`, `tipo_prioridade`, `num_participantes`, `status_reserva`)
- `reserva_equipamento` (`id_reserva` **PK/FK**, `id_equipamento` **PK/FK**, `quantidade_solicitada`) — *PK Composta da relação Solicita*

---

## 4. Modelagem Física no SGBD PostgreSQL

A implementação física foi realizada no SGBD **PostgreSQL** por meio de scripts SQL modulares localizados em `database/postgres/`:

1. **`01_schema.sql` (DDL e Integridade):**
   - Criação das 7 tabelas com chaves primárias (`SERIAL PRIMARY KEY` e chaves compostas nas tabelas associativas `quadra_modalidade` e `reserva_equipamento`).
   - Chaves estrangeiras (`FOREIGN KEY`) com propagação referencial `ON DELETE CASCADE ON UPDATE CASCADE`.
   - Restrições `UNIQUE` para `email`, `matricula_ra`, `nome_quadra`, `nome_modalidade` e `(id_quadra, nome_equipamento)`.
   - Restrições `CHECK` garantindo domínio válido para `tipo_vinculo` (`aluno`, `docente`, `servidor`), `tipo_prioridade` (`P1`, `P2`, `P3`), `status_reserva` (`confirmada`, `pendente`, `cancelada`, `concluida`), `estado_conservacao` (`novo`, `bom`, `regular`, `manutencao`), quantidades/capacidades positivas e intervalo temporal válido (`hora_fim > hora_inicio`).
   - Índices compostos (`idx_reserva_quadra_data`, `idx_reserva_usuario`, `idx_reserva_status`, `idx_equipamento_quadra`, `idx_quadra_modalidade_m`) para acelerar a detecção de conflitos de horário.

2. **`02_regras_negocio.sql` (Triggers PL/pgSQL, Funções e Views):**
   - **`fn_validar_reserva()` (`BEFORE INSERT OR UPDATE ON reserva`):**
     - Impede reservas de prioridade `P1` por usuários cujo `tipo_vinculo` não seja `docente`.
     - Bloqueia agendamentos em quadras com `status_ativa = FALSE` ou quando `num_participantes > capacidade_pessoas`.
     - Valida a compatibilidade física consultando a relação N:N `quadra_modalidade`.
     - Detecta sobreposição de horários (`NEW.hora_inicio < r.hora_fim AND NEW.hora_fim > r.hora_inicio`) entre reservas ativas (`confirmada` ou `pendente`): bloqueia conflitos de prioridade igual ou superior e aplica **preempção institucional automática** (cancelamento da reserva de menor prioridade) quando uma reserva `P1` ou `P2` sobrepõe uma de menor prioridade (`P3` ou `P2`).
   - **`fn_validar_reserva_equipamento()` (`BEFORE INSERT OR UPDATE ON reserva_equipamento`):**
     - Garante que o equipamento solicitado pertence exatamente à `id_quadra` da reserva.
     - Impede empréstimo de itens com `estado_conservacao = 'manutencao'`.
     - Controla o estoque disponível no intervalo reservado (`alocada + solicitada <= quantidade_disponivel`).
   - **Funções Operacionais e Views:** `fn_cancelar_reserva()`, `fn_concluir_reservas_passadas()`, `vw_agenda_detalhada`, `vw_quadras_compatibilidade` e `vw_estatisticas_uso`.

3. **`03_seed.sql` (Povoamento Inicial):**
   - **5 Quadras Testadas** cobrindo todos os pisos especificados:
     1. `Quadra 01 — Ginásio Principal (Madeira)` (coberta, capacidade 40)
     2. `Quadra 02 — Poliesportiva Externa (Cimento)` (descoberta, capacidade 30)
     3. `Quadra 03 — Arena de Areia UNESP (Areia)` (descoberta, capacidade 20)
     4. `Quadra 04 — Quadra de Tênis Oficial (Saibro)` (descoberta, capacidade 8)
     5. `Quadra 05 — Ginásio Anexo Multiuso (Epóxi)` (coberta, capacidade 35)
   - **6 Modalidades Esportivas:** Basquete, Futebol, Handebol, Tênis, Vôlei e Vôlei de Areia.
   - **17 Equipamentos de Apoio** (redes, postes telescópicos/fixos/móveis, tabelas, fitas de marcação e nivelador de saibro), **7 Usuários** (alunos, docentes e servidores) e **8 Reservas** demonstrando todos os status (`confirmada`, `pendente`, `cancelada` e `concluida`).

---

## 5. Consultas SQL de Validação e Relatórios

O arquivo `database/postgres/04_consultas_demonstracao.sql` reúne 8 consultas gerenciais e operacionais cobrindo junções múltiplas (`JOIN`), agregações (`COUNT`, `SUM`, `AVG`, `STRING_AGG`) e subconsultas (`NOT EXISTS`):

- **Q1:** Agenda detalhada com usuário, quadra, modalidade e equipamentos solicitados (`vw_agenda_detalhada`).
- **Q2:** Matriz de compatibilidade física entre quadras e modalidades (`quadra_modalidade`).
- **Q3:** Busca de quadras livres para uma modalidade e faixa horária específica via `NOT EXISTS`.
- **Q4:** Ranking de ocupação por quadra discriminando prioridades `P1`, `P2` e `P3`.
- **Q5:** Histórico de reservas e cancelamentos por usuário e vínculo institucional.
- **Q6:** Auditoria de estoque, estado de conservação e empréstimos por equipamento.
- **Q7:** Demanda e média de participantes por modalidade esportiva.
- **Q8:** Fila de reservas `pendente` aguardando aprovação administrativa.

---

## 6. Aplicação Web — Sistema Vem pro Jogo

Para operacionalizar o banco de dados em uma interface acessível à comunidade universitária, foi desenvolvida a aplicação web **Vem pro Jogo**, composta por:

- **Backend REST em Python (`backend/`):**
  - Adaptador dual (`backend/db.py`) que conecta nativamente ao **PostgreSQL** (via `DATABASE_URL` com `psycopg`/`psycopg2`) ou executa localmente sobre um espelho físico idêntico em **SQLite 3** (`database/sqlite/init.sql`) com chaves estrangeiras e triggers ativados.
  - Camada de serviços (`backend/services.py`) com validação de regras de negócio, preempção por prioridade, gestão do ciclo de status, cadastro de usuários/equipamentos e explorador SQL somente leitura (`SELECT`/`WITH`).
  - Autenticação por sessão (`backend/auth.py` e tabelas `usuario_credencial`/`sessao`): senhas em hash PBKDF2-HMAC-SHA256, tokens opacos com expiração, perfis `admin`/`usuario` e prioridade padrão por conta.
  - Servidor HTTP (`backend/server.py`) servindo a API `/api/*` e a interface estática.

- **Frontend Web (`frontend/`):**
  - **Login:** Tela de entrada com contas presetadas para demonstração, seleção rápida de perfil e persistência segura do token de sessão.
  - **Agenda:** Resumo geral do campus, tabela de agendamentos por data com ações rápidas e quadro estatístico de ocupação por prioridade (P1/P2/P3).
  - **Nova Reserva:** Formulário simples com seleção de usuário, modalidade, prioridade, quadra filtrada por compatibilidade física e equipamentos da quadra, com verificação de disponibilidade em tempo real. Usuários comuns reservam apenas para si e com a prioridade da própria conta; a secretaria agenda em nome de qualquer usuário.
  - **Reservas:** Tabela com filtros por data, quadra, prioridade e status, permitindo aprovar, concluir, cancelar ou reativar reservas. Usuários comuns visualizam e cancelam apenas os próprios pedidos.
  - **Painel Admin (Secretaria):** Fila de pedidos pendentes, edição/remarcação completa de qualquer reserva, além de gestão integrada de usuários: filtro por vínculo, perfil, prioridade, ativação, redefinição de senha e cadastro com login, senha, perfil e prioridade.
  - **Quadras e Equipamentos:** Tabela das 5 quadras (com ativação/desativação), listagem de equipamentos com estado de conservação editável e cadastro de novos equipamentos (controles administrativos).
  - **Consultas SQL:** Resumo de registros das 7 tabelas, botões de consultas prontas, editor SQL somente leitura (`SELECT`) e botão para restaurar os dados de demonstração (acesso administrativo).

---

## 7. Testes Automatizados e Conclusão

A suíte automatizada em `tests/test_vem_pro_jogo.py` valida diretamente as restrições do banco de dados (`CHECK`, triggers e `ON DELETE CASCADE`), o fluxo completo da API REST (incompatibilidade física, exclusividade de `P1` para docentes, bloqueio de equipamentos em manutenção, conflito no mesmo nível, preempção automática de `P3` por `P1`, ciclo `pendente -> confirmada -> concluida`, liberação após cancelamento e bloqueio de escrita no explorador SQL).

Dessa forma, o projeto atende integralmente os objetivos propostos para o **Laboratório de Banco de Dados da UNESP**, unindo modelagem conceitual, lógica e física rigorosas a uma aplicação web funcional, intuitiva e gratuita.
