/* =============================================================================
   PipeTrack 4D — Desmontagem e Montagem
   -----------------------------------------------------------------------------
   Fontes (somente estas):
     - pastas PJ-USIMINAS-UMSA-XXXX: desenho de referência (desmontagem) e
       plotagem do DWG (montagem)
     - APP_3D/controle_avanco.xlsx: avanço lançado pela equipe
   Módulos: utilidades · estado (fase/projeto) · KPIs · resumo · detalhe por
            projeto com visualizador do desenho · planilha · relatório · polling
   ============================================================================= */
(() => {
  'use strict';
  const bootstrap = window.bootstrap;

  /* ---------------------------------------------------------------- utilidades */
  const _nf = {};
  const nf = (d) => (_nf[d] ||= new Intl.NumberFormat('pt-BR', { minimumFractionDigits: d, maximumFractionDigits: d }));
  const isNum = (x) => x !== null && x !== undefined && !Number.isNaN(x);
  const fmt = (x, d = 0) => (isNum(x) ? nf(d).format(x) : '–');
  const fmtPct = (x, d = 1) => (isNum(x) ? `${fmt(x, d)}%` : '–');
  const fmtPP = (x) => (isNum(x) ? `${x > 0 ? '+' : ''}${fmt(x, 1)} p.p.` : '–');
  const fmtDate = (iso) => { if (!iso) return '–'; const [y, m, d] = String(iso).slice(0, 10).split('-'); return `${d}/${m}/${y}`; };
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
  const $id = (id) => document.getElementById(id);

  async function api(url, opts = {}) {
    const r = await fetch(url, opts);
    const ct = r.headers.get('content-type') || '';
    const body = ct.includes('json') ? await r.json() : null;
    if (!r.ok) throw new Error(body?.erro || `${r.status} ${r.statusText}`);
    return body;
  }

  function toast(msg, type = 'info', delay = 5000) {
    const icon = { ok: 'bi-check-circle-fill text-success', err: 'bi-x-octagon-fill text-danger', warn: 'bi-exclamation-triangle-fill text-warning', info: 'bi-info-circle-fill text-info' }[type];
    const el = document.createElement('div');
    el.className = 'toast align-items-center';
    el.setAttribute('role', type === 'err' ? 'alert' : 'status');
    el.innerHTML = `<div class="d-flex"><div class="toast-body"><i class="bi ${icon} me-2"></i>${esc(msg)}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Fechar"></button></div>`;
    $id('toasts').appendChild(el);
    const t = new bootstrap.Toast(el, { delay });
    el.addEventListener('hidden.bs.toast', () => el.remove());
    t.show();
  }

  const banner = (type, html) => {
    const icon = { warn: 'bi-exclamation-triangle text-warning', err: 'bi-x-octagon text-danger', info: 'bi-info-circle text-info' }[type];
    return `<div class="banner ${type}"><i class="bi ${icon}"></i><div>${html}</div></div>`;
  };
  const statusBadge = (o) => `<span class="status-badge"><span class="dot" style="background:${o.cor}"></span>${esc(o.status_rotulo)}</span>`;
  const meter = (v, cor) => `<div class="meter neutral"><span style="width:${clamp(v || 0, 0, 100)}%;background:${cor}"></span></div>`;
  function desvioChip(d) {
    if (!isNum(d)) return '';
    const cls = d >= 0 ? 'chip-ok' : d > -5 ? 'chip-info' : d > -15 ? 'chip-warn' : 'chip-crit';
    return `<span class="chip ${cls}"><i class="bi ${d >= 0 ? 'bi-arrow-up-right' : 'bi-arrow-down-right'}"></i>${esc(fmtPP(d))}</span>`;
  }

  /* ---------------------------------------------------------------- estado */
  const PHASE_LABEL = { desmontagem: 'Desmontagem', montagem: 'Montagem' };
  const S = { data: null, versao: null, fase: 'desmontagem', projeto: '', viewers: new Map(), v3d: new Map(), edits: {},
    vista: localStorage.getItem('pt-vista') === 'pdf' ? 'pdf' : '3d' };
  (function readHash() {
    const h = new URLSearchParams(location.hash.slice(1));
    if (PHASE_LABEL[h.get('fase')]) S.fase = h.get('fase');
    S.projeto = h.get('projeto') || '';
  })();
  const writeHash = () => history.replaceState(null, '', `#fase=${S.fase}${S.projeto ? `&projeto=${encodeURIComponent(S.projeto)}` : ''}`);
  const selected = () => (S.data?.projetos || []).filter((p) => !S.projeto || p.codigo === S.projeto);

  /* ---------------------------------------------------------------- render geral */
  function render() {
    const d = S.data;
    if (!d) return;
    const fase = S.fase; const label = PHASE_LABEL[fase];
    document.querySelectorAll('.seg-btn').forEach((b) => {
      const on = b.dataset.fase === fase;
      b.classList.toggle('active', on); b.setAttribute('aria-checked', on ? 'true' : 'false'); b.tabIndex = on ? 0 : -1;
    });
    const sel = $id('fProjeto');
    const opts = ['<option value="">Todos os projetos</option>', ...d.projetos.map((p) => `<option value="${esc(p.codigo)}">${esc(p.codigo)} — ${esc(p.rede)}</option>`)];
    sel.innerHTML = opts.join('');
    if (S.projeto && !d.projetos.some((p) => p.codigo === S.projeto)) S.projeto = '';
    sel.value = S.projeto;
    sel.classList.toggle('is-active', !!S.projeto);
    $id('phaseOrigin').innerHTML = `<i class="bi bi-info-circle"></i> ${esc(label)}: ${esc(d.fases[fase].origem)}`;
    $id('btnPdfTxt').textContent = `Relatório de ${label}`;
    writeHash();

    // cabeçalho
    const ctl = d.controle;
    $id('headTitle').textContent = `Controle de desmontagem e montagem — ${d.projetos.length} projeto(s) na pasta`;
    $id('cutDate').textContent = ctl ? `${fmtDate(ctl.data_corte)}${ctl.data_corte_origem === 'data de hoje' ? ' (hoje)' : ''}` : '–';
    $id('dataSource').innerHTML = `<i class="bi bi-file-earmark-spreadsheet"></i> ${ctl ? `${esc(ctl.arquivo)} · salva em ${esc(ctl.modificado_em)}` : 'planilha não carregada'}`;
    const live = $id('liveStatus');
    live.className = `live ${d.erro_planilha ? 'err' : 'ok'}`;
    live.querySelector('.txt').textContent = d.erro_planilha ? 'erro na planilha' : 'monitorando arquivos';

    // avisos
    let html = '';
    if (d.erro_planilha) html += banner('err', `Erro ao ler a planilha de controle: <b>${esc(d.erro_planilha)}</b>${ctl ? ' — exibindo a última versão válida.' : ''}`);
    if (d.avisos?.length) html += banner('warn', `<b>Avisos da planilha:</b> ${d.avisos.map(esc).join(' · ')}`);
    if (!d.projetos.length) html += banner('warn', 'Nenhuma pasta <b>PJ-USIMINAS-*</b> encontrada na pasta do app.');
    $id('banners').innerHTML = html;

    renderKpis();
    renderSummary();
    renderDetails();
  }

  function renderKpis() {
    const fase = S.fase; const projs = selected(); const label = PHASE_LABEL[fase];
    const phs = projs.map((p) => p.fases[fase]);
    const withItems = phs.filter((f) => f.itens);
    const av = S.projeto ? phs[0]?.avanco : S.data.fases[fase].avanco;
    const ref = S.projeto ? phs[0] : S.data.fases[fase];
    $id('kAvLabel').textContent = S.projeto ? `Avanço da ${label.toLowerCase()} — ${S.projeto}` : `Avanço da ${label.toLowerCase()} (média dos projetos)`;
    $id('kAv').textContent = fmtPct(av);
    $id('kAvBar').style.width = `${clamp(av || 0, 0, 100)}%`;
    $id('kAvBar').style.background = ref?.cor || '#808080';
    const plans = withItems.map((f) => f.planejado);
    const plan = plans.length && plans.every(isNum) ? plans.reduce((a, b) => a + b, 0) / plans.length : null;
    const pm = $id('kAvPlan');
    pm.classList.toggle('d-none', !isNum(plan));
    if (isNum(plan)) { pm.style.left = `calc(${clamp(plan, 0, 100)}% - 1.5px)`; pm.title = `Planejado ${fmtPct(plan)}`; }
    $id('kAvSub').innerHTML = ref ? `${statusBadge(ref)}${S.projeto ? '' : ' · média simples dos projetos'}` : '';
    $id('kProj').textContent = fmt(projs.length);
    $id('kProjSub').textContent = `${withItems.length} com itens na aba ${label}`;
    const done = phs.reduce((a, f) => a + f.concluidos, 0); const tot = phs.reduce((a, f) => a + f.itens, 0);
    $id('kDone').innerHTML = `${fmt(done)} <small>de ${fmt(tot)}</small>`;
    $id('kDoneSub').textContent = fase === 'desmontagem' ? 'trechos (marcação, corte e retirada) e itens do plano de corte' : 'trechos (posicionamento, ajuste e solda)';
    $id('kPlan').textContent = fmtPct(plan);
    $id('kPlanSub').innerHTML = isNum(plan) ? desvioChip(av - plan) : 'informe Início Previsto e Data Prevista';
    const late = phs.reduce((a, f) => a + f.atrasados, 0);
    $id('kLate').textContent = fmt(late);
    $id('kLateSub').textContent = late ? 'Data Prevista vencida e avanço < 100%' : 'nenhum item com Data Prevista vencida';
  }

  function usedDrawing(p, fase) {
    if (fase === 'desmontagem') return p.referencia.map((r) => r.arquivo).join(', ') || 'não encontrado';
    return p.plotagem ? `${p.plotagem.arquivo} (plotagem de ${p.dwg?.arquivo || 'DWG'})` : 'PDF plotado não encontrado';
  }

  function renderSummary() {
    const fase = S.fase;
    $id('sumHint').textContent = `${PHASE_LABEL[fase]} · clique numa linha para ver o projeto`;
    const rows = S.data.projetos.map((p) => {
      const f = p.fases[fase];
      return `<tr data-proj="${esc(p.codigo)}" class="${S.projeto === p.codigo ? 'selected' : ''}" tabindex="0">
        <td class="fw-semibold">${esc(p.codigo)}${p.avisos.length ? ` <i class="bi bi-exclamation-triangle text-warning" title="${esc(p.avisos.join(' · '))}"></i>` : ''}</td>
        <td>${esc(p.rede)}</td>
        <td class="dim">${esc(usedDrawing(p, fase))}</td>
        <td><div class="av-cell">${meter(f.avanco, f.cor)}<b>${fmtPct(f.avanco)}</b></div></td>
        <td>${statusBadge(f)}</td>
        <td class="num">${fmt(f.concluidos)}/${fmt(f.itens)}</td>
        <td class="num">${fmtPct(f.planejado)}</td>
        <td class="num">${fmtPP(f.desvio)}</td>
        <td class="num">${fmt(f.atrasados)}</td></tr>`;
    }).join('');
    const tb = $id('sumTable').querySelector('tbody');
    tb.innerHTML = rows || '<tr><td colspan="9" class="empty">Nenhum projeto.</td></tr>';
    tb.querySelectorAll('tr[data-proj]').forEach((tr) => {
      const go = () => { S.projeto = S.projeto === tr.dataset.proj ? '' : tr.dataset.proj; render(); if (S.projeto) $id('details').scrollIntoView({ behavior: 'smooth', block: 'start' }); };
      tr.addEventListener('click', go);
      tr.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
    });
  }

  /* ---------------------------------------------------------------- detalhe */
  function renderDetails() {
    const fase = S.fase;
    S.viewers.forEach((v) => v.destroy());
    S.viewers.clear();
    const host = $id('details');
    // os visualizadores 3D sobrevivem à nova renderização (o GLB não é recarregado)
    S.v3d.forEach((v) => v.el.remove());
    host.innerHTML = selected().map((p) => detailHtml(p, fase)).join('');
    selected().forEach((p) => {
      const el = host.querySelector(`[data-detail="${CSS.escape(p.codigo)}"]`);
      el.querySelectorAll('.vtab').forEach((b) => b.addEventListener('click', () => setVista(b.dataset.vista)));
      attach3d(el, p, fase);
      bindEditor(el, p);
    });
    setVista(S.vista);
    // libera os modelos de projetos que saíram da tela
    const keep = new Set(selected().map((p) => p.codigo));
    S.v3d.forEach((v, k) => { if (!keep.has(k.split('|')[0])) { v.dispose(); S.v3d.delete(k); } });
  }

  function setVista(vista) {
    S.vista = vista;
    localStorage.setItem('pt-vista', vista);
    selected().forEach((p) => {
      const el = document.querySelector(`[data-detail="${CSS.escape(p.codigo)}"]`);
      if (!el) return;
      el.querySelectorAll('.vtab').forEach((b) => { const on = b.dataset.vista === vista; b.classList.toggle('active', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
      el.querySelectorAll('.vpane').forEach((pn) => { pn.hidden = pn.dataset.pane !== vista; });
      const pages = p.fases[S.fase].paginas;
      if (vista === 'pdf' && pages.length && !S.viewers.has(p.codigo)) S.viewers.set(p.codigo, new DrawingViewer(el.querySelector('.dv'), p, pages));
      if (vista === '3d') viewersOf(p.codigo).forEach(([, v]) => v.resize());
    });
  }

  /* ---------------------------------------------------------------- modelo 3D: situação e anexação */
  function v3dState(p, u = '') {
    const f = p.fases[S.fase];
    // fase com trechos: cada trecho na cor da sua faixa (inclui o que foi lançado e ainda não salvo);
    // projeto com unidades (boosters): só os trechos da unidade u, cada unidade no seu 3D
    const trechos = trechosOf(p).filter((i) => !u || unidadeOf(i) === u).map((i) => {
      const av = previewAv(ek(p), i); const s = statusOf(av);
      return { nome: nomeCurto(i), linha: i.linha, pecas: i.pecas, avanco: av, cor: s.cor, status: s.rotulo, editado: !!S.edits[ek(p)]?.[i.linha] };
    });
    // avanço da fase com o que foi lançado e ainda não salvo (mesma conta do servidor: média simples dos itens);
    // é a cor da tubulação quando os trechos não têm peças ligadas no modelo (ex.: 0056 na desmontagem)
    const vals = f.itens_lista.map((i) => (i.tipo === 'trecho' ? previewAv(ek(p), i) : i.avanco)).filter(isNum);
    const av = vals.length ? Math.round((vals.reduce((a, b) => a + b, 0) / vals.length) * 10) / 10 : f.avanco;
    const sf = isNum(av) ? statusOf(av) : { cor: f.cor, rotulo: f.status_rotulo };
    const m = modelOf(p);
    return { cor: sf.cor, avanco: av, status: sf.rotulo, fase: PHASE_LABEL[S.fase], codigo: p.codigo, trechos, unidade: u,
      equipamento: !!m.equipamento, cortes: m.cortes || 0 };
  }

  function attach3d(el, p, fase) {
    const host = el.querySelector('.v3d-host'); const info = el.querySelector('.v3d-info');
    const m = modelOf(p, fase);
    const ref = m.origem === 'referencia';
    const conv = m.estado === 'fila' || m.estado === 'convertendo';
    let note = '';
    if (m.disponivel && m.desatualizado) note = conv ? 'O DWG foi alterado: gerando o modelo de novo…' : 'O DWG foi alterado depois deste modelo.';
    if (m.disponivel) {
      if (trechosOf(p).length && !m.por_peca) note = conv ? 'Gerando de novo o modelo com as peças separadas, para a cor por trecho…' : 'Modelo antigo: gere de novo para a cor por trecho.';
      // um 3D por unidade (ex.: Booster 1 e Booster 2, lado a lado); projeto sem unidades: um 3D só
      const us = unidadesOf(p, fase);
      const keys = us.length ? us.map((u) => [`${p.codigo}|${u}`, u]) : [[p.codigo, '']];
      viewersOf(p.codigo).forEach(([k, v]) => { if (!keys.some(([kk]) => kk === k)) { v.dispose(); S.v3d.delete(k); } });
      const wrap = document.createElement('div');
      wrap.className = us.length ? 'v3d-multi' : 'v3d-single';
      keys.forEach(([k, u]) => {
        let v = S.v3d.get(k);
        if (v && v.url !== m.url) { v.dispose(); S.v3d.delete(k); v = null; }
        if (!v) { v = new Viewer3D(p.codigo, m.url, u); S.v3d.set(k, v); }
        v.onPick = (t) => { if (t) focusTrecho(p.codigo, t.linha); };
        wrap.appendChild(v.el);
        v.setState(v3dState(p, u), note);
      });
      host.appendChild(wrap);
      if (ref) {
        const est = (m.pecas_tubulacao || []).filter((x) => x.estimado).map((x) => x.handle);
        info.innerHTML = `<i class="bi bi-box"></i> Modelo esquemático montado com as cotas do desenho de referência <b>${esc(m.desenho || '')}</b> (${esc(m.regiao || '')}) · gerado em ${esc(m.gerado_em || '–')}
          <br><i class="bi bi-exclamation-triangle text-warning"></i> ${(m.avisos || []).map(esc).join(' · ')}${est.length ? ` · <b>Estimado</b> (sem cota no desenho): ${esc(est.join(', '))}` : ''}`;
        el.querySelectorAll('.btn-conv').forEach((b) => b.addEventListener('click', () => convert3d(p.codigo, b)));
        return;
      }
      const tub = m.tubulacao || {};
      info.innerHTML = `<i class="bi bi-box"></i> ${fmt(m.solidos)} sólidos 3D de <b>${esc(m.dwg?.arquivo || '')}</b> (modificado em ${esc(m.dwg?.modificado_em || '–')}) · modelo gerado em ${esc(m.gerado_em || '–')} pelo AutoCAD
        <br><i class="bi bi-bounding-box"></i> Tubulação: ${tub.encontrada ? `${esc((tub.layers || []).join(', '))} — ${fmt(tub.solidos)} sólidos` : '<b class="text-warning">não identificada</b>'} · <span class="dim">${esc(tub.regra || '')}</span>
        ${conv ? '' : `<button type="button" class="btn btn-sm btn-ghost ms-1 btn-conv" title="Exportar de novo os sólidos do DWG pelo AutoCAD"><i class="bi bi-arrow-repeat"></i> Gerar de novo</button>`}`;
    } else {
      let msg;
      if (conv) msg = `<div class="spinner-border spinner-border-sm text-success me-2" role="status"></div>Gerando o modelo 3D a partir do DWG pelo AutoCAD… <span class="dim">(${esc(m.mensagem || '')}; leva de 1 a 4 minutos)</span>`;
      else if (m.estado === 'erro') msg = `<i class="bi bi-x-octagon text-danger me-2"></i>Falha ao gerar o modelo 3D: ${esc(m.mensagem)} <button type="button" class="btn btn-sm btn-ghost ms-2 btn-conv"><i class="bi bi-arrow-repeat"></i> Tentar de novo</button>`;
      else if (m.sem_dwg) msg = '<i class="bi bi-exclamation-triangle text-warning me-2"></i>Projeto sem DWG na pasta: não há geometria 3D para exibir.';
      else if (!m.autocad) msg = '<i class="bi bi-exclamation-triangle text-warning me-2"></i>AutoCAD não encontrado nesta máquina: o modelo 3D é gerado pelo accoreconsole.exe do AutoCAD (defina PIPETRACK_AUTOCAD se estiver em outra pasta).';
      else msg = `<i class="bi bi-box me-2"></i>Modelo 3D ainda não gerado. <button type="button" class="btn btn-sm btn-primary ms-2 btn-conv"><i class="bi bi-box"></i> Gerar modelo 3D</button>`;
      host.innerHTML = `<div class="v3d-empty">${msg}</div>`;
      info.innerHTML = '';
    }
    el.querySelectorAll('.btn-conv').forEach((b) => b.addEventListener('click', () => convert3d(p.codigo, b)));
  }

  async function convert3d(code, btn) {
    btn.disabled = true;
    try {
      const r = await api(`/api/modelo3d/${encodeURIComponent(code)}/converter`, { method: 'POST' });
      toast(`${code}: ${r.mensagem}`, 'info');
      await load();
    } catch (e) { toast(e.message, 'err'); btn.disabled = false; }
  }

  function transcricaoHtml(p, fase) {
    const t = p.transcricao;
    if (!t) return '<div class="empty">Projeto sem linha na aba Projetos da planilha de controle.</div>';
    const fields = [['Título no carimbo do projeto', t.titulo]];
    if (fase === 'desmontagem') fields.push(['Desenho de referência', t.referencia], ['Título no carimbo do desenho de referência', t.titulo_referencia]);
    fields.push(['Diâmetro da tubulação (mm)', t.diametro]);
    if (fase === 'desmontagem') fields.push(['Peso informado no plano de corte', t.peso]);   // peso da tubulação velha
    return `<dl class="facts">${fields.filter((f) => f[1]).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>
      <div class="fonte"><i class="bi bi-bookmark"></i> Fonte: ${esc(t.fonte || '–')}</div>`;
  }

  function itemsHtml(p, fase) {
    const f = p.fases[fase]; const items = f.itens_lista;
    if (!items.length) return `<div class="empty">Sem itens deste projeto na aba ${PHASE_LABEL[fase]} da planilha.</div>`;
    const rows = items.map((i) => `<tr title="${esc(i.observacao)}">
      <td><span class="fw-semibold">${esc(i.item)}</span>${i.atrasado ? ' <i class="bi bi-clock-history text-danger" title="Data Prevista vencida"></i>' : ''}<div class="src" title="${esc(i.fonte)}">${esc(i.tipo === 'trecho' && i.pecas.length ? `${PECAS_TXT(p, fase)}: ${i.pecas.join(', ')}` : i.fonte)}</div></td>
      <td><div class="av-cell">${meter(i.avanco, i.cor)}<b>${fmtPct(i.avanco)}</b></div><div class="src">${statusBadge(i)}</div></td>
      <td class="num">${fmtDate(i.fim_prev)}<div class="src">${i.ini_prev ? `início ${fmtDate(i.ini_prev)}` : ''}</div></td>
      <td class="num">${fmtDate(i.fim_real)}<div class="src">${i.ini_real ? `início ${fmtDate(i.ini_real)}` : ''}</div></td>
      <td class="num">${fmtPP(i.desvio)}</td></tr>`).join('');
    let stages = '';
    if (fase === 'montagem') {
      stages = items.filter((i) => i.tipo !== 'trecho').map((i) => `<h4 class="sub-h">Etapas — ${esc(i.item)} <span class="f">(peso no avanço)</span></h4>
        <div class="stages">${i.atividades.map((e) => `<div class="stage-row"><div>${esc(e.nome)}<span class="w">peso ${fmt(e.peso, 0)}</span></div>
          <div class="meter"><span style="width:${clamp(e.valor || 0, 0, 100)}%"></span></div>
          <div class="v">${isNum(e.valor) ? fmtPct(e.valor, 0) : '–'}</div></div>`).join('')}</div>`).join('');
    }
    return `<div class="table-responsive"><table class="table pt-table items">
      <thead><tr><th>Item</th><th>Avanço</th><th class="num">Data prevista</th><th class="num">Data realizada</th><th class="num">Desvio</th></tr></thead>
      <tbody>${rows}</tbody></table></div>${stages}`;
  }

  /* ---------------------------------------------------------------- avanço por trecho (lançamento no painel) */
  function statusOf(av) {
    const k = !isNum(av) || av <= 0 ? 'nao_iniciado' : av >= 100 ? 'concluido' : av <= 30 ? 'baixo' : av <= 70 ? 'medio' : 'alto';
    const b = S.data.faixas.find((f) => f.chave === k);
    return { chave: k, cor: b.cor, rotulo: b.rotulo };
  }
  const trechosOf = (p, fase = S.fase) => p.fases[fase].itens_lista.filter((i) => i.tipo === 'trecho');
  // unidades (ex.: 3 boosters idênticos): nome do trecho "Booster 1 | Trecho 1 - superior"
  const unidadeOf = (i) => (i.item.includes(' | ') ? i.item.split(' | ')[0].trim() : '');
  const nomeCurto = (i) => (i.item.includes(' | ') ? i.item.split(' | ').slice(1).join(' | ').trim() : i.item);
  const unidadesOf = (p, fase = S.fase) => [...new Set(trechosOf(p, fase).map(unidadeOf).filter(Boolean))];
  // visualizadores 3D de um projeto: chave "codigo" ou, com unidades, "codigo|Booster N" (um por unidade)
  const viewersOf = (code) => [...S.v3d].filter(([k]) => k === code || k.startsWith(`${code}|`));
  const refresh3d = (p) => viewersOf(p.codigo).forEach(([k, v]) => v.setState(v3dState(p, k.includes('|') ? k.slice(p.codigo.length + 1) : '')));
  // alterações não salvas: por projeto e fase (montagem e desmontagem têm trechos diferentes)
  const ek = (p, fase = S.fase) => `${p.codigo}|${fase}`;
  const editVal = (k, i, a) => S.edits[k]?.[i.linha]?.[a.nome];
  function previewAv(k, i) {
    const tw = i.atividades.reduce((s, a) => s + a.peso, 0);
    if (!tw) return 0;
    return Math.round((i.atividades.reduce((s, a) => s + ((editVal(k, i, a) ?? a.valor) || 0) * a.peso, 0) / tw) * 10) / 10;
  }
  const nEdits = (k) => Object.values(S.edits[k] || {}).reduce((s, o) => s + Object.keys(o).length, 0);
  // modelo 3D exibido: na desmontagem, o montado das cotas do desenho de referência (quando houver)
  const modelOf = (p, fase = S.fase) => (fase === 'desmontagem' && p.modelo_ref?.disponivel ? p.modelo_ref : p.modelo3d) || {};
  const PECAS_TXT = (p, fase = S.fase) => (modelOf(p, fase).origem === 'referencia' ? 'Peças do modelo' : 'Peças do DWG');

  /* cabeçalho de cada unidade (ex.: Booster 1 e Booster 2): avanço com o que foi lançado e não salvo */
  function unidadeAv(p, u) {
    const its = trechosOf(p).filter((i) => unidadeOf(i) === u);
    return its.length ? Math.round((its.reduce((a, i) => a + previewAv(ek(p), i), 0) / its.length) * 10) / 10 : 0;
  }
  function unidadeHeadHtml(p, u) {
    const av = unidadeAv(p, u); const s = statusOf(av);
    return `<span class="te-swatch" style="background:${s.cor}"></span>${esc(u)} <b>${fmtPct(av)}</b><span class="dim">${esc(s.rotulo)}</span>`;
  }

  function trechoEditorHtml(p) {
    const items = trechosOf(p);
    if (!items.length) {
      return `<div class="te-none"><i class="bi bi-info-circle"></i> Trechos de montagem ainda não definidos para este projeto.
        Defina-os na aba <b>Trechos</b> da planilha (projeto, nome do trecho e peças do DWG). O código de cada peça aparece ao passar o mouse sobre a tubulação no modelo 3D.</div>`;
    }
    const pecasModelo = new Map((modelOf(p).pecas_tubulacao || []).map((x) => [x.handle, x]));
    const pesos = items[0].atividades.map((a) => `${a.nome} ${fmt(a.peso, a.peso % 1 ? 1 : 0)}`).join(' · ');
    const cards = items.map((i, n) => {
      const u = unidadeOf(i);
      const head = u && (n === 0 || unidadeOf(items[n - 1]) !== u) ? `<div class="te-ugroup" data-unidade="${esc(u)}">${unidadeHeadHtml(p, u)}</div>` : '';
      const av = previewAv(ek(p), i); const s = statusOf(av); const dirty = !!S.edits[ek(p)]?.[i.linha];
      const pecas = i.pecas.map((hp) => {
        const [h, rg] = hp.split(':');                     // "32DAC:0-37" = parte da peça
        const x = pecasModelo.get(h);
        if (!x) return `<span class="text-warning" title="Peça não encontrada no modelo 3D">${esc(hp)} ⚠</span>`;
        if (rg) return `${esc(h)} <span class="dim">(parte ${esc(rg.replace('-', '–'))}% do eixo)</span>`;
        if (x.nome) return `<span title="${esc(x.nome)}${x.fonte ? ` — ${esc(x.fonte)}` : ''}">${esc(h)}${x.estimado ? '<sup class="text-warning">*</sup>' : ''}</span>`;
        return `${h} <span class="dim">(${x.dim_mm.map((d) => fmt(d)).join(' × ')} mm)</span>`;
      }).join(', ');
      const acts = i.atividades.map((a) => {
        const v = editVal(ek(p), i, a) ?? a.valor ?? 0; const ch = editVal(ek(p), i, a) !== undefined;
        const id = `te-${p.codigo}-${i.linha}-${a.nome}`.replace(/[^\w-]/g, '_');
        return `<div class="te-act${ch ? ' changed' : ''}" data-ativ="${esc(a.nome)}">
          <label for="${id}">${esc(a.nome)}</label>
          <input type="range" min="0" max="100" step="5" value="${v}" aria-label="${esc(a.nome)} — ${esc(i.item)}">
          <div class="te-num"><input type="number" id="${id}" min="0" max="100" step="1" value="${v}" inputmode="decimal"><span>%</span></div>
          <div class="te-quick">${[0, 50, 100].map((q) => `<button type="button" data-q="${q}" title="${q}%">${q}</button>`).join('')}</div>
        </div>`;
      }).join('');
      return `${head}<div class="te-card${dirty ? ' dirty' : ''}" data-linha="${i.linha}" data-trecho="${esc(i.item)}" tabindex="-1">
        <div class="te-head">
          <span class="te-swatch" style="background:${s.cor}"></span>
          <div class="min-w-0"><div class="te-name">${esc(nomeCurto(i))}${dirty ? ' <span class="te-badge">não salvo</span>' : ''}</div>
            <div class="te-pecas">${pecas ? `${PECAS_TXT(p)}: ${pecas}` : esc(i.fonte)}</div></div>
          <div class="te-av"><b>${fmtPct(av)}</b><span class="status-badge"><span class="dot" style="background:${s.cor}"></span>${esc(s.rotulo)}</span></div>
        </div>
        <div class="meter neutral te-meter"><span style="width:${clamp(av, 0, 100)}%;background:${s.cor}"></span></div>
        <div class="te-acts">${acts}</div>
      </div>`;
    }).join('');
    const n = nEdits(ek(p));
    return `<div class="te" data-te="${esc(p.codigo)}">
      <div class="te-cards">${cards}</div>
      <div class="te-foot">
        <span class="te-count">${n ? `<i class="bi bi-pencil-square"></i> ${n} alteração(ões) não salva(s)` : `<i class="bi bi-check2"></i> Avanço = média ponderada das atividades (pesos: ${esc(pesos)})`}</span>
        <button type="button" class="btn btn-sm btn-ghost te-discard"${n ? '' : ' disabled'}>Descartar</button>
        <button type="button" class="btn btn-sm btn-primary te-save"${n ? '' : ' disabled'}><i class="bi bi-floppy"></i> Salvar avanço</button>
      </div>
    </div>`;
  }

  function bindEditor(el, p) {
    const te = el.querySelector('.te');
    if (!te) return;
    const code = p.codigo; const key = ek(p); const fase = S.fase;
    const items = new Map(trechosOf(p).map((i) => [String(i.linha), i]));
    const refreshCard = (card) => {
      const i = items.get(card.dataset.linha); const av = previewAv(key, i); const s = statusOf(av);
      const dirty = !!S.edits[key]?.[i.linha];
      card.classList.toggle('dirty', dirty);
      card.querySelector('.te-swatch').style.background = s.cor;
      card.querySelector('.te-av').innerHTML = `<b>${fmtPct(av)}</b><span class="status-badge"><span class="dot" style="background:${s.cor}"></span>${esc(s.rotulo)}</span>`;
      const m = card.querySelector('.te-meter span'); m.style.width = `${clamp(av, 0, 100)}%`; m.style.background = s.cor;
      const nm = card.querySelector('.te-name'); nm.innerHTML = `${esc(nomeCurto(i))}${dirty ? ' <span class="te-badge">não salvo</span>' : ''}`;
      const n = nEdits(key);
      te.querySelector('.te-count').innerHTML = n ? `<i class="bi bi-pencil-square"></i> ${n} alteração(ões) não salva(s)` : '<i class="bi bi-check2"></i> Sem alterações';
      te.querySelector('.te-save').disabled = !n; te.querySelector('.te-discard').disabled = !n;
      te.querySelectorAll('.te-ugroup').forEach((g) => { g.innerHTML = unidadeHeadHtml(p, g.dataset.unidade); });
      refresh3d(p);
    };
    const setVal = (card, act, v) => {
      const i = items.get(card.dataset.linha); const a = i.atividades.find((x) => x.nome === act.dataset.ativ);
      v = clamp(Math.round(Number(v) || 0), 0, 100);
      act.querySelector('input[type=range]').value = v; act.querySelector('input[type=number]').value = v;
      S.edits[key] ||= {}; S.edits[key][i.linha] ||= {};
      if (v === (a.valor ?? 0)) delete S.edits[key][i.linha][a.nome]; else S.edits[key][i.linha][a.nome] = v;
      if (!Object.keys(S.edits[key][i.linha]).length) delete S.edits[key][i.linha];
      act.classList.toggle('changed', S.edits[key]?.[i.linha]?.[a.nome] !== undefined);
      refreshCard(card);
    };
    te.querySelectorAll('.te-card').forEach((card) => {
      card.querySelectorAll('.te-act').forEach((act) => {
        act.querySelector('input[type=range]').addEventListener('input', (e) => setVal(card, act, e.target.value));
        act.querySelector('input[type=number]').addEventListener('change', (e) => setVal(card, act, e.target.value));
        act.querySelectorAll('[data-q]').forEach((b) => b.addEventListener('click', () => setVal(card, act, b.dataset.q)));
      });
      card.addEventListener('mouseenter', () => viewersOf(code).forEach(([, v]) => v.highlight(Number(card.dataset.linha))));
      card.addEventListener('mouseleave', () => viewersOf(code).forEach(([, v]) => v.highlight(null)));
    });
    te.querySelector('.te-discard').addEventListener('click', () => { delete S.edits[key]; render(); });
    te.querySelector('.te-save').addEventListener('click', async (ev) => {
      const btn = ev.currentTarget; btn.disabled = true;
      const trechos = Object.entries(S.edits[key] || {}).map(([linha, valores]) => ({ linha: Number(linha), trecho: items.get(linha).item, valores }));
      try {
        const r = await api(`/api/trechos/${encodeURIComponent(code)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ trechos, fase }) });
        delete S.edits[key];
        S.data = r; S.versao = r.versao; render();
        toast(`${code}: ${r.gravados} valor(es) gravado(s) na planilha de controle.`, 'ok');
      } catch (e) { toast(e.message, 'err', 9000); btn.disabled = false; }
    });
  }

  function focusTrecho(code, linha) {
    const card = document.querySelector(`.te[data-te="${CSS.escape(code)}"] .te-card[data-linha="${linha}"]`);
    if (!card) return;
    card.scrollIntoView({ behavior: 'smooth', block: 'center' });
    card.classList.remove('flash'); void card.offsetWidth; card.classList.add('flash');
    card.querySelector('input[type=number]')?.focus({ preventScroll: true });
  }

  function detailHtml(p, fase) {
    const f = p.fases[fase]; const pages = f.paginas;
    const src = fase === 'desmontagem' ? p.referencia[0] : p.plotagem;
    const tabs = pages.length > 1 ? `<div class="dv-tabs" role="tablist">${pages.map((g, k) => `<button type="button" role="tab" class="dv-tab${k ? '' : ' active'}" data-page="${k}" aria-selected="${k ? 'false' : 'true'}">${esc(g.rotulo)}</button>`).join('')}</div>` : '';
    const viewer = pages.length ? `
      <div class="dv">
        <div class="dv-bar">${tabs}
          <div class="dv-tools">
            <button type="button" class="btn btn-sm btn-ghost" data-zoom="out" title="Diminuir"><i class="bi bi-zoom-out"></i></button>
            <span class="dv-scale" aria-live="polite">–</span>
            <button type="button" class="btn btn-sm btn-ghost" data-zoom="in" title="Aumentar"><i class="bi bi-zoom-in"></i></button>
            <button type="button" class="btn btn-sm btn-ghost" data-zoom="fit" title="Ajustar à tela"><i class="bi bi-arrows-angle-contract"></i></button>
            <a class="btn btn-sm btn-ghost dv-open" target="_blank" rel="noopener" title="Abrir o PDF original"><i class="bi bi-box-arrow-up-right"></i> PDF</a>
          </div>
        </div>
        <div class="dv-stage" tabindex="0" aria-label="Desenho — arraste para mover, role para aproximar"><img alt="" draggable="false"><div class="dv-loading">Carregando desenho…</div></div>
        <div class="dv-cap"></div>
      </div>` : `<div class="empty">${fase === 'desmontagem' ? 'Nenhum PDF na pasta DESENHO DE REFERÊNCIA.' : 'Nenhum PDF plotado do DWG na pasta do projeto.'}</div>`;
    const warn = p.avisos.length ? banner('warn', p.avisos.map(esc).join('<br>')) : '';
    const ref = modelOf(p, fase).origem === 'referencia';
    // editor de trechos: sempre na montagem; na desmontagem, quando o projeto tiver trechos de desmontagem
    const editor = fase === 'montagem' || trechosOf(p, fase).length
      ? `<h4 class="sub-h"><i class="bi bi-sliders"></i> Lançar avanço por trecho <span class="f">— ${fase === 'montagem' ? 'posicionamento, ajuste e solda' : 'marcação, corte e retirada'}</span></h4>${trechoEditorHtml(p)}` : '';
    return `<article class="card pt-card mb-3 detail" data-detail="${esc(p.codigo)}">
      <div class="card-header detail-head">
        <div class="min-w-0"><div class="kicker">${esc(PHASE_LABEL[fase])} · ${esc(fase === 'montagem' ? 'projeto em DWG' : ref ? 'desenho de referência e modelo 3D das suas cotas' : 'desenho de referência e modelo 3D do DWG')}</div>
          <h3>${esc(p.codigo)} <span class="rede">— ${esc(p.rede)}</span></h3>
          <div class="file"><i class="bi bi-file-earmark-pdf"></i> ${esc(src ? `${src.arquivo} · modificado em ${src.modificado_em}` : 'arquivo não encontrado')}${fase === 'montagem' && p.dwg ? ` · DWG ${esc(p.dwg.arquivo)} (${esc(p.dwg.modificado_em)})` : ''}</div></div>
        <div class="detail-hero"><div class="v">${fmtPct(f.avanco)}</div>${statusBadge(f)}</div>
      </div>
      <div class="card-body">
        ${warn}
        <div class="row g-3">
          <div class="col-xl-7">
            <div class="vtabs" role="tablist" aria-label="Visualização">
              <button type="button" role="tab" class="vtab" data-vista="3d"><i class="bi bi-box"></i> Modelo 3D (${ref ? 'desenho de referência' : 'DWG'})</button>
              <button type="button" role="tab" class="vtab" data-vista="pdf"><i class="bi bi-file-earmark-pdf"></i> ${fase === 'desmontagem' ? 'Desenho de referência' : 'Plotagem do DWG'} (PDF)</button>
            </div>
            <div class="vpane" data-pane="3d"><div class="v3d-host"></div><div class="v3d-info"></div></div>
            <div class="vpane" data-pane="pdf" hidden>${viewer}</div>
          </div>
          <div class="col-xl-5">
            ${editor}
            <h4 class="sub-h${editor ? ' mt-3' : ''}">Dados do desenho</h4>${transcricaoHtml(p, fase)}
            <h4 class="sub-h mt-3">Itens e avanço lançado</h4>${itemsHtml(p, fase)}
          </div>
        </div>
      </div>
    </article>`;
  }

  /* ---------------------------------------------------------------- visualizador do desenho
     Imagem da página (1600 px; troca para 3600 px ao aproximar) com zoom pela roda / botões
     e arraste para mover. A imagem é a página do PDF da pasta, sem alterações. */
  class DrawingViewer {
    constructor(root, proj, pages) {
      this.root = root; this.proj = proj; this.pages = pages;
      this.stage = root.querySelector('.dv-stage'); this.img = root.querySelector('img');
      this.loading = root.querySelector('.dv-loading');
      this.s = 1; this.x = 0; this.y = 0; this.fitS = 1; this.hiRes = false; this.page = 0;
      this.ac = new AbortController();
      const sig = { signal: this.ac.signal };
      root.querySelectorAll('.dv-tab').forEach((t) => t.addEventListener('click', () => this.show(+t.dataset.page), sig));
      root.querySelector('[data-zoom="in"]').addEventListener('click', () => this.zoomAt(1.4), sig);
      root.querySelector('[data-zoom="out"]').addEventListener('click', () => this.zoomAt(1 / 1.4), sig);
      root.querySelector('[data-zoom="fit"]').addEventListener('click', () => this.fit(), sig);
      this.stage.addEventListener('wheel', (e) => { e.preventDefault(); const r = this.stage.getBoundingClientRect(); this.zoomAt(e.deltaY < 0 ? 1.2 : 1 / 1.2, e.clientX - r.left, e.clientY - r.top); }, { passive: false, signal: this.ac.signal });
      this.stage.addEventListener('pointerdown', (e) => {
        if (e.button !== 0) return;
        this.drag = { x: e.clientX, y: e.clientY, ox: this.x, oy: this.y };
        this.stage.setPointerCapture(e.pointerId); this.stage.classList.add('dragging');
      }, sig);
      this.stage.addEventListener('pointermove', (e) => { if (!this.drag) return; this.x = this.drag.ox + e.clientX - this.drag.x; this.y = this.drag.oy + e.clientY - this.drag.y; this.apply(); }, sig);
      const end = () => { this.drag = null; this.stage.classList.remove('dragging'); };
      this.stage.addEventListener('pointerup', end, sig); this.stage.addEventListener('pointercancel', end, sig);
      this.stage.addEventListener('dblclick', (e) => { const r = this.stage.getBoundingClientRect(); this.zoomAt(2, e.clientX - r.left, e.clientY - r.top); }, sig);
      this.stage.addEventListener('keydown', (e) => {
        const k = { '+': [1.3], '=': [1.3], '-': [1 / 1.3], 0: null }[e.key];
        if (k === undefined) return; e.preventDefault(); if (k === null) this.fit(); else this.zoomAt(k[0]);
      }, sig);
      this.ro = new ResizeObserver(() => { if (this.nw) { const keep = this.s / this.fitS; this.computeFit(); this.s = this.fitS * keep; this.clampPos(); this.apply(); } });
      this.ro.observe(this.stage);
      this.show(0);
    }
    url(w) { const g = this.pages[this.page]; return `/desenhos/${encodeURIComponent(this.proj.codigo)}/${g.tipo}/${g.indice}/${g.pagina}.png?w=${w}`; }
    show(k) {
      this.page = k; this.hiRes = false; this.nw = 0;
      this.root.querySelectorAll('.dv-tab').forEach((t, i) => { t.classList.toggle('active', i === k); t.setAttribute('aria-selected', i === k ? 'true' : 'false'); });
      const g = this.pages[k];
      const info = g.tipo === 'referencia' ? this.proj.referencia[g.indice] : this.proj.plotagem;
      this.root.querySelector('.dv-open').href = `/arquivos/${encodeURIComponent(this.proj.codigo)}/${g.tipo}/${g.indice}#page=${g.pagina + 1}`;
      this.root.querySelector('.dv-cap').textContent = `${g.rotulo === info.arquivo ? '' : `${g.rotulo} · `}${info.arquivo} · modificado em ${info.modificado_em} · arraste para mover, role ou dê duplo clique para aproximar`;
      this.loading.style.display = 'flex';
      this.img.onload = () => {
        this.loading.style.display = 'none';
        if (!this.nw) { this.nw = this.img.naturalWidth; this.nh = this.img.naturalHeight; this.computeFit(); this.fit(); }
      };
      this.img.onerror = () => { this.loading.textContent = 'Não foi possível converter esta página do PDF.'; };
      this.img.src = this.url(1600);
    }
    computeFit() {
      const r = this.stage.getBoundingClientRect();
      this.fitS = Math.min(r.width / this.nw, r.height / this.nh) || 1;
    }
    fit() { this.s = this.fitS; const r = this.stage.getBoundingClientRect(); this.x = (r.width - this.nw * this.s) / 2; this.y = (r.height - this.nh * this.s) / 2; this.apply(); }
    zoomAt(f, cx, cy) {
      if (!this.nw) return;
      const r = this.stage.getBoundingClientRect();
      cx ??= r.width / 2; cy ??= r.height / 2;
      const ns = clamp(this.s * f, this.fitS, this.fitS * 14);
      this.x = cx - (cx - this.x) * (ns / this.s); this.y = cy - (cy - this.y) * (ns / this.s); this.s = ns;
      this.clampPos(); this.apply();
      if (!this.hiRes && this.s > 1.05) {            // passou de 1:1 na imagem de 1600 px -> versão de 3600 px
        this.hiRes = true;
        const hi = new Image(); hi.onload = () => { if (this.hiRes) this.img.src = hi.src; }; hi.src = this.url(3600);
      }
    }
    clampPos() {
      const r = this.stage.getBoundingClientRect(); const w = this.nw * this.s; const h = this.nh * this.s;
      this.x = w <= r.width ? (r.width - w) / 2 : clamp(this.x, r.width - w, 0);
      this.y = h <= r.height ? (r.height - h) / 2 : clamp(this.y, r.height - h, 0);
    }
    apply() {
      this.img.style.width = `${this.nw}px`; this.img.style.height = `${this.nh}px`;
      this.img.style.transform = `translate(${this.x}px, ${this.y}px) scale(${this.s})`;
      this.root.querySelector('.dv-scale').textContent = `${fmt((this.s / this.fitS) * 100, 0)}%`;
    }
    destroy() { this.ac.abort(); this.ro.disconnect(); }
  }

  /* ---------------------------------------------------------------- visualizador 3D
     GLB com os sólidos do DWG (gerado pelo AutoCAD). A tubulação recebe a cor da faixa de avanço
     da fase selecionada; os demais sólidos são contexto em cinza (transparente / opaco / oculto). */
  let _three = null;
  function loadThree() {
    _three ||= Promise.all([
      import('three'),
      import('three/addons/loaders/GLTFLoader.js'),
      import('three/addons/controls/OrbitControls.js'),
      import('three/addons/utils/BufferGeometryUtils.js'),
    ]).then(([THREE, { GLTFLoader }, { OrbitControls }, BGU]) => ({ THREE, GLTFLoader, OrbitControls, BGU }));
    return _three;
  }

  // cores fixas do modelo do desenho de referência (fora das faixas de status)
  const COR_EQUIP = 0x8f86c4; const COR_EQUIP_DET = 0x4e4878; const COR_CORTE = 0xe0218a;
  const hex = (n) => `#${n.toString(16).padStart(6, '0')}`;
  const CTX_MODES = [['transp', 'Contexto transparente'], ['opaco', 'Contexto opaco'], ['oculto', 'Só a tubulação']];

  class Viewer3D {
    constructor(code, url, unidade = '') {
      this.code = code; this.url = url; this.state = null; this.ctxMode = localStorage.getItem('pt-ctx') || 'transp';
      this.el = document.createElement('div');
      this.el.className = 'v3d';
      this.el.innerHTML = `${unidade ? `<div class="v3d-title">${esc(unidade)}</div>` : ''}
        <div class="v3d-canvas" tabindex="0" aria-label="Modelo 3D — arraste para girar, botão direito para mover, role para aproximar"></div>
        <div class="v3d-load"><div class="spinner-border spinner-border-sm text-success me-2" role="status"></div>Carregando o modelo 3D…</div>
        <div class="v3d-tools">
          <div class="btn-group btn-group-sm" role="group" aria-label="Vistas">
            <button type="button" class="btn btn-ghost" data-v="iso" title="Vista isométrica"><i class="bi bi-box"></i></button>
            <button type="button" class="btn btn-ghost" data-v="topo" title="Vista de topo">Topo</button>
            <button type="button" class="btn btn-ghost" data-v="frente" title="Vista frontal">Frente</button>
            <button type="button" class="btn btn-ghost" data-v="lado" title="Vista lateral">Lado</button>
            <button type="button" class="btn btn-ghost" data-v="tubo" title="Enquadrar a tubulação"><i class="bi bi-bullseye"></i></button>
          </div>
          <select class="form-select form-select-sm v3d-ctx" aria-label="Exibição dos demais sólidos">${CTX_MODES.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select>
        </div>
        <div class="v3d-legend" aria-live="polite"></div>
        <div class="v3d-note"></div>
        <div class="v3d-tip"></div>`;
      this.el.querySelector('.v3d-ctx').value = this.ctxMode;
      this.el.querySelector('.v3d-ctx').addEventListener('change', (e) => { this.ctxMode = e.target.value; localStorage.setItem('pt-ctx', this.ctxMode); this.applyCtx(); });
      this.el.querySelectorAll('[data-v]').forEach((b) => b.addEventListener('click', () => this.view(b.dataset.v)));
      this.ready = this.init().catch((e) => {
        console.error(e);
        this.el.querySelector('.v3d-load').innerHTML = `<i class="bi bi-x-octagon text-danger me-2"></i>Não foi possível abrir o modelo 3D: ${esc(e.message || e)}`;
      });
    }

    async init() {
      const { THREE, GLTFLoader, OrbitControls, BGU } = await loadThree();
      this.T = THREE;
      const box = this.el.querySelector('.v3d-canvas');
      const r = this.renderer = new THREE.WebGLRenderer({ antialias: true });
      r.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      r.setClearColor(cores3d().fundo);
      box.appendChild(r.domElement);
      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(40, 1, 0.05, 2000);
      this.hemi = new THREE.HemisphereLight(0xffffff, cores3d().chao, 1.6); this.scene.add(this.hemi);
      const sun = new THREE.DirectionalLight(0xffffff, 1.6); sun.position.set(30, 50, 20); this.scene.add(sun);
      const fill = new THREE.DirectionalLight(0xffffff, 0.5); fill.position.set(-30, 20, -25); this.scene.add(fill);
      this.controls = new OrbitControls(this.camera, r.domElement);
      this.controls.enableDamping = false;
      this.controls.addEventListener('change', () => this.draw());

      const gltf = await new GLTFLoader().loadAsync(this.url);
      this.pipe = []; this.ctx = []; this.fixed = [];
      this.pipeMat = new THREE.MeshStandardMaterial({ color: 0x808080, metalness: 0.25, roughness: 0.45 });
      this.ctxMat = new THREE.MeshLambertMaterial({ color: 0x9ea6b0, flatShading: true, transparent: true, opacity: 0.22, depthWrite: false });
      gltf.scene.traverse((o) => {
        if (!o.isMesh) return;
        const x = (o.parent?.userData?.tipo ? o.parent.userData : o.userData) || {};
        if (x.tipo === 'tubulacao') {
          o.geometry = BGU.toCreasedNormals(o.geometry, Math.PI / 6);    // tubo liso, arestas vivas
          o.material = this.pipeMat.clone();                              // uma cor por peça (trechos)
          o.userData.handle = x.handle || null; o.userData.dim = x.dim_mm || null;
          o.userData.nome = x.nome || null; o.userData.estimado = !!x.estimado;   // modelo do desenho de referência
          o.renderOrder = 1; this.pipe.push(o);
        } else if (x.tipo === 'equipamento' || x.tipo === 'corte') {
          // modelo do desenho de referência: equipamento (remoção futura) e linhas de corte, em cores fixas
          o.geometry = BGU.toCreasedNormals(o.geometry, Math.PI / 6);
          const det = /detalhe/.test((o.parent?.userData?.tipo ? o.parent : o).name || '');
          o.material = new THREE.MeshStandardMaterial(x.tipo === 'corte'
            ? { color: COR_CORTE, emissive: 0x40001f, metalness: 0.1, roughness: 0.5, side: THREE.DoubleSide }
            : { color: det ? COR_EQUIP_DET : COR_EQUIP, metalness: 0.35, roughness: 0.5 });
          Object.assign(o.userData, { fixo: true, tipo: x.tipo, nome: x.nome || '', fonte: x.fonte || '' });
          o.renderOrder = 1; this.fixed.push(o);
        } else {
          o.material = this.ctxMat; o.renderOrder = 2; this.ctx.push(o);
        }
      });
      this.scene.add(gltf.scene);
      this.bbAll = new THREE.Box3().setFromObject(gltf.scene);
      this.bbPipe = new THREE.Box3();
      this.pipe.forEach((m) => this.bbPipe.expandByObject(m));
      if (this.bbPipe.isEmpty()) this.bbPipe.copy(this.bbAll);
      this.makeGrid();

      // dica ao passar sobre a tubulação
      this.ray = new THREE.Raycaster(); const ndc = new THREE.Vector2(); const tip = this.el.querySelector('.v3d-tip');
      r.domElement.addEventListener('pointermove', (e) => {
        const b = r.domElement.getBoundingClientRect();
        ndc.set(((e.clientX - b.left) / b.width) * 2 - 1, -((e.clientY - b.top) / b.height) * 2 + 1);
        this.ray.setFromCamera(ndc, this.camera);
        const hit = this.pick(this.ray.intersectObjects([...this.pipe, ...this.fixed].filter((m) => m.visible), false));
        if (hit && hit.object.userData.fixo) {
          const u = hit.object.userData;
          tip.style.display = 'block'; tip.style.left = `${e.clientX - b.left + 14}px`; tip.style.top = `${e.clientY - b.top + 10}px`;
          tip.innerHTML = `<b>${esc(u.nome)}</b><br><span class="dim">${esc(u.fonte)}</span>`;
          r.domElement.style.cursor = '';
        } else if (hit && this.state) {
          const o = hit.object; const t = o.userData.trecho;
          const u = o.userData;
          const peca = !u.handle ? '' : u.nome
            ? `<span class="dim">peça ${esc(u.handle)} · ${esc(u.nome)}${u.estimado ? ' <b class="text-warning">(estimada)</b>' : ''}</span>`
            : `<span class="dim">peça do DWG ${esc(u.handle)}${u.faixa ? ` (parte de ${u.faixa[0]}% a ${u.faixa[1]}% do eixo)` : ''}${u.dim ? ` · ${u.dim.map((d) => fmt(d)).join(' × ')} mm` : ''}</span>`;
          tip.style.display = 'block'; tip.style.left = `${e.clientX - b.left + 14}px`; tip.style.top = `${e.clientY - b.top + 10}px`;
          tip.innerHTML = t ? `<b>${esc(t.nome)}</b>${t.editado ? ' <span class="te-badge">não salvo</span>' : ''}<br>${fmtPct(t.avanco)} — ${esc(t.status)}<br>${peca}<br><span class="dim">clique para lançar o avanço</span>`
            : this.byTrecho ? `<b>${this.state.fase === 'Desmontagem' ? 'Permanece — fora dos trechos de desmontagem' : `Tubulação fora dos trechos de ${esc((this.state.fase || '').toLowerCase())}`}</b><br>${peca}`
              : `<b>Tubulação</b> · ${esc(this.state.fase)}<br>${fmtPct(this.state.avanco)} — ${esc(this.state.status)}<br>${peca}`;
          r.domElement.style.cursor = t ? 'pointer' : '';
        } else { tip.style.display = 'none'; r.domElement.style.cursor = ''; }
      });
      r.domElement.addEventListener('pointerleave', () => { tip.style.display = 'none'; });
      // clique (sem arrastar) numa peça de trecho -> abre o lançamento daquele trecho
      let down = null;
      r.domElement.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
      r.domElement.addEventListener('pointerup', (e) => {
        if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
        const b = r.domElement.getBoundingClientRect();
        ndc.set(((e.clientX - b.left) / b.width) * 2 - 1, -((e.clientY - b.top) / b.height) * 2 + 1);
        this.ray.setFromCamera(ndc, this.camera);
        const hit = this.pick(this.ray.intersectObjects(this.pipe.filter((m) => m.visible), false));
        if (hit?.object.userData.trecho) this.onPick?.(hit.object.userData.trecho);
      });

      this.ro = new ResizeObserver(() => this.resize());
      this.ro.observe(box);
      this.el.querySelector('.v3d-load').remove();
      this.applyCtx(); this.applyState(); this.resize(); this.view('iso');
    }

    setState(st, note) {
      this.state = st;
      if (note !== undefined) {
        this.el.querySelector('.v3d-note').textContent = note || '';
        this.el.querySelector('.v3d-note').style.display = note ? 'block' : 'none';
      }
      const bands = (on) => S.data.faixas.map((b) => `<span class="lg${on.has(b.rotulo) ? ' on' : ''}"><i style="background:${b.cor}"></i>${esc(b.rotulo)} <small>${esc(b.faixa)}</small></span>`).join('');
      const lg = this.el.querySelector('.v3d-legend');
      if (st.trechos?.length) {
        lg.innerHTML = `<div class="lg-head">${st.unidade ? `<b>${esc(st.unidade)}</b> · ` : ''}${esc(st.fase || 'Montagem')} por trecho — cor = faixa de avanço do trecho</div>
          <div class="lg-trechos">${st.trechos.map((t) => `<span class="lg-tr" data-linha="${t.linha}"><i style="background:${t.cor}"></i>${esc(t.nome)} <b>${fmtPct(t.avanco)}</b>${t.editado ? ' <span class="te-badge">não salvo</span>' : ''}</span>`).join('')}
          ${st.trechos.some((t) => t.pecas.length) ? `<span class="lg-tr"><i class="ghost"></i>${st.fase === 'Desmontagem' ? 'permanece (fora dos trechos)' : 'fora dos trechos'}</span>` : ''}
          ${st.cortes ? `<span class="lg-tr"><i style="background:${hex(COR_CORTE)}"></i>linha de corte</span>` : ''}
          ${st.equipamento ? `<span class="lg-tr"><i style="background:${hex(COR_EQUIP)}"></i>equipamento — remoção futura (esquemático)</span>` : ''}</div>
          <div class="lg-bands">${bands(new Set(st.trechos.map((t) => t.status)))}</div>`;
        lg.querySelectorAll('.lg-tr[data-linha]').forEach((s) => {
          s.addEventListener('mouseenter', () => this.highlight(Number(s.dataset.linha)));
          s.addEventListener('mouseleave', () => this.highlight(null));
          s.addEventListener('click', () => this.onPick?.(st.trechos.find((t) => t.linha === Number(s.dataset.linha))));
        });
      } else {
        lg.innerHTML = `<div class="lg-head">Tubulação · ${esc(st.fase)}: <b>${fmtPct(st.avanco)}</b> — ${esc(st.status)}</div><div class="lg-bands">${bands(new Set([st.status]))}</div>`;
      }
      this.applyState();
    }

    highlight(linha) { this.hl = linha; this.applyState(); }

    /* grade do piso nas cores do tema */
    makeGrid() {
      const T = this.T; const c = cores3d();
      if (this.grid) { this.scene.remove(this.grid); this.grid.geometry.dispose(); this.grid.material.dispose(); }
      const size = this.bbAll.getSize(new T.Vector3()); const n = Math.ceil(Math.max(size.x, size.z) * 1.4);
      this.grid = new T.GridHelper(n, n, c.grade1, c.grade2);
      const ctr = this.bbAll.getCenter(new T.Vector3());
      this.grid.position.set(ctr.x, this.bbAll.min.y - 0.01, ctr.z);
      this.scene.add(this.grid);
    }

    /* troca de tema claro/escuro sem recarregar o modelo */
    applyTheme() {
      if (!this.renderer || !this.scene) return;
      this.renderer.setClearColor(cores3d().fundo);
      this.hemi?.groundColor.set(cores3d().chao);
      this.makeGrid(); this.applyCtx(); this.applyState();
    }

    /* eixo principal de uma peça (mundo), orientado da ponta mais baixa para a mais alta, e a faixa s do eixo */
    axisOf(m) {
      const T = this.T; m.updateWorldMatrix(true, false);
      const pa = m.geometry.attributes.position; const v = new T.Vector3(); const pts = [];
      const step = Math.max(1, Math.floor(pa.count / 4000));
      for (let i = 0; i < pa.count; i += step) pts.push(v.fromBufferAttribute(pa, i).applyMatrix4(m.matrixWorld).clone());
      const c = pts.reduce((a, p) => a.add(p), new T.Vector3()).divideScalar(pts.length);
      const C = [0, 0, 0, 0, 0, 0, 0, 0, 0];
      pts.forEach((p) => { const d = [p.x - c.x, p.y - c.y, p.z - c.z]; for (let r = 0; r < 3; r++) for (let k = 0; k < 3; k++) C[r * 3 + k] += d[r] * d[k]; });
      let a = new T.Vector3(1, 1, 1).normalize();
      for (let it = 0; it < 40; it++) {          // iteração de potência: maior autovetor da covariância
        a = new T.Vector3(C[0] * a.x + C[1] * a.y + C[2] * a.z, C[3] * a.x + C[4] * a.y + C[5] * a.z, C[6] * a.x + C[7] * a.y + C[8] * a.z).normalize();
      }
      if (a.y < -1e-3 || (Math.abs(a.y) <= 1e-3 && a.x < 0)) a.negate();
      const s = pts.map((p) => a.dot(p));
      return { a, smin: Math.min(...s), smax: Math.max(...s) };
    }

    /* parte de uma peça ("HANDLE:a-b" = entre a% e b% do eixo, a partir da ponta mais baixa): cópia recortada */
    partOf(key) {
      this.parts ||= new Map();
      if (this.parts.has(key)) return this.parts.get(key);
      const T = this.T; const [h, rg] = key.split(':'); const [a, b] = (rg || '').split('-').map(Number);
      const base = this.pipe.find((m) => m.userData.handle === h && !m.userData.parte);
      if (!base || !(b > a)) { this.parts.set(key, null); return null; }
      const ax = this.axisOf(base); const L = ax.smax - ax.smin;
      const sa = ax.smin + (L * a) / 100; const sb = ax.smin + (L * b) / 100;
      const m = new T.Mesh(base.geometry, base.material.clone());
      m.position.copy(base.position); m.quaternion.copy(base.quaternion); m.scale.copy(base.scale);
      m.material.clippingPlanes = [new T.Plane(ax.a.clone(), -sa), new T.Plane(ax.a.clone().negate(), sb)];
      m.material.side = T.DoubleSide;           // a ponta recortada mostra o interior do tubo
      Object.assign(m.userData, { ...base.userData, parte: key, faixa: [a, b], eixo: ax.a, s: [sa, sb] });
      m.renderOrder = base.renderOrder;
      base.parent.add(m); this.pipe.push(m); this.parts.set(key, m);
      this.renderer.localClippingEnabled = true;
      return m;
    }

    /* primeiro acerto do raio que esteja dentro da parte visível (o raio ignora os planos de recorte) */
    pick(hits) {
      return hits.find((h) => { const u = h.object.userData; if (!u.parte) return true; const s = u.eixo.dot(h.point); return s >= u.s[0] - 1e-6 && s <= u.s[1] + 1e-6; });
    }

    applyState() {
      if (!this.pipeMat || !this.state) return;
      const st = this.state; const byHandle = new Map();
      (st.trechos || []).forEach((t) => t.pecas.forEach((h) => byHandle.set(h, t)));
      // partes de peças pedidas pelos trechos: a peça inteira some e aparecem as partes; o que sobra da
      // peça (ex.: 32DAC:0-37, que permanece) aparece como parte fora dos trechos
      const partes = [...byHandle.keys()].filter((k) => k.includes(':'));
      const faixas = new Map();
      partes.forEach((k) => { const [h, rg] = k.split(':'); const [a, b] = rg.split('-').map(Number); if (b > a) (faixas.get(h) || faixas.set(h, []).get(h)).push([a, b]); });
      const resto = [];
      faixas.forEach((fx, h) => {
        let ini = 0;
        fx.sort((x, y) => x[0] - y[0]).forEach(([a, b]) => { if (a > ini) resto.push(`${h}:${ini}-${a}`); ini = Math.max(ini, b); });
        if (ini < 100) resto.push(`${h}:${ini}-100`);
      });
      [...partes, ...resto].forEach((k) => this.partOf(k));
      const visiveis = new Set([...partes, ...resto]);
      this.pipe.forEach((m) => { m.visible = m.userData.parte ? visiveis.has(m.userData.parte) : !faixas.has(m.userData.handle); });
      this.byTrecho = byHandle.size > 0 && this.pipe.some((m) => m.userData.handle);
      this.pipe.forEach((m) => {
        const t = this.byTrecho ? byHandle.get(m.userData.parte || m.userData.handle) || null : null;
        const mat = m.material; m.userData.trecho = t;
        if (this.byTrecho && !t) {                       // peça fora dos trechos: translúcida
          mat.color.set(cores3d().fora); mat.transparent = true; mat.opacity = cores3d().foraOp; mat.depthWrite = false;
        } else {
          mat.color.set(t ? t.cor : st.cor); mat.transparent = false; mat.opacity = 1; mat.depthWrite = true;
        }
        mat.emissive.set(t && this.hl === t.linha ? 0x3a3a3a : 0x000000);
        mat.needsUpdate = true;
      });
      this.draw();
    }

    applyCtx() {
      if (!this.ctxMat) return;
      const m = this.ctxMode;
      this.ctx.forEach((o) => { o.visible = m !== 'oculto'; });
      this.ctxMat.transparent = m === 'transp'; this.ctxMat.opacity = m === 'transp' ? 0.22 : 1;
      this.ctxMat.depthWrite = m !== 'transp'; this.ctxMat.color.set(m === 'transp' ? cores3d().ctx : cores3d().ctxSolido);
      this.ctxMat.needsUpdate = true;
      this.draw();
    }

    view(kind) {
      if (!this.camera) return;
      const T = this.T;
      let bb = kind === 'tubo' ? this.bbPipe : this.bbAll;
      if (kind === 'tubo' && this.byTrecho) {             // enquadra só os trechos de montagem
        bb = new T.Box3();
        this.pipe.filter((m) => m.userData.trecho).forEach((m) => bb.expandByObject(m));
        if (bb.isEmpty()) bb = this.bbPipe;
      }
      const c = bb.getCenter(new T.Vector3()); const s = bb.getSize(new T.Vector3());
      const dirs = { iso: [1, 0.8, 1], topo: [0, 1, 0.0001], frente: [0, 0.15, 1], lado: [1, 0.15, 0], tubo: [1, 0.8, 1] };
      const d = new T.Vector3(...dirs[kind] || dirs.iso).normalize();
      const radius = Math.max(s.length() / 2, 1);
      const dist = radius / Math.sin((this.camera.fov * Math.PI) / 360) * (kind === 'tubo' ? 1.25 : 1.05);
      this.camera.position.copy(c).addScaledVector(d, dist);
      this.camera.near = dist / 200; this.camera.far = dist * 20; this.camera.updateProjectionMatrix();
      this.controls.target.copy(c); this.controls.update();
      this.draw();
    }

    resize() {
      if (!this.renderer) return;
      const box = this.el.querySelector('.v3d-canvas');
      const w = box.clientWidth; const h = box.clientHeight;
      if (!w || !h) return;
      this.renderer.setSize(w, h, false);
      this.camera.aspect = w / h; this.camera.updateProjectionMatrix();
      this.draw();
    }

    draw() {
      if (!this.renderer || this._raf) return;
      this._raf = requestAnimationFrame(() => { this._raf = 0; this.renderer.render(this.scene, this.camera); });
    }

    /* imagem para o relatório: enquadra os trechos (como o botão de alvo), fundo claro, 1800 x 1100 px;
       depois volta a câmera para a vista que estava na tela */
    async snapshot() {
      await this.ready;
      if (!this.renderer) return null;
      const r = this.renderer; const pr = r.getPixelRatio();
      const cam = { pos: this.camera.position.clone(), alvo: this.controls.target.clone(), near: this.camera.near, far: this.camera.far };
      r.setPixelRatio(1); r.setSize(1800, 1100, false); r.setClearColor(0xf4f5f7);
      this.camera.aspect = 1800 / 1100; this.camera.updateProjectionMatrix();
      this.view('tubo');
      cancelAnimationFrame(this._raf); this._raf = 0;
      r.render(this.scene, this.camera);
      const url = r.domElement.toDataURL('image/png');
      this.camera.position.copy(cam.pos); this.controls.target.copy(cam.alvo);
      this.camera.near = cam.near; this.camera.far = cam.far; this.controls.update();
      r.setClearColor(cores3d().fundo); r.setPixelRatio(pr); this.resize();
      return url;
    }

    dispose() {
      this.ro?.disconnect();
      this.scene?.traverse((o) => { if (o.isMesh) o.geometry.dispose(); });
      this.pipe?.forEach((m) => m.material.dispose());
      this.pipeMat?.dispose(); this.ctxMat?.dispose();
      this.renderer?.dispose(); this.renderer?.forceContextLoss?.();
      this.el.remove();
    }
  }

  /* ---------------------------------------------------------------- tema claro / escuro */
  // Cores da cena 3D por tema. As cores das faixas de avanço (dados) são as mesmas nos dois temas.
  const TEMA3D = {
    dark: { fundo: 0x16181b, chao: 0x3a3d44, grade1: 0x3a3d44, grade2: 0x2a2c31, fora: 0xd5dae0, foraOp: 0.3, ctx: 0x9ea6b0, ctxSolido: 0x6f7782 },
    light: { fundo: 0xe9ecf0, chao: 0x9aa1ab, grade1: 0xaeb6c0, grade2: 0xcfd4db, fora: 0x8f99a5, foraOp: 0.35, ctx: 0x7d8794, ctxSolido: 0x9aa3ad },
  };
  const temaAtual = () => (document.documentElement.getAttribute('data-bs-theme') === 'light' ? 'light' : 'dark');
  function cores3d() { return TEMA3D[temaAtual()]; }
  function syncTemaBtn() {
    const claro = temaAtual() === 'light'; const b = $id('btnTema');
    b.innerHTML = claro ? '<i class="bi bi-moon-stars"></i><span class="d-none d-xl-inline"> Tema escuro</span>'
      : '<i class="bi bi-sun"></i><span class="d-none d-xl-inline"> Tema claro</span>';
    b.setAttribute('aria-pressed', String(claro));
  }
  function setTema(t) {
    document.documentElement.setAttribute('data-bs-theme', t);
    document.querySelector('meta[name=theme-color]')?.setAttribute('content', t === 'light' ? '#FFFFFF' : '#1B1B1B');
    try { localStorage.setItem('pt-tema', t); } catch (e) { /* navegador sem armazenamento */ }
    syncTemaBtn();
    S.v3d.forEach((v) => v.applyTheme());
  }

  /* ---------------------------------------------------------------- planilha, relatório, lista */
  async function loadReports() {
    try {
      const r = await api('/api/relatorios');
      $id('reportList').innerHTML = r.itens.length ? r.itens.map((it) => `<li><span class="t">PDF</span><a href="${esc(it.url)}">${esc(it.arquivo)}</a><span class="m">${esc(it.data)} · ${fmt(it.tamanho_kb, 0)} KB</span></li>`).join('')
        : '<li class="empty">Nenhum relatório emitido ainda.</li>';
    } catch (e) { /* silencioso */ }
  }

  /* imagens dos 3D das unidades (ex.: Booster 1 e 2) lado a lado, numa imagem só para o relatório */
  async function juntarImagens(urls, nomes = []) {
    const ims = await Promise.all(urls.map((u) => new Promise((res, rej) => { const im = new Image(); im.onload = () => res(im); im.onerror = rej; im.src = u; })));
    const gap = 24; const w = ims.reduce((s, im) => s + im.width, 0) + gap * (ims.length - 1);
    const cv = document.createElement('canvas'); cv.width = w; cv.height = Math.max(...ims.map((im) => im.height));
    const g = cv.getContext('2d'); g.fillStyle = '#ffffff'; g.fillRect(0, 0, cv.width, cv.height);
    let x = 0;
    ims.forEach((im, k) => {
      g.drawImage(im, x, 0);
      if (nomes[k]) { g.font = 'bold 44px Arial, sans-serif'; g.fillStyle = '#1b1b1b'; g.fillText(nomes[k], x + 40, 80); }
      x += im.width + gap;
    });
    return cv.toDataURL('image/png');
  }

  async function generatePdf() {
    const el = $id('pdfModal'); const modal = bootstrap.Modal.getOrCreateInstance(el);
    $id('pdfModalTxt').textContent = `Gerando o relatório de ${PHASE_LABEL[S.fase].toLowerCase()}${S.projeto ? ` — ${S.projeto}` : ''}…`;
    await new Promise((res) => { el.addEventListener('shown.bs.modal', res, { once: true }); modal.show(); });
    try {
      // imagem do modelo 3D de cada projeto do relatório, com a tubulação na cor atual
      const imagens = {};
      if (S.vista !== '3d') setVista('3d');
      for (const p of selected()) {
        const urls = []; const nomes = [];
        for (const [, v] of viewersOf(p.codigo)) { const url = await v.snapshot(); if (url) { urls.push(url); nomes.push(v.state?.unidade || ''); } }
        if (urls.length) imagens[p.codigo] = urls.length === 1 ? urls[0] : await juntarImagens(urls, nomes);
      }
      const r = await api('/api/relatorio/pdf', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ fase: S.fase, projetos: S.projeto ? [S.projeto] : [], imagens }) });
      toast(`Relatório gerado: ${r.arquivo} (${fmt(r.tamanho_kb, 0)} KB)`, 'ok', 7000);
      window.location.href = r.url;
      loadReports();
    } catch (e) { toast(`Falha ao gerar o PDF: ${e.message}`, 'err', 9000); } finally { modal.hide(); }
  }

  async function submitUpload(ev) {
    ev.preventDefault();
    const file = $id('uploadFile').files[0];
    if (!file) return;
    const fd = new FormData(); fd.append('arquivo', file);
    const prog = $id('uploadProgress'); const msg = $id('uploadMsg'); const btn = $id('uploadSubmit');
    prog.classList.remove('d-none'); btn.disabled = true; msg.textContent = '';
    try {
      S.data = await api('/api/upload/planilha', { method: 'POST', body: fd });
      S.versao = S.data.versao;
      bootstrap.Modal.getInstance($id('uploadModal')).hide();
      toast('Planilha de controle enviada e validada.', 'ok');
      render();
    } catch (e) {
      msg.innerHTML = `<span class="text-danger"><i class="bi bi-x-octagon"></i> ${esc(e.message)}</span>`;
    } finally { prog.classList.add('d-none'); btn.disabled = false; }
  }

  /* ---------------------------------------------------------------- carga e atualização */
  async function load(url = '/api/dados', opts) {
    S.data = await api(url, opts);
    S.versao = S.data.versao;
    render();
  }

  async function poll() {
    try {
      const v = await api('/api/versao');
      const live = $id('liveStatus');
      if (v.versao !== S.versao || (v.erro_planilha || null) !== (S.data?.erro_planilha || null)) {
        const before = new Map((S.data?.projetos || []).map((p) => [p.codigo, p.modelo3d?.estado]));
        await load();
        const done = S.data.projetos.filter((p) => ['fila', 'convertendo'].includes(before.get(p.codigo)) && !['fila', 'convertendo'].includes(p.modelo3d?.estado));
        if (done.length) done.forEach((p) => toast(`${p.codigo}: ${p.modelo3d.estado === 'erro' ? `falha no modelo 3D — ${p.modelo3d.mensagem}` : 'modelo 3D gerado.'}`, p.modelo3d.estado === 'erro' ? 'err' : 'ok'));
        else if (![...before.values()].some((e) => ['fila', 'convertendo'].includes(e))) toast('Planilha ou desenhos alterados — painel atualizado.', 'info');
      } else {
        live.className = `live ${v.erro_planilha ? 'err' : 'ok'}`;
        live.querySelector('.txt').textContent = v.erro_planilha ? 'erro na planilha' : 'monitorando arquivos';
      }
    } catch (e) {
      const live = $id('liveStatus'); live.className = 'live err'; live.querySelector('.txt').textContent = 'servidor indisponível';
    }
  }

  function bindUi() {
    document.querySelectorAll('.seg-btn').forEach((b) => b.addEventListener('click', () => { if (S.fase !== b.dataset.fase) { S.fase = b.dataset.fase; render(); } }));
    document.querySelector('.seg').addEventListener('keydown', (e) => {     // setas alternam a fase (radiogroup)
      if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) return;
      e.preventDefault(); S.fase = S.fase === 'desmontagem' ? 'montagem' : 'desmontagem'; render();
      document.querySelector('.seg-btn.active')?.focus();
    });
    $id('fProjeto').addEventListener('change', (e) => { S.projeto = e.target.value; render(); });
    $id('btnPdf').addEventListener('click', generatePdf);
    syncTemaBtn();
    $id('btnTema').addEventListener('click', () => setTema(temaAtual() === 'light' ? 'dark' : 'light'));
    $id('btnUpload').addEventListener('click', () => {
      $id('uploadFile').value = ''; $id('uploadMsg').textContent = '';
      bootstrap.Modal.getOrCreateInstance($id('uploadModal')).show();
    });
    $id('uploadForm').addEventListener('submit', submitUpload);
    $id('btnRefreshReports').addEventListener('click', loadReports);
    $id('btnReload').addEventListener('click', async () => {
      try { await load('/api/recarregar', { method: 'POST' }); toast('Planilha e desenhos relidos.', 'ok'); } catch (e) { toast(e.message, 'err'); }
    });
    window.addEventListener('hashchange', () => {
      const h = new URLSearchParams(location.hash.slice(1));
      const f = PHASE_LABEL[h.get('fase')] ? h.get('fase') : S.fase; const p = h.get('projeto') || '';
      if (f !== S.fase || p !== S.projeto) { S.fase = f; S.projeto = p; render(); }
    });
  }

  async function boot() {
    bindUi();
    window.pipetrack = { S };                      // depuração pelo console
    try {
      await load();
      loadReports();
      // 15 s normalmente; 5 s enquanto algum modelo 3D estiver sendo gerado
      const tick = async () => {
        await poll();
        const busy = (S.data?.projetos || []).some((p) => ['fila', 'convertendo'].includes(p.modelo3d?.estado));
        setTimeout(tick, busy ? 5000 : 15000);
      };
      setTimeout(tick, 5000);
    } catch (e) {
      console.error(e);
      $id('banners').innerHTML = banner('err', `Falha ao carregar o painel: <b>${esc(e.message)}</b>. Verifique se o servidor está em execução (iniciar_pipetrack.bat).`);
    }
  }
  boot();
})();
