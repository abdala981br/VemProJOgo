-- ============================================================================
-- VEM PRO JOGO - Sistema de Agendamento das Quadras da UNESP
-- Script 04: Consultas SQL de Demonstração e Relatórios Gerenciais
-- ============================================================================

-- Q1. Agenda completa com usuário, quadra, modalidade e equipamentos solicitados
SELECT *
  FROM vw_agenda_detalhada
 ORDER BY data_reserva DESC, hora_inicio ASC;

-- Q2. Matriz de compatibilidade física entre quadras e modalidades (N:N)
SELECT
    q.id_quadra,
    q.nome_quadra,
    CASE WHEN q.coberta THEN 'Coberta' ELSE 'Descoberta' END AS cobertura,
    q.capacidade_pessoas,
    STRING_AGG(m.nome_modalidade, ', ' ORDER BY m.nome_modalidade) AS modalidades_compativeis
  FROM quadra q
  JOIN quadra_modalidade qm ON qm.id_quadra = q.id_quadra
  JOIN modalidade m         ON m.id_modalidade = qm.id_modalidade
 WHERE q.status_ativa = TRUE
 GROUP BY q.id_quadra, q.nome_quadra, q.coberta, q.capacidade_pessoas
 ORDER BY q.id_quadra;

-- Q3. Quadras disponíveis para uma modalidade específica ('Tênis') em um horário
-- Exemplo: hoje das 16:00 às 17:30
SELECT
    q.id_quadra,
    q.nome_quadra,
    q.capacidade_pessoas,
    q.coberta
  FROM quadra q
  JOIN quadra_modalidade qm ON qm.id_quadra = q.id_quadra
  JOIN modalidade m         ON m.id_modalidade = qm.id_modalidade
 WHERE m.nome_modalidade = 'Tênis'
   AND q.status_ativa = TRUE
   AND NOT EXISTS (
       SELECT 1
         FROM reserva r
        WHERE r.id_quadra = q.id_quadra
          AND r.data_reserva = CURRENT_DATE
          AND r.status_reserva IN ('confirmada', 'pendente')
          AND TIME '16:00' < r.hora_fim
          AND TIME '17:30' > r.hora_inicio
   )
 ORDER BY q.nome_quadra;

-- Q4. Ranking de ocupação das quadras por prioridade (P1, P2, P3)
SELECT
    q.nome_quadra,
    COUNT(r.id_reserva) AS total_agendamentos,
    SUM(CASE WHEN r.tipo_prioridade = 'P1' THEN 1 ELSE 0 END) AS aulas_p1,
    SUM(CASE WHEN r.tipo_prioridade = 'P2' THEN 1 ELSE 0 END) AS extensao_p2,
    SUM(CASE WHEN r.tipo_prioridade = 'P3' THEN 1 ELSE 0 END) AS recreativo_p3,
    COALESCE(SUM(r.num_participantes), 0) AS total_participantes_atendidos
  FROM quadra q
  LEFT JOIN reserva r
    ON r.id_quadra = q.id_quadra
   AND r.status_reserva <> 'cancelada'
 GROUP BY q.id_quadra, q.nome_quadra
 ORDER BY total_agendamentos DESC, q.nome_quadra;

-- Q5. Usuários mais ativos e seu vínculo institucional
SELECT
    u.id_usuario,
    u.nome,
    u.tipo_vinculo,
    u.matricula_ra,
    COUNT(r.id_reserva) AS total_reservas,
    SUM(CASE WHEN r.status_reserva = 'cancelada' THEN 1 ELSE 0 END) AS cancelamentos
  FROM usuario u
  LEFT JOIN reserva r ON r.id_usuario = u.id_usuario
 GROUP BY u.id_usuario, u.nome, u.tipo_vinculo, u.matricula_ra
 ORDER BY total_reservas DESC, u.nome;

-- Q6. Auditoria de equipamentos por quadra (incluindo itens em manutenção e uso acumulado)
SELECT
    q.nome_quadra,
    e.nome_equipamento,
    e.quantidade_disponivel,
    e.estado_conservacao,
    COALESCE(SUM(re.quantidade_solicitada), 0) AS total_emprestimos_registrados
  FROM equipamento e
  JOIN quadra q ON q.id_quadra = e.id_quadra
  LEFT JOIN reserva_equipamento re ON re.id_equipamento = e.id_equipamento
 GROUP BY q.nome_quadra, e.id_equipamento, e.nome_equipamento, e.quantidade_disponivel, e.estado_conservacao
 ORDER BY q.nome_quadra, e.nome_equipamento;

-- Q7. Demanda por modalidade esportiva e taxa de comparecimento/conclusão
SELECT
    m.nome_modalidade,
    COUNT(r.id_reserva) AS total_reservas,
    ROUND(AVG(r.num_participantes), 1) AS media_participantes,
    SUM(CASE WHEN r.status_reserva = 'confirmada' THEN 1 ELSE 0 END) AS confirmadas,
    SUM(CASE WHEN r.status_reserva = 'concluida' THEN 1 ELSE 0 END) AS concluidas,
    SUM(CASE WHEN r.status_reserva = 'cancelada' THEN 1 ELSE 0 END) AS canceladas
  FROM modalidade m
  LEFT JOIN reserva r ON r.id_modalidade = m.id_modalidade
 GROUP BY m.id_modalidade, m.nome_modalidade
 ORDER BY total_reservas DESC, m.nome_modalidade;

-- Q8. Reservas pendentes de aprovação (útil para coordenação/administração do campus)
SELECT
    r.id_reserva,
    r.data_reserva,
    r.hora_inicio,
    r.hora_fim,
    r.tipo_prioridade,
    u.nome AS solicitante,
    u.tipo_vinculo,
    q.nome_quadra,
    m.nome_modalidade
  FROM reserva r
  JOIN usuario u    ON u.id_usuario = r.id_usuario
  JOIN quadra q     ON q.id_quadra = r.id_quadra
  JOIN modalidade m ON m.id_modalidade = r.id_modalidade
 WHERE r.status_reserva = 'pendente'
 ORDER BY r.data_reserva, r.hora_inicio;
