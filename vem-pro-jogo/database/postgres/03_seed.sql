-- ============================================================================
-- VEM PRO JOGO - Sistema de Agendamento das Quadras da UNESP
-- Script 03: Povoamento Inicial (5 Quadras, 6 Modalidades, Equipamentos, Usuários, Reservas)
-- ============================================================================

BEGIN;

-- ============================================================================
-- 1. USUÁRIOS (Alunos, Docentes e Servidores Técnicos)
-- ============================================================================
INSERT INTO usuario (nome, email, matricula_ra, tipo_vinculo) VALUES
    ('Lucas Abdala Martins',      'lucas.abdala@unesp.br',      '202410018', 'aluno'),
    ('Prof. Dr. Ricardo Mendes',  'ricardo.mendes@unesp.br',    'DOC-4091',  'docente'),
    ('Profa. Dra. Camila Duarte', 'camila.duarte@unesp.br',     'DOC-4128',  'docente'),
    ('Mariana Costa Oliveira',    'mariana.costa@unesp.br',     '202310442', 'aluno'),
    ('Gabriel Henrique Silva',    'gabriel.silva@unesp.br',     '202510119', 'aluno'),
    ('Carlos Eduardo Nogueira',   'carlos.nogueira@unesp.br',   'SRV-8820',  'servidor'),
    ('Fernanda Almeida Prado',    'fernanda.prado@unesp.br',    'SRV-8904',  'servidor');

-- ============================================================================
-- 1.1 CREDENCIAIS DE ACESSO (perfil + prioridade padrão dos pedidos)
--     Senhas armazenadas apenas como hash PBKDF2-HMAC-SHA256 com salt.
--     Contas: secretaria/admin123, ricardo|camila/docente123,
--             fernanda/servidor123, lucas|mariana|gabriel/aluno123
-- ============================================================================
INSERT INTO usuario_credencial
    (id_usuario, login, senha_hash, perfil, prioridade_padrao, ativo)
SELECT u.id_usuario, v.login, v.senha_hash, v.perfil, v.prioridade_padrao, TRUE
  FROM usuario u
  JOIN (VALUES
    ('carlos.nogueira@unesp.br', 'secretaria',
     'pbkdf2_sha256$180000$b7449b62f6a487a239e86b44de617c13$5395708467a170becc37969a1513e37b4f1f482fd59e7ee26e93a0fe39fedf35',
     'admin', 'P2'),
    ('ricardo.mendes@unesp.br', 'ricardo',
     'pbkdf2_sha256$180000$d142635579d6f9eff4e80aafcaa03908$59307297b468d65e480f313957df921d79880de3e3fe17be3f85ae2c4511db26',
     'usuario', 'P1'),
    ('camila.duarte@unesp.br', 'camila',
     'pbkdf2_sha256$180000$caac3ec5b30e8a8a6c0243eb37695946$4d8ce8888c43c4886e8b510fe7192c82de6ec6e81fc03da774d95368d85d8301',
     'usuario', 'P1'),
    ('fernanda.prado@unesp.br', 'fernanda',
     'pbkdf2_sha256$180000$eaec02976490e521784bdcd8a7d98e37$0d3486bf4216158cd437cc8816ea4a60e8c2b04015339c017962a6d5bb4e0617',
     'usuario', 'P2'),
    ('lucas.abdala@unesp.br', 'lucas',
     'pbkdf2_sha256$180000$111162c1af211f17b8a4dd8defe79110$9e7b9fe10826f12a5d5b88e7d3a4aa49a921bbd4eb30d87a6878860e314855ac',
     'usuario', 'P3'),
    ('mariana.costa@unesp.br', 'mariana',
     'pbkdf2_sha256$180000$1ba2d12b8119dacf5dc6879575e24835$80f7d2da4ff22c294c13d3afbc7618efd47d11d770f0a3ce5a88de5cc4ecbe40',
     'usuario', 'P3'),
    ('gabriel.silva@unesp.br', 'gabriel',
     'pbkdf2_sha256$180000$ee2cca58175002aca5f38495b4fa2715$14abc50a82af33bdf7a174c8fbb60c88bba7a392c2380901fbb4fcd9cf0161cc',
     'usuario', 'P3')
  ) AS v(email, login, senha_hash, perfil, prioridade_padrao)
    ON lower(u.email) = lower(v.email);

-- ============================================================================
-- 2. QUADRAS (5 Quadras testadas cobrindo os 5 pisos dos slides:
--    madeira, cimento, areia, saibro, epóxi)
-- ============================================================================
INSERT INTO quadra (nome_quadra, coberta, capacidade_pessoas, status_ativa) VALUES
    ('Quadra 01 — Ginásio Principal (Madeira)', TRUE,  40, TRUE),
    ('Quadra 02 — Poliesportiva Externa (Cimento)', FALSE, 30, TRUE),
    ('Quadra 03 — Arena de Areia UNESP (Areia)', FALSE, 20, TRUE),
    ('Quadra 04 — Quadra de Tênis Oficial (Saibro)', FALSE, 8,  TRUE),
    ('Quadra 05 — Ginásio Anexo Multiuso (Epóxi)', TRUE,  35, TRUE);

-- ============================================================================
-- 3. MODALIDADES (6 Modalidades esportivas)
-- ============================================================================
INSERT INTO modalidade (nome_modalidade) VALUES
    ('Basquete'),
    ('Futebol'),
    ('Handebol'),
    ('Tênis'),
    ('Vôlei'),
    ('Vôlei de Areia');

-- ============================================================================
-- 4. COMPATIBILIDADE QUADRA x MODALIDADE (quadra_modalidade)
-- ============================================================================
-- Quadra 01 (Madeira): Basquete, Futebol, Handebol, Vôlei
INSERT INTO quadra_modalidade (id_quadra, id_modalidade)
SELECT q.id_quadra, m.id_modalidade
  FROM quadra q, modalidade m
 WHERE q.nome_quadra LIKE 'Quadra 01%'
   AND m.nome_modalidade IN ('Basquete', 'Futebol', 'Handebol', 'Vôlei');

-- Quadra 02 (Cimento): Basquete, Futebol, Handebol, Tênis
INSERT INTO quadra_modalidade (id_quadra, id_modalidade)
SELECT q.id_quadra, m.id_modalidade
  FROM quadra q, modalidade m
 WHERE q.nome_quadra LIKE 'Quadra 02%'
   AND m.nome_modalidade IN ('Basquete', 'Futebol', 'Handebol', 'Tênis');

-- Quadra 03 (Areia): Vôlei de Areia
INSERT INTO quadra_modalidade (id_quadra, id_modalidade)
SELECT q.id_quadra, m.id_modalidade
  FROM quadra q, modalidade m
 WHERE q.nome_quadra LIKE 'Quadra 03%'
   AND m.nome_modalidade IN ('Vôlei de Areia');

-- Quadra 04 (Saibro): Tênis
INSERT INTO quadra_modalidade (id_quadra, id_modalidade)
SELECT q.id_quadra, m.id_modalidade
  FROM quadra q, modalidade m
 WHERE q.nome_quadra LIKE 'Quadra 04%'
   AND m.nome_modalidade IN ('Tênis');

-- Quadra 05 (Epóxi): Basquete, Futebol, Handebol, Tênis, Vôlei
INSERT INTO quadra_modalidade (id_quadra, id_modalidade)
SELECT q.id_quadra, m.id_modalidade
  FROM quadra q, modalidade m
 WHERE q.nome_quadra LIKE 'Quadra 05%'
   AND m.nome_modalidade IN ('Basquete', 'Futebol', 'Handebol', 'Tênis', 'Vôlei');

-- ============================================================================
-- 5. EQUIPAMENTOS DE APOIO FIXOS/MÓVEIS POR QUADRA
-- ============================================================================
-- Quadra 01 (Madeira)
INSERT INTO equipamento (id_quadra, nome_equipamento, quantidade_disponivel, estado_conservacao) VALUES
    (1, 'Rede de Vôlei Oficial',             2, 'bom'),
    (1, 'Postes Telescópicos de Vôlei',      2, 'novo'),
    (1, 'Par de Tabelas Hidráulicas Basquete', 1, 'bom'),
    (1, 'Redes de Gol Futsal/Handebol',      2, 'regular');

-- Quadra 02 (Cimento)
INSERT INTO equipamento (id_quadra, nome_equipamento, quantidade_disponivel, estado_conservacao) VALUES
    (2, 'Redes de Gol Externa',              2, 'bom'),
    (2, 'Rede de Tênis Externa',             1, 'regular'),
    (2, 'Postes Móveis de Tênis',            2, 'bom');

-- Quadra 03 (Areia)
INSERT INTO equipamento (id_quadra, nome_equipamento, quantidade_disponivel, estado_conservacao) VALUES
    (3, 'Rede de Vôlei de Areia',            2, 'novo'),
    (3, 'Postes de Alumínio para Areia',     4, 'bom'),
    (3, 'Fitas de Marcação Oficial Areia',   2, 'bom');

-- Quadra 04 (Saibro)
INSERT INTO equipamento (id_quadra, nome_equipamento, quantidade_disponivel, estado_conservacao) VALUES
    (4, 'Rede de Tênis Saibro',              1, 'novo'),
    (4, 'Postes de Tênis Fixos com Catraca', 2, 'novo'),
    (4, 'Vassourão Nivelador de Saibro',     2, 'bom');

-- Quadra 05 (Epóxi)
INSERT INTO equipamento (id_quadra, nome_equipamento, quantidade_disponivel, estado_conservacao) VALUES
    (5, 'Rede de Vôlei Multiuso',            1, 'novo'),
    (5, 'Postes Móveis Multiuso',            2, 'novo'),
    (5, 'Rede de Tênis Indoor',              1, 'bom'),
    (5, 'Redes de Baliza Handebol',          2, 'manutencao');

-- ============================================================================
-- 6. RESERVAS DE EXEMPLO (Ciclo completo: confirmada, pendente, cancelada, concluida)
-- ============================================================================
-- Reserva 1 (Concluída no passado): P1 Aula de Basquete (Docente Ricardo) na Quadra 01
INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes, status_reserva)
VALUES (2, 1, 1, CURRENT_DATE - INTERVAL '2 days', '08:00', '10:00', 'P1', 28, 'concluida');

-- Reserva 2 (Concluída no passado): P3 Recreativo Vôlei de Areia (Lucas) na Quadra 03
INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes, status_reserva)
VALUES (1, 3, 6, CURRENT_DATE - INTERVAL '1 day', '17:00', '19:00', 'P3', 8, 'concluida');

-- Reserva 3 (Confirmada Hoje): P1 Aula de Handebol (Docente Camila) na Quadra 01
INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes, status_reserva)
VALUES (3, 1, 3, CURRENT_DATE, '10:00', '12:00', 'P1', 30, 'confirmada');

-- Reserva 4 (Confirmada Hoje): P2 Projeto de Extensão Vôlei (Servidor Carlos) na Quadra 05
INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes, status_reserva)
VALUES (6, 5, 5, CURRENT_DATE, '14:00', '16:00', 'P2', 18, 'confirmada');

-- Reserva 5 (Confirmada Hoje): P3 Recreativo Vôlei de Areia (Lucas) na Quadra 03
INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes, status_reserva)
VALUES (1, 3, 6, CURRENT_DATE, '16:00', '18:00', 'P3', 10, 'confirmada');

-- Reserva 6 (Confirmada Hoje): P3 Recreativo Tênis (Mariana) na Quadra 04 Saibro
INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes, status_reserva)
VALUES (4, 4, 4, CURRENT_DATE, '18:00', '19:30', 'P3', 4, 'confirmada');

-- Reserva 7 (Pendente Amanhã): P2 Treino Extensão Futebol (Gabriel - aluno aguardando confirmação) na Quadra 02
INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes, status_reserva)
VALUES (5, 2, 2, CURRENT_DATE + INTERVAL '1 day', '18:00', '20:00', 'P2', 20, 'pendente');

-- Reserva 8 (Cancelada Hoje): P3 Futebol na Quadra 02 (Fernanda cancelou previamente)
INSERT INTO reserva (id_usuario, id_quadra, id_modalidade, data_reserva, hora_inicio, hora_fim, tipo_prioridade, num_participantes, status_reserva)
VALUES (7, 2, 2, CURRENT_DATE, '19:00', '21:00', 'P3', 14, 'cancelada');

-- ============================================================================
-- 7. EQUIPAMENTOS SOLICITADOS NAS RESERVAS (reserva_equipamento)
-- ============================================================================
INSERT INTO reserva_equipamento (id_reserva, id_equipamento, quantidade_solicitada) VALUES
    (1, 3, 1),  -- Reserva 1 (Quadra 01 Basquete) -> Par de Tabelas Hidráulicas Basquete
    (2, 8, 1),  -- Reserva 2 (Quadra 03 Areia) -> Rede de Vôlei de Areia
    (2, 9, 2),  -- Reserva 2 (Quadra 03 Areia) -> Postes de Alumínio para Areia
    (3, 4, 2),  -- Reserva 3 (Quadra 01 Handebol) -> Redes de Gol Futsal/Handebol
    (4, 14, 1), -- Reserva 4 (Quadra 05 Vôlei) -> Rede de Vôlei Multiuso
    (4, 15, 2), -- Reserva 4 (Quadra 05 Vôlei) -> Postes Móveis Multiuso
    (5, 8, 1),  -- Reserva 5 (Quadra 03 Areia) -> Rede de Vôlei de Areia
    (5, 10, 1), -- Reserva 5 (Quadra 03 Areia) -> Fitas de Marcação Oficial Areia
    (6, 11, 1), -- Reserva 6 (Quadra 04 Saibro) -> Rede de Tênis Saibro
    (6, 12, 2), -- Reserva 6 (Quadra 04 Saibro) -> Postes de Tênis Fixos com Catraca
    (7, 5, 2);  -- Reserva 7 (Quadra 02 Cimento) -> Redes de Gol Externa

COMMIT;
