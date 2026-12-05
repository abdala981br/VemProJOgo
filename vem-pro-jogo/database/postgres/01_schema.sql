-- ============================================================================
-- VEM PRO JOGO - Sistema de Agendamento das Quadras da UNESP
-- Script 01: Modelagem Física (DDL) - PostgreSQL 15+
-- Autor: Lucas Abdala Martins
-- Disciplina: Laboratório de Banco de Dados - UNESP
-- ============================================================================

-- Limpeza segura para reexecução em ambiente de laboratório
DROP TABLE IF EXISTS reserva_equipamento CASCADE;
DROP TABLE IF EXISTS reserva CASCADE;
DROP TABLE IF EXISTS equipamento CASCADE;
DROP TABLE IF EXISTS quadra_modalidade CASCADE;
DROP TABLE IF EXISTS modalidade CASCADE;
DROP TABLE IF EXISTS quadra CASCADE;
DROP TABLE IF EXISTS sessao CASCADE;
DROP TABLE IF EXISTS usuario_credencial CASCADE;
DROP TABLE IF EXISTS usuario CASCADE;

-- ============================================================================
-- 1. TABELA: usuario
-- Armazena alunos, docentes e servidores técnicos da UNESP.
-- ============================================================================
CREATE TABLE usuario (
    id_usuario   SERIAL       PRIMARY KEY,
    nome         VARCHAR(120) NOT NULL CHECK (char_length(trim(nome)) >= 3),
    email        VARCHAR(160) NOT NULL UNIQUE
                 CHECK (email ~* '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$'),
    matricula_ra VARCHAR(30)  NOT NULL UNIQUE CHECK (char_length(trim(matricula_ra)) >= 4),
    tipo_vinculo VARCHAR(20)  NOT NULL
                 CHECK (tipo_vinculo IN ('aluno', 'docente', 'servidor'))
);

COMMENT ON TABLE usuario IS 'Usuários da comunidade acadêmica da UNESP habilitados para agendamento.';
COMMENT ON COLUMN usuario.tipo_vinculo IS 'Vínculo institucional: aluno, docente ou servidor.';

-- ============================================================================
-- 1.1 TABELA: usuario_credencial (Autenticação, Perfil e Prioridade de Pedidos)
-- ============================================================================
CREATE TABLE usuario_credencial (
    id_usuario        INTEGER      PRIMARY KEY
                      REFERENCES usuario(id_usuario) ON DELETE CASCADE ON UPDATE CASCADE,
    login             VARCHAR(40)  NOT NULL UNIQUE,
    senha_hash        TEXT         NOT NULL,
    perfil            VARCHAR(20)  NOT NULL DEFAULT 'usuario'
                      CHECK (perfil IN ('admin', 'usuario')),
    prioridade_padrao VARCHAR(2)   NOT NULL DEFAULT 'P3'
                      CHECK (prioridade_padrao IN ('P1', 'P2', 'P3')),
    ativo             BOOLEAN      NOT NULL DEFAULT TRUE,
    criado_em         TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE usuario_credencial IS 'Credenciais de login, perfil de acesso (admin/usuário) e prioridade padrão aplicada aos pedidos.';
COMMENT ON COLUMN usuario_credencial.senha_hash IS 'Hash PBKDF2-HMAC-SHA256 com salt; a senha em texto nunca é persistida.';

-- ============================================================================
-- 1.2 TABELA: sessao (Tokens de autenticação com expiração)
-- ============================================================================
CREATE TABLE sessao (
    token      TEXT      PRIMARY KEY,
    id_usuario INTEGER   NOT NULL
               REFERENCES usuario(id_usuario) ON DELETE CASCADE ON UPDATE CASCADE,
    criado_em  TIMESTAMP NOT NULL,
    expira_em  TIMESTAMP NOT NULL
);

CREATE INDEX idx_sessao_usuario ON sessao (id_usuario);
CREATE INDEX idx_sessao_expira  ON sessao (expira_em);

COMMENT ON TABLE sessao IS 'Sessões autenticadas do sistema (tokens opacos com validade de 12 horas).';

-- ============================================================================
-- 2. TABELA: quadra
-- Cadastro físico das quadras esportivas e arenas do campus.
-- ============================================================================
CREATE TABLE quadra (
    id_quadra          SERIAL       PRIMARY KEY,
    nome_quadra        VARCHAR(100) NOT NULL UNIQUE CHECK (char_length(trim(nome_quadra)) >= 3),
    coberta            BOOLEAN      NOT NULL DEFAULT FALSE,
    capacidade_pessoas INTEGER      NOT NULL CHECK (capacidade_pessoas > 0),
    status_ativa       BOOLEAN      NOT NULL DEFAULT TRUE
);

COMMENT ON TABLE quadra IS 'Espaços físicos esportivos (areia, cimento, madeira, saibro, epóxi).';

-- ============================================================================
-- 3. TABELA: modalidade
-- Catálogo oficial das modalidades esportivas suportadas no campus.
-- ============================================================================
CREATE TABLE modalidade (
    id_modalidade   SERIAL      PRIMARY KEY,
    nome_modalidade VARCHAR(60) NOT NULL UNIQUE CHECK (char_length(trim(nome_modalidade)) >= 2)
);

COMMENT ON TABLE modalidade IS 'Modalidades esportivas praticáveis nas quadras da UNESP.';

-- ============================================================================
-- 4. TABELA: quadra_modalidade (Relação N:N "Suporta")
-- Garante compatibilidade física entre quadra e modalidade esportiva.
-- ============================================================================
CREATE TABLE quadra_modalidade (
    id_quadra     INTEGER NOT NULL
                  REFERENCES quadra(id_quadra) ON DELETE CASCADE ON UPDATE CASCADE,
    id_modalidade INTEGER NOT NULL
                  REFERENCES modalidade(id_modalidade) ON DELETE CASCADE ON UPDATE CASCADE,
    PRIMARY KEY (id_quadra, id_modalidade)
);

COMMENT ON TABLE quadra_modalidade IS 'Mapeamento N:N de compatibilidade física entre quadra e modalidade.';

-- ============================================================================
-- 5. TABELA: equipamento
-- Itens de apoio fixos/móveis vinculados diretamente a uma quadra (redes, postes).
-- ============================================================================
CREATE TABLE equipamento (
    id_equipamento        SERIAL       PRIMARY KEY,
    id_quadra             INTEGER      NOT NULL
                          REFERENCES quadra(id_quadra) ON DELETE CASCADE ON UPDATE CASCADE,
    nome_equipamento      VARCHAR(100) NOT NULL CHECK (char_length(trim(nome_equipamento)) >= 2),
    quantidade_disponivel INTEGER      NOT NULL CHECK (quantidade_disponivel >= 0),
    estado_conservacao    VARCHAR(20)  NOT NULL DEFAULT 'bom'
                          CHECK (estado_conservacao IN ('novo', 'bom', 'regular', 'manutencao')),
    CONSTRAINT uq_equipamento_quadra UNIQUE (id_quadra, nome_equipamento)
);

COMMENT ON TABLE equipamento IS 'Equipamentos de suporte fixos ou móveis pertencentes a uma quadra.';

-- ============================================================================
-- 6. TABELA: reserva
-- Registro central de agendamentos, prioridades (P1/P2/P3) e ciclo de status.
-- ============================================================================
CREATE TABLE reserva (
    id_reserva        SERIAL      PRIMARY KEY,
    id_usuario        INTEGER     NOT NULL
                      REFERENCES usuario(id_usuario) ON DELETE CASCADE ON UPDATE CASCADE,
    id_quadra         INTEGER     NOT NULL
                      REFERENCES quadra(id_quadra) ON DELETE CASCADE ON UPDATE CASCADE,
    id_modalidade     INTEGER     NOT NULL
                      REFERENCES modalidade(id_modalidade) ON DELETE CASCADE ON UPDATE CASCADE,
    data_reserva      DATE        NOT NULL,
    hora_inicio       TIME        NOT NULL,
    hora_fim          TIME        NOT NULL,
    tipo_prioridade   VARCHAR(10) NOT NULL
                      CHECK (tipo_prioridade IN ('P1', 'P2', 'P3')),
    num_participantes INTEGER     NOT NULL CHECK (num_participantes > 0),
    status_reserva    VARCHAR(20) NOT NULL DEFAULT 'confirmada'
                      CHECK (status_reserva IN ('confirmada', 'pendente', 'cancelada', 'concluida')),
    CONSTRAINT chk_reserva_intervalo_valido CHECK (hora_fim > hora_inicio)
);

COMMENT ON TABLE reserva IS 'Agendamentos de quadras com prioridade institucional e ciclo completo de status.';
COMMENT ON COLUMN reserva.tipo_prioridade IS 'P1: Aulas/Disciplinas (Alta), P2: Projetos de Extensão (Média), P3: Uso Recreativo (Livre).';

-- ============================================================================
-- 7. TABELA: reserva_equipamento (Relação N:N "Solicita")
-- Vincula equipamentos de apoio específicos e quantidades a uma reserva.
-- ============================================================================
CREATE TABLE reserva_equipamento (
    id_reserva            INTEGER NOT NULL
                          REFERENCES reserva(id_reserva) ON DELETE CASCADE ON UPDATE CASCADE,
    id_equipamento        INTEGER NOT NULL
                          REFERENCES equipamento(id_equipamento) ON DELETE CASCADE ON UPDATE CASCADE,
    quantidade_solicitada INTEGER NOT NULL CHECK (quantidade_solicitada > 0),
    PRIMARY KEY (id_reserva, id_equipamento)
);

COMMENT ON TABLE reserva_equipamento IS 'Relação N:N entre reserva e equipamentos de suporte solicitados.';

-- ============================================================================
-- ÍNDICES PARA PERFORMANCE DE CONSULTAS E DETECÇÃO DE CONFLITOS
-- ============================================================================
CREATE INDEX idx_reserva_quadra_data ON reserva (id_quadra, data_reserva, hora_inicio, hora_fim);
CREATE INDEX idx_reserva_usuario     ON reserva (id_usuario, data_reserva);
CREATE INDEX idx_reserva_status      ON reserva (status_reserva, tipo_prioridade);
CREATE INDEX idx_equipamento_quadra  ON equipamento (id_quadra);
CREATE INDEX idx_quadra_modalidade_m ON quadra_modalidade (id_modalidade, id_quadra);
