// Interface do app de alertas. Todo dado vindo da API entra na página por textContent:
// nada de HTML montado a partir de texto (titulo/detalhes podem ter texto de terceiros).
import {
  ROTULOS, base64urlParaBytes, cabecalho, contar, ehResumo, numeroDoResumo, explicacao, periodoResumo, quando, subtitulo, temExplicacao,
  avisoDoItem, fusoOuPadrao, hojeNoFuso, lidoQuando, sequenciador, rotuloData, rotuloDia, secoesLembretes, subtituloLembretes, textoDesatualizado, textoErros,
  tituloErros,
} from "./formato.js";

const CHAVE_DISPENSADO = "alertas.notificacoes.dispensado";
const ATUALIZAR_A_CADA_MS = 60000;
// Fuso dos horários dos lembretes: vem da API (o do servidor); este é só o reserva.
const FUSO_PADRAO = "America/Manaus";

const PC = window.matchMedia("(min-width: 900px)");
const $ = (id) => document.getElementById(id);
const estado = { alertas: [], tentou: false, falhou: false, notificacoes: false };
// Lembretes: "emVoo" guarda o feito pedido de cada item enquanto o POST/DELETE não responde,
// para um recarregamento no meio do caminho não desfazer a atualização otimista.
const lem = { dados: null, tentou: false, falhou: false, emVoo: new Map(), falha: "", fuso: FUSO_PADRAO, chaveErros: null };
const pedidos = sequenciador();

// ---------- API ----------

function carregar() {
  carregarAlertas();
  carregarLembretes();
}

async function carregarAlertas() {
  try {
    const r = await fetch("/api/alertas", { headers: { Accept: "application/json" } });
    if (!r.ok) throw new Error(String(r.status));
    estado.alertas = await r.json();
    estado.falhou = false;
  } catch {
    estado.falhou = true;
  }
  estado.tentou = true;
  desenhar();
}

async function marcarLido(a, botoes) {
  for (const b of botoes) b.disabled = true;
  try {
    const r = await fetch(`/api/alertas/${encodeURIComponent(a.id)}/lido`, { method: "POST" });
    if (r.ok) a.lido = true;
  } catch {
    /* sem rede: o botão volta e dá para tentar de novo */
  }
  for (const b of botoes) b.disabled = false;
  desenhar();
}

// Só a resposta do pedido mais recente vale; "manterFalha" deixa o aviso de erro do Feito/Desfazer na tela.
async function carregarLembretes(manterFalha = false) {
  const meu = pedidos.nova();
  let dados = null;
  try {
    const r = await fetch("/api/lembretes", { headers: { Accept: "application/json" } });
    if (!r.ok) throw new Error(String(r.status));
    dados = await r.json();
    if (!Array.isArray(dados.itens)) throw new Error("resposta inesperada");
  } catch {
    dados = null;
  }
  if (!pedidos.vigente(meu)) return;
  if (dados) {
    for (const item of dados.itens) {
      if (lem.emVoo.has(item.id)) item.feito = lem.emVoo.get(item.id);
    }
    lem.dados = dados;
    lem.fuso = fusoOuPadrao(dados.fuso, FUSO_PADRAO);
    lem.falhou = false;
    if (!manterFalha) lem.falha = "";
  } else {
    lem.falhou = true;
  }
  lem.tentou = true;
  desenhar();
}

// Feito (POST) e Desfazer (DELETE): muda na hora, volta se o servidor recusar, depois recarrega.
async function mudarFeito(item, feito) {
  if (lem.emVoo.has(item.id)) return;
  const antes = { feito: item.feito, proximo_aviso: item.proximo_aviso };
  lem.emVoo.set(item.id, feito);
  lem.falha = "";
  item.feito = feito;
  desenhar();
  let deuCerto = false;
  try {
    const r = await fetch(`/api/lembretes/${encodeURIComponent(item.id)}/feito`, { method: feito ? "POST" : "DELETE" });
    deuCerto = r.ok;
  } catch {
    /* sem rede: volta como estava */
  }
  lem.emVoo.delete(item.id);
  if (!deuCerto) {
    const atual = lem.dados?.itens.find((i) => i.id === item.id) ?? item;
    Object.assign(atual, antes);
    lem.falha = feito ? "Não deu para marcar como feito. Tente de novo." : "Não deu para desfazer. Tente de novo.";
  }
  desenhar();
  carregarLembretes(!deuCerto);
}

// ---------- rotas (hash) ----------

// "#lembretes" abre a aba Lembretes; "#servidor", "#/", "#/alerta/N" e vazio ficam no Servidor.
function abaDaRota() {
  return location.hash === "#lembretes" ? "lembretes" : "servidor";
}

function idDaRota() {
  const m = /^#\/alerta\/(\d+)$/.exec(location.hash);
  return m ? Number(m[1]) : null;
}

function alertaSelecionado() {
  const id = idDaRota();
  const pedido = id === null ? null : estado.alertas.find((a) => a.id === id) ?? null;
  // No PC o painel da direita mostra o primeiro item quando nada foi escolhido.
  return { pedido, painel: pedido ?? estado.alertas[0] ?? null };
}

// ---------- desenho ----------

function desenhar() {
  const app = $("app");
  const { pedido, painel } = alertaSelecionado();
  const aba = abaDaRota();
  app.dataset.vista = estado.notificacoes ? "notif" : aba === "lembretes" ? "lembretes" : pedido ? "detalhe" : "lista";
  for (const el of document.querySelectorAll("[data-aba]")) {
    const atual = el.dataset.aba === aba;
    el.classList.toggle("atual", atual);
    if (atual) el.setAttribute("aria-current", "page");
    else el.removeAttribute("aria-current");
  }

  const { naoLidos } = contar(estado.alertas);
  const cab = cabecalho(estado);
  $("subtitulo").textContent = cab.subtitulo;
  const contador = $("contador");
  contador.hidden = naoLidos === 0;
  contador.textContent = String(naoLidos);

  desenharLista(painel);
  desenharDetalhe(painel);
  desenharLembretes();
}

function desenharLembretes() {
  const agora = new Date();
  const FUSO = lem.fuso;
  const hoje = hojeNoFuso(agora, FUSO);
  const d = lem.dados;
  const itens = d?.itens ?? [];
  const erros = d?.erros ?? [];

  $("l-subtitulo").textContent = subtituloLembretes(lem, agora, FUSO);
  const lido = !lem.falhou && d && d.lido_em && !d.desatualizado ? lidoQuando(d.lido_em, agora, FUSO) : "";
  $("l-lido").textContent = lido ? ` · lido ${lido}` : "";

  $("l-falha").textContent = lem.falha;
  $("l-falha").hidden = !lem.falha;

  $("l-erros").hidden = erros.length === 0;
  // O cartão é role="alert": só reconstrói quando o conteúdo muda, senão o leitor de tela repete o aviso a cada minuto.
  const chaveErros = erros.map(String).join("\n");
  if (lem.chaveErros !== chaveErros) {
    lem.chaveErros = chaveErros;
    $("l-erros-titulo").textContent = tituloErros(erros.length);
    $("l-erros-texto").textContent = textoErros(erros.length);
    $("l-erros-linhas").replaceChildren(...erros.map((linha) => {
      const el = document.createElement("span");
      el.className = "mono";
      el.textContent = String(linha);
      return el;
    }));
  }

  // Nota nunca lida: só o subtítulo "Ainda sem ler a nota" (a faixa repetiria a mesma frase).
  const faixa = !!d && d.desatualizado && !!d.lido_em;
  $("l-desatualizado").hidden = !faixa;
  $("l-desatualizado").textContent = faixa ? textoDesatualizado(d.lido_em, agora, FUSO) : "";

  // Lista vazia só depois de um carregamento que deu certo, com a nota já lida e sem linhas com erro
  // (nota nunca lida: só a faixa "Ainda sem ler a nota").
  $("l-vazia").hidden = !d || lem.falhou || !d.lido_em || itens.length > 0 || erros.length > 0;
  $("l-lista").hidden = !d || (itens.length === 0 && erros.length === 0);

  const secoes = secoesLembretes(itens, hoje);
  $("l-hoje-titulo").textContent = `Hoje · ${rotuloDia(hoje)}`;
  $("l-hoje-nada").hidden = secoes.hoje.length > 0;
  const lista = $("l-lista");
  const focoId = lista.contains(document.activeElement) ? document.activeElement.dataset.id : undefined;
  $("l-hoje").replaceChildren(...secoes.hoje.map((i) => itemLembrete(i, hoje, agora)));
  $("l-proximos").replaceChildren(...secoes.proximos.map((i) => itemLembrete(i, hoje, agora)));
  $("l-proximos-titulo").hidden = secoes.proximos.length === 0;
  // A lista foi refeita: devolve o foco ao botão do mesmo item (Feito ou Desfazer, o que estiver à mostra).
  if (focoId !== undefined) {
    const botoes = [...lista.querySelectorAll(".botao-feito, .botao-desfazer")];
    botoes.find((b) => b.dataset.id === focoId && !b.hidden && !b.disabled)?.focus();
  }
}

let sequencia = 0;

function itemLembrete(item, hoje, agora) {
  const el = $("modelo-lembrete").content.firstElementChild.cloneNode(true);
  const id = `lembrete-${++sequencia}`;
  el.classList.toggle("feito", item.feito);
  if (!item.importante) el.querySelector(".icone-importante").remove();
  if (!item.online) el.querySelector(".icone-online").remove();
  el.querySelector(".lembrete-data").textContent = rotuloData(item.data, item.hora, item.periodo, hoje);
  const texto = el.querySelector(".lembrete-texto");
  texto.id = id;
  texto.textContent = item.texto;
  el.querySelector(".lembrete-aviso").textContent = avisoDoItem(item, agora, lem.fuso);
  el.querySelector(".selo-feito").hidden = !item.feito;
  const emVoo = lem.emVoo.has(item.id);
  const feito = el.querySelector(".botao-feito");
  const desfazer = el.querySelector(".botao-desfazer");
  feito.hidden = item.feito;
  desfazer.hidden = !item.feito;
  for (const b of [feito, desfazer]) {
    b.dataset.id = String(item.id);
    b.setAttribute("aria-describedby", id);
    b.disabled = emVoo;
  }
  feito.addEventListener("click", () => mudarFeito(item, true));
  desfazer.addEventListener("click", () => mudarFeito(item, false));
  return el;
}

function desenharLista(selecionado) {
  const agora = new Date();
  const modelo = $("modelo-item");
  const itens = estado.alertas.map((a) => {
    const el = modelo.content.firstElementChild.cloneNode(true);
    el.href = `#/alerta/${a.id}`;
    el.classList.toggle("lido", a.lido);
    if (selecionado && selecionado.id === a.id && (idDaRota() !== null || PC.matches)) el.setAttribute("aria-current", "true");
    const selo = el.querySelector(".selo");
    selo.classList.add(`selo-${a.gravidade}`);
    el.querySelector(".item-rotulo").textContent = ROTULOS[a.gravidade] ?? a.gravidade;
    el.querySelector(".item-quando").textContent = quando(a.criado_em, agora);
    el.querySelector(".item-texto").textContent = a.titulo;
    el.querySelector(".item-origem").textContent = a.origem;
    return el;
  });
  $("itens").replaceChildren(...itens);
  $("vazia").hidden = !cabecalho(estado).mostrarVazia;
}

function desenharDetalhe(a) {
  const normal = $("corpo-normal");
  const resumo = $("corpo-resumo");
  normal.hidden = resumo.hidden = true;
  if (!a) return;
  const agora = new Date();

  if (ehResumo(a)) {
    $("r-periodo").textContent = periodoResumo(a.criado_em, agora);
    $("r-numero").textContent = String(numeroDoResumo(a.detalhes));
    $("r-lido").hidden = a.lido;
    $("r-lido").onclick = () => marcarLido(a, [$("r-lido")]);
    resumo.hidden = false;
    return;
  }

  const selo = $("d-selo");
  selo.className = `selo selo-grande selo-${a.gravidade}`;
  $("d-rotulo").textContent = ROTULOS[a.gravidade] ?? a.gravidade;
  $("d-titulo").textContent = a.titulo;
  $("d-origem").textContent = a.origem;
  $("d-quando").textContent = quando(a.criado_em, agora);
  $("d-detalhes").textContent = a.detalhes;
  $("d-detalhes").hidden = !a.detalhes;
  $("d-detalhes").parentElement.hidden = !a.detalhes && !temExplicacao(a);
  $("d-explica").textContent = explicacao(a);
  $("d-explica").hidden = !temExplicacao(a);
  $("d-lido").hidden = a.lido;
  $("d-lido").onclick = () => marcarLido(a, [$("d-lido")]);
  normal.hidden = false;
}

// ---------- notificações ----------

function dispensado() {
  try {
    return localStorage.getItem(CHAVE_DISPENSADO) === "1";
  } catch {
    return false;
  }
}

function dispensar() {
  try {
    localStorage.setItem(CHAVE_DISPENSADO, "1");
  } catch {
    /* sem armazenamento: a tela pode voltar na próxima abertura */
  }
}

function deveOferecerNotificacoes() {
  return "PushManager" in window && "Notification" in window
    && Notification.permission === "default" && !dispensado();
}

function sairDasNotificacoes() {
  estado.notificacoes = false;
  if (!["#/", "#servidor", "#lembretes"].includes(location.hash) && idDaRota() === null) location.hash = "#/";
  desenhar();
}

async function ativarNotificacoes() {
  const botao = $("ativar");
  botao.disabled = true;
  try {
    const permissao = await Notification.requestPermission();
    if (permissao === "granted") {
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      await navigator.serviceWorker.ready;
      const r = await fetch("/api/push/chave-publica");
      if (!r.ok) throw new Error("sem chave");
      const { chave } = await r.json();
      const sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: base64urlParaBytes(chave),
      });
      const { endpoint, keys } = sub.toJSON();
      const env = await fetch("/api/push/inscrever", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ endpoint, keys }),
      });
      if (!env.ok) throw new Error("inscrição recusada");
    }
  } catch {
    /* falhou: segue para a lista sem derrubar nada */
  }
  botao.disabled = false;
  sairDasNotificacoes();
}

async function registrarServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  try {
    await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  } catch {
    /* sem service worker o app continua funcionando */
  }
}

// ---------- início ----------

function iniciar() {
  $("atualizar").addEventListener("click", carregarAlertas);
  $("l-atualizar").addEventListener("click", () => carregarLembretes());
  $("ativar").addEventListener("click", ativarNotificacoes);
  $("agora-nao").addEventListener("click", (e) => {
    e.preventDefault();
    dispensar();
    sairDasNotificacoes();
  });
  PC.addEventListener("change", desenhar);
  window.addEventListener("hashchange", () => {
    estado.notificacoes = false;
    desenhar();
    window.scrollTo(0, 0);
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") carregar();
  });
  setInterval(() => {
    if (document.visibilityState === "visible") carregar();
  }, ATUALIZAR_A_CADA_MS);

  estado.notificacoes = deveOferecerNotificacoes();
  desenhar();
  carregar();
  registrarServiceWorker();
}

iniciar();
