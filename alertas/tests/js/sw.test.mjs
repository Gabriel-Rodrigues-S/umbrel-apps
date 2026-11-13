// Executa o service worker num "self" falso e confere a página sem conexão. Rodar: node --test tests/js/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const CODIGO = readFileSync(new URL("../../alertas/static/sw.js", import.meta.url), "utf8");

// Carrega o sw.js com um fetch controlado pelo teste e devolve o handler de "fetch".
function carregar(fetchFalso) {
  const handlers = {};
  const self = {
    addEventListener: (nome, fn) => { handlers[nome] = fn; },
    skipWaiting() {},
    clients: { claim() {} },
    registration: { showNotification() {} },
  };
  vm.runInNewContext(CODIGO, { self, fetch: fetchFalso, Response });
  return handlers.fetch;
}

// Simula um evento de fetch; devolve a resposta passada a respondWith (ou undefined se ignorado).
async function disparar(handler, mode) {
  let resposta;
  handler({ request: { mode, url: "https://exemplo.test/" }, respondWith: (p) => { resposta = p; } });
  return resposta === undefined ? undefined : await resposta;
}

test("sem rede: abrir o app mostra a página fixa com as dicas", async () => {
  const h = carregar(() => Promise.reject(new TypeError("Load failed")));
  const r = await disparar(h, "navigate");
  assert.equal(r.status, 503);
  assert.match(r.headers.get("content-type"), /text\/html/);
  assert.equal(r.headers.get("cache-control"), "no-store");
  const html = await r.text();
  assert.match(html, /Não foi possível carregar/);
  assert.match(html, /Tailscale/);
  assert.match(html, /Retransmissão Privada do iCloud/);
  assert.match(html, /Tentar de novo/);
});

test("com rede: a resposta do servidor passa sem mudança (inclusive 403)", async () => {
  const doServidor = new Response("negado", { status: 403 });
  const h = carregar(() => Promise.resolve(doServidor));
  const r = await disparar(h, "navigate");
  assert.equal(r, doServidor);
});

test("pedidos que não são abertura de página não passam pelo SW", async () => {
  const h = carregar(() => { throw new Error("não deveria buscar"); });
  for (const mode of ["cors", "same-origin", "no-cors"]) {
    assert.equal(await disparar(h, mode), undefined);
  }
});

test("a página fixa não carrega nada de fora", () => {
  assert.doesNotMatch(CODIGO, /<script[^>]+src=|<link[^>]+href=|@import|url\(/);
});

// Carrega o sw.js e devolve todos os handlers, com showNotification/openWindow gravados.
function carregarTudo(janelas = []) {
  const handlers = {};
  const notificacoes = [];
  const abertas = [];
  const self = {
    addEventListener: (nome, fn) => { handlers[nome] = fn; },
    skipWaiting() {},
    clients: {
      claim() {},
      matchAll: async () => janelas,
      openWindow: async (url) => { abertas.push(url); },
    },
    registration: {
      showNotification: async (titulo, opcoes) => { notificacoes.push({ titulo, opcoes }); },
    },
  };
  vm.runInNewContext(CODIGO, { self, fetch: () => Promise.reject(new Error("sem rede")), Response, JSON });
  return { handlers, notificacoes, abertas };
}

async function empurrar(handlers, texto) {
  let espera;
  handlers.push({
    data: texto === undefined ? null : { text: () => texto },
    waitUntil: (p) => { espera = p; },
  });
  await espera;
}

test("push em JSON: usa título, corpo e guarda o tipo", async () => {
  const { handlers, notificacoes } = carregarTudo();
  await empurrar(handlers, JSON.stringify({ tipo: "lembrete", titulo: "Lembrete", corpo: "Hoje: X" }));
  assert.equal(notificacoes.length, 1);
  assert.equal(notificacoes[0].titulo, "Lembrete");
  assert.equal(notificacoes[0].opcoes.body, "Hoje: X");
  assert.deepEqual({ ...notificacoes[0].opcoes.data }, { tipo: "lembrete" });
  assert.equal(notificacoes[0].opcoes.icon, "/static/icone-192.png");
});

test("push com texto cru (inscrição antiga): título Alertas e o texto como corpo", async () => {
  const { handlers, notificacoes } = carregarTudo();
  await empurrar(handlers, "Novo alerta no servidor");
  assert.equal(notificacoes[0].titulo, "Alertas");
  assert.equal(notificacoes[0].opcoes.body, "Novo alerta no servidor");
});

test("push em JSON sem os campos esperados cai no texto cru", async () => {
  const { handlers, notificacoes } = carregarTudo();
  await empurrar(handlers, "42");
  assert.equal(notificacoes[0].titulo, "Alertas");
  assert.equal(notificacoes[0].opcoes.body, "42");
});

async function tocar(handlers, data) {
  let espera;
  handlers.notificationclick({
    notification: { data, close() {} },
    waitUntil: (p) => { espera = p; },
  });
  await espera;
}

test("tocar num lembrete abre a aba de lembretes; os outros abrem a raiz", async () => {
  const { handlers, abertas } = carregarTudo();
  await tocar(handlers, { tipo: "lembrete" });
  await tocar(handlers, { tipo: "servidor" });
  await tocar(handlers, null);
  assert.deepEqual(abertas, ["/#lembretes", "/", "/"]);
});

test("com o app já aberto: foca a janela e leva para a aba certa (lembretes ou servidor)", async () => {
  const visitas = [];
  const janela = {
    focus: async () => janela,
    navigate: async (url) => { visitas.push(url); return janela; },
  };
  const { handlers, abertas } = carregarTudo([janela]);
  await tocar(handlers, { tipo: "lembrete" });
  await tocar(handlers, { tipo: "servidor" });
  assert.deepEqual(visitas, ["/#lembretes", "/#servidor"]);
  assert.deepEqual(abertas, []);
});

test("janela sem navigate ou com navigate recusado: só foca, sem erro", async () => {
  const semNavegar = { focus: async () => semNavegar };
  const recusa = { focus: async () => recusa, navigate: async () => { throw new Error("recusado"); } };
  for (const janela of [semNavegar, recusa]) {
    const { handlers, abertas } = carregarTudo([janela]);
    await tocar(handlers, { tipo: "servidor" });
    await tocar(handlers, { tipo: "lembrete" });
    assert.deepEqual(abertas, []);
  }
});
