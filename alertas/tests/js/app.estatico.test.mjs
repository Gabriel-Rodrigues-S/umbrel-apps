// Confere o app.js sem executá-lo. Rodar: node --test tests/js/*.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const CODIGO = readFileSync(new URL("../../alertas/static/app.js", import.meta.url), "utf8");

test("função com parâmetro opcional não vai direto como ouvinte (o evento viraria o argumento)", () => {
  const comPadrao = [...CODIGO.matchAll(/function\s+(\w+)\s*\(\s*\w+\s*=[^)]*\)/g)].map((m) => m[1]);
  assert.ok(comPadrao.includes("carregarLembretes"), "a verificação deveria enxergar carregarLembretes");
  for (const nome of comPadrao) {
    assert.doesNotMatch(CODIGO, new RegExp(`addEventListener\\(\\s*["'][\\w-]+["']\\s*,\\s*${nome}\\s*[,)]`), `${nome} passado direto a addEventListener`);
    assert.doesNotMatch(CODIGO, new RegExp(`\\.onclick\\s*=\\s*${nome}\\s*;`), `${nome} atribuído direto a onclick`);
  }
});

test("dados da API nunca entram por innerHTML", () => {
  assert.doesNotMatch(CODIGO, /innerHTML|insertAdjacentHTML|outerHTML/);
});
