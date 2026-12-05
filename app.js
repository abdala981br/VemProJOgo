(() => {
  'use strict';

  function hojeLocalISO() {
    const d = new Date();
    const ano = d.getFullYear();
    const mes = String(d.getMonth() + 1).padStart(2, '0');
    const dia = String(d.getDate()).padStart(2, '0');
    return `${ano}-${mes}-${dia}`;
  }

  function formatarDataBR(iso) {
    if (!iso || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return esc(iso);
    const [ano, mes, dia] = iso.split('-');
    return `${dia}/${mes}/${ano}`;
  }

  function esc(valor) {
    return String(valor ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  const TOKEN_KEY = 'vem_pro_jogo_token';

  const dados = {
    health: null,
    dashboard: null,
    quadras: [],
    modalidades: [],
    usuarios: [],
    equipamentos: [],
    reservas: [],
    pendentes: [],
    sqlCatalogo: null,
    sessao: null,
    token: null,
    dataAgenda: hojeLocalISO(),
    timerConflito: null,
    editandoReserva: null,
  };

  function tokenSalvo() {
    try {
      return localStorage.getItem(TOKEN_KEY);
    } catch (_) {
      return null;
    }
  }

  function guardarToken(token) {
    dados.token = token;
    try {
      if (token) localStorage.setItem(TOKEN_KEY, token);
      else localStorage.removeItem(TOKEN_KEY);
    } catch (_) {
      /* localStorage indisponível */
    }
  }

  async function requisicao(url, opcoes = {}) {
    const headers = { 'Content-Type': 'application/json', ...(opcoes.headers || {}) };
    const token = dados.token || tokenSalvo();
    if (token) headers.Authorization = `Bearer ${token}`;
    const resp = await fetch(url, { ...opcoes, headers });
    const json = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      if (resp.status === 401 && !url.includes('/api/auth/login')) {
        guardarToken(null);
        dados.sessao = null;
        exibirTelaLogin();
      }
      throw new Error(json.erro || `Erro HTTP ${resp.status}`);
    }
    return json;
  }

  function exibirTelaLogin() {
    document.getElementById('app-shell').hidden = true;
    document.getElementById('tela-login').hidden = false;
    const erro = document.getElementById('login-erro');
    erro.hidden = true;
    erro.textContent = '';
  }

  function exibirErroLogin(texto) {
    const erro = document.getElementById('login-erro');
    erro.className = 'alerta alerta-err';
    erro.textContent = texto;
    erro.hidden = false;
  }

  async function carregarContasDemo() {
    const box = document.getElementById('login-presets-lista');
    try {
      const res = await requisicao('/api/auth/preset-users');
      box.innerHTML = res.itens
        .map(
          (c) => `
          <button type="button" class="login-preset" data-login="${esc(c.login)}" data-senha="${esc(c.senha)}">
            <span>
              <strong>${esc(c.nome)}</strong>
              <small>${esc(c.descricao)} • login: <code>${esc(c.login)}</code> / senha: <code>${esc(c.senha)}</code></small>
            </span>
            <span class="tag ${c.perfil === 'admin' ? 'tag-admin' : `tag-${c.prioridade_padrao.toLowerCase()}`}">
              ${c.perfil === 'admin' ? 'ADMIN' : esc(c.prioridade_padrao)}
            </span>
          </button>`
        )
        .join('');
    } catch (err) {
      box.innerHTML = `<span class="dica">Não foi possível carregar as contas de demonstração: ${esc(err.message)}</span>`;
    }
  }

  function aplicarPermissoes() {
    const isAdmin = Boolean(dados.sessao && dados.sessao.is_admin);
    document.body.classList.toggle('is-admin', isAdmin);
    document.querySelectorAll('[data-admin-only]').forEach((el) => {
      el.hidden = !isAdmin;
    });

    const s = dados.sessao;
    document.getElementById('usuario-nome').textContent = s ? s.nome : '—';
    document.getElementById('usuario-detalhe').textContent = s
      ? `${isAdmin ? 'Administrador/Secretaria' : 'Usuário'} • ${s.prioridade_label || s.prioridade_padrao}`
      : '—';

    if (!isAdmin) {
      const abasAdmin = ['admin', 'sql'];
      const ativa = document.querySelector('.menu-btn.active');
      if (ativa && abasAdmin.includes(ativa.dataset.tab)) {
        mudarAba('agenda');
      }
    }
  }

  async function entrarNoApp() {
    document.getElementById('tela-login').hidden = true;
    document.getElementById('app-shell').hidden = false;
    aplicarPermissoes();
    await carregarTudo();
    mudarAba(dados.sessao && dados.sessao.is_admin ? 'admin' : 'agenda');
  }

  async function iniciarAplicacao() {
    await carregarContasDemo();
    const token = tokenSalvo();
    if (!token) {
      exibirTelaLogin();
      return;
    }
    dados.token = token;
    try {
      const res = await requisicao('/api/auth/me');
      dados.sessao = res.usuario;
      await entrarNoApp();
    } catch (_) {
      guardarToken(null);
      dados.sessao = null;
      exibirTelaLogin();
    }
  }

  function mostrarAlerta(texto, tipo = 'ok') {
    const box = document.getElementById('mensagem-alerta');
    box.className = `alerta alerta-${tipo}`;
    box.textContent = texto;
    box.hidden = false;
    setTimeout(() => {
      box.hidden = true;
    }, 5000);
  }

  function mudarAba(nomeAba) {
    const abasAdmin = ['admin', 'sql'];
    if (abasAdmin.includes(nomeAba) && !(dados.sessao && dados.sessao.is_admin)) {
      nomeAba = 'agenda';
    }
    document.querySelectorAll('.menu-btn').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.tab === nomeAba);
    });
    document.querySelectorAll('.secao').forEach((sec) => {
      sec.classList.toggle('active', sec.id === `tab-${nomeAba}`);
    });
    if (nomeAba === 'nova-reserva') {
      atualizarCamposReserva();
      agendarVerificacao();
    } else if (nomeAba === 'reservas') {
      carregarReservas();
    } else if (nomeAba === 'admin') {
      carregarPainelAdmin();
    }
  }

  async function carregarTudo() {
    const isAdmin = Boolean(dados.sessao && dados.sessao.is_admin);
    const [health, dashboard, quadrasRes, modsRes, usersRes, equipsRes, sqlCat] = await Promise.all([
      requisicao('/api/health'),
      requisicao(`/api/dashboard?data=${encodeURIComponent(dados.dataAgenda)}`),
      requisicao('/api/quadras'),
      requisicao('/api/modalidades'),
      requisicao('/api/usuarios'),
      requisicao('/api/equipamentos'),
      isAdmin ? requisicao('/api/sql-explorer') : Promise.resolve(null),
    ]);

    dados.health = health;
    dados.dashboard = dashboard;
    dados.quadras = quadrasRes.itens;
    dados.modalidades = modsRes.itens;
    dados.usuarios = usersRes.itens;
    dados.equipamentos = equipsRes.itens;
    dados.sqlCatalogo = sqlCat;

    if (dados.sessao && dados.sessao.is_admin) {
      dados.pendentes = (await requisicao('/api/reservas?status_reserva=pendente')).itens;
    } else {
      dados.pendentes = [];
    }

    aplicarPermissoes();
    renderFiltros();
    renderAgenda();
    renderQuadrasEquipamentos();
    renderAreaSql();
    renderAdmin();
    atualizarCamposReserva();
    await carregarReservas();
  }

  // ------------------------------------------------------------------
  // Aba 1: Agenda
  // ------------------------------------------------------------------
  function renderAgenda() {
    const d = dados.dashboard;
    if (!d) return;

    const fQuadra = document.getElementById('agenda-filtro-quadra').value;
    const fModalidade = document.getElementById('agenda-filtro-modalidade').value;
    const fPrioridade = document.getElementById('agenda-filtro-prioridade').value;
    const fStatus = document.getElementById('agenda-filtro-status').value;

    const agendaFiltrada = d.agenda_dia.filter((r) => {
      if (fQuadra && String(r.id_quadra) !== fQuadra) return false;
      if (fModalidade && String(r.id_modalidade) !== fModalidade) return false;
      if (fPrioridade && r.tipo_prioridade !== fPrioridade) return false;
      if (fStatus && r.status_reserva !== fStatus) return false;
      return true;
    });

    const temFiltro = Boolean(fQuadra || fModalidade || fPrioridade || fStatus);
    const tbody = document.getElementById('tbody-agenda');
    if (!agendaFiltrada.length) {
      const msg = !d.agenda_dia.length
        ? `Nenhuma reserva encontrada para ${formatarDataBR(d.data_referencia)}.`
        : 'Nenhuma reserva encontrada com os filtros selecionados.';
      tbody.innerHTML = `<tr><td colspan="9">${msg}</td></tr>`;
    } else {
      tbody.innerHTML = agendaFiltrada
        .map((r) => {
          const equips = (r.equipamentos || [])
            .map((e) => `${esc(e.nome_equipamento)} (${e.quantidade_solicitada})`)
            .join(', ') || '-';
          return `
            <tr>
              <td>${esc(r.hora_inicio)} - ${esc(r.hora_fim)}</td>
              <td>${esc(r.nome_quadra)}</td>
              <td>${esc(r.nome_modalidade)}</td>
              <td>${esc(r.nome_usuario)} (${esc(r.tipo_vinculo)})</td>
              <td><span class="tag tag-${r.tipo_prioridade.toLowerCase()}">${esc(r.tipo_prioridade)}</span></td>
              <td>${r.num_participantes}</td>
              <td>${equips}</td>
              <td><span class="tag tag-${esc(r.status_reserva)}">${esc(r.status_reserva)}</span></td>
              <td>${gerarBotoesStatus(r)}</td>
            </tr>
          `;
        })
        .join('');
    }

    document.getElementById('resumo-agenda-filtros').textContent = temFiltro
      ? `${agendaFiltrada.length} de ${d.agenda_dia.length} reserva(s) exibida(s).`
      : '';

    document.getElementById('tbody-stats').innerHTML = d.estatisticas_quadras
      .map(
        (s) => `
        <tr>
          <td>${esc(s.nome_quadra)}</td>
          <td>${s.total_reservas || 0}</td>
          <td>${s.total_p1 || 0}</td>
          <td>${s.total_p2 || 0}</td>
          <td>${s.total_p3 || 0}</td>
          <td>${s.confirmadas || 0}</td>
          <td>${s.pendentes || 0}</td>
          <td>${s.concluidas || 0}</td>
          <td>${s.canceladas || 0}</td>
        </tr>`
      )
      .join('');
  }

  function gerarBotoesStatus(r) {
    const isAdmin = Boolean(dados.sessao && dados.sessao.is_admin);
    const proprio = Boolean(
      dados.sessao && Number(r.id_usuario) === Number(dados.sessao.id_usuario)
    );

    if (!isAdmin) {
      if (proprio && (r.status_reserva === 'pendente' || r.status_reserva === 'confirmada')) {
        return `<button class="btn btn-perigo btn-mini" data-status="cancelada" data-id="${r.id_reserva}">Cancelar pedido</button>`;
      }
      return '-';
    }

    const editar = `<button class="btn btn-sec btn-mini" data-editar-reserva="${r.id_reserva}">Editar</button>`;
    if (r.status_reserva === 'pendente') {
      return `
        <button class="btn btn-pri btn-mini" data-status="confirmada" data-id="${r.id_reserva}">Aprovar</button>
        <button class="btn btn-perigo btn-mini" data-status="cancelada" data-id="${r.id_reserva}">Cancelar</button>
        ${editar}
      `;
    }
    if (r.status_reserva === 'confirmada') {
      return `
        <button class="btn btn-sec btn-mini" data-status="concluida" data-id="${r.id_reserva}">Concluir</button>
        <button class="btn btn-perigo btn-mini" data-status="cancelada" data-id="${r.id_reserva}">Cancelar</button>
        ${editar}
      `;
    }
    if (r.status_reserva === 'cancelada') {
      return `
        <button class="btn btn-sec btn-mini" data-status="confirmada" data-id="${r.id_reserva}">Reativar</button>
        ${editar}
      `;
    }
    return editar;
  }

  // ------------------------------------------------------------------
  // Aba 2: Nova Reserva
  // ------------------------------------------------------------------
  function atualizarCamposReserva() {
    const selUsuario = document.getElementById('res-usuario');
    const selModalidade = document.getElementById('res-modalidade');
    const inpData = document.getElementById('res-data');
    const isAdmin = Boolean(dados.sessao && dados.sessao.is_admin);

    const prevUser = selUsuario.value;
    if (!isAdmin && dados.sessao) {
      const s = dados.sessao;
      selUsuario.innerHTML = `<option value="${s.id_usuario}">${esc(s.nome)} (${esc(s.tipo_vinculo)} - ${esc(s.matricula_ra)})</option>`;
      selUsuario.value = String(s.id_usuario);
      selUsuario.disabled = true;
    } else {
      selUsuario.disabled = false;
      selUsuario.innerHTML = dados.usuarios
        .map((u) => `<option value="${u.id_usuario}">${esc(u.nome)} (${esc(u.tipo_vinculo)} - ${esc(u.matricula_ra)})</option>`)
        .join('');
      if (prevUser && dados.usuarios.some((u) => String(u.id_usuario) === prevUser)) {
        selUsuario.value = prevUser;
      }
    }

    const prevMod = selModalidade.value;
    selModalidade.innerHTML = dados.modalidades
      .map((m) => `<option value="${m.id_modalidade}">${esc(m.nome_modalidade)}</option>`)
      .join('');
    if (prevMod && dados.modalidades.some((m) => String(m.id_modalidade) === prevMod)) {
      selModalidade.value = prevMod;
    }

    if (!inpData.value) {
      inpData.value = dados.dataAgenda;
    }

    atualizarPrioridadePorUsuario();
    atualizarSelectQuadras();
  }

  function atualizarPrioridadePorUsuario() {
    const uid = Number(document.getElementById('res-usuario').value);
    const user = dados.usuarios.find((u) => u.id_usuario === uid);
    const selPrio = document.getElementById('res-prioridade');
    const optP1 = selPrio.querySelector('option[value="P1"]');
    const isAdmin = Boolean(dados.sessao && dados.sessao.is_admin);

    if (!isAdmin && dados.sessao) {
      const prioridade = dados.sessao.prioridade_padrao || 'P3';
      selPrio.value = prioridade;
      selPrio.disabled = true;
      optP1.disabled = prioridade !== 'P1';
      document.getElementById('info-usuario').textContent =
        `Vínculo: ${dados.sessao.tipo_vinculo} | Login: ${dados.sessao.login} | ` +
        `Prioridade fixa dos seus pedidos: ${prioridade} (${dados.sessao.prioridade_label || ''})`;
      return;
    }

    selPrio.disabled = false;
    const isDocente = Boolean(user && user.tipo_vinculo === 'docente');
    optP1.disabled = !isDocente;
    if (!isDocente && selPrio.value === 'P1') {
      selPrio.value = 'P3';
    }
    document.getElementById('info-usuario').textContent = user
      ? `Vínculo: ${user.tipo_vinculo} | E-mail: ${user.email}${isDocente ? ' | Habilitado para P1' : ' | P1 restrito a docentes'}`
      : '';
  }

  function atualizarSelectQuadras() {
    const modId = Number(document.getElementById('res-modalidade').value);
    const selQuadra = document.getElementById('res-quadra');
    const prevQ = selQuadra.value;

    selQuadra.innerHTML = dados.quadras
      .map((q) => {
        const compativel = q.modalidades.some((m) => m.id_modalidade === modId);
        const ativa = q.status_ativa;
        const liberada = compativel && ativa;
        const obs = !ativa
          ? 'Inativa'
          : !compativel
          ? 'Incompatível com a modalidade'
          : `Cap. ${q.capacidade_pessoas} pessoas`;
        return `<option value="${q.id_quadra}" ${liberada ? '' : 'disabled'}>${esc(q.nome_quadra)} (${obs})</option>`;
      })
      .join('');

    const opcoesValidas = Array.from(selQuadra.options).filter((o) => !o.disabled);
    if (opcoesValidas.some((o) => o.value === prevQ)) {
      selQuadra.value = prevQ;
    } else if (opcoesValidas.length) {
      selQuadra.value = opcoesValidas[0].value;
    }

    renderEquipamentosReserva();
  }

  function renderEquipamentosReserva() {
    const qid = Number(document.getElementById('res-quadra').value);
    const quadra = dados.quadras.find((q) => q.id_quadra === qid);
    const box = document.getElementById('lista-equip-reserva');

    if (!quadra || !quadra.equipamentos.length) {
      box.innerHTML = `<span class="dica">Nenhum equipamento cadastrado para esta quadra.</span>`;
      return;
    }

    box.innerHTML = quadra.equipamentos
      .map((eq) => {
        const bloqueado = eq.estado_conservacao === 'manutencao' || eq.quantidade_disponivel <= 0;
        return `
          <div class="equip-linha ${bloqueado ? 'desativado' : ''}">
            <label>
              <input type="checkbox" class="chk-equip" data-id="${eq.id_equipamento}" ${bloqueado ? 'disabled' : ''}>
              ${esc(eq.nome_equipamento)} (Disp.: ${eq.quantidade_disponivel} • Estado: ${esc(eq.estado_conservacao)})
            </label>
            <input type="number" class="qtd-equip" data-id="${eq.id_equipamento}" min="1" max="${Math.max(1, eq.quantidade_disponivel)}" value="1" style="width:70px" ${bloqueado ? 'disabled' : ''}>
          </div>
        `;
      })
      .join('');
  }

  function montarPayloadReserva() {
    const equipamentos = [];
    document.querySelectorAll('.chk-equip:checked').forEach((chk) => {
      const id = Number(chk.dataset.id);
      const qtdEl = document.querySelector(`.qtd-equip[data-id="${id}"]`);
      equipamentos.push({
        id_equipamento: id,
        quantidade_solicitada: Number(qtdEl ? qtdEl.value : 1),
      });
    });

    return {
      id_usuario: Number(document.getElementById('res-usuario').value),
      id_modalidade: Number(document.getElementById('res-modalidade').value),
      id_quadra: Number(document.getElementById('res-quadra').value),
      tipo_prioridade: document.getElementById('res-prioridade').value,
      data_reserva: document.getElementById('res-data').value,
      hora_inicio: document.getElementById('res-inicio').value,
      hora_fim: document.getElementById('res-fim').value,
      num_participantes: Number(document.getElementById('res-participantes').value),
      equipamentos,
    };
  }

  function agendarVerificacao() {
    clearTimeout(dados.timerConflito);
    dados.timerConflito = setTimeout(verificarDisponibilidade, 150);
  }

  async function verificarDisponibilidade() {
    const payload = montarPayloadReserva();
    const box = document.getElementById('status-disponibilidade');
    if (!payload.id_quadra || !payload.data_reserva || !payload.hora_inicio || !payload.hora_fim) {
      box.className = 'alerta alerta-info';
      box.textContent = 'Preencha quadra, data e horário para verificar disponibilidade.';
      return;
    }
    try {
      const res = await requisicao('/api/reservas/verificar-conflito', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (!res.disponivel) {
        box.className = 'alerta alerta-err';
      } else if (res.preempcao) {
        box.className = 'alerta alerta-warn';
      } else {
        box.className = 'alerta alerta-ok';
      }
      box.textContent = res.mensagem;
    } catch (err) {
      box.className = 'alerta alerta-err';
      box.textContent = err.message;
    }
  }

  // ------------------------------------------------------------------
  // Aba 3: Reservas
  // ------------------------------------------------------------------
  function renderFiltros() {
    const fltQ = document.getElementById('flt-quadra');
    const eqQ = document.getElementById('eq-quadra');
    const prevFlt = fltQ.value;

    fltQ.innerHTML = `<option value="">Todas as quadras</option>` +
      dados.quadras.map((q) => `<option value="${q.id_quadra}">${esc(q.nome_quadra)}</option>`).join('');
    if (prevFlt) fltQ.value = prevFlt;

    const agQuadra = document.getElementById('agenda-filtro-quadra');
    const prevAgQuadra = agQuadra.value;
    agQuadra.innerHTML = `<option value="">Todas as quadras</option>` +
      dados.quadras.map((q) => `<option value="${q.id_quadra}">${esc(q.nome_quadra)}</option>`).join('');
    if (prevAgQuadra) agQuadra.value = prevAgQuadra;

    const agModalidade = document.getElementById('agenda-filtro-modalidade');
    const prevAgModalidade = agModalidade.value;
    agModalidade.innerHTML = `<option value="">Todas as modalidades</option>` +
      dados.modalidades.map((m) => `<option value="${m.id_modalidade}">${esc(m.nome_modalidade)}</option>`).join('');
    if (prevAgModalidade) agModalidade.value = prevAgModalidade;

    eqQ.innerHTML = dados.quadras
      .map((q) => `<option value="${q.id_quadra}">${esc(q.nome_quadra)}</option>`)
      .join('');
  }

  async function carregarReservas() {
    const params = new URLSearchParams();
    const fData = document.getElementById('flt-data').value;
    const fQuadra = document.getElementById('flt-quadra').value;
    const fPrio = document.getElementById('flt-prioridade').value;
    const fStatus = document.getElementById('flt-status').value;

    if (fData) params.set('data_reserva', fData);
    if (fQuadra) params.set('id_quadra', fQuadra);
    if (fPrio) params.set('tipo_prioridade', fPrio);
    if (fStatus) params.set('status_reserva', fStatus);
    if (dados.sessao && !dados.sessao.is_admin) {
      params.set('id_usuario', dados.sessao.id_usuario);
    }

    const res = await requisicao(`/api/reservas?${params.toString()}`);
    dados.reservas = res.itens;

    const tbody = document.getElementById('tbody-reservas');
    if (!dados.reservas.length) {
      tbody.innerHTML = `<tr><td colspan="10">Nenhuma reserva encontrada.</td></tr>`;
      return;
    }

    tbody.innerHTML = dados.reservas
      .map((r) => {
        const equips = (r.equipamentos || [])
          .map((e) => `${esc(e.nome_equipamento)} (${e.quantidade_solicitada})`)
          .join(', ') || '-';
        return `
          <tr>
            <td>#${r.id_reserva}</td>
            <td>${formatarDataBR(r.data_reserva)}</td>
            <td>${esc(r.hora_inicio)} - ${esc(r.hora_fim)}</td>
            <td>${esc(r.nome_quadra)}</td>
            <td>${esc(r.nome_modalidade)}</td>
            <td>${esc(r.nome_usuario)} (${esc(r.tipo_vinculo)})</td>
            <td><span class="tag tag-${r.tipo_prioridade.toLowerCase()}">${esc(r.tipo_prioridade)}</span></td>
            <td>${equips}</td>
            <td><span class="tag tag-${esc(r.status_reserva)}">${esc(r.status_reserva)}</span></td>
            <td>${gerarBotoesStatus(r)}</td>
          </tr>
        `;
      })
      .join('');
  }

  // ------------------------------------------------------------------
  // Aba 4: Quadras e Equipamentos
  // ------------------------------------------------------------------
  function renderQuadrasEquipamentos() {
    const isAdmin = Boolean(dados.sessao && dados.sessao.is_admin);
    document.getElementById('tbody-quadras').innerHTML = dados.quadras
      .map((q) => {
        const mods = q.modalidades.map((m) => esc(m.nome_modalidade)).join(', ');
        const acao = isAdmin
          ? `<button class="btn btn-sec btn-mini" data-toggle-quadra="${q.id_quadra}" data-ativa="${q.status_ativa ? '1' : '0'}">
               ${q.status_ativa ? 'Desativar' : 'Ativar'}
             </button>`
          : '-';
        return `
          <tr>
            <td>#${q.id_quadra}</td>
            <td><strong>${esc(q.nome_quadra)}</strong></td>
            <td>${q.coberta ? 'Coberta' : 'Descoberta'}</td>
            <td>${q.capacidade_pessoas} pessoas</td>
            <td>${mods}</td>
            <td>${q.status_ativa ? 'Ativa' : 'Inativa'}</td>
            <td>${acao}</td>
          </tr>
        `;
      })
      .join('');

    document.getElementById('tbody-equipamentos').innerHTML = dados.equipamentos
      .map((eq) => {
        const estado = isAdmin
          ? `<select data-eq-estado="${eq.id_equipamento}">
               ${['novo', 'bom', 'regular', 'manutencao']
                 .map((st) => `<option value="${st}" ${eq.estado_conservacao === st ? 'selected' : ''}>${st}</option>`)
                 .join('')}
             </select>`
          : esc(eq.estado_conservacao);
        return `
        <tr>
          <td>${esc(eq.nome_quadra)}</td>
          <td>${esc(eq.nome_equipamento)}</td>
          <td>${eq.quantidade_disponivel}</td>
          <td>${estado}</td>
        </tr>`;
      })
      .join('');

    const formEquip = document.getElementById('form-equipamento');
    if (formEquip) formEquip.hidden = !isAdmin;
  }

  // ------------------------------------------------------------------
  // Aba 7: Painel Administrativo
  // ------------------------------------------------------------------
  function renderAdmin() {
    if (!dados.sessao || !dados.sessao.is_admin) return;
    const k = (dados.dashboard && dados.dashboard.kpis) || {};

    document.getElementById('admin-kpis').innerHTML = `
      <div class="resumo-card">
        <div class="resumo-num">${dados.pendentes.length}</div>
        <div class="resumo-rotulo">Pedidos pendentes</div>
      </div>
      <div class="resumo-card">
        <div class="resumo-num">${k.reservas_ativas || 0}</div>
        <div class="resumo-rotulo">Reservas ativas</div>
      </div>
      <div class="resumo-card">
        <div class="resumo-num">${dados.usuarios.length}</div>
        <div class="resumo-rotulo">Usuários com acesso</div>
      </div>
      <div class="resumo-card">
        <div class="resumo-num">${dados.quadras.filter((q) => q.status_ativa).length}/${dados.quadras.length}</div>
        <div class="resumo-rotulo">Quadras ativas</div>
      </div>
    `;

    const pend = document.getElementById('tbody-admin-pendentes');
    if (!dados.pendentes.length) {
      pend.innerHTML = '<tr><td colspan="8">Nenhum pedido pendente de aprovação.</td></tr>';
    } else {
      pend.innerHTML = dados.pendentes
        .map(
          (r) => `
          <tr>
            <td>#${r.id_reserva}</td>
            <td>${formatarDataBR(r.data_reserva)}</td>
            <td>${esc(r.hora_inicio)} - ${esc(r.hora_fim)}</td>
            <td>${esc(r.nome_quadra)}</td>
            <td>${esc(r.nome_modalidade)}</td>
            <td>${esc(r.nome_usuario)} (${esc(r.tipo_vinculo)})</td>
            <td><span class="tag tag-${r.tipo_prioridade.toLowerCase()}">${esc(r.tipo_prioridade)}</span></td>
            <td>${gerarBotoesStatus(r)}</td>
          </tr>`
        )
        .join('');
    }

    const filtroVinculo = document.getElementById('admin-filtro-vinculo').value;
    const listaUsuarios = filtroVinculo
      ? dados.usuarios.filter((u) => u.tipo_vinculo === filtroVinculo)
      : dados.usuarios;

    const corpo = document.getElementById('tbody-admin-usuarios');
    if (!listaUsuarios.length) {
      corpo.innerHTML = '<tr><td colspan="9">Nenhum usuário encontrado para este vínculo.</td></tr>';
      return;
    }
    corpo.innerHTML = listaUsuarios
      .map((u) => {
        const perfil = u.perfil || 'usuario';
        const prioridade = u.prioridade_padrao || 'P3';
        const ativo = u.credencial_ativa !== false && u.credencial_ativa !== 0;
        return `
          <tr>
            <td>#${u.id_usuario}</td>
            <td>
              <strong>${esc(u.nome)}</strong><br>
              <span class="dica">${esc(u.email)} • RA ${esc(u.matricula_ra)}</span>
            </td>
            <td>${esc(u.tipo_vinculo)}</td>
            <td><code>${esc(u.login || '-')}</code></td>
            <td>
              <select data-cred-id="${u.id_usuario}" data-cred-campo="perfil">
                <option value="usuario" ${perfil === 'usuario' ? 'selected' : ''}>Usuário</option>
                <option value="admin" ${perfil === 'admin' ? 'selected' : ''}>Admin</option>
              </select>
            </td>
            <td>
              <select data-cred-id="${u.id_usuario}" data-cred-campo="prioridade_padrao">
                <option value="P1" ${prioridade === 'P1' ? 'selected' : ''}>P1 — Alta</option>
                <option value="P2" ${prioridade === 'P2' ? 'selected' : ''}>P2 — Média</option>
                <option value="P3" ${prioridade === 'P3' ? 'selected' : ''}>P3 — Livre</option>
              </select>
            </td>
            <td>
              <button class="btn ${ativo ? 'btn-sec' : 'btn-perigo'} btn-mini"
                      data-admin-acao="toggle-ativo" data-id="${u.id_usuario}" data-ativo="${ativo ? '1' : '0'}">
                ${ativo ? 'Ativo' : 'Inativo'}
              </button>
            </td>
            <td>${u.total_reservas || 0} (${u.reservas_ativas || 0} ativas)</td>
            <td><button class="btn btn-sec btn-mini" data-admin-acao="reset-senha" data-id="${u.id_usuario}">Resetar</button></td>
          </tr>`;
      })
      .join('');
  }

  async function carregarPainelAdmin() {
    if (!dados.sessao || !dados.sessao.is_admin) return;
    try {
      const [pend, users] = await Promise.all([
        requisicao('/api/reservas?status_reserva=pendente'),
        requisicao('/api/usuarios'),
      ]);
      dados.pendentes = pend.itens;
      dados.usuarios = users.itens;
      renderAdmin();
    } catch (err) {
      mostrarAlerta(err.message, 'err');
    }
  }

  // ------------------------------------------------------------------
  // Aba 6: Consultas SQL
  // ------------------------------------------------------------------
  function renderAreaSql() {
    if (!dados.sessao || !dados.sessao.is_admin) return;
    const t = (dados.health && dados.health.tabelas) || {};
    document.getElementById('resumo-tabelas').textContent =
      `Tabelas: usuario (${t.usuario || 0}), quadra (${t.quadra || 0}), modalidade (${t.modalidade || 0}), ` +
      `quadra_modalidade (${t.quadra_modalidade || 0}), equipamento (${t.equipamento || 0}), ` +
      `reserva (${t.reserva || 0}), reserva_equipamento (${t.reserva_equipamento || 0}).`;

    if (!dados.sqlCatalogo) return;
    document.getElementById('botoes-sql').innerHTML = dados.sqlCatalogo.preset_queries
      .map(
        (q) =>
          `<button type="button" class="btn btn-sec btn-mini" data-preset="${esc(q.id)}">${esc(q.titulo)}</button>`
      )
      .join('');

    const sqlInput = document.getElementById('sql-input');
    if (!sqlInput.value && dados.sqlCatalogo.preset_queries.length) {
      sqlInput.value = dados.sqlCatalogo.preset_queries[0].sql;
      executarConsultaSql();
    }
  }

  async function executarConsultaSql() {
    const sql = document.getElementById('sql-input').value;
    const status = document.getElementById('sql-status');
    const resultado = document.getElementById('sql-resultado');
    try {
      const res = await requisicao('/api/sql-explorer/run', {
        method: 'POST',
        body: JSON.stringify({ sql }),
      });
      status.textContent = `${res.row_count} linha(s) retornada(s).`;
      if (!res.columns.length) {
        resultado.innerHTML = '<p class="dica">Sem colunas retornadas.</p>';
        return;
      }
      resultado.innerHTML = `
        <table class="tabela">
          <thead><tr>${res.columns.map((c) => `<th>${esc(c)}</th>`).join('')}</tr></thead>
          <tbody>
            ${res.rows
              .map((row) => `<tr>${res.columns.map((c) => `<td>${esc(row[c] ?? '')}</td>`).join('')}</tr>`)
              .join('')}
          </tbody>
        </table>
      `;
    } catch (err) {
      status.textContent = `Erro: ${err.message}`;
      resultado.innerHTML = `<div class="alerta alerta-err">${esc(err.message)}</div>`;
    }
  }

  // ------------------------------------------------------------------
  // Modal de edição de reserva (admin)
  // ------------------------------------------------------------------
  function localizarReserva(id) {
    const listas = [
      ...dados.reservas,
      ...dados.pendentes,
      ...((dados.dashboard && dados.dashboard.agenda_dia) || []),
    ];
    return listas.find((r) => Number(r.id_reserva) === Number(id));
  }

  function abrirModalReserva(id) {
    const r = localizarReserva(id);
    if (!r) {
      mostrarAlerta('Reserva não encontrada na visão atual. Atualize a lista e tente novamente.', 'err');
      return;
    }
    dados.editandoReserva = r;

    const selQuadra = document.getElementById('modal-quadra');
    selQuadra.innerHTML = dados.quadras
      .map((q) => `<option value="${q.id_quadra}">${esc(q.nome_quadra)}</option>`)
      .join('');
    selQuadra.value = String(r.id_quadra);

    const selMod = document.getElementById('modal-modalidade');
    selMod.innerHTML = dados.modalidades
      .map((m) => `<option value="${m.id_modalidade}">${esc(m.nome_modalidade)}</option>`)
      .join('');
    selMod.value = String(r.id_modalidade);

    document.getElementById('modal-res-id').textContent = `#${r.id_reserva}`;
    document.getElementById('modal-data').value = r.data_reserva;
    document.getElementById('modal-inicio').value = r.hora_inicio;
    document.getElementById('modal-fim').value = r.hora_fim;
    document.getElementById('modal-participantes').value = r.num_participantes;
    document.getElementById('modal-prioridade').value = r.tipo_prioridade;
    document.getElementById('modal-status').value = r.status_reserva;
    document.getElementById('modal-remover-equips').checked = false;

    const equips = (r.equipamentos || [])
      .map((e) => `${esc(e.nome_equipamento)} (${e.quantidade_solicitada})`)
      .join(', ');
    document.getElementById('modal-equip-info').innerHTML =
      `<span class="dica">Solicitante: ${esc(r.nome_usuario)} • Vínculo: ${esc(r.tipo_vinculo)} • ` +
      `Equipamentos atuais: ${equips || 'nenhum'}</span>`;

    document.getElementById('modal-reserva').hidden = false;
  }

  function fecharModalReserva() {
    document.getElementById('modal-reserva').hidden = true;
    dados.editandoReserva = null;
  }

  // ------------------------------------------------------------------
  // Eventos
  // ------------------------------------------------------------------
  function iniciarEventos() {
    document.querySelectorAll('.menu-btn').forEach((btn) => {
      btn.addEventListener('click', () => mudarAba(btn.dataset.tab));
    });
    document.querySelectorAll('[data-ir-tab]').forEach((btn) => {
      btn.addEventListener('click', () => mudarAba(btn.dataset.irTab));
    });

    // Login / logout
    document.getElementById('form-login').addEventListener('submit', async (e) => {
      e.preventDefault();
      const erro = document.getElementById('login-erro');
      erro.hidden = true;
      try {
        const res = await requisicao('/api/auth/login', {
          method: 'POST',
          body: JSON.stringify({
            login: document.getElementById('login-identificador').value,
            senha: document.getElementById('login-senha').value,
          }),
        });
        guardarToken(res.token);
        dados.sessao = res.usuario;
        document.getElementById('form-login').reset();
        await entrarNoApp();
        mostrarAlerta(`Bem-vindo(a), ${res.usuario.nome}!`, 'ok');
      } catch (err) {
        exibirErroLogin(err.message);
      }
    });

    document.getElementById('login-presets-lista').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-login]');
      if (!btn) return;
      document.getElementById('login-identificador').value = btn.dataset.login;
      document.getElementById('login-senha').value = btn.dataset.senha;
      document.getElementById('login-senha').focus();
    });

    document.getElementById('btn-logout').addEventListener('click', async () => {
      try {
        await requisicao('/api/auth/logout', { method: 'POST', body: '{}' });
      } catch (_) {
        /* sessão já pode ter expirado */
      }
      guardarToken(null);
      dados.sessao = null;
      dados.dashboard = null;
      dados.reservas = [];
      dados.pendentes = [];
      document.getElementById('app-shell').hidden = true;
      exibirTelaLogin();
      await carregarContasDemo();
    });

    const inpAgendaData = document.getElementById('agenda-data');
    inpAgendaData.value = dados.dataAgenda;
    inpAgendaData.addEventListener('change', async () => {
      dados.dataAgenda = inpAgendaData.value;
      dados.dashboard = await requisicao(`/api/dashboard?data=${encodeURIComponent(dados.dataAgenda)}`);
      renderAgenda();
    });
    document.getElementById('btn-hoje').addEventListener('click', async () => {
      dados.dataAgenda = hojeLocalISO();
      inpAgendaData.value = dados.dataAgenda;
      dados.dashboard = await requisicao(`/api/dashboard?data=${encodeURIComponent(dados.dataAgenda)}`);
      renderAgenda();
    });

    ['agenda-filtro-quadra', 'agenda-filtro-modalidade', 'agenda-filtro-prioridade', 'agenda-filtro-status'].forEach((id) => {
      document.getElementById(id).addEventListener('change', renderAgenda);
    });
    document.getElementById('btn-limpar-agenda').addEventListener('click', () => {
      ['agenda-filtro-quadra', 'agenda-filtro-modalidade', 'agenda-filtro-prioridade', 'agenda-filtro-status'].forEach((id) => {
        document.getElementById(id).value = '';
      });
      renderAgenda();
    });

    // Formulário de reserva
    document.getElementById('res-usuario').addEventListener('change', () => {
      atualizarPrioridadePorUsuario();
      agendarVerificacao();
    });
    document.getElementById('res-modalidade').addEventListener('change', () => {
      atualizarSelectQuadras();
      agendarVerificacao();
    });
    document.getElementById('res-quadra').addEventListener('change', () => {
      renderEquipamentosReserva();
      agendarVerificacao();
    });
    ['res-prioridade', 'res-data', 'res-inicio', 'res-fim', 'res-participantes'].forEach((id) => {
      document.getElementById(id).addEventListener('change', agendarVerificacao);
      document.getElementById(id).addEventListener('input', agendarVerificacao);
    });
    document.getElementById('lista-equip-reserva').addEventListener('change', agendarVerificacao);
    document.getElementById('lista-equip-reserva').addEventListener('input', agendarVerificacao);

    document.getElementById('form-reserva').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        const res = await requisicao('/api/reservas', {
          method: 'POST',
          body: JSON.stringify(montarPayloadReserva()),
        });
        const r = res.reserva;
        if (res.preempted_ids && res.preempted_ids.length) {
          mostrarAlerta(
            `Reserva #${r.id_reserva} confirmada! Reserva(s) #${res.preempted_ids.join(', #')} cancelada(s) por prioridade ${r.tipo_prioridade}.`,
            'warn'
          );
        } else if (r.status_reserva === 'pendente') {
          mostrarAlerta(
            `Pedido #${r.id_reserva} enviado! Aguardando aprovação da secretaria para uso recreativo.`,
            'warn'
          );
        } else {
          mostrarAlerta(`Reserva #${r.id_reserva} registrada com status "${r.status_reserva}".`, 'ok');
        }
        dados.dataAgenda = r.data_reserva;
        inpAgendaData.value = dados.dataAgenda;
        await carregarTudo();
        mudarAba('agenda');
      } catch (err) {
        mostrarAlerta(err.message, 'err');
      }
    });

    // Ações nas tabelas (aprovar, concluir, cancelar, reativar, ativar/desativar quadra)
    document.body.addEventListener('click', async (e) => {
      const btnStatus = e.target.closest('[data-status]');
      if (btnStatus) {
        try {
          const id = btnStatus.dataset.id;
          const novoStatus = btnStatus.dataset.status;
          await requisicao(`/api/reservas/${id}/status`, {
            method: 'PATCH',
            body: JSON.stringify({ status_reserva: novoStatus }),
          });
          mostrarAlerta(`Reserva #${id} alterada para "${novoStatus}".`, 'ok');
          await carregarTudo();
        } catch (err) {
          mostrarAlerta(err.message, 'err');
        }
        return;
      }

      const btnQuadra = e.target.closest('[data-toggle-quadra]');
      if (btnQuadra) {
        try {
          const qid = btnQuadra.dataset.toggleQuadra;
          const ativa = btnQuadra.dataset.ativa === '1';
          await requisicao(`/api/quadras/${qid}`, {
            method: 'PATCH',
            body: JSON.stringify({ status_ativa: !ativa }),
          });
          mostrarAlerta('Status da quadra atualizado.', 'ok');
          await carregarTudo();
        } catch (err) {
          mostrarAlerta(err.message, 'err');
        }
      }
    });

    document.getElementById('tbody-equipamentos').addEventListener('change', async (e) => {
      const sel = e.target.closest('[data-eq-estado]');
      if (!sel) return;
      try {
        await requisicao(`/api/equipamentos/${sel.dataset.eqEstado}`, {
          method: 'PATCH',
          body: JSON.stringify({ estado_conservacao: sel.value }),
        });
        mostrarAlerta('Estado do equipamento atualizado.', 'ok');
        await carregarTudo();
      } catch (err) {
        mostrarAlerta(err.message, 'err');
      }
    });

    // Painel administrativo: perfis, prioridades, ativação e senha
    document.getElementById('btn-recarregar-admin').addEventListener('click', carregarPainelAdmin);

    document.getElementById('tbody-admin-usuarios').addEventListener('change', async (e) => {
      const sel = e.target.closest('[data-cred-campo]');
      if (!sel) return;
      try {
        await requisicao(`/api/credenciais/${sel.dataset.credId}`, {
          method: 'PATCH',
          body: JSON.stringify({ [sel.dataset.credCampo]: sel.value }),
        });
        mostrarAlerta('Credencial atualizada com sucesso.', 'ok');
        await carregarTudo();
      } catch (err) {
        mostrarAlerta(err.message, 'err');
        await carregarPainelAdmin();
      }
    });

    document.getElementById('tbody-admin-usuarios').addEventListener('click', async (e) => {
      const btn = e.target.closest('[data-admin-acao]');
      if (!btn) return;
      const id = btn.dataset.id;
      try {
        if (btn.dataset.adminAcao === 'toggle-ativo') {
          const ativo = btn.dataset.ativo === '1';
          await requisicao(`/api/credenciais/${id}`, {
            method: 'PATCH',
            body: JSON.stringify({ ativo: !ativo }),
          });
          mostrarAlerta(`Acesso ${!ativo ? 'ativado' : 'desativado'}.`, 'ok');
          await carregarTudo();
        } else if (btn.dataset.adminAcao === 'reset-senha') {
          const nova = window.prompt('Informe a nova senha (mínimo 4 caracteres):');
          if (nova === null) return;
          if (nova.trim().length < 4) {
            mostrarAlerta('A senha deve possuir ao menos 4 caracteres.', 'err');
            return;
          }
          await requisicao(`/api/credenciais/${id}`, {
            method: 'PATCH',
            body: JSON.stringify({ senha: nova.trim() }),
          });
          mostrarAlerta('Senha redefinida com sucesso.', 'ok');
        }
      } catch (err) {
        mostrarAlerta(err.message, 'err');
      }
    });

    document.getElementById('adm-vinculo').addEventListener('change', () => {
      const vinculo = document.getElementById('adm-vinculo').value;
      document.getElementById('adm-prioridade').value =
        vinculo === 'docente' ? 'P1' : vinculo === 'servidor' ? 'P2' : 'P3';
    });

    document.getElementById('form-admin-usuario').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        const res = await requisicao('/api/usuarios', {
          method: 'POST',
          body: JSON.stringify({
            nome: document.getElementById('adm-nome').value,
            email: document.getElementById('adm-email').value,
            matricula_ra: document.getElementById('adm-ra').value,
            tipo_vinculo: document.getElementById('adm-vinculo').value,
            login: document.getElementById('adm-login').value,
            senha: document.getElementById('adm-senha').value,
            perfil: document.getElementById('adm-perfil').value,
            prioridade_padrao: document.getElementById('adm-prioridade').value,
          }),
        });
        mostrarAlerta(`Usuário "${res.usuario.nome}" criado com acesso "${res.usuario.login}".`, 'ok');
        e.target.reset();
        document.getElementById('adm-senha').value = 'unesp123';
        document.getElementById('adm-prioridade').value = 'P3';
        await carregarTudo();
      } catch (err) {
        mostrarAlerta(err.message, 'err');
      }
    });

    // Edição/remarcação de reservas pelo admin
    document.body.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-editar-reserva]');
      if (btn) abrirModalReserva(btn.dataset.editarReserva);
    });

    document.getElementById('modal-fechar').addEventListener('click', fecharModalReserva);
    document.getElementById('modal-reserva').addEventListener('click', (e) => {
      if (e.target.id === 'modal-reserva') fecharModalReserva();
    });

    document.getElementById('form-editar-reserva').addEventListener('submit', async (e) => {
      e.preventDefault();
      const id = dados.editandoReserva && dados.editandoReserva.id_reserva;
      if (!id) return;
      const payload = {
        id_quadra: Number(document.getElementById('modal-quadra').value),
        id_modalidade: Number(document.getElementById('modal-modalidade').value),
        data_reserva: document.getElementById('modal-data').value,
        hora_inicio: document.getElementById('modal-inicio').value,
        hora_fim: document.getElementById('modal-fim').value,
        num_participantes: Number(document.getElementById('modal-participantes').value),
        tipo_prioridade: document.getElementById('modal-prioridade').value,
        status_reserva: document.getElementById('modal-status').value,
      };
      if (document.getElementById('modal-remover-equips').checked) {
        payload.equipamentos = [];
      }
      try {
        await requisicao(`/api/reservas/${id}`, {
          method: 'PATCH',
          body: JSON.stringify(payload),
        });
        mostrarAlerta(`Reserva #${id} atualizada com sucesso.`, 'ok');
        fecharModalReserva();
        await carregarTudo();
      } catch (err) {
        mostrarAlerta(err.message, 'err');
      }
    });

    // Filtros
    ['flt-data', 'flt-quadra', 'flt-prioridade', 'flt-status'].forEach((id) => {
      document.getElementById(id).addEventListener('change', carregarReservas);
    });
    document.getElementById('btn-limpar-filtros').addEventListener('click', () => {
      ['flt-data', 'flt-quadra', 'flt-prioridade', 'flt-status'].forEach((id) => {
        document.getElementById(id).value = '';
      });
      carregarReservas();
    });
    document.getElementById('admin-filtro-vinculo').addEventListener('change', renderAdmin);

    document.getElementById('form-equipamento').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        const res = await requisicao('/api/equipamentos', {
          method: 'POST',
          body: JSON.stringify({
            id_quadra: Number(document.getElementById('eq-quadra').value),
            nome_equipamento: document.getElementById('eq-nome').value,
            quantidade_disponivel: Number(document.getElementById('eq-qtd').value),
            estado_conservacao: document.getElementById('eq-estado').value,
          }),
        });
        mostrarAlerta(`Equipamento "${res.equipamento.nome_equipamento}" adicionado!`, 'ok');
        e.target.reset();
        await carregarTudo();
      } catch (err) {
        mostrarAlerta(err.message, 'err');
      }
    });

    // SQL
    document.getElementById('botoes-sql').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-preset]');
      if (!btn || !dados.sqlCatalogo) return;
      const item = dados.sqlCatalogo.preset_queries.find((q) => q.id === btn.dataset.preset);
      if (item) {
        document.getElementById('sql-input').value = item.sql;
        executarConsultaSql();
      }
    });
    document.getElementById('btn-executar-sql').addEventListener('click', executarConsultaSql);

    document.getElementById('btn-reset-demo').addEventListener('click', async () => {
      try {
        const res = await requisicao('/api/demo/reset', { method: 'POST', body: '{}' });
        mostrarAlerta(res.mensagem, 'ok');
        await carregarTudo();
      } catch (err) {
        mostrarAlerta(err.message, 'err');
      }
    });
  }

  document.addEventListener('DOMContentLoaded', async () => {
    iniciarEventos();
    try {
      await iniciarAplicacao();
    } catch (err) {
      exibirTelaLogin();
      exibirErroLogin(`Erro ao iniciar o sistema: ${err.message}`);
    }
  });
})();
