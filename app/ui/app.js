const MESES = ["Janeiro","Fevereiro","Março","Abril","Maio","Junho","Julho","Agosto","Setembro","Outubro","Novembro","Dezembro"];
const SEMANA = ["Domingo","Segunda","Terça","Quarta","Quinta","Sexta","Sábado"];
const MODOS = {altura: "mesma altura", cover: "preencher", largura: "mesma largura", conter: "caber inteira"};

let S = { templates: [], linhas: [], campos: [], editando: null, config: {}, notifs: [], pagina: "inicio" };
const $ = s => document.querySelector(s);
const api = () => window.pywebview.api;
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));

function toast(msg, err) {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast" + (err ? " err" : "");
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.add("hidden"), err ? 7000 : 3200);
}
function loading(on, txt) {
  $("#loading").classList.toggle("hidden", !on);
  if (txt) $("#loading-txt").textContent = txt;
  status(on ? (txt || "Trabalhando…") : null);
}
function status(txt) {
  $("#st-dot").classList.toggle("busy", !!txt);
  $("#st-txt").textContent = txt || "Sistema pronto para uso";
}
function notificar(msg, err) {
  S.notifs.unshift({ msg, err, quando: new Date().toLocaleTimeString("pt-BR", {hour: "2-digit", minute: "2-digit"}) });
  S.notifs = S.notifs.slice(0, 30);
  $("#bell-dot").classList.remove("hidden");
}
$("#bell").onclick = e => {
  e.stopPropagation();
  const n = $("#notif");
  n.innerHTML = S.notifs.length ? S.notifs.map(x => `<div class="n ${x.err ? "err" : ""}">${esc(x.msg)}<small>${x.quando}</small></div>`).join("")
    : `<div class="n muted">Nenhuma notificação por enquanto.</div>`;
  n.classList.toggle("hidden"); $("#bell-dot").classList.add("hidden");
};
document.addEventListener("click", e => { if (!e.target.closest("#notif")) $("#notif").classList.add("hidden"); });

// caixinha para digitar um nome (pastas, unidades)
function pedirTexto(titulo, rotulo, exemplo) {
  return new Promise(res => {
    const m = $("#modal");
    m.innerHTML = `<div class="modal-box card"><h2>${esc(titulo)}</h2>
      <label>${esc(rotulo)}<input id="modal-in" placeholder="${esc(exemplo || "")}"></label>
      <div class="row gap end"><button class="btn ghost" data-r="0">Cancelar</button><button class="btn primary" data-r="1">${icon("check")}Criar</button></div></div>`;
    m.classList.remove("hidden");
    const inp = $("#modal-in"); inp.focus();
    const fim = ok => { m.classList.add("hidden"); res(ok ? inp.value.trim() : ""); };
    m.onclick = e => { const b = e.target.closest("[data-r]"); if (b) fim(b.dataset.r === "1"); else if (e.target === m) fim(false); };
    inp.onkeydown = e => { if (e.key === "Enter") fim(true); if (e.key === "Escape") fim(false); };
  });
}

// ---------- navegação ----------
function ir(p) {
  S.pagina = p;
  document.querySelectorAll(".page").forEach(x => x.classList.toggle("active", x.id === "p-" + p));
  const navAlvo = p === "editor" ? "templates" : p;
  document.querySelectorAll("[data-go]").forEach(b => b.classList.toggle("active", b.dataset.go === navAlvo));
  if (p === "fotos") carregarFotos();
  if (p === "projetos") carregarProjetos();
  if (p === "inicio") carregarInicio();
  $("#main").scrollTop = 0;
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-go]");
  if (b) ir(b.dataset.go);
});

// ---------- início ----------
window.addEventListener("pywebviewready", async () => {
  const st = await api().estado();
  S.templates = st.templates; S.campos = st.campos; S.config = st.config; S.papeis = st.papeis || {};
  $("#g-mes").innerHTML = MESES.map((m, i) => `<option value="${i+1}">${m}</option>`).join("");
  const anoAtual = new Date().getFullYear();
  $("#g-ano").innerHTML = [anoAtual - 1, anoAtual, anoAtual + 1, anoAtual + 2].map(a => `<option>${a}</option>`).join("");
  $("#g-mes").value = st.mes; $("#g-ano").value = st.ano;
  renderUnidades();
  $("#g-unidade").value = S.config.unidade_atual || "";
  $("#e-campos").innerHTML = S.campos.map(c => `<span class="chip" data-c="{${c}}">{${c}}</span>`).join("");
  $("#c-base").innerHTML = "Pasta deste PC (artes, agendas): " + esc(st.base) + "<br>" + (st.equipe ? "Pasta da equipe no OneDrive (templates, fotos, endereços): " + esc(st.equipe) : "Pasta da equipe no OneDrive não encontrada: templates e fotos ficam só neste PC.");
  aplicarConfig();
  renderTemplates();
  ir("inicio");
});

function aplicarConfig() {
  const c = S.config;
  const nome = (c.nome_usuario || "").trim();
  const ini = nome.split(/\s+/).filter(Boolean).map(p => p[0]).slice(0, 2).join("").toUpperCase();
  $("#avatar").innerHTML = ini || icon("user");
  $("#ola").textContent = nome ? `Olá, ${nome.split(" ")[0]}!` : "Bem-vindo!";
  $("#st-ult").textContent = "Última atualização: " + (c.ultima_geracao || "—");
  $("#s-ult").textContent = c.ultima_geracao || "—";
  $("#c-fundo").checked = !!c.remover_fundo;
  $("#c-nome").value = nome;
  const end = c.enderecos || {};
  $("#c-enderecos").innerHTML = (c.unidades || []).map(u => `
    <label class="end-linha"><span>${icon("folder")}${esc(u)}</span><input data-unidade="${esc(u)}" value="${esc(end[u] || "")}" placeholder="ex.: ESTRADA DAS MIRINDIBAS, N° 12"></label>`).join("");
}

async function carregarInicio() {
  const st = await api().estado();
  $("#s-tpl").textContent = st.templates.length;
  $("#s-fotos").textContent = st.fotos;
  $("#s-artes").textContent = st.artes_total;
  const pr = await api().listar_projetos(10);
  const artes = pr.length ? pr[0].artes : [];
  $("#i-recentes").innerHTML = artes.length ? artes.map(cardArte).join("")
    : `<div class="muted">As artes geradas vão aparecer aqui.</div>`;
}
function cardArte(a) {
  return `<div class="arte" data-arq="${esc(a.arquivo)}" title="${esc(a.nome)}"><img src="${a.img}" alt=""><div class="cap">${esc(a.nome)}</div></div>`;
}
document.addEventListener("click", e => {
  const a = e.target.closest(".arte[data-arq]");
  if (a) api().abrir_arquivo(a.dataset.arq);
});

// ================= AGENDA =================
function semanaDe(data) {
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(data || "");
  if (!m) return "";
  const d = new Date(+m[3], +m[2] - 1, +m[1]);
  return isNaN(d) ? "" : SEMANA[d.getDay()];
}
function nomeArquivo(p) { return p ? p.split(/[\\/]/).pop() : ""; }

function unidadeAgenda() { return $("#g-unidade").value || ""; }
function daUnidade(t, u) { return !u || !t.unidade || t.unidade === u; }
function renderUnidades() {
  const us = S.config.unidades || [];
  const atual = $("#g-unidade").value;
  $("#g-unidade").innerHTML = `<option value="">Todas as unidades</option>` + us.map(u => `<option value="${esc(u)}">${esc(u)}</option>`).join("");
  if (us.includes(atual)) $("#g-unidade").value = atual;
  $("#e-unidade").innerHTML = `<option value="">Todas (geral)</option>` + us.map(u => `<option value="${esc(u)}">${esc(u)}</option>`).join("");
}
$("#g-unidade").onchange = async () => {
  S.config = await api().salvar_config({ unidade_atual: unidadeAgenda() });
  if (!S.linhas.length) return;
  for (const l of S.linhas) Object.assign(l, await api().recalcular_linha(l, true, unidadeAgenda()));
  renderTabela(); toast("Templates escolhidos de novo para " + (unidadeAgenda() || "todas as unidades") + ".");
};

function renderTabela() {
  const tb = $("#g-tabela tbody");
  const porCulto = S.templates.filter(t => t.tipo === "culto" && daUnidade(t, unidadeAgenda()));
  const opts = sel => `<option value="">— não gerar —</option>` +
    porCulto.map(t => `<option value="${t.id}" ${t.id === sel ? "selected" : ""}>${esc(t.nome)}</option>`).join("");
  tb.innerHTML = S.linhas.map((l, i) => {
    const pres = l.preletores || [];
    const fotos = pres.map((p, k) => `<span class="av ${p.foto ? "ok" : ""}" data-foto="${k}" title="${esc(p.nome)}${p.foto ? " · " + esc(nomeArquivo(p.foto)) : " · clique para escolher a foto"}" style="${p.thumb ? `background-image:url('${p.thumb}')` : ""}">${p.foto ? "" : icon("plus")}</span>`).join("");
    return `
    <tr class="${l.incluir ? "" : "off"}" data-i="${i}">
      <td><label class="check"><input type="checkbox" data-k="incluir" ${l.incluir ? "checked" : ""}><i></i></label></td>
      <td><input data-k="data" value="${esc(l.data)}" placeholder="dd/mm/aaaa"><div class="sem">${semanaDe(l.data)}</div></td>
      <td><input data-k="horario" value="${esc(l.horario)}"></td>
      <td><input data-k="culto" value="${esc(l.culto)}"></td>
      <td><input data-k="nome" value="${esc(l.nome)}" placeholder="Pr. Nome e Pra. Nome"></td>
      <td><div class="fotos-cell">${fotos || '<span class="muted small">—</span>'}</div></td>
      <td><select data-k="template">${opts(l.template)}</select></td>
      <td><button class="x" data-del title="Remover">${icon("x")}</button></td>
    </tr>`;
  }).join("");
  $("#g-vazio").classList.toggle("hidden", S.linhas.length > 0);
  renderMensais();
}

$("#g-tabela").addEventListener("change", async e => {
  const tr = e.target.closest("tr"); if (!tr) return;
  const l = S.linhas[+tr.dataset.i], k = e.target.dataset.k;
  if (!k) return;
  l[k] = e.target.type === "checkbox" ? e.target.checked : e.target.value;
  if (k === "incluir") tr.classList.toggle("off", !l.incluir);
  if (k === "data") { tr.querySelector(".sem").textContent = semanaDe(l.data); }
  if (k === "nome" || k === "data") { Object.assign(l, await api().recalcular_linha(l, k === "data", unidadeAgenda())); renderTabela(); }
});
$("#g-tabela").addEventListener("click", async e => {
  const tr = e.target.closest("tr"); if (!tr) return;
  const i = +tr.dataset.i;
  if (e.target.closest("[data-del]")) { S.linhas.splice(i, 1); renderTabela(); return; }
  const av = e.target.closest("[data-foto]");
  if (av) {
    const p = S.linhas[i].preletores[+av.dataset.foto];
    const caminho = await api().escolher_foto(p.nome);
    if (caminho) {
      p.foto = caminho;
      p.thumb = await api().miniatura_de(caminho);
      renderTabela(); toast("Foto guardada no banco de fotos.");
    }
  }
});
$("#g-add").onclick = () => {
  const ult = S.linhas[S.linhas.length - 1];
  S.linhas.push({ data: "", horario: ult ? ult.horario : "", culto: ult ? ult.culto : "", nome: "", preletores: [], incluir: true,
                  template: (S.templates.find(t => t.tipo === "culto" && t.padrao && daUnidade(t, unidadeAgenda())) || {}).id || "" });
  renderTabela();
};
$("#g-limpar").onclick = () => { S.linhas = []; renderTabela(); };
$("#g-ler").onclick = async () => {
  const txt = $("#g-texto").value.trim();
  if (!txt) return toast("Cole a agenda primeiro.", true);
  loading(true, "Lendo a agenda…");
  try {
    const r = await api().ler_agenda(txt, $("#g-mes").value, $("#g-ano").value, unidadeAgenda());
    S.linhas = r.linhas;
    if (String(r.mes) !== $("#g-mes").value || String(r.ano) !== $("#g-ano").value) {
      if (![...$("#g-ano").options].some(o => o.value == r.ano)) $("#g-ano").insertAdjacentHTML("beforeend", `<option>${r.ano}</option>`);
      $("#g-mes").value = r.mes; $("#g-ano").value = r.ano;
      notificar(`A agenda é de ${MESES[r.mes - 1]} ${r.ano}: mês ajustado.`);
    }
  } finally { loading(false); }
  renderTabela();
  const sem = S.linhas.reduce((n, l) => n + (l.preletores || []).filter(p => !p.foto).length, 0);
  toast(`${S.linhas.length} cultos encontrados` + (sem ? ` · ${sem} preletor(es) sem foto` : ""));
};
$("#g-carregar").onclick = async () => {
  const t = await api().ultima_agenda($("#g-mes").value, $("#g-ano").value);
  if (t) $("#g-texto").value = t; else toast("Nenhuma agenda salva para este mês.");
};

function renderMensais() {
  const m = S.templates.filter(t => t.tipo === "mensal" && daUnidade(t, unidadeAgenda()));
  $("#g-mensais").innerHTML = m.length
    ? `<span class="muted small">Gerar também:</span>` + m.map(t => `<label class="check"><input type="checkbox" value="${t.id}" checked><i></i>${esc(t.nome)}</label>`).join("")
    : "";
}

// Observações antes de gerar: gerais (valem para todas as artes) e por culto
function pedirObservacoes(ativas) {
  return new Promise(res => {
    const m = $("#modal");
    m.innerHTML = `<div class="modal-box card obs-box">
      <h2>${icon("doc")} Observações para esta geração</h2>
      <p class="muted small">Escreva do seu jeito, uma instrução por linha — a equipe segue à risca e a Revisão confere se entrou na arte.
        Ex.: <code>alterar a localização para Rua Uruguaiana, Lt. 36</code> <code>horário: 18h</code> <code>sem horário</code>
        <code>título: Culto de Missões</code> <code>preletor: Pr. Fulano</code> <code>unidade: Saracuruna</code>.
        Comece com o dia para valer só para ele: <code>15/11 - horário: 20h</code>.
        O que não for instrução fica anotado no relatório para você conferir.</p>
      <label>Para todas as artes<textarea id="obs-geral" rows="3" placeholder="ex.: horário: 19h">${esc(S.obsGeral || "")}</textarea></label>
      <div class="obs-lista">${ativas.map(l => `
        <label class="obs-linha"><span><b>${esc((l.data || "").slice(0, 5))}</b> ${esc(l.culto || "")} <span class="muted">· ${esc(l.nome || "")}</span></span>
          <input data-obs="${S.linhas.indexOf(l)}" value="${esc(l.obs || "")}" placeholder="observação só deste culto"></label>`).join("")}</div>
      <div class="row gap end"><button class="btn ghost" data-r="0">Cancelar</button>
        <button class="btn primary" data-r="1">${icon("wand")}Gerar artes</button></div></div>`;
    m.classList.remove("hidden");
    const fim = ok => {
      if (ok) {
        S.obsGeral = $("#obs-geral").value;
        m.querySelectorAll("[data-obs]").forEach(i => S.linhas[+i.dataset.obs].obs = i.value.trim());
      }
      m.classList.add("hidden"); res(ok);
    };
    m.onclick = e => { const b = e.target.closest("[data-r]"); if (b) fim(b.dataset.r === "1"); else if (e.target === m) fim(false); };
    $("#obs-geral").focus();
  });
}

$("#g-gerar").onclick = async () => {
  if (!S.templates.length) return toast("Importe pelo menos um template antes.", true);
  const mensais = [...document.querySelectorAll("#g-mensais input:checked")].map(i => i.value);
  const ativas = S.linhas.filter(l => l.incluir);
  if (!ativas.length && !mensais.length) return toast("Nada para gerar. Leia a agenda primeiro.", true);
  const ruins = ativas.filter(l => !semanaDe(l.data));
  if (ruins.length) return toast(`Confira a data de ${ruins.length} linha(s): use dd/mm/aaaa.`, true);
  if (!(await pedirObservacoes(ativas))) return;
  S.relatorios = {};
  $("#g-relatorio").classList.add("hidden");
  $("#g-galeria").innerHTML = "";
  $("#g-ocioso").classList.add("hidden");
  $("#g-progresso").classList.remove("hidden");
  $("#g-bar").style.width = "0";
  $("#g-prog-txt").textContent = "Preparando…";
  $("#g-gerar").disabled = true;
  ir("gerar");
  status("Preparando a geração…");
  const ok = await api().gerar(S.linhas, mensais, $("#g-mes").value, $("#g-ano").value, unidadeAgenda(), S.obsGeral || "");
  if (!ok) { $("#g-gerar").disabled = false; status(null); toast("Já tem uma geração em andamento.", true); }
};
$("#g-abrir-saida").onclick = () => api().abrir_pasta(S.pastaSaida || "saidas");

function mostrarRelatorio(i) {
  const r = S.relatorios[i]; if (!r) return;
  document.querySelectorAll("#g-galeria .arte").forEach(a => a.classList.toggle("sel", a.dataset.rel == i));
  const bloco = (cls, n, titulo, itens, vazio) => `<div class="rel-bloco"><div class="rel-tit"><span class="gico ${cls}">${n}</span>${titulo}</div>
    ${itens.length ? `<ul>${itens.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : `<p class="muted small">${vazio}</p>`}</div>`;
  const a = $("#g-relatorio");
  a.innerHTML = `<div class="rel-head"><img src="${r.img}"><div><b>${esc(r.nome)}</b>
      <button class="btn ghost sm" id="rel-abrir">${icon("image")}Abrir arte</button></div></div>
    ${bloco("c", 1, "Gerente de Criação", r.criacao, "—")}
    ${bloco("d", 2, "Gerente de Design · o que fez", r.design, "Nada precisou ser ajustado.")}
    ${bloco("r", 3, "Gerente de Revisão · medido na arte pronta", r.conferido || [], "Sem medidas de foto nesta arte.")}
    ${bloco("r", "!", "Precisa da sua atenção", r.revisao.map(x => "⚠ " + x), "Nada — tudo conferido e certo.")}`;
  a.querySelectorAll("li").forEach(li => { if (/^✗/.test(li.textContent)) li.classList.add("falhou"); else if (/^✓/.test(li.textContent)) li.classList.add("ok"); });
  a.classList.remove("hidden");
  $("#rel-abrir").onclick = () => api().abrir_arquivo(r.arquivo);
}
$("#g-galeria").addEventListener("click", e => { const a = e.target.closest(".arte[data-rel]"); if (a) mostrarRelatorio(+a.dataset.rel); });

// os 3 gerentes acendem conforme trabalham de verdade (o Python avisa cada fase de cada arte)
const FASES = ["criacao", "design", "revisao"];
const ROTULO_FASE = { criacao: "Preenchendo as camadas", design: "Ajustando a composição", revisao: "Medindo e conferindo" };
function faseEquipe(fase, texto) {
  document.querySelectorAll(".gerente[data-g]").forEach(g => {
    const k = FASES.indexOf(g.dataset.g), atual = FASES.indexOf(fase);
    g.classList.toggle("ativo", g.dataset.g === fase);
    const st = g.querySelector(".g-status");
    if (fase === "fim") { g.classList.remove("ativo"); st.textContent = texto; }
    else if (g.dataset.g === fase) st.textContent = ROTULO_FASE[fase] + " · " + texto;
    else if (k < atual) st.textContent = "Entregou para o próximo";
    else st.textContent = "Aguardando";
  });
}

window.onProgresso = p => {
  if (p.etapa === "fase") { faseEquipe(p.fase, `${p.nome} (${p.i} de ${p.total})`); return; }
  if (p.etapa === "aviso") {
    $("#g-prog-txt").textContent = p.msg; status(p.msg);
    if (/Não consegui/.test(p.msg)) notificar(p.msg, true);
  } else if (p.etapa === "inicio") {
    $("#g-prog-txt").textContent = `Preparando… 0 de ${p.total}`;
  } else if (p.etapa === "item") {
    const id = "arte-" + p.i;
    let el = document.getElementById(id);
    if (!el) { el = document.createElement("div"); el.id = id; $("#g-galeria").appendChild(el); }
    if (p.status === "gerando") {
      el.className = "arte gerando"; el.innerHTML = `<div class="spinner"></div>Gerando<br>${esc(p.nome)}`;
      const msg = `Gerando ${p.i} de ${p.total}: ${p.nome}`;
      $("#g-prog-txt").textContent = msg; status(`Gerando ${p.i} de ${p.total}…`);
    } else if (p.status === "ok") {
      const eq = p.equipe || { criacao: [], design: [], revisao: p.avisos || [] };
      S.relatorios[p.i] = { ...eq, nome: p.nome, arquivo: p.arquivo, img: p.img };
      el.className = "arte"; el.dataset.rel = p.i; el.title = "Clique para ver o relatório da equipe";
      // selos fiéis: cada um mostra o resultado real daquele gerente nesta arte
      const nRev = eq.revisao.length, nDes = eq.design.filter(x => !/nada precisou/i.test(x)).length;
      const conf = eq.conferido || [], falhas = conf.filter(x => /^✗/.test(x)).length, oks = conf.length - falhas;
      const obsNao = eq.revisao.filter(x => /^(Observação|A observação|Você pediu)/.test(x)).length;
      el.innerHTML = `<img src="${p.img}"><div class="cap">${esc(p.nome)}</div>
        <div class="selos"><span class="selo ${obsNao ? "r-aviso" : "c"}" title="Criação: ${obsNao ? obsNao + " observação(ões) para você conferir" : "tudo preenchido"}">${obsNao ? "⚠ " + obsNao : icon("check")}C</span>
        <span class="selo ${falhas ? "r-aviso" : "d"}" title="Design: ${nDes} ajuste(s); ${falhas ? falhas + " não deu certo" : "conferido na arte pronta"}">${falhas ? "✗ " + falhas : nDes}D</span>
        <span class="selo ${nRev ? "r-aviso" : "r"}" title="Revisão: ${oks} ponto(s) conferido(s) ✓, ${nRev} para sua atenção">${nRev ? "⚠ " + nRev : icon("check") + oks}R</span></div>`;
      $("#g-bar").style.width = (p.i / p.total * 100) + "%";
      if (nRev) notificar(`${p.nome}: ${eq.revisao.join("; ")}`, true);
      if (p.i === 1 || nRev) mostrarRelatorio(p.i);
    } else {
      el.className = "arte erro"; el.innerHTML = `<div class="cap">✕ ${esc(p.nome)}<br>${esc(p.erro)}</div>`;
      $("#g-bar").style.width = (p.i / p.total * 100) + "%";
      notificar(`Erro em ${p.nome}: ${p.erro}`, true);
    }
  } else if (p.etapa === "fim") {
    $("#g-gerar").disabled = false; status(null);
    faseEquipe("fim", p.erro ? "Parou por um erro" : "Terminou");
    if (p.erro) { $("#g-prog-txt").textContent = "Erro: " + p.erro; toast(p.erro, true); notificar(p.erro, true); return; }
    S.pastaSaida = p.pasta;
    S.config.ultima_geracao = p.quando; aplicarConfig();
    const erros = document.querySelectorAll("#g-galeria .arte.erro").length;
    const total = document.querySelectorAll("#g-galeria .arte").length;
    const msg = erros ? `Pronto, com ${erros} erro(s).` : `Pronto! ${total} arte(s) gerada(s).`;
    $("#g-prog-txt").textContent = msg + " Clique numa arte para abrir.";
    $("#g-bar").style.width = "100%";
    notificar(msg, !!erros); toast(msg, !!erros);
  }
};

// ================= FORMATOS (recriar PSD em outros tamanhos) =================
S.formatos = [
  { nome: "Feed", w: 1080, h: 1350, on: true, dica: "Instagram 4:5" },
  { nome: "Quadrado", w: 1080, h: 1080, on: true, dica: "1:1" },
  { nome: "Story", w: 1080, h: 1920, on: false, dica: "Stories / Reels 9:16" },
  { nome: "Telão", w: 1920, h: 1080, on: false, dica: "Telão / YouTube 16:9" },
  { nome: "Capa YouTube", w: 1280, h: 720, on: false, dica: "Miniatura" },
];
S.fmPsd = null;
function renderFormatos() {
  $("#fm-lista").innerHTML = S.formatos.map((f, i) => {
    const r = Math.min(46 / f.w, 46 / f.h);
    const igual = S.fmPsd && S.fmPsd.w === f.w && S.fmPsd.h === f.h;
    return `<label class="fmt-item ${f.on ? "on" : ""} ${igual ? "igual" : ""}" title="${igual ? "Mesmo tamanho do PSD de origem" : ""}">
      <input type="checkbox" data-fmt="${i}" ${f.on ? "checked" : ""}>
      <span class="fmt-forma"><i style="width:${Math.round(f.w * r)}px;height:${Math.round(f.h * r)}px"></i></span>
      <span><b>${esc(f.nome)}</b><small>${f.w} × ${f.h}${f.dica ? " · " + esc(f.dica) : ""}${igual ? " · igual ao original" : ""}</small></span></label>`;
  }).join("");
  $("#fm-recriar").disabled = !S.fmPsd || !S.formatos.some(f => f.on);
}
$("#fm-lista").addEventListener("change", e => {
  const c = e.target.closest("[data-fmt]"); if (!c) return;
  S.formatos[+c.dataset.fmt].on = c.checked; renderFormatos();
});
$("#fm-add").onclick = () => {
  const w = +$("#fm-w").value, h = +$("#fm-h").value;
  if (!(w >= 100 && h >= 100 && w <= 8000 && h <= 8000)) return toast("Informe largura e altura entre 100 e 8000 px.", true);
  S.formatos.push({ nome: $("#fm-nome").value.trim() || "Personalizado", w, h, on: true });
  $("#fm-nome").value = $("#fm-w").value = $("#fm-h").value = "";
  renderFormatos();
};
$("#fm-escolher").onclick = async () => {
  $("#fm-psd").innerHTML = `<div class="spinner"></div><p class="muted">Lendo o PSD…</p>`;
  const r = await api().escolher_psd_formato();
  if (!r) { if (!S.fmPsd) $("#fm-psd").innerHTML = `<p class="muted">Nenhum PSD escolhido.</p>`; else mostrarPsdFmt(); return; }
  if (r.erro) { toast(r.erro, true); $("#fm-psd").innerHTML = `<p class="muted">Não consegui abrir: ${esc(r.erro)}</p>`; return; }
  S.fmPsd = r; mostrarPsdFmt(); renderFormatos();
};
function mostrarPsdFmt() {
  const r = S.fmPsd;
  $("#fm-psd").className = "fmt-psd";
  $("#fm-psd").innerHTML = `${r.img ? `<img src="${r.img}">` : ""}<div><b>${esc(r.nome)}</b><small class="muted">${r.w} × ${r.h} px</small></div>`;
}
$("#fm-recriar").onclick = async () => {
  const escolhidos = S.formatos.filter(f => f.on).map(f => ({ nome: f.nome, w: f.w, h: f.h }));
  $("#fm-saidas").innerHTML = "";
  $("#fm-recriar").disabled = true;
  $("#fm-status").textContent = "Preparando…";
  const ok = await api().recriar_formatos(S.fmPsd.psd, escolhidos);
  if (!ok) { $("#fm-recriar").disabled = false; toast("O app já está gerando outras artes. Espere terminar.", true); }
};
window.onFormato = p => {
  if (p.etapa === "inicio") { S.fmPasta = p.pasta; status("Recriando em outros formatos…"); return; }
  if (p.etapa === "item") {
    let el = document.getElementById("fm-" + p.i);
    if (!el) { el = document.createElement("div"); el.id = "fm-" + p.i; $("#fm-saidas").appendChild(el); }
    if (p.status === "gerando") {
      el.className = "arte gerando"; el.innerHTML = `<div class="spinner"></div>Recriando<br>${esc(p.nome)}`;
      $("#fm-status").textContent = `Recriando ${p.i} de ${p.total}: ${p.nome}`;
    } else if (p.status === "ok") {
      el.className = "arte fmt-arte";
      el.innerHTML = `<img src="${p.img}"><div class="cap">${esc(p.nome)}</div>
        <div class="row gap fmt-acoes"><button class="btn ghost sm" data-abrir="${esc(p.psd)}">${icon("layers")}PSD</button>
        <button class="btn ghost sm" data-abrir="${esc(p.png)}">${icon("image")}PNG</button></div>`;
    } else {
      el.className = "arte erro"; el.innerHTML = `<div class="cap">✕ ${esc(p.nome)}<br>${esc(p.erro)}</div>`;
    }
    return;
  }
  if (p.etapa === "fim") {
    status(null); renderFormatos();
    if (p.erro) { $("#fm-status").textContent = "Erro: " + p.erro; toast(p.erro, true); return; }
    const erros = document.querySelectorAll("#fm-saidas .arte.erro").length;
    const msg = erros ? `Pronto, com ${erros} erro(s).` : "Pronto! Confira e ajuste no PSD se quiser.";
    $("#fm-status").textContent = msg; toast(msg, !!erros); notificar("Formatos: " + msg, !!erros);
  }
};
$("#fm-saidas").addEventListener("click", e => { const b = e.target.closest("[data-abrir]"); if (b) api().abrir_arquivo(b.dataset.abrir); });
renderFormatos();

// ================= TEMPLATES =================
S.unidadeTpl = "*";
function renderTemplates() {
  $("#cnt-tpl").textContent = S.templates.length;
  const us = S.config.unidades || [];
  if (S.unidadeTpl !== "*" && S.unidadeTpl !== "" && !us.includes(S.unidadeTpl)) S.unidadeTpl = "*";
  const gerais = S.templates.filter(t => !t.unidade).length;
  const itens = [{ v: "*", t: "Todas", n: S.templates.length, ic: "grid" }]
    .concat(us.map(u => ({ v: u, t: u, n: S.templates.filter(t => t.unidade === u).length })));
  if (gerais) itens.push({ v: "", t: "Gerais", n: gerais, ic: "layers" });
  const real = S.unidadeTpl !== "*" && S.unidadeTpl !== "";
  abas($("#t-unidades"), itens, S.unidadeTpl,
    `<button class="pasta nova" id="t-nova-unidade">${icon("plus")}Nova unidade</button>` +
    (real ? `<button class="pasta perigo" id="t-del-unidade" title="Apagar a unidade (só se não tiver templates)">${icon("trash")}</button>` : ""));
  const lista = S.unidadeTpl === "*" ? S.templates : S.templates.filter(t => (t.unidade || "") === S.unidadeTpl);
  $("#t-lista").innerHTML = lista.length ? lista.map(t => `
    <div class="tpl" data-id="${t.id}">
      <img src="${t.preview_img}" alt="">
      <div class="info"><b>${esc(t.nome)}</b>
        ${t.unidade ? `<span class="tag un">${icon("folder")}${esc(t.unidade)}</span>` : ""}
        <span class="tag">${t.tipo === "mensal" ? "Arte do mês" : "Por culto"}</span>
        ${t.padrao ? '<span class="tag o">padrão</span>' : ""}
        ${(t.regras || []).length ? `<span class="tag o">${t.regras.length} regra(s)</span>` : ""}
        ${t.palavras ? `<span class="tag">${esc(t.palavras)}</span>` : ""}
        ${t.descricao ? `<p>${esc(t.descricao)}</p>` : ""}
      </div>
    </div>`).join("")
    : `<div class="card empty small"><p class="big">Nenhum template aqui.</p><p class="muted">Clique em <b class="o">Importar PSD</b>${real ? ` para criar um template de <b>${esc(S.unidadeTpl)}</b>` : ""}.</p></div>`;
  document.querySelectorAll(".tpl").forEach(c => c.onclick = () => abrirEditor(S.templates.find(t => t.id === c.dataset.id)));
  renderMensais();
  if (S.linhas.length) renderTabela();
}
$("#t-unidades").addEventListener("click", async e => {
  if (e.target.closest("#t-nova-unidade")) {
    const nome = await pedirTexto("Nova unidade", "Nome da unidade", "ex.: CRER+SER SARACURUNA");
    if (!nome) return;
    S.config.unidades = await api().criar_unidade(nome);
    S.unidadeTpl = nome.toUpperCase().replace(/\s+/g, " ");
    renderUnidades(); renderTemplates(); toast("Unidade criada.");
    return;
  }
  if (e.target.closest("#t-del-unidade")) {
    if (!confirm(`Apagar a unidade "${S.unidadeTpl}"?`)) return;
    const r = await api().excluir_unidade(S.unidadeTpl);
    if (r && r.erro) return toast(r.erro, true);
    S.config.unidades = r; S.unidadeTpl = "*"; renderUnidades(); renderTemplates();
    return;
  }
  const b = e.target.closest(".pasta[data-v]");
  if (b) { S.unidadeTpl = b.dataset.v; renderTemplates(); }
});

async function importar() {
  loading(true, "Lendo as camadas do PSD…");
  try {
    let t = await api().importar_psd();
    if (!t) return;
    if (t.erro) return toast(t.erro, true);
    const faltam = t.fontes_faltando || [];
    if (S.unidadeTpl !== "*" && S.unidadeTpl !== "") { t.unidade = S.unidadeTpl; t = await api().salvar_template(t); }
    S.templates.push(t); renderTemplates(); abrirEditor(t);
    if (faltam.length) toast("Instale estas fontes neste PC para o template funcionar: " + faltam.join(", "), true);
    toast("PSD importado. Confira o que cada camada vira e salve.");
  } finally { loading(false); }
}
$("#t-importar").onclick = importar;
$("#i-importar").onclick = importar;

let ultimoInput = null;
function abrirEditor(t) {
  S.editando = JSON.parse(JSON.stringify(t));
  const e = S.editando;
  $("#e-titulo").textContent = e.nome;
  $("#e-preview").src = e.preview_img || "";
  $("#e-nome").value = e.nome; $("#e-tipo").value = e.tipo; $("#e-palavras").value = e.palavras || "";
  $("#e-descricao").value = e.descricao || "";
  $("#e-unidade").value = e.unidade || ""; $("#e-horario").value = e.horario_padrao || "";
  $("#e-formato").value = e.formato || "png"; $("#e-padrao").checked = !!e.padrao; $("#e-salvar-psd").checked = !!e.salvar_psd;
  $("#e-busca").value = "";
  renderRegras(e.regras_texto || []);
  renderCamadas();
  ir("editor");
}
function renderRegras(lista) {
  $("#e-regras").innerHTML = lista.length
    ? `<span class="lbl">O app entendeu:</span>` + lista.map(r => `<span class="tag">${esc(r)}</span>`).join("")
    : "";
}
let tDesc;
$("#e-descricao").addEventListener("input", () => {
  clearTimeout(tDesc);
  tDesc = setTimeout(async () => renderRegras(await api().entender_descricao($("#e-descricao").value)), 350);
});

function camadaAtiva(c) { return (c.kind === "text" && c.modelo) || (c.kind === "smart" && c.foto); }
function renderCamadas() {
  const e = S.editando, todas = $("#e-mostrar-todas").checked, mensal = $("#e-tipo").value === "mensal";
  const busca = $("#e-busca").value.trim().toLowerCase(), ordem = $("#e-ordem").value;
  $("#e-palavras-wrap").classList.toggle("hidden", mensal);
  let lista = e.camadas.map((c, i) => ({ c, i }))
    .filter(({ c }) => (todas || c.kind !== "other") && (!busca || (c.path + " " + (c.text || "")).toLowerCase().includes(busca)));
  if (ordem === "config") lista.sort((a, b) => (camadaAtiva(b.c) ? 1 : 0) - (camadaAtiva(a.c) ? 1 : 0));
  if (ordem === "nome") lista.sort((a, b) => a.c.name.localeCompare(b.c.name));
  const slotLbl = mensal ? "culto nº" : "preletor nº";
  const avisos = {};
  (e.avisos || []).forEach(a => avisos[a.id] = a.msg);
  $("#e-avisos").innerHTML = (e.avisos || []).length
    ? `${icon("alert")}<div><b>A revisão encontrou ${e.avisos.length} camada(s) com informação misturada:</b>${e.avisos.map(a => `<div>${esc(a.msg)}</div>`).join("")}<small>Na hora de gerar, o Gerente de Criação tira o que não é do tipo da camada.</small></div>` : "";
  $("#e-avisos").classList.toggle("hidden", !(e.avisos || []).length);
  $("#e-camadas tbody").innerHTML = lista.map(({ c, i }) => {
    const ativo = camadaAtiva(c);
    const k = c.kind === "text" ? `<span class="kind text ${ativo ? "on" : ""}">T</span>`
      : c.kind === "smart" ? `<span class="kind ${c.foto ? "foto" : "smart"}">${icon(c.foto ? "user" : "image")}</span>`
      : `<span class="kind other">·</span>`;
    const nome = `<div class="lname" title="${esc(c.path)}">${k}<div>${esc(c.name)}${c.path !== c.name ? `<div class="lpath">${esc(c.path)}</div>` : ""}</div></div>`;
    let vira = "", larg = "", chk = "", tipo = "";
    if (c.kind === "text") {
      tipo = `<select class="papel ${c.papel ? "on" : ""}" data-i="${i}" data-k="papel"><option value="">Não muda</option>` +
        Object.entries(S.papeis).map(([k, v]) => `<option value="${k}" ${c.papel === k ? "selected" : ""}>${esc(v.nome)}</option>`).join("") + `</select>`;
    } else if (c.kind === "smart" && c.foto) {
      tipo = `<span class="papel-fixo">${icon("user")}Foto</span>`;
    }
    if (c.kind === "text") {
      chk = `<label class="check"><input type="checkbox" data-i="${i}" data-k="ativo" ${ativo ? "checked" : ""}><i></i></label>`;
      vira = `<input data-i="${i}" data-k="modelo" value="${esc(c.modelo)}" placeholder="não muda" list="dl-campos">`;
      larg = `<input data-i="${i}" data-k="maxWidth" type="number" min="0" value="${c.maxWidth || 0}" title="0 = sem limite">`;
    } else if (c.kind === "smart") {
      chk = `<label class="check"><input type="checkbox" data-i="${i}" data-k="foto" ${c.foto ? "checked" : ""}><i></i></label>`;
      vira = c.foto ? `<div class="smart-opts"><span class="mini-lbl">${icon("image")} foto · ${slotLbl}
          <input type="number" min="1" style="width:58px" data-i="${i}" data-k="slot" value="${c.slot || 1}"></span>
          <select data-i="${i}" data-k="modo">${Object.entries(MODOS).map(([k, v]) => `<option value="${k}" ${c.modo === k ? "selected" : ""}>${v}</option>`).join("")}</select></div>`
        : `<span class="nao-muda" title="Marque a caixa da esquerda para esta camada virar foto">${icon("eye")} não muda</span>`;
    } else vira = `<span class="nao-muda">não é alterada</span>`;
    const av = avisos[c.id] ? `<div class="aviso-camada">${icon("alert")}${esc(avisos[c.id])}</div>` : "";
    return `<tr class="${avisos[c.id] ? "com-aviso" : ""}"><td>${chk}</td><td>${nome}</td><td title="${esc(c.text)}">${esc((c.text || "").replace(/\r/g, " / "))}</td><td>${tipo}</td><td>${vira}${av}</td><td>${larg}</td></tr>`;
  }).join("");
  if (!document.getElementById("dl-campos")) {
    const dl = document.createElement("datalist"); dl.id = "dl-campos";
    dl.innerHTML = S.campos.flatMap(c => [`{${c}}`, `{${c}|maiusculo}`]).concat(["{1.nome_linhas|maiusculo}", "{2.nome_linhas|maiusculo}"]).map(v => `<option value="${v}">`).join("");
    document.body.appendChild(dl);
  }
}
$("#e-camadas").addEventListener("change", ev => {
  const el = ev.target, i = el.dataset.i, k = el.dataset.k; if (i === undefined) return;
  const c = S.editando.camadas[+i];
  if (k === "ativo") {
    if (!el.checked) { c.modelo = ""; c.papel = ""; }
    else if (!c.modelo) { c.papel = "livre"; toast("Escolha o Tipo da camada (data, horário, preletor…)."); }
  } else if (k === "papel") {
    c.papel = el.value;
    if (!c.papel) c.modelo = "";
    else if (c.papel !== "livre") {
      let padrao = S.papeis[c.papel].padrao;
      if (c.papel === "preletor") {  // número do preletor pela posição (esquerda = 1)
        const outros = S.editando.camadas.filter(x => x !== c && x.papel === "preletor");
        const n = 1 + outros.filter(x => (x.bounds[0] + x.bounds[2]) < (c.bounds[0] + c.bounds[2])).length;
        padrao = padrao.replace("{1.", `{${n}.`);
      }
      if ((c.text || "") && c.text === c.text.toLowerCase()) padrao = padrao.replace(/\|maiusculo/g, "|minusculo");
      c.modelo = padrao;
    }
  } else {
    c[k] = el.type === "checkbox" ? el.checked : (el.type === "number" ? +el.value : el.value);
  }
  if (k === "foto" && c.foto) {
    c.modo = c.modo === "cover" ? "altura" : c.modo;
    if (!c.slot) c.slot = S.editando.camadas.filter(x => x.foto && x !== c).length + 1;
  }
  if ((k === "modelo" || k === "ativo" || k === "papel") && c.modelo && !c.maxWidth) c.maxWidth = c.maxAuto || Math.round(c.bounds[2] - c.bounds[0]);
  if (k === "modelo" || k === "papel" || k === "ativo") conferirEditor(); else renderCamadas();
});
async function conferirEditor() {
  S.editando.avisos = await api().conferir_template(S.editando);
  renderCamadas();
}
$("#e-camadas").addEventListener("focusin", ev => { if (ev.target.dataset.k === "modelo") ultimoInput = ev.target; });
$("#e-campos").addEventListener("click", ev => {
  const c = ev.target.dataset.c; if (!c) return;
  if (!ultimoInput || !document.body.contains(ultimoInput)) return toast("Clique primeiro no campo “Vira” de uma camada.");
  const pos = ultimoInput.selectionStart ?? ultimoInput.value.length;
  ultimoInput.value = ultimoInput.value.slice(0, pos) + c + ultimoInput.value.slice(pos);
  ultimoInput.dispatchEvent(new Event("change", { bubbles: true }));
});
$("#e-mostrar-todas").onchange = renderCamadas;
$("#e-tipo").onchange = renderCamadas;
$("#e-busca").oninput = renderCamadas;
$("#e-ordem").onchange = renderCamadas;
$("#e-voltar").onclick = () => ir("templates");

function coletarEditor() {
  const e = S.editando;
  e.nome = $("#e-nome").value.trim() || e.nome; e.tipo = $("#e-tipo").value; e.palavras = $("#e-palavras").value;
  e.descricao = $("#e-descricao").value;
  e.unidade = $("#e-unidade").value; e.horario_padrao = $("#e-horario").value.trim();
  e.formato = $("#e-formato").value; e.padrao = $("#e-padrao").checked; e.salvar_psd = $("#e-salvar-psd").checked;
  return e;
}
async function recarregarTemplates() { S.templates = await api().listar_templates(); renderTemplates(); }

$("#e-salvar").onclick = async () => {
  const e = coletarEditor();
  const usadas = e.camadas.filter(camadaAtiva).length;
  const salvo = await api().salvar_template(e);
  await recarregarTemplates();
  ir("templates");
  toast(`Template salvo · ${usadas} camada(s) configurada(s)` + ((salvo.regras || []).length ? ` · ${salvo.regras.length} regra(s)` : "") + ".");
};
$("#e-reanalisar").onclick = async () => {
  await api().salvar_template(coletarEditor());
  loading(true, "Relendo o PSD…");
  try {
    const t = await api().reanalisar_template(S.editando.id);
    if (t.erro) return toast(t.erro, true);
    abrirEditor(t); await recarregarTemplates();
    const faltam = t.fontes_faltando || [];
    toast(faltam.length ? "PSD relido, mas faltam estas fontes neste PC: " + faltam.join(", ")
                        : "PSD relido. O que já estava configurado foi mantido.", !!faltam.length);
  } finally { loading(false); }
};
$("#e-abrir-ps").onclick = () => { api().abrir_psd_template(S.editando.id); toast("Depois de editar e salvar o PSD, clique em “Reler PSD”."); };
$("#e-excluir").onclick = async () => {
  if (!confirm(`Excluir o template "${S.editando.nome}"? Ele vai para a pasta lixeira.`)) return;
  await api().excluir_template(S.editando.id);
  await recarregarTemplates(); ir("templates");
};

// ================= FOTOS =================
// pasta selecionada: "*" = todas, "" = sem pasta, ou o nome da pasta
S.pastaFotos = "*";
function abas(el, itens, atual, extra) {
  el.innerHTML = itens.map(it => `<button class="pasta ${it.v === atual ? "active" : ""}" data-v="${esc(it.v)}">${icon(it.ic || "folder")}${esc(it.t)}<span class="cnt">${it.n}</span></button>`).join("") + (extra || "");
}
async function carregarFotos() {
  const { pastas, fotos } = await api().listar_fotos();
  S.pastasFotos = pastas;
  if (S.pastaFotos !== "*" && S.pastaFotos !== "" && !pastas.includes(S.pastaFotos)) S.pastaFotos = "*";
  const semPasta = fotos.filter(f => !f.pasta).length;
  const itens = [{ v: "*", t: "Todas", n: fotos.length, ic: "grid" }]
    .concat(pastas.map(p => ({ v: p, t: p, n: fotos.filter(f => f.pasta === p).length })));
  if (semPasta) itens.push({ v: "", t: "Sem pasta", n: semPasta, ic: "image" });
  const pastaReal = S.pastaFotos !== "*" && S.pastaFotos !== "";
  abas($("#f-pastas"), itens, S.pastaFotos,
    `<button class="pasta nova" id="f-nova-pasta">${icon("plus")}Nova pasta</button>` +
    (pastaReal ? `<button class="pasta perigo" id="f-del-pasta" title="Apagar a pasta (só se estiver vazia)">${icon("trash")}</button>` : ""));
  const lista = S.pastaFotos === "*" ? fotos : fotos.filter(f => f.pasta === S.pastaFotos);
  const opcoesPasta = atual => `<option value="" ${!atual ? "selected" : ""}>Sem pasta</option>` +
    pastas.map(p => `<option value="${esc(p)}" ${p === atual ? "selected" : ""}>${esc(p)}</option>`).join("");
  $("#f-lista").innerHTML = lista.length ? lista.map(f => `
    <div class="foto">
      <div class="thumb">${f.img ? `<img src="${f.img}">` : ""}
        <button class="foto-del" data-apagar="${esc(f.arquivo)}" title="Apagar foto">${icon("trash")}</button></div>
      ${f.com_fundo ? `<div class="flag"><span class="tag">com fundo</span><button class="btn primary" data-recortar="${esc(f.arquivo)}">${icon("scissors")}Remover</button></div>` : ""}
      <div class="nome-edit">${icon("type")}<input value="${esc(f.nome)}" data-arq="${esc(f.arquivo)}" title="Clique para editar o nome (nome da pessoa, sem o cargo)"></div>
      <select class="mover" data-mover="${esc(f.arquivo)}" title="Mudar de pasta">${opcoesPasta(f.pasta)}</select>
    </div>`).join("")
    : `<div class="card empty small"><p class="big">Nenhuma foto aqui.</p><p class="muted">Clique em <b class="o">Adicionar fotos</b>${pastaReal ? ` para colocar fotos em <b>${esc(S.pastaFotos)}</b>` : ""}.</p></div>`;
}
$("#f-pastas").addEventListener("click", async e => {
  if (e.target.closest("#f-nova-pasta")) {
    const nome = await pedirTexto("Nova pasta de fotos", "Nome da pasta", "ex.: Pregadores de Fora");
    if (!nome) return;
    await api().criar_pasta_fotos(nome.trim());
    S.pastaFotos = nome.trim(); carregarFotos(); toast("Pasta criada.");
    return;
  }
  if (e.target.closest("#f-del-pasta")) {
    if (!confirm(`Apagar a pasta "${S.pastaFotos}"? Ela precisa estar vazia.`)) return;
    const r = await api().excluir_pasta_fotos(S.pastaFotos);
    if (r && r.erro) return toast(r.erro, true);
    S.pastaFotos = "*"; carregarFotos(); toast("Pasta apagada.");
    return;
  }
  const b = e.target.closest(".pasta[data-v]");
  if (b) { S.pastaFotos = b.dataset.v; carregarFotos(); }
});
$("#f-lista").addEventListener("change", async e => {
  const el = e.target;
  let r;
  if (el.dataset.arq) {
    if (!el.value.trim()) return carregarFotos();
    r = await api().renomear_foto(el.dataset.arq, el.value.trim());
    if (!r || !r.erro) toast("Nome da foto alterado.");
  } else if (el.dataset.mover !== undefined) {
    r = await api().mover_foto(el.dataset.mover, el.value);
    if (!r || !r.erro) toast("Foto movida para " + (el.value || "Sem pasta") + ".");
  } else return;
  if (r && r.erro) toast(r.erro, true);
  carregarFotos();
});
$("#f-lista").addEventListener("keydown", e => { if (e.key === "Enter" && e.target.dataset.arq) e.target.blur(); });
$("#f-lista").addEventListener("click", async e => {
  const del = e.target.closest("[data-apagar]");
  if (del) {
    const nome = del.dataset.apagar.split(/[\\/]/).pop();
    if (!confirm(`Apagar a foto "${nome}"?\n\nEla vai para a pasta fotos\\_lixeira (dá para recuperar de lá).`)) return;
    await api().apagar_foto(del.dataset.apagar);
    toast("Foto apagada."); carregarFotos();
    return;
  }
  const b = e.target.closest("[data-recortar]"); if (!b) return;
  await recortar([b.dataset.recortar]);
});
async function recortar(arquivos) {
  for (let k = 0; k < arquivos.length; k++) {
    loading(true, `Removendo o fundo da foto (${k + 1} de ${arquivos.length})…`);
    try {
      const r = await api().remover_fundo(arquivos[k]);
      if (r.erro) { toast(r.erro, true); notificar(r.erro, true); }
    } finally { loading(false); }
  }
  carregarFotos();
}
$("#f-adicionar").onclick = async () => {
  const pasta = S.pastaFotos === "*" ? "" : S.pastaFotos;
  const novos = await api().adicionar_fotos(pasta);
  if (!novos.length) return;
  toast(novos.length + " foto(s) adicionada(s)" + (pasta ? " em " + pasta : "") + ".");
  if (S.config.remover_fundo) {
    const lista = (await api().listar_fotos()).fotos.filter(f => f.com_fundo && novos.includes(f.arquivo)).map(f => f.arquivo);
    if (lista.length) await recortar(lista);
  }
  carregarFotos();
};

// ================= PROJETOS =================
async function carregarProjetos() {
  const pr = await api().listar_projetos(0);
  $("#pr-lista").innerHTML = pr.length ? pr.map(p => `
    <div class="card proj">
      <div class="card-head"><h2><span data-icon="folder" class="ic-orange"></span>${esc(p.rotulo)} <span class="tag">${p.total} arte(s)</span></h2>
        <button class="btn ghost sm" data-pasta="${esc(p.pasta)}">${icon("folder")}Abrir pasta</button></div>
      <div class="gallery">${p.artes.map(cardArte).join("")}</div>
    </div>`).join("")
    : `<div class="card empty small"><p class="big">Nenhum projeto ainda.</p><p class="muted">As artes geradas aparecem aqui.</p></div>`;
  hydrateIcons($("#pr-lista"));
}
$("#pr-lista").addEventListener("click", e => { const b = e.target.closest("[data-pasta]"); if (b) api().abrir_pasta(b.dataset.pasta); });

// ================= CONFIG =================
$("#c-salvar").onclick = async () => {
  const enderecos = {};
  document.querySelectorAll("#c-enderecos [data-unidade]").forEach(i => { if (i.value.trim()) enderecos[i.dataset.unidade] = i.value.trim(); });
  S.config = await api().salvar_config({ remover_fundo: $("#c-fundo").checked, nome_usuario: $("#c-nome").value.trim(), enderecos });
  aplicarConfig(); toast("Configurações salvas.");
};
async function mostrarVersao() {
  const v = await api().versao_info();
  $("#c-fonte").value = (S.config && S.config.atualizacao_fonte) || "";
  $("#c-versao").innerHTML = `Versão instalada: <b>${esc(v.versao)}</b>` +
    (v.pronta ? ` · <b class="o">versão ${esc(v.pronta)} baixada — feche e abra o app para usar</b>` : "") +
    `<br><span class="muted">${v.fonte ? "Atualizações em: " + esc(v.fonte) : "Pasta de atualizações do OneDrive não encontrada neste PC."}</span>`;
  if (v.pronta) notificar("Atualização " + v.pronta + " pronta: feche e abra o app para usar.");
}
$("#c-atualizar").onclick = async () => {
  S.config = await api().salvar_config({ atualizacao_fonte: $("#c-fonte").value.trim() });
  loading(true, "Procurando atualização…");
  try { const r = await api().verificar_atualizacao(); toast(r.msg, !!r.erro); }
  finally { loading(false); mostrarVersao(); }
};
setTimeout(() => { if (window.pywebview && api().versao_info) mostrarVersao().catch(() => {}); }, 4000);
