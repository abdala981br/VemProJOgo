-- ============================================================================
-- VEM PRO JOGO - Espelho Físico SQLite (Compatível com o Modelo PostgreSQL)
-- Garante funcionamento imediato local com as mesmas 7 tabelas, FKs em CASCADE,
-- CHECK constraints, triggers de integridade e views do script PostgreSQL.
-- ============================================================================

PRAGMA foreign_keys = ON;

DROP VIEW IF EXISTS vw_estatisticas_uso;
DROP VIEW IF EXISTS vw_quadras_compatibilidade;
DROP VIEW IF EXISTS vw_agenda_detalhada;

DROP TABLE IF EXISTS reserva_equipamento;
DROP TABLE IF EXISTS reserva;
DROP TABLE IF EXISTS equipamento;
DROP TABLE IF EXISTS quadra_modalidade;
DROP TABLE IF EXISTS modalidade;
DROP TABLE IF EXISTS quadra;
DROP TABLE IF EXISTS sessao;
DROP TABLE IF EXISTS usuario_credencial;
DROP TABLE IF EXISTS usuario;

-- 1. usuario
CREATE TABLE usuario (
    id_usuario   INTEGER PRIMARY KEY AUTOINCREMENT,
    nome         TEXT NOT NULL CHECK (length(trim(nome)) >= 3),
    email        TEXT NOT NULL UNIQUE CHECK (email LIKE '%_@_%._%'),
    matricula_ra TEXT NOT NULL UNIQUE CHECK (length(trim(matricula_ra)) >= 4),
    tipo_vinculo TEXT NOT NULL CHECK (tipo_vinculo IN ('aluno', 'docente', 'servidor'))
);

-- 1.1 credenciais de acesso (login, senha hash, perfil e prioridade de pedidos)
CREATE TABLE usuario_credencial (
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
);

-- 1.2 sessões autenticadas (tokens opacos com expiração)
CREATE TABLE sessao (
    token      TEXT PRIMARY KEY,
    id_usuario INTEGER NOT NULL
               REFERENCES usuario(id_usuario) ON DELETE CASCADE ON UPDATE CASCADE,
    criado_em  TEXT NOT NULL,
    expira_em  TEXT NOT NULL
);

CREATE INDEX idx_sessao_usuario ON sessao (id_usuario);
CREATE INDEX idx_sessao_expira  ON sessao (expira_em);

-- 2. quadra
CREATE TABLE quadra (
    id_quadra          INTEGER PRIMARY KEY AUTOINCREMENT,
    nome_quadra        TEXT NOT NULL UNIQUE CHECK (length(trim(nome_quadra)) >= 3),
    coberta            INTEGER NOT NULL DEFAULT 0 CHECK (coberta IN (0, 1)),
    capacidade_pessoas INTEGER NOT NULL CHECK (capacidade_pessoas > 0),
    status_ativa       INTEGER NOT NULL DEFAULT 1 CHECK (status_ativa IN (0, 1))
);

-- 3. modalidade
CREATE TABLE modalidade (
    id_modalidade   INTEGER PRIMARY KEY AUTOINCREMENT,
    nome_modalidade TEXT NOT NULL UNIQUE CHECK (length(trim(nome_modalidade)) >= 2)
);

-- 4. quadra_modalidade
CREATE TABLE quadra_modalidade (
    id_quadra     INTEGER NOT NULL REFERENCES quadra(id_quadra) ON DELETE CASCADE ON UPDATE CASCADE,
    id_modalidade INTEGER NOT NULL REFERENCES modalidade(id_modalidade) ON DELETE CASCADE ON UPDATE CASCADE,
    PRIMARY KEY (id_quadra, id_modalidade)
);

-- 5. equipamento
CREATE TABLE equipamento (
    id_equipamento        INTEGER PRIMARY KEY AUTOINCREMENT,
    id_quadra             INTEGER NOT NULL REFERENCES quadra(id_quadra) ON DELETE CASCADE ON UPDATE CASCADE,
    nome_equipamento      TEXT NOT NULL CHECK (length(trim(nome_equipamento)) >= 2),
    quantidade_disponivel INTEGER NOT NULL CHECK (quantidade_disponivel >= 0),
    estado_conservacao    TEXT NOT NULL DEFAULT 'bom'
                          CHECK (estado_conservacao IN ('novo', 'bom', 'regular', 'manutencao')),
    UNIQUE (id_quadra, nome_equipamento)
);

-- 6. reserva
CREATE TABLE reserva (
    id_reserva        INTEGER PRIMARY KEY AUTOINCREMENT,
    id_usuario        INTEGER NOT NULL REFERENCES usuario(id_usuario) ON DELETE CASCADE ON UPDATE CASCADE,
    id_quadra         INTEGER NOT NULL REFERENCES quadra(id_quadra) ON DELETE CASCADE ON UPDATE CASCADE,
    id_modalidade     INTEGER NOT NULL REFERENCES modalidade(id_modalidade) ON DELETE CASCADE ON UPDATE CASCADE,
    data_reserva      TEXT NOT NULL,
    hora_inicio       TEXT NOT NULL,
    hora_fim          TEXT NOT NULL,
    tipo_prioridade   TEXT NOT NULL CHECK (tipo_prioridade IN ('P1', 'P2', 'P3')),
    num_participantes INTEGER NOT NULL CHECK (num_participantes > 0),
    status_reserva    TEXT NOT NULL DEFAULT 'confirmada'
                      CHECK (status_reserva IN ('confirmada', 'pendente', 'cancelada', 'concluida')),
    CHECK (hora_fim > hora_inicio)
);

-- 7. reserva_equipamento
CREATE TABLE reserva_equipamento (
    id_reserva            INTEGER NOT NULL REFERENCES reserva(id_reserva) ON DELETE CASCADE ON UPDATE CASCADE,
    id_equipamento        INTEGER NOT NULL REFERENCES equipamento(id_equipamento) ON DELETE CASCADE ON UPDATE CASCADE,
    quantidade_solicitada INTEGER NOT NULL CHECK (quantidade_solicitada > 0),
    PRIMARY KEY (id_reserva, id_equipamento)
);

CREATE INDEX idx_reserva_quadra_data ON reserva (id_quadra, data_reserva, hora_inicio, hora_fim);
CREATE INDEX idx_reserva_usuario     ON reserva (id_usuario, data_reserva);
CREATE INDEX idx_reserva_status      ON reserva (status_reserva, tipo_prioridade);
CREATE INDEX idx_equipamento_quadra  ON equipamento (id_quadra);

-- ============================================================================
-- TRIGGERS DE INTEGRIDADE NO SGBD (espelho das regras PL/pgSQL)
-- ============================================================================
CREATE TRIGGER trg_reserva_validar_insert
BEFORE INSERT ON reserva
FOR EACH ROW
WHEN NEW.status_reserva IN ('confirmada', 'pendente')
BEGIN
    SELECT RAISE(ABORT, 'Prioridade P1 (Aulas e Disciplinas) é exclusiva para usuários com vínculo docente.')
    WHERE NEW.tipo_prioridade = 'P1'
      AND (SELECT tipo_vinculo FROM usuario WHERE id_usuario = NEW.id_usuario) <> 'docente';

    SELECT RAISE(ABORT, 'A quadra selecionada está inativa para agendamentos.')
    WHERE (SELECT status_ativa FROM quadra WHERE id_quadra = NEW.id_quadra) = 0;

    SELECT RAISE(ABORT, 'Número de participantes excede a capacidade máxima da quadra.')
    WHERE NEW.num_participantes > (SELECT capacidade_pessoas FROM quadra WHERE id_quadra = NEW.id_quadra);

    SELECT RAISE(ABORT, 'Incompatibilidade física: a quadra não suporta a modalidade selecionada.')
    WHERE NOT EXISTS (
        SELECT 1 FROM quadra_modalidade
        WHERE id_quadra = NEW.id_quadra AND id_modalidade = NEW.id_modalidade
    );

    SELECT RAISE(ABORT, 'Conflito de horário com reserva existente de prioridade igual ou superior.')
    WHERE EXISTS (
        SELECT 1 FROM reserva r
        WHERE r.id_quadra = NEW.id_quadra
          AND r.data_reserva = NEW.data_reserva
          AND r.status_reserva IN ('confirmada', 'pendente')
          AND NEW.hora_inicio < r.hora_fim
          AND NEW.hora_fim > r.hora_inicio
          AND NEW.tipo_prioridade >= r.tipo_prioridade
    );
END;

CREATE TRIGGER trg_reserva_validar_update
BEFORE UPDATE ON reserva
FOR EACH ROW
WHEN NEW.status_reserva IN ('confirmada', 'pendente')
BEGIN
    SELECT RAISE(ABORT, 'Prioridade P1 (Aulas e Disciplinas) é exclusiva para usuários com vínculo docente.')
    WHERE NEW.tipo_prioridade = 'P1'
      AND (SELECT tipo_vinculo FROM usuario WHERE id_usuario = NEW.id_usuario) <> 'docente';

    SELECT RAISE(ABORT, 'A quadra selecionada está inativa para agendamentos.')
    WHERE (SELECT status_ativa FROM quadra WHERE id_quadra = NEW.id_quadra) = 0;

    SELECT RAISE(ABORT, 'Número de participantes excede a capacidade máxima da quadra.')
    WHERE NEW.num_participantes > (SELECT capacidade_pessoas FROM quadra WHERE id_quadra = NEW.id_quadra);

    SELECT RAISE(ABORT, 'Incompatibilidade física: a quadra não suporta a modalidade selecionada.')
    WHERE NOT EXISTS (
        SELECT 1 FROM quadra_modalidade
        WHERE id_quadra = NEW.id_quadra AND id_modalidade = NEW.id_modalidade
    );

    SELECT RAISE(ABORT, 'Conflito de horário com reserva existente de prioridade igual ou superior.')
    WHERE EXISTS (
        SELECT 1 FROM reserva r
        WHERE r.id_quadra = NEW.id_quadra
          AND r.data_reserva = NEW.data_reserva
          AND r.id_reserva <> NEW.id_reserva
          AND r.status_reserva IN ('confirmada', 'pendente')
          AND NEW.hora_inicio < r.hora_fim
          AND NEW.hora_fim > r.hora_inicio
          AND NEW.tipo_prioridade >= r.tipo_prioridade
    );
END;

CREATE TRIGGER trg_reserva_equipamento_insert
BEFORE INSERT ON reserva_equipamento
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'Equipamento incompatível: o item pertence a outra quadra.')
    WHERE (SELECT id_quadra FROM equipamento WHERE id_equipamento = NEW.id_equipamento)
       <> (SELECT id_quadra FROM reserva WHERE id_reserva = NEW.id_reserva);

    SELECT RAISE(ABORT, 'Equipamento em manutenção e indisponível para empréstimo.')
    WHERE (SELECT estado_conservacao FROM equipamento WHERE id_equipamento = NEW.id_equipamento) = 'manutencao';

    SELECT RAISE(ABORT, 'Quantidade solicitada excede o estoque disponível do equipamento neste horário.')
    WHERE (
        COALESCE((
            SELECT SUM(re.quantidade_solicitada)
            FROM reserva_equipamento re
            JOIN reserva r ON r.id_reserva = re.id_reserva
            JOIN reserva r_cur ON r_cur.id_reserva = NEW.id_reserva
            WHERE re.id_equipamento = NEW.id_equipamento
              AND r.id_reserva <> NEW.id_reserva
              AND r.data_reserva = r_cur.data_reserva
              AND r.status_reserva IN ('confirmada', 'pendente')
              AND r_cur.hora_inicio < r.hora_fim
              AND r_cur.hora_fim > r.hora_inicio
        ), 0) + NEW.quantidade_solicitada
    ) > (SELECT quantidade_disponivel FROM equipamento WHERE id_equipamento = NEW.id_equipamento);
END;

-- ============================================================================
-- VIEWS ANALÍTICAS
-- ============================================================================
CREATE VIEW vw_agenda_detalhada AS
SELECT
    r.id_reserva,
    r.data_reserva,
    r.hora_inicio,
    r.hora_fim,
    r.tipo_prioridade,
    CASE r.tipo_prioridade
        WHEN 'P1' THEN 'Alta (Aula/Disciplina)'
        WHEN 'P2' THEN 'Média (Projeto de Extensão)'
        WHEN 'P3' THEN 'Livre (Uso Recreativo)'
    END AS descricao_prioridade,
    r.num_participantes,
    r.status_reserva,
    u.id_usuario,
    u.nome AS nome_usuario,
    u.email AS email_usuario,
    u.matricula_ra,
    u.tipo_vinculo,
    q.id_quadra,
    q.nome_quadra,
    q.coberta,
    q.capacidade_pessoas,
    m.id_modalidade,
    m.nome_modalidade,
    COALESCE(
        GROUP_CONCAT(e.nome_equipamento || ' (x' || re.quantidade_solicitada || ')', ', '),
        'Sem equipamentos solicitados'
    ) AS equipamentos_solicitados
FROM reserva r
JOIN usuario u    ON u.id_usuario = r.id_usuario
JOIN quadra q     ON q.id_quadra = r.id_quadra
JOIN modalidade m ON m.id_modalidade = r.id_modalidade
LEFT JOIN reserva_equipamento re ON re.id_reserva = r.id_reserva
LEFT JOIN equipamento e          ON e.id_equipamento = re.id_equipamento
GROUP BY r.id_reserva;

CREATE VIEW vw_quadras_compatibilidade AS
SELECT
    q.id_quadra,
    q.nome_quadra,
    q.coberta,
    q.capacidade_pessoas,
    q.status_ativa,
    COALESCE((
        SELECT GROUP_CONCAT(m.nome_modalidade, ', ')
        FROM quadra_modalidade qm
        JOIN modalidade m ON m.id_modalidade = qm.id_modalidade
        WHERE qm.id_quadra = q.id_quadra
    ), 'Nenhuma') AS modalidades_suportadas,
    (SELECT COUNT(*) FROM quadra_modalidade qm WHERE qm.id_quadra = q.id_quadra) AS total_modalidades,
    (SELECT COUNT(*) FROM equipamento e WHERE e.id_quadra = q.id_quadra) AS total_itens_equipamento
FROM quadra q;

CREATE VIEW vw_estatisticas_uso AS
SELECT
    q.id_quadra,
    q.nome_quadra,
    COUNT(r.id_reserva) AS total_reservas,
    SUM(CASE WHEN r.status_reserva = 'confirmada' THEN 1 ELSE 0 END) AS confirmadas,
    SUM(CASE WHEN r.status_reserva = 'pendente' THEN 1 ELSE 0 END) AS pendentes,
    SUM(CASE WHEN r.status_reserva = 'concluida' THEN 1 ELSE 0 END) AS concluidas,
    SUM(CASE WHEN r.status_reserva = 'cancelada' THEN 1 ELSE 0 END) AS canceladas,
    SUM(CASE WHEN r.tipo_prioridade = 'P1' THEN 1 ELSE 0 END) AS total_p1,
    SUM(CASE WHEN r.tipo_prioridade = 'P2' THEN 1 ELSE 0 END) AS total_p2,
    SUM(CASE WHEN r.tipo_prioridade = 'P3' THEN 1 ELSE 0 END) AS total_p3
FROM quadra q
LEFT JOIN reserva r ON r.id_quadra = q.id_quadra
GROUP BY q.id_quadra, q.nome_quadra
ORDER BY q.id_quadra;

-- ============================================================================
-- POVOAMENTO INICIAL (Idêntico ao 03_seed.sql do PostgreSQL)
-- ============================================================================
INSERT INTO usuario (nome, email, matricula_ra, tipo_vinculo) VALUES
    ('Lucas Abdala Martins',      'lucas.abdala@unesp.br',      '202410018', 'aluno'),
    ('Prof. Dr. Ricardo Mendes',  'ricardo.mendes@unesp.br',    'DOC-4091',  'docente'),
    ('Profa. Dra. Camila Duarte', 'camila.duarte@unesp.br',     'DOC-4128',  'docente'),
    ('Mariana Costa Oliveira',    'mariana.costa@unesp.br',     '202310442', 'aluno'),
    ('Gabriel Henrique Silva',    'gabriel.silva@unesp.br',     '202510119', 'aluno'),
    ('Carlos Eduardo Nogueira',   'carlos.nogueira@unesp.br',   'SRV-8820',  'servidor'),
    ('Fernanda Almeida Prado',    'fernanda.prado@unesp.br',    'SRV-8904',  'servidor');

INSERT INTO quadra (nome_quadra, coberta, capacidade_pessoas, status_ativa) VALUES
    ('Quadra 01 — Ginásio Principal (Madeira)', 1, 40, 1),
    ('Quadra 02 — Poliesportiva Externa (Cimento)', 0, 30, 1),
    ('Quadra 03 — Arena de Areia UNESP (Areia)', 0, 20, 1),
    ('Quadra 04 — Quadra de Tênis Oficial (Saibro)', 0, 8, 1),
    ('Quadra 05 — Ginásio Anexo Multiuso (Epóxi)', 1, 35, 1);

INSERT INTO modalidade (nome_modalidade) VALUES
    ('Basquete'),
    ('Futebol'),
    ('Handebol'),
    ('Tênis'),
    ('Vôlei'),
    ('Vôlei de Areia');

INSERT INTO quadra_modalidade (id_quadra, id_modalidade)
SELECT q.id_quadra, m.id_modalidade
FROM quadra q, modalidade m
WHERE q.nome_quadra LIKE 'Quadra 01%'
  AND m.nome_modalidade IN ('Basquete', 'Futebol', 'Handebol', 'Vôlei');

INSERT INTO quadra_modalidade (id_quadra, id_modalidade)
SELECT q.id_quadra, m.id_modalidade
FROM quadra q, modalidade m
WHERE q.nome_quadra LIKE 'Quadra 02%'
  AND m.nome_modalidade IN ('Basquete', 'Futebol', 'Handebol', 'Tênis');

INSERT INTO quadra_modalidade (id_quadra, id_modalidade)
SELECT q.id_quadra, m.id_modalidade
FROM quadra q, modalidade m
WHERE q.nome_quadra LIKE 'Quadra 03%'
  AND m.nome_modalidade IN ('Vôlei de Areia');

INSERT INTO quadra_modalidade (id_quadra, id_modalidade)
SELECT q.id_quadra, m.id_modalidade
FROM quadra q, modalidade m
WHERE q.nome_quadra LIKE 'Quadra 04%'
  AND m.nome_modalidade IN ('Tênis');

INSERT INTO quadra_modalidade (id_quadra, id_modalidade)
SELECT q.id_quadra, m.id_modalidade
FROM quadra q, modalidade m
WHERE q.nome_quadra LIKE 'Quadra 05%'
  AND m.nome_modalidade IN ('Basquete', 'Futebol', 'Handebol', 'Tênis', 'Vôlei');

INSERT INTO equipamento (id_quadra, nome_equipamento, quantidade_disponivel, estado_conservacao) VALUES
    (1, 'Rede de Vôlei Oficial',               2, 'bom'),
    (1, 'Postes Telescópicos de Vôlei',        2, 'novo'),
    (1, 'Par de Tabelas Hidráulicas Basquete', 1, 'bom'),
    (1, 'Redes de Gol Futsal/Handebol',        2, 'regular'),
    (2, 'Redes de Gol Externa',                2, 'bom'),
    (2, 'Rede de Tênis Externa',               1, 'regular'),
    (2, 'Postes Móveis de Tênis',              2, 'bom'),
    (3, 'Rede de Vôlei de Areia',              2, 'novo'),
    (3, 'Postes de Alumínio para Areia',       4, 'bom'),
    (3, 'Fitas de Marcação Oficial Areia',     2, 'bom'),
    (4, 'Rede de Tênis Saibro',                1, 'novo'),
    (4, 'Postes de Tênis Fixos com Catraca',   2, 'novo'),
    (4, 'Vassourão Nivelador de Saibro',       2, 'bom'),
    (5, 'Rede de Vôlei Multiuso',              1, 'novo'),
    (5, 'Postes Móveis Multiuso',              2, 'novo'),
    (5, 'Rede de Tênis Indoor',                1, 'bom'),
    (5, 'Redes de Baliza Handebol',            2, 'manutencao');

INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes, status_reserva) VALUES
    (2, 1, 1, date('now', 'localtime', '-2 days'), '08:00', '10:00', 'P1', 28, 'concluida'),
    (1, 3, 6, date('now', 'localtime', '-1 day'),  '17:00', '19:00', 'P3', 8,  'concluida'),
    (3, 1, 3, date('now', 'localtime'),            '10:00', '12:00', 'P1', 30, 'confirmada'),
    (6, 5, 5, date('now', 'localtime'),            '14:00', '16:00', 'P2', 18, 'confirmada'),
    (1, 3, 6, date('now', 'localtime'),            '16:00', '18:00', 'P3', 10, 'confirmada'),
    (4, 4, 4, date('now', 'localtime'),            '18:00', '19:30', 'P3', 4,  'confirmada'),
    (5, 2, 2, date('now', 'localtime', '+1 day'),  '18:00', '20:00', 'P2', 20, 'pendente'),
    (7, 2, 2, date('now', 'localtime'),            '19:00', '21:00', 'P3', 14, 'cancelada');

INSERT INTO reserva_equipamento (id_reserva, id_equipamento, quantidade_solicitada) VALUES
    (1, 3, 1),
    (2, 8, 1),
    (2, 9, 2),
    (3, 4, 2),
    (4, 14, 1),
    (4, 15, 2),
    (5, 8, 1),
    (5, 10, 1),
    (6, 11, 1),
    (6, 12, 2),
    (7, 5, 2);
