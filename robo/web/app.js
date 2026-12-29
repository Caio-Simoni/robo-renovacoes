/* A tela da Ana. So desenha: quem decide tudo e o ana.py. Cada mensagem do servidor e uma foto completa do estado. */
'use strict';
const $ = s => document.querySelector(s), falas = $('#falas'), mesa = $('#mesa'), fig = $('#fig');
const espera = ms => new Promise(r => setTimeout(r, ms)), reduz = matchMedia('(prefers-reduced-motion:reduce)').matches;
/* Tudo que vem da planilha passa por aqui antes de virar pagina. */
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const rico = t => esc(t).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/\[\[(.+?)\]\]/g, '<kbd>$1</kbd>');
const n = v => Number(v) || 0;

/* ------------------------------------------------------------------ a Ana */
const POSES = {oi: 0, folha: 0, digita: 1, sua: 1, festa: 0, pare: 0};
const gota = (x, y, d, e = 1) => `<g transform="translate(${x} ${y}) scale(${e * 1.8})"><path class="gota" style="animation-delay:${d}s" d="M0-6C3-1 4.6 1 4.6 4A4.6 4.6 0 0 1-4.6 4C-4.6 1-3-1 0-6Z"/></g>`;
const letra = (x, y, s, d) => `<text class="sobe" x="${x}" y="${y}" style="animation-delay:${d}s">${s}</text>`;
const vapor = (x, y, d) => `<path class="vapor" style="animation-delay:${d}s" d="M${x} ${y}q-11-13 0-26t0-26"/>`;
for (const p in POSES) {
  const suor = p == 'sua' ? gota(424, 176, 0) + gota(268, 232, .35, .8) + gota(441, 216, .6, .9) + gota(352, 164, .85, .7) : '';
  const frente = p == 'digita' ? letra(500, 398, '123', 0) + letra(566, 390, 'ok', .55) + letra(612, 394, 'xlsx', 1.1)
    : p == 'sua' ? vapor(262, 62, 0) + vapor(322, 50, .4) + vapor(384, 64, .75) + letra(500, 398, '?', 0) + letra(552, 390, '.ods', .5) + letra(596, 398, '1.234,0', 1) : '';
  const im = k => `<img src="/ana/${p}-${k}.webp" alt="" class="${k == 'olhos' ? 'palp' : k == 'mao' ? 'mao' : ''}">`;
  fig.insertAdjacentHTML('beforeend', `<div class="pose" data-p="${p}"><div class="vida">${im('corpo')}${POSES[p] ? im('mao') : ''}<div class="cab">${im('cabeca')}${im('olhos')}<svg viewBox="0 0 702 702">${suor}</svg></div><svg viewBox="0 0 702 702" class="fora">${frente}</svg></div></div>`);
}
let atual = '', brincando = false;
function pose(p, faz) {
  if (p != atual) {
    document.querySelectorAll('.pose').forEach(d => { d.classList.remove('chega', 'fecha'); d.classList.toggle('on', d.dataset.p == p); });
    const d = document.querySelector(`[data-p=${p}]`); void d.offsetWidth; d.classList.add('chega'); atual = p;
  }
  $('#faz').textContent = faz || ''; $('#faz').classList.toggle('on', !!faz);
}
(function piscar() {
  setTimeout(() => {
    const d = $('.pose.on');
    if (d && !reduz) { const f = ms => { d.classList.add('fecha'); setTimeout(() => d.classList.remove('fecha'), ms); }; f(120); if (Math.random() < .2) setTimeout(() => f(110), 260); }
    piscar();
  }, 1700 + Math.random() * 3200);
})();
addEventListener('pointermove', e => {
  const r = fig.getBoundingClientRect(), l = v => Math.max(-1, Math.min(1, v));
  fig.style.setProperty('--mx', l((e.clientX - r.left - 190) / 500)); fig.style.setProperty('--my', l((e.clientY - r.top - 120) / 300));
});
function confete() {
  if (reduz || document.hidden) return;
  const r = fig.getBoundingClientRect();
  for (let i = 0; i < 46; i++) {
    const c = document.createElement('i'); c.className = 'conf';
    c.style.cssText = `left:${r.left + 190}px;top:${r.top + 130}px;background:${['#fff', '#ffd2cb', '#c7ccd1', '#7df0b4', '#ffb02e'][i % 5]}`;
    document.body.append(c);
    const a = Math.random() * 6.3, f = 110 + Math.random() * 230, x = Math.cos(a) * f, y = Math.sin(a) * f;
    c.animate([{transform: 'none', opacity: 1}, {transform: `translate(${x}px,${y - 120}px) rotate(${f * 2}deg)`, opacity: 1, offset: .45}, {transform: `translate(${x * 1.2}px,${y + 260}px) rotate(${f * 5}deg)`, opacity: 0}], {duration: 1500 + Math.random() * 900, easing: 'cubic-bezier(.2,.7,.4,1)'}).onfinish = () => c.remove();
  }
}
function voa(de, para, pasta) {
  if (reduz || document.hidden) return;
  const a = de.getBoundingClientRect(), b = para.getBoundingClientRect(), v = document.createElement('div');
  v.className = 'voador' + (pasta ? ' pasta' : ''); document.body.append(v);
  const x0 = a.left + a.width / 2 - 40, y0 = a.top + a.height / 2 - 50, x1 = b.left + b.width / 2 - (pasta ? 40 : 0), y1 = b.top + b.height / 2 + (pasta ? -30 : 10);
  v.animate([{transform: `translate(${x0}px,${y0}px) scale(.5)`, opacity: 0}, {transform: `translate(${x0}px,${y0 - 20}px) scale(1.15) rotate(-6deg)`, opacity: 1, offset: .2}, {transform: `translate(${(x0 + x1) / 2}px,${Math.min(y0, y1) - 90}px) scale(1.05) rotate(9deg)`, offset: .6}, {transform: `translate(${x1}px,${y1}px) scale(.7)`, opacity: .9}], {duration: 850, easing: 'cubic-bezier(.4,0,.3,1)', fill: 'forwards'}).onfinish = () => v.remove();
}
const graca = ['Oi! Estou aqui.', 'Pode mandar trabalho.', 'Hoje o cabelo acordou bom.']; let g = 0;
$('#palco').onclick = async () => {
  if (brincando || !E || E.ocupada) return;
  brincando = true; pose('festa', graca[g++ % 3]); confete(); await espera(1500); brincando = false; pose(E.pose, E.faz);
};

/* --------------------------------------------------------------- conversa */
const NOS = [['Planilha', 'Solte o arquivo'], ['Atendente', 'Quem está abrindo'], ['i-Manager', 'Tela pronta']];
NOS.forEach(x => $('#fibra').insertAdjacentHTML('beforeend', `<div class="no"><i><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l5 5L20 7"/></svg></i><div><strong>${x[0]}</strong><span></span></div></div>`));
const desce = () => falas.scrollTo({top: 1e6, behavior: 'smooth'});
let ultima = 0, fila = [], falando = false, primeira = true;
function balao(f) { falas.insertAdjacentHTML('beforeend', `<div class="f${f.ana ? '' : ' eu'}">${rico(f.texto)}</div>`); while (falas.children.length > 90) falas.firstChild.remove(); desce(); }
async function conversar() {
  if (falando) return;
  falando = true;
  while (fila.length) {
    const f = fila.shift();
    if (f.ana && !document.hidden) {
      falas.insertAdjacentHTML('beforeend', '<div class="f pensa"><i></i><i></i><i></i></div>'); desce();
      await espera(fila.length > 2 ? 150 : 520); falas.querySelector('.pensa')?.remove();
    }
    balao(f);
  }
  falando = false; botoes();
}
function botoes() {
  falas.querySelectorAll('.ops').forEach(o => o.remove());
  if (falando || !E?.opcoes?.length) return;
  const d = document.createElement('div'); d.className = 'ops';
  E.opcoes.forEach(o => { const b = document.createElement('button'); b.textContent = o.texto; if (o.leve) b.className = 'leve'; b.onclick = () => agir(o.acao, o.valor, b); d.append(b); });
  falas.append(d); desce();
}

/* ----------------------------------------------------------------- pedidos */
const CAB = {'X-Robo': '1'};
let pedindo = false;
async function agir(acao, valor, botao) {
  if (acao == 'relatorio') return copiar(botao);
  if (acao == 'mandar') return $('#arquivo').click();
  if (pedindo) return;
  pedindo = true; if (botao) botao.disabled = true;
  try { await fetch('/agir', {method: 'POST', headers: {...CAB, 'Content-Type': 'application/json'}, body: JSON.stringify({acao, valor})}); }
  catch { } finally { pedindo = false; if (botao?.isConnected) botao.disabled = false; }
}
async function copiar(botao) {
  try {
    const r = await (await fetch('/agir', {method: 'POST', headers: CAB, body: JSON.stringify({acao: 'relatorio'})})).json();
    await navigator.clipboard.writeText(r.texto); if (botao) botao.textContent = 'Copiado, é só colar no WhatsApp';
  } catch { if (botao) botao.textContent = 'Não consegui copiar. Clique de novo'; }
}
async function mandar(arquivo) {
  if (!arquivo || E?.fase == 'rodando') return;
  voa($('#solta') || mesa, fig);
  try {
    const r = await fetch('/arquivo', {method: 'POST', headers: {...CAB, 'X-Nome': encodeURIComponent(arquivo.name)}, body: arquivo});
    if (!r.ok) avisar((await r.json()).erro);
  } catch { avisar('Não consegui ler esse arquivo. Se ele está na nuvem, espere baixar e me manda de novo.'); }
}
const avisar = t => { fila.push({ana: true, texto: t || 'Não deu certo. Tenta de novo.'}); conversar(); };
$('#arquivo').onchange = e => { mandar(e.target.files[0]); e.target.value = ''; };
let dentro = 0;
const temArquivo = e => [...(e.dataTransfer?.types || [])].includes('Files');
addEventListener('dragenter', e => { if (temArquivo(e) && E?.fase != 'rodando') { dentro++; $('#solte').hidden = false; } });
addEventListener('dragleave', e => { if (temArquivo(e) && --dentro <= 0) { dentro = 0; $('#solte').hidden = true; } });
addEventListener('dragover', e => e.preventDefault());
addEventListener('drop', e => { e.preventDefault(); dentro = 0; $('#solte').hidden = true; if (temArquivo(e)) mandar(e.dataTransfer.files[0]); });
$('#perg').onsubmit = e => { e.preventDefault(); const t = $('#texto').value.trim(); if (t) { $('#texto').value = ''; agir('perguntar', t); } };
mesa.addEventListener('click', e => { const b = e.target.closest('[data-acao]'); if (b && !b.disabled) agir(b.dataset.acao, b.dataset.valor, b); });

/* ---------------------------------------------------------------- cartoes */
const bt = (acao, valor, texto, c = 'sec') => `<button class="bt ${c}" data-acao="${esc(acao)}" data-valor="${esc(valor)}">${esc(texto)}</button>`;
const arq = (nome, sub) => `<div class="arq"><u></u><div><b>${esc(nome)}</b><br><span>${esc(sub)}</span></div></div>`;
const linha = (...b) => `<div class="linha">${b.filter(Boolean).join('')}</div>`;
const lista = l => l?.length ? `<ul class="avisos">${l.map(a => `<li>${esc(a)}</li>`).join('')}</ul>` : '';
const barra = d => `<div class="prog"><b style="width:${Math.min(100, n(d.abertos) / Math.max(1, n(d.total)) * 100)}%"></b></div>`;
const numero = (a, b) => `<div class="num">${n(a)}<small>de ${n(b)}</small></div>`;
const clientes = q => `${n(q)} ${n(q) == 1 ? 'cliente' : 'clientes'}`;
const relat = d => d.relatorio ? bt('relatorio', '', 'Copiar relatório para o Caio') : '';
const RES = {ABERTO: ['Aberto', ''], 'NAO ENCONTRADO': ['Não encontrado', ' r'], CONFERIR: ['Conferir', ' r'], ERRO: ['Não abriu', ' r'], INTERROMPIDO: ['Interrompido', ' r'], PULADO: ['Pulado', '']};
const cartoes = {
  inicio: () => ['cheia', `<div class="solta" id="solta"><svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><path d="M38 6H16a6 6 0 0 0-6 6v40a6 6 0 0 0 6 6h32a6 6 0 0 0 6-6V22zM38 6v16h16"/><path d="M32 50V32M24 39l8-8 8 8"/></svg><h2>Solte a planilha aqui</h2><p>Pode ser do Google Sheets, do Excel ou do LibreOffice. Se o formato estiver errado, a Ana arruma.</p>${bt('mandar', '', 'Escolher a planilha', 'pri')}</div>`],
  analisando: d => ['', `<h2>A Ana está com a sua planilha</h2><p>${esc(d.arquivo)}</p><ul class="passos"></ul>`],
  conferindo: () => ['', '<h2>Conferindo o i-Manager</h2><p>Só olho a tela. Não clico nem gravo nada.</p><ul class="passos"></ul>'],
  planilha: d => ['', `<h2>${d.mudancas.length == 1 ? 'Arrumei uma coisa no arquivo' : `Arrumei ${d.mudancas.length} coisas no arquivo`}</h2><ul class="feitos">${d.mudancas.map(m => `<li>${esc(m)}</li>`).join('')}</ul>${lista(d.avisos)}${arq(d.arquivo, `${clientes(d.linhas)}, nenhum apagado. O seu arquivo não mudou.`)}${linha(bt('usar', '', 'Colocar no robô', 'pri'), bt('abrir_arquivo', 'planilha', 'Abrir para conferir'))}`],
  ajuda: d => ['', `<h2>Preciso de você</h2><p class="grande">${esc(d.texto)}</p>${linha(...(d.abas || []).slice(0, 8).map(a => bt('aba', a, a)), ...(d.meses || []).map(m => bt('mes', m, m)), d.outra && bt('mandar', '', 'Mandar outra planilha', 'pri'), d.relatorio === true && bt('nova', '', 'Começar de novo', 'pri'), d.relatorio === true && relat(d))}`],
  atendente: d => ['', `<h2>Quem está abrindo?</h2><p>Os nomes vêm da planilha, então não tem como digitar errado.</p><div class="nomes">${d.nomes.map(x => `<button class="bt sec at" data-acao="atendente" data-valor="${esc(x.nome)}"><b>${esc(x.nome)}</b><span>${x.quantos ? `${n(x.quantos)} para abrir` : 'nada para abrir'}${x.conferir ? `, ${n(x.conferir)} pela metade` : ''}</span></button>`).join('')}</div>`],
  nada: d => ['', `<h2>Nenhum cliente para abrir</h2><p class="grande">Os clientes de ${esc(d.nome)} já foram abertos ou estão marcados com SIM na coluna Aberto.</p>${linha(bt('nova', '', 'Mandar outra planilha', 'pri'))}`],
  ambiente: d => ['', `<h2>Falta arrumar no i-Manager</h2><ol class="mao-ped">${d.faltando.map(f => `<li><span>${esc(f)}</span></li>`).join('')}</ol>${linha(bt('conferir', '', 'Já arrumei, conferir de novo', 'pri'))}`],
  pronto: d => ['', `<div class="num">${n(d.quantos)}<small>${d.quantos == 1 ? 'renovação' : 'renovações'}</small></div><p class="grande">Leva cerca de ${esc(d.tempo)}. Enquanto o robô trabalha, não mexa no mouse nem no teclado: a tela é dele.</p>${linha(bt('abrir', d.quantos, `Abrir ${d.quantos == 1 ? '1 renovação' : `${n(d.quantos)} renovações`}`, 'pri gr'), d.quantos > 3 && bt('abrir', 3, 'Começar com 3'))}`],
  rodando: d => ['', `${numero(d.abertos, d.total)}${barra(d)}<div class="duas"><span>${d.contrato ? `Agora: contrato ${esc(d.contrato)}` : 'Preparando a tela…'}</span><span>${d.contrato ? `Faltam cerca de ${esc(d.tempo)}` : ''}</span></div><div class="ult">${(d.ultimos || []).map(u => { const r = RES[u.resultado] || [u.resultado, '']; return `<div><span>Contrato ${esc(u.contrato)}</span><span class="tag${r[1]}">${esc(r[0])}</span></div>`; }).join('')}</div>${d.lento ? '<div class="motivo"><strong>Está demorando mais que o normal neste cliente</strong>Pode ser o i-Manager lento. Se a tela dele estiver com um aviso, aperte Ctrl+Alt+P.</div>' : ''}<div class="linha parar">${d.parando ? (d.parando == 'agora' ? 'Parando agora…' : 'Vai parar quando este cliente terminar.') : `Para parar: <kbd>Ctrl</kbd><kbd>Alt</kbd><kbd>P</kbd>${bt('parar', '', 'Parar')}`}</div>`],
  parou: d => ['', `<div class="parou">${barra(d)}<div class="duas"><span>${n(d.abertos)} abertas</span><span>${d.continuar ? `${n(d.continuar.quantos)} para continuar` : ''}</span></div></div><div class="motivo"><strong>${esc(d.mensagem)}</strong>${esc(d.o_que_fazer)}</div>${d.continuar ? arq(d.continuar.arquivo, `${clientes(d.continuar.quantos)}, só quem falta`) : ''}${linha(d.caio && !d.continuar ? '' : bt('continuar', '', d.continuar ? `Continuar com ${n(d.continuar.quantos)}` : 'Tentar de novo', 'pri'), relat(d), d.resultado && bt('abrir_arquivo', 'resultado', 'Abrir o resultado'))}`],
  metade: d => {
    const falta = d.a_mao.some(i => !i.resolvido);
    return ['', `<h2>${d.a_mao.length == 1 ? `Finalize o contrato ${esc(d.a_mao[0].contrato)} à mão` : 'Finalize estes contratos à mão'}</h2>${d.a_mao.map(i => `<div class="pend${i.resolvido ? ' ok' : ''}"><div><b>${esc(i.contrato)}</b>${i.protocolo ? ` <small>protocolo ${esc(i.protocolo)}</small>` : ''}<p>${i.resolvido == 'feito' ? 'Finalizado por você.' : i.resolvido ? 'Nada tinha sido criado. Volta para o robô.' : esc(i.ate_onde_foi)}</p></div>${i.resolvido ? '' : `<div class="dupla">${bt('finalizei', i.contrato, 'Já finalizei', 'pri')}${bt('nao_existe', i.contrato, 'Olhei: não tem nada lá')}</div>`}</div>`).join('')}<p class="nota">${falta ? 'Abra o contrato no i-Manager e confira o histórico e a ordem de serviço de hoje. Só marque "não tem nada lá" se não existir nenhum dos dois: o robô vai abrir de novo.' : 'Tudo resolvido.'}</p>${d.continuar ? arq(d.continuar.arquivo, `${clientes(d.continuar.quantos)}, só quem falta`) : ''}${linha(d.da_rodada && (d.liberado || d.continuar) ? `<button class="bt pri" data-acao="continuar"${d.liberado ? '' : ' disabled'}>Continuar com ${n(d.liberado || d.continuar.quantos)}</button>` : '', relat(d))}`];
  },
  terminou: d => ['', `${numero(n(d.abertos) + n(d.finalizados), Math.max(n(d.total), n(d.abertos) + n(d.finalizados)))}${d.finalizados ? `<p class="grande">${n(d.abertos)} pelo robô e ${n(d.finalizados)} ${d.finalizados == 1 ? 'finalizada' : 'finalizadas'} por você nesta última parte.</p>` : ''}${d.nao_encontrados?.length ? `<div class="motivo"><strong>Não encontrei no i-Manager</strong>${esc(d.nao_encontrados.join(', '))}</div>` : ''}${d.resultado ? arq(d.resultado, 'Com o protocolo de cada cliente') : ''}${linha(d.resultado && bt('abrir_arquivo', 'resultado', 'Abrir o resultado', 'pri'), bt('abrir_arquivo', 'pasta', 'Abrir a pasta'), bt('nova', '', 'Começar outra'))}`],
};

/* ------------------------------------------------------------------ estado */
let E = null, desenho = '';
function passos() {
  const u = $('.passos'); if (!u) return;
  E.passos.forEach((p, i) => {
    let li = u.children[i];
    if (!li) { u.insertAdjacentHTML('beforeend', `<li class="${p.ruim ? 'ruim' : ''}"><i></i><span>${esc(p.texto)}</span></li>`); li = u.children[i]; li.scrollIntoView({block: 'nearest'}); }
    li.classList.toggle('f0', p.feito);
  });
}
function mostrar(novo) {
  const antes = E; E = novo;
  document.title = E.fase == 'rodando' ? `${n(E.dados.abertos)} de ${n(E.dados.total)} | Robô das renovações` : 'Robô das renovações';
  $('#tit').textContent = E.titulo; $('#sub').textContent = E.sub; $('#ver').textContent = `Versão ${E.versao}`;
  document.querySelectorAll('.no').forEach((d, i) => { d.className = 'no' + (i < E.fibra ? ' ok' : i == E.fibra ? ' vez' : ''); d.querySelector('span').textContent = E.nos[i] || NOS[i][1]; });
  $('.cabo b').style.width = [0, 50, 100, 100][E.fibra] + '%';
  if (!brincando) pose(E.pose, E.faz);
  const chave = E.fase + JSON.stringify(E.dados);
  if (chave != desenho) {
    const [classe, html] = cartoes[E.fase](E.dados);
    mesa.innerHTML = `<div class="cartao ${classe}">${html}</div>`;
    if (antes?.fase == E.fase) mesa.firstChild.style.animation = 'none';
    desenho = chave;
  }
  passos();
  if (antes && antes.fase != E.fase) {
    if (antes.fase == 'analisando' && E.fibra >= 1 || E.fase == 'planilha') voa(fig, mesa, true);
    if (['planilha', 'terminou', 'nada'].includes(E.fase)) confete();
    const fase = E.fase;
    if (E.pose == 'festa') setTimeout(() => { if (E.fase == fase && atual == 'festa' && !brincando) { E.pose = 'oi'; E.faz = ''; pose('oi'); } }, 4200);
  }
  const novas = E.falas.filter(f => f.id > ultima); if (novas.length) ultima = novas.at(-1).id;
  if (primeira) { novas.forEach(balao); primeira = false; botoes(); }
  else { fila.push(...novas); novas.length ? conversar() : botoes(); }
}
let sumiu = 0;
const fonte = new EventSource('/eventos');
fonte.onmessage = e => { sumiu = 0; $('#caiu').hidden = true; mostrar(JSON.parse(e.data)); };
fonte.onerror = () => { sumiu ||= Date.now(); setTimeout(() => { if (sumiu && Date.now() - sumiu > 4000) $('#caiu').hidden = false; }, 4200); };
