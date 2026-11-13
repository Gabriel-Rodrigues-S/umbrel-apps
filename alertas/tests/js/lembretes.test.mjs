// Testes da formatação da aba Lembretes (dados inventados). Rodar: node --test tests/js/*.mjs
// Todo horário é lido num fuso explícito: o resultado não depende do fuso da máquina.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  rotuloData, rotuloDia, rotuloProximoAviso, hojeNoFuso, secoesLembretes, resumoLembretes, subtituloLembretes,
  textoDesatualizado, lidoAs, lidoQuando, fusoOuPadrao, sequenciador, avisoDoItem, tituloErros, textoErros,
} from "../../alertas/static/formato.js";

const MANAUS = "America/Manaus";
const MADRID = "Europe/Madrid";
const AGORA = new Date("2026-11-13T12:00:00-04:00"); // sex 13/11 12:00 em Manaus
const lem = (id, data, extra = {}) => ({
  id, data, hora: null, periodo: null, texto: "t", importante: false, online: false, feito: false,
  proximo_aviso: null, ...extra,
});

test("rotuloDia: dia da semana e data", () => {
  assert.equal(rotuloDia("2026-11-13"), "sex 13/11");
  assert.equal(rotuloDia("2026-11-15"), "dom 15/11");
  assert.equal(rotuloDia("2026-11-21"), "sáb 21/11");
  assert.equal(rotuloDia("2027-01-04"), "seg 04/01");
});

test("rotuloData: horário, período ou sem horário", () => {
  assert.equal(rotuloData("2026-11-17", null, "noite"), "ter 17/11 · noite");
  assert.equal(rotuloData("2026-11-17", null, "manha"), "ter 17/11 · manhã");
  assert.equal(rotuloData("2026-11-17", null, "tarde"), "ter 17/11 · tarde");
  assert.equal(rotuloData("2026-11-19", "17:00"), "qui 19/11 · 17:00");
  assert.equal(rotuloData("2026-11-19", "17:00", null), "qui 19/11 · 17:00");
  assert.equal(rotuloData("2026-11-17", null), "ter 17/11 · sem horário");
  assert.equal(rotuloData("2026-11-17", null, null), "ter 17/11 · sem horário");
});

test("rotuloData: o dia de hoje vira 'hoje'", () => {
  assert.equal(rotuloData("2026-11-13", "17:00", null, "2026-11-13"), "hoje · 17:00");
  assert.equal(rotuloData("2026-11-13", null, null, "2026-11-13"), "hoje · sem horário");
  assert.equal(rotuloData("2026-11-14", null, "noite", "2026-11-13"), "sáb 14/11 · noite");
});

test("rotuloData: texto inválido não quebra", () => {
  assert.equal(rotuloData("lixo", null, null), "");
});

test("hojeNoFuso: a data depende do fuso, não da máquina", () => {
  const madrugadaUtc = new Date("2026-11-14T03:30:00Z"); // 23:30 de 13/11 em Manaus, 04:30 de 14/11 em Madri
  assert.equal(hojeNoFuso(madrugadaUtc, MANAUS), "2026-11-13");
  assert.equal(hojeNoFuso(madrugadaUtc, MADRID), "2026-11-14");
});

test("rotuloProximoAviso: hoje, amanhã e outro dia", () => {
  assert.equal(rotuloProximoAviso("2026-11-13T16:55:00-04:00", AGORA, MANAUS), "hoje 16h55");
  assert.equal(rotuloProximoAviso("2026-11-13T16:00:00-04:00", AGORA, MANAUS), "hoje 16h");
  assert.equal(rotuloProximoAviso("2026-11-14T21:00:00-04:00", AGORA, MANAUS), "amanhã 21h");
  assert.equal(rotuloProximoAviso("2026-11-16T21:00:00-04:00", AGORA, MANAUS), "seg 16/11 21h");
  assert.equal(rotuloProximoAviso("2026-11-16T08:05:00-04:00", AGORA, MANAUS), "seg 16/11 8h05");
});

test("rotuloProximoAviso: virada do dia no fuso", () => {
  const noite = new Date("2026-11-13T23:30:00-04:00");
  assert.equal(rotuloProximoAviso("2026-11-14T00:10:00-04:00", noite, MANAUS), "amanhã 0h10");
  // ISO em UTC: 03:50Z do dia 14 ainda é 23:50 do dia 13 em Manaus
  assert.equal(rotuloProximoAviso("2026-11-14T03:50:00Z", noite, MANAUS), "hoje 23h50");
});

test("rotuloProximoAviso: virada do mês e do ano", () => {
  const reveillon = new Date("2026-12-31T20:00:00-04:00");
  assert.equal(rotuloProximoAviso("2027-01-01T08:00:00-04:00", reveillon, MANAUS), "amanhã 8h");
  assert.equal(rotuloProximoAviso("2027-01-02T21:00:00-04:00", reveillon, MANAUS), "sáb 02/01 21h");
});

test("rotuloProximoAviso: Europe/Madrid", () => {
  const agora = new Date("2026-11-13T22:30:00Z"); // 23:30 em Madri, 18:30 em Manaus
  assert.equal(rotuloProximoAviso("2026-11-13T23:10:00Z", agora, MADRID), "amanhã 0h10");
  assert.equal(rotuloProximoAviso("2026-11-13T23:10:00Z", agora, MANAUS), "hoje 19h10");
  assert.equal(rotuloProximoAviso("2026-11-16T20:00:00Z", agora, MADRID), "seg 16/11 21h");
});

test("rotuloProximoAviso: texto inválido não quebra", () => {
  assert.equal(rotuloProximoAviso("lixo", AGORA, MANAUS), "");
});

test("avisoDoItem: próximo aviso, silenciado ou sem mais avisos", () => {
  assert.equal(avisoDoItem(lem("a", "2026-11-17", { proximo_aviso: "2026-11-16T21:00:00-04:00" }), AGORA, MANAUS),
    "Próximo aviso: seg 16/11 21h");
  assert.equal(avisoDoItem(lem("a", "2026-11-17", { feito: true, proximo_aviso: null }), AGORA, MANAUS), "Avisos silenciados");
  assert.equal(avisoDoItem(lem("a", "2026-11-13"), AGORA, MANAUS), "Sem mais avisos");
});

test("secoesLembretes: hoje e próximos, feitos no fim de cada seção", () => {
  const itens = [
    lem("1", "2026-11-13", { feito: true }),
    lem("2", "2026-11-13", { hora: "17:00" }),
    lem("3", "2026-11-17", { feito: true }),
    lem("4", "2026-11-19"),
    lem("5", "2026-11-25"),
  ];
  const s = secoesLembretes(itens, "2026-11-13");
  assert.deepEqual(s.hoje.map((i) => i.id), ["2", "1"]);
  assert.deepEqual(s.proximos.map((i) => i.id), ["4", "5", "3"]);
});

test("secoesLembretes: dia que já passou fica em hoje; lista vazia", () => {
  assert.deepEqual(secoesLembretes([lem("1", "2026-11-12")], "2026-11-13").hoje.map((i) => i.id), ["1"]);
  assert.deepEqual(secoesLembretes([], "2026-11-13"), { hoje: [], proximos: [] });
});

test("resumoLembretes: conta só os que faltam", () => {
  assert.equal(resumoLembretes([]), "Nada pela frente");
  assert.equal(resumoLembretes([lem("1", "2026-11-13", { feito: true })]), "Nada pela frente");
  assert.equal(resumoLembretes([lem("1", "2026-11-13")]), "1 pela frente");
  assert.equal(resumoLembretes([lem("1", "2026-11-13", { importante: true })]), "1 pela frente · 1 importante");
  const itens = [
    lem("1", "2026-11-13", { online: true }),
    lem("2", "2026-11-13", { feito: true, importante: true }),
    lem("3", "2026-11-17", { importante: true }),
    lem("4", "2026-11-19", { importante: true }),
    lem("5", "2026-11-25", { importante: true }),
  ];
  assert.equal(resumoLembretes(itens), "4 pela frente · 3 importantes");
});

test("lidoAs: hora no fuso; data quando não é hoje", () => {
  assert.equal(lidoAs("2026-11-13T07:35:00-04:00", AGORA, MANAUS), "07:35");
  assert.equal(lidoAs("2026-11-13T11:35:00Z", AGORA, MANAUS), "07:35");
  assert.equal(lidoAs("2026-11-12T22:05:00-04:00", AGORA, MANAUS), "12/11 22:05");
  assert.equal(lidoAs(null, AGORA, MANAUS), "");
});

test("textoDesatualizado", () => {
  assert.equal(textoDesatualizado("2026-11-13T07:35:00-04:00", AGORA, MANAUS),
    "Sem ler a nota desde 07:35. Os avisos seguem com a última leitura.");
  assert.equal(textoDesatualizado("2026-11-12T22:05:00-04:00", AGORA, MANAUS),
    "Sem ler a nota desde 12/11 22:05. Os avisos seguem com a última leitura.");
  assert.equal(textoDesatualizado(null, AGORA, MANAUS), "Ainda sem ler a nota.");
});

test("subtituloLembretes: estados do carregamento", () => {
  const ok = { itens: [lem("1", "2026-11-13", { importante: true })], erros: [], lido_em: "2026-11-13T11:55:00-04:00", desatualizado: false };
  assert.equal(subtituloLembretes({ tentou: false, falhou: false, dados: null }, AGORA, MANAUS), "");
  assert.equal(subtituloLembretes({ tentou: true, falhou: true, dados: ok }, AGORA, MANAUS), "Não foi possível carregar");
  assert.equal(subtituloLembretes({ tentou: true, falhou: false, dados: ok }, AGORA, MANAUS), "1 pela frente · 1 importante");
  const velho = { ...ok, lido_em: "2026-11-13T07:35:00-04:00", desatualizado: true };
  assert.equal(subtituloLembretes({ tentou: true, falhou: false, dados: velho }, AGORA, MANAUS), "Lido às 07:35 · desatualizado");
  const ontem = { ...ok, lido_em: "2026-11-12T22:05:00-04:00", desatualizado: true };
  assert.equal(subtituloLembretes({ tentou: true, falhou: false, dados: ontem }, AGORA, MANAUS), "Lido em 12/11 22:05 · desatualizado");
  const nunca = { itens: [], erros: [], lido_em: null, desatualizado: true };
  assert.equal(subtituloLembretes({ tentou: true, falhou: false, dados: nunca }, AGORA, MANAUS), "Ainda sem ler a nota");
});

test("cartão de erro: singular e plural", () => {
  assert.equal(tituloErros(1), "Não entendi uma linha da nota Lembretes");
  assert.equal(tituloErros(3), "Não entendi 3 linhas da nota Lembretes");
  assert.equal(textoErros(1), "Os outros lembretes seguem normais. Peça ao Claude para corrigir a linha.");
  assert.equal(textoErros(2), "Os outros lembretes seguem normais. Peça ao Claude para corrigir as linhas.");
});

test("lidoQuando: 'às' no mesmo dia, 'em dd/mm' em outro", () => {
  assert.equal(lidoQuando("2026-11-13T07:35:00-04:00", AGORA, MANAUS), "às 07:35");
  assert.equal(lidoQuando("2026-11-12T22:05:00-04:00", AGORA, MANAUS), "em 12/11 22:05");
  assert.equal(lidoQuando(null, AGORA, MANAUS), "");
});

test("fusoOuPadrao: usa o da API, cai no reserva se ausente ou inválido", () => {
  assert.equal(fusoOuPadrao("Europe/Madrid"), "Europe/Madrid");
  assert.equal(fusoOuPadrao(undefined), "America/Manaus");
  assert.equal(fusoOuPadrao(""), "America/Manaus");
  assert.equal(fusoOuPadrao("Nao/Existe"), "America/Manaus");
});

test("sequenciador: só o último pedido emitido continua vigente", () => {
  const seq = sequenciador();
  const a = seq.nova();
  const b = seq.nova();
  assert.equal(seq.vigente(a), false);
  assert.equal(seq.vigente(b), true);
});
