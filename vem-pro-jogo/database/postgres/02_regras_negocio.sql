-- ============================================================================
-- VEM PRO JOGO - Sistema de Agendamento das Quadras da UNESP
-- Script 02: Regras de Negócio, Triggers PL/pgSQL, Funções e Views
-- ============================================================================

-- ============================================================================
-- 1. FUNÇÃO DE VALIDAÇÃO INTEGRAL DE RESERVA
-- Garante no SGBD:
--   a) Quadra ativa e capacidade suficiente para num_participantes;
--   b) Compatibilidade física entre quadra e modalidade (quadra_modalidade);
--   c) Regra de prioridade vs vínculo (P1 exclusivo para docentes);
--   d) Detecção de conflito de horário e preempção por prioridade (P1 > P2 > P3).
-- ============================================================================
CREATE OR REPLACE FUNCTION fn_validar_reserva()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_vinculo          VARCHAR(20);
    v_quadra_ativa     BOOLEAN;
    v_capacidade       INTEGER;
    v_nome_quadra      VARCHAR(100);
    v_compativel       BOOLEAN;
    v_conflito         RECORD;
BEGIN
    -- Evita recursão quando o próprio trigger cancela uma reserva de menor prioridade
    IF pg_trigger_depth() > 1 THEN
        RETURN NEW;
    END IF;

    -- Permite cancelamento ou conclusão sem revalidar conflitos futuros
    IF TG_OP = 'UPDATE' AND NEW.status_reserva IN ('cancelada', 'concluida') THEN
        RETURN NEW;
    END IF;

    -- 1. Verifica vínculo do usuário
    SELECT tipo_vinculo
      INTO v_vinculo
      FROM usuario
     WHERE id_usuario = NEW.id_usuario;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Usuário % não encontrado.', NEW.id_usuario;
    END IF;

    IF NEW.tipo_prioridade = 'P1' AND v_vinculo <> 'docente' THEN
        RAISE EXCEPTION 'Prioridade P1 (Aulas e Disciplinas) é exclusiva para usuários com vínculo docente (vínculo atual: %).', v_vinculo;
    END IF;

    -- 2. Verifica estado ativo e capacidade da quadra
    SELECT status_ativa, capacidade_pessoas, nome_quadra
      INTO v_quadra_ativa, v_capacidade, v_nome_quadra
      FROM quadra
     WHERE id_quadra = NEW.id_quadra;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Quadra % não encontrada.', NEW.id_quadra;
    END IF;

    IF NOT v_quadra_ativa THEN
        RAISE EXCEPTION 'A quadra "%" está inativa para agendamentos no momento.', v_nome_quadra;
    END IF;

    IF NEW.num_participantes > v_capacidade THEN
        RAISE EXCEPTION 'Número de participantes (%) excede a capacidade máxima da quadra "%" (% pessoas).',
            NEW.num_participantes, v_nome_quadra, v_capacidade;
    END IF;

    -- 3. Verifica compatibilidade física quadra x modalidade
    SELECT EXISTS (
        SELECT 1
          FROM quadra_modalidade qm
         WHERE qm.id_quadra = NEW.id_quadra
           AND qm.id_modalidade = NEW.id_modalidade
    ) INTO v_compativel;

    IF NOT v_compativel THEN
        RAISE EXCEPTION 'Incompatibilidade física: a quadra "%" não possui suporte estrutural para a modalidade selecionada (id=%).',
            v_nome_quadra, NEW.id_modalidade;
    END IF;

    -- 4. Verifica sobreposição de horário para reservas ativas (confirmada/pendente)
    IF NEW.status_reserva IN ('confirmada', 'pendente') THEN
        FOR v_conflito IN
            SELECT r.id_reserva, r.tipo_prioridade, r.hora_inicio, r.hora_fim, u.nome AS nome_usuario
              FROM reserva r
              JOIN usuario u ON u.id_usuario = r.id_usuario
             WHERE r.id_quadra = NEW.id_quadra
               AND r.data_reserva = NEW.data_reserva
               AND r.status_reserva IN ('confirmada', 'pendente')
               AND (TG_OP = 'INSERT' OR r.id_reserva <> NEW.id_reserva)
               AND NEW.hora_inicio < r.hora_fim
               AND NEW.hora_fim > r.hora_inicio
        LOOP
            -- Como 'P1' < 'P2' < 'P3' em ordem lexicográfica:
            -- Se a nova prioridade for menor ou igual (ex: P3 vs P3, P3 vs P1, P2 vs P1), bloqueia.
            IF NEW.tipo_prioridade >= v_conflito.tipo_prioridade THEN
                RAISE EXCEPTION 'Conflito de horário: a quadra "%" já possui reserva #% (% — % às %) de prioridade %, impedindo agendamento de prioridade %.',
                    v_nome_quadra,
                    v_conflito.id_reserva,
                    v_conflito.nome_usuario,
                    to_char(v_conflito.hora_inicio, 'HH24:MI'),
                    to_char(v_conflito.hora_fim, 'HH24:MI'),
                    v_conflito.tipo_prioridade,
                    NEW.tipo_prioridade;
            ELSE
                -- Nova reserva possui prioridade estritamente maior (ex: P1 sobre P3, P2 sobre P3):
                -- Aplica preempção institucional cancelando a reserva de menor prioridade.
                UPDATE reserva
                   SET status_reserva = 'cancelada'
                 WHERE id_reserva = v_conflito.id_reserva;
            END IF;
        END LOOP;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validar_reserva ON reserva;
CREATE TRIGGER trg_validar_reserva
    BEFORE INSERT OR UPDATE ON reserva
    FOR EACH ROW
    EXECUTE FUNCTION fn_validar_reserva();

-- ============================================================================
-- 2. FUNÇÃO DE VALIDAÇÃO DE EQUIPAMENTOS DE APOIO
-- Garante no SGBD:
--   a) Equipamento pertence exatamente à quadra da reserva;
--   b) Equipamento não está em manutenção;
--   c) Quantidade solicitada não excede o estoque disponível no horário.
-- ============================================================================
CREATE OR REPLACE FUNCTION fn_validar_reserva_equipamento()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_equip_quadra   INTEGER;
    v_qtd_disp       INTEGER;
    v_estado         VARCHAR(20);
    v_nome_equip     VARCHAR(100);
    v_res_quadra     INTEGER;
    v_data           DATE;
    v_inicio         TIME;
    v_fim            TIME;
    v_qtd_alocada    INTEGER;
BEGIN
    SELECT id_quadra, quantidade_disponivel, estado_conservacao, nome_equipamento
      INTO v_equip_quadra, v_qtd_disp, v_estado, v_nome_equip
      FROM equipamento
     WHERE id_equipamento = NEW.id_equipamento;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Equipamento % não encontrado.', NEW.id_equipamento;
    END IF;

    SELECT id_quadra, data_reserva, hora_inicio, hora_fim
      INTO v_res_quadra, v_data, v_inicio, v_fim
      FROM reserva
     WHERE id_reserva = NEW.id_reserva;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Reserva % não encontrada.', NEW.id_reserva;
    END IF;

    IF v_equip_quadra <> v_res_quadra THEN
        RAISE EXCEPTION 'Equipamento "%" pertence à quadra %, incompatível com a reserva na quadra %.',
            v_nome_equip, v_equip_quadra, v_res_quadra;
    END IF;

    IF v_estado = 'manutencao' THEN
        RAISE EXCEPTION 'Equipamento "%" encontra-se em manutenção e não pode ser solicitado.', v_nome_equip;
    END IF;

    SELECT COALESCE(SUM(re.quantidade_solicitada), 0)
      INTO v_qtd_alocada
      FROM reserva_equipamento re
      JOIN reserva r ON r.id_reserva = re.id_reserva
     WHERE re.id_equipamento = NEW.id_equipamento
       AND r.id_reserva <> NEW.id_reserva
       AND r.data_reserva = v_data
       AND r.status_reserva IN ('confirmada', 'pendente')
       AND v_inicio < r.hora_fim
       AND v_fim > r.hora_inicio;

    IF (v_qtd_alocada + NEW.quantidade_solicitada) > v_qtd_disp THEN
        RAISE EXCEPTION 'Quantidade indisponível para "%": solicitado %, já alocado %, disponível %.',
            v_nome_equip, NEW.quantidade_solicitada, v_qtd_alocada, v_qtd_disp;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validar_reserva_equipamento ON reserva_equipamento;
CREATE TRIGGER trg_validar_reserva_equipamento
    BEFORE INSERT OR UPDATE ON reserva_equipamento
    FOR EACH ROW
    EXECUTE FUNCTION fn_validar_reserva_equipamento();

-- ============================================================================
-- 3. PROCEDIMENTOS OPERACIONAIS (Cancelamento e Conclusão de Ciclo)
-- ============================================================================
CREATE OR REPLACE FUNCTION fn_cancelar_reserva(p_id_reserva INTEGER)
RETURNS BOOLEAN
LANGUAGE plpgsql
AS $$
DECLARE
    v_status VARCHAR(20);
BEGIN
    SELECT status_reserva INTO v_status FROM reserva WHERE id_reserva = p_id_reserva;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Reserva % não encontrada.', p_id_reserva;
    END IF;
    IF v_status IN ('cancelada', 'concluida') THEN
        RETURN FALSE;
    END IF;
    UPDATE reserva SET status_reserva = 'cancelada' WHERE id_reserva = p_id_reserva;
    RETURN TRUE;
END;
$$;

CREATE OR REPLACE FUNCTION fn_concluir_reservas_passadas()
RETURNS INTEGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_atualizadas INTEGER;
BEGIN
    UPDATE reserva
       SET status_reserva = 'concluida'
     WHERE status_reserva = 'confirmada'
       AND (data_reserva < CURRENT_DATE OR (data_reserva = CURRENT_DATE AND hora_fim <= CURRENT_TIME));
    GET DIAGNOSTICS v_atualizadas = ROW_COUNT;
    RETURN v_atualizadas;
END;
$$;

-- ============================================================================
-- 4. VIEWS ANALÍTICAS E DE CONSULTA RÁPIDA
-- ============================================================================
CREATE OR REPLACE VIEW vw_agenda_detalhada AS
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
        string_agg(e.nome_equipamento || ' (x' || re.quantidade_solicitada || ')', ', ' ORDER BY e.nome_equipamento),
        'Sem equipamentos solicitados'
    ) AS equipamentos_solicitados
FROM reserva r
JOIN usuario u    ON u.id_usuario = r.id_usuario
JOIN quadra q     ON q.id_quadra = r.id_quadra
JOIN modalidade m ON m.id_modalidade = r.id_modalidade
LEFT JOIN reserva_equipamento re ON re.id_reserva = r.id_reserva
LEFT JOIN equipamento e          ON e.id_equipamento = re.id_equipamento
GROUP BY
    r.id_reserva, u.id_usuario, q.id_quadra, m.id_modalidade;

CREATE OR REPLACE VIEW vw_quadras_compatibilidade AS
SELECT
    q.id_quadra,
    q.nome_quadra,
    q.coberta,
    q.capacidade_pessoas,
    q.status_ativa,
    COALESCE(string_agg(DISTINCT m.nome_modalidade, ', ' ORDER BY m.nome_modalidade), 'Nenhuma') AS modalidades_suportadas,
    COUNT(DISTINCT m.id_modalidade) AS total_modalidades,
    COUNT(DISTINCT e.id_equipamento) AS total_itens_equipamento
FROM quadra q
LEFT JOIN quadra_modalidade qm ON qm.id_quadra = q.id_quadra
LEFT JOIN modalidade m         ON m.id_modalidade = qm.id_modalidade
LEFT JOIN equipamento e        ON e.id_quadra = q.id_quadra
GROUP BY q.id_quadra;

CREATE OR REPLACE VIEW vw_estatisticas_uso AS
SELECT
    q.id_quadra,
    q.nome_quadra,
    COUNT(r.id_reserva) AS total_reservas,
    COUNT(r.id_reserva) FILTER (WHERE r.status_reserva = 'confirmada') AS confirmadas,
    COUNT(r.id_reserva) FILTER (WHERE r.status_reserva = 'pendente') AS pendentes,
    COUNT(r.id_reserva) FILTER (WHERE r.status_reserva = 'concluida') AS concluidas,
    COUNT(r.id_reserva) FILTER (WHERE r.status_reserva = 'cancelada') AS canceladas,
    COUNT(r.id_reserva) FILTER (WHERE r.tipo_prioridade = 'P1') AS total_p1,
    COUNT(r.id_reserva) FILTER (WHERE r.tipo_prioridade = 'P2') AS total_p2,
    COUNT(r.id_reserva) FILTER (WHERE r.tipo_prioridade = 'P3') AS total_p3
FROM quadra q
LEFT JOIN reserva r ON r.id_quadra = q.id_quadra
GROUP BY q.id_quadra, q.nome_quadra
ORDER BY q.id_quadra;
