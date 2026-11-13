// Funções puras de formatação da interface (sem DOM, testáveis em Node).

const dois = (n) => String(n).padStart(2, "0");
const hhmm = (d) => `${dois(d.getHours())}:${dois(d.getMinutes())}`;
const inicioDoDia = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());

export const TITULO_RESUMO = "Resumo diário";

export const ROTULOS = { grave: "Grave", normal: "Normal", info: "Info" };

// Dia de "d" em relação a "agora": "hoje", "ontem" ou "DD/MM".
export function diaRelativo(d, agora) {
  const dias = Math.round((inicioDoDia(agora) - inicioDoDia(d)) / 86400000);
  if (dias === 0) return "hoje";
  if (dias === 1) return "ontem";
  return `${dois(d.getDate())}/${dois(d.getMonth() + 1)}`;
}

// "quando" da lista e do detalhe: há N min / hoje, HH:MM / ontem, HH:MM / DD/MM, HH:MM.
export function quando(iso, agora = new Date()) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const min = Math.floor((agora - d) / 60000);
  if (min >= 0 && min < 60) return min === 0 ? "agora" : `há ${min} min`;
  return `${diaRelativo(d, agora)}, ${hhmm(d)}`;
}

export function contar(alertas) {
  const naoLidos = alertas.filter((a) => !a.lido);
  return { naoLidos: naoLidos.length, graves: naoLidos.filter((a) => a.gravidade === "grave").length };
}

// Subtítulo do cabeçalho: "N não lidos · M grave(s)" ou "Tudo em dia".
export function subtitulo(alertas) {
  const { naoLidos, graves } = contar(alertas);
  if (naoLidos === 0) return "Tudo em dia";
  let t = naoLidos === 1 ? "1 não lido" : `${naoLidos} não lidos`;
  if (graves > 0) t += graves === 1 ? " · 1 grave" : ` · ${graves} graves`;
  return t;
}

// Número final de "detalhes" (resumo diário); null se não houver.
export function numeroDoResumo(detalhes) {
  const m = /(\d+)\s*\.?\s*$/.exec(String(detalhes ?? ""));
  return m ? Number.parseInt(m[1], 10) : null;
}

export function ehResumo(a) {
  return a.gravidade === "info" && a.titulo === TITULO_RESUMO && numeroDoResumo(a.detalhes) !== null;
}

// "Últimas 24 horas, até hoje às 08:00"
export function periodoResumo(iso, agora = new Date()) {
  const d = new Date(iso);
  return `Últimas 24 horas, até ${diaRelativo(d, agora)} às ${hhmm(d)}`;
}

// A frase explicativa só vale para tentativas negadas.
export function temExplicacao(a) {
  return a.titulo.startsWith("Tentativa negada");
}

// Texto da frase explicativa ("" quando não se aplica). Só a 1ª linha dos detalhes
// ("ferramenta: <nome>") decide: as outras linhas trazem texto escolhido pelo cliente.
export function explicacao(a) {
  if (!temExplicacao(a)) return "";
  const ferramenta = (a.detalhes ?? "").split("\n")[0];
  if (ferramenta === "ferramenta: criar_nota") {
    return "Um cliente com token válido tentou gravar uma nota fora do que é permitido. Nada foi gravado.";
  }
  return "Um cliente com token válido pediu algo fora do que pode ler. Nada foi entregue.";
}

// base64url -> Uint8Array (applicationServerKey do push)
export function base64urlParaBytes(texto) {
  const b64 = texto.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (texto.length % 4)) % 4);
  const bin = atob(b64);
  const saida = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) saida[i] = bin.charCodeAt(i);
  return saida;
}

// Cabeçalho e estado vazio conforme o resultado do carregamento.
// "Tudo em dia" / "Nenhum alerta" só valem depois de um carregamento que deu certo.
export function cabecalho({ tentou, falhou, alertas }) {
  if (falhou) return { subtitulo: "Não foi possível carregar", mostrarVazia: false };
  if (!tentou) return { subtitulo: "", mostrarVazia: false };
  return { subtitulo: subtitulo(alertas), mostrarVazia: alertas.length === 0 };
}

// ---------- Lembretes ----------
// Horários sempre lidos num fuso explícito (Intl com timeZone), nunca no relógio da máquina.

const DIAS_SEMANA = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
const PERIODOS = { manha: "manhã", tarde: "tarde", noite: "noite" };
const formatadores = new Map();

function partesNoFuso(d, fuso) {
  let f = formatadores.get(fuso);
  if (!f) {
    f = new Intl.DateTimeFormat("en-CA", {
      timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    });
    formatadores.set(fuso, f);
  }
  const p = Object.fromEntries(f.formatToParts(d).map((x) => [x.type, x.value]));
  return { data: `${p.year}-${p.month}-${p.day}`, h: Number(p.hour) % 24, min: Number(p.minute) };
}

function dataUtc(dataIso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dataIso ?? ""));
  return m ? new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))) : null;
}

function diaSeguinte(dataIso) {
  const d = dataUtc(dataIso);
  if (!d) return "";
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

// "AAAA-MM-DD" de hoje no fuso.
export function hojeNoFuso(agora, fuso) {
  return partesNoFuso(agora, fuso).data;
}

// "sex 13/11"
export function rotuloDia(dataIso) {
  const d = dataUtc(dataIso);
  if (!d) return "";
  return `${DIAS_SEMANA[d.getUTCDay()]} ${dois(d.getUTCDate())}/${dois(d.getUTCMonth() + 1)}`;
}

// "ter 17/11 · noite", "qui 19/11 · 17:00", "ter 17/11 · sem horário"; com hojeIso, o dia de hoje vira "hoje".
export function rotuloData(dataIso, hora, periodo = null, hojeIso = null) {
  const dia = dataIso === hojeIso ? "hoje" : rotuloDia(dataIso);
  if (!dia) return "";
  return `${dia} · ${hora || PERIODOS[periodo] || "sem horário"}`;
}

// "hoje 16h55", "hoje 16h", "amanhã 21h", "seg 16/11 21h" (no fuso dado).
export function rotuloProximoAviso(iso, agora, fuso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const p = partesNoFuso(d, fuso);
  const hoje = hojeNoFuso(agora, fuso);
  const dia = p.data === hoje ? "hoje" : p.data === diaSeguinte(hoje) ? "amanhã" : rotuloDia(p.data);
  return `${dia} ${p.h}h${p.min ? dois(p.min) : ""}`;
}

export function avisoDoItem(item, agora, fuso) {
  if (item.feito) return "Avisos silenciados";
  const r = item.proximo_aviso ? rotuloProximoAviso(item.proximo_aviso, agora, fuso) : "";
  return r ? `Próximo aviso: ${r}` : "Sem mais avisos";
}

// Hoje (inclui dia que já passou) e próximos; os feitos vão para o fim de cada seção.
export function secoesLembretes(itens, hojeIso) {
  const ordenar = (lista) => [...lista.filter((i) => !i.feito), ...lista.filter((i) => i.feito)];
  return {
    hoje: ordenar(itens.filter((i) => i.data <= hojeIso)),
    proximos: ordenar(itens.filter((i) => i.data > hojeIso)),
  };
}

// "4 pela frente · 3 importantes" (só os que não foram feitos) ou "Nada pela frente".
export function resumoLembretes(itens) {
  const pendentes = itens.filter((i) => !i.feito);
  if (pendentes.length === 0) return "Nada pela frente";
  const imp = pendentes.filter((i) => i.importante).length;
  let t = `${pendentes.length} pela frente`;
  if (imp > 0) t += imp === 1 ? " · 1 importante" : ` · ${imp} importantes`;
  return t;
}

// Hora da última leitura no fuso ("07:35"), com a data se não for de hoje ("12/11 22:05").
export function lidoAs(iso, agora, fuso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const p = partesNoFuso(d, fuso);
  const hora = `${dois(p.h)}:${dois(p.min)}`;
  if (p.data === hojeNoFuso(agora, fuso)) return hora;
  return `${p.data.slice(8, 10)}/${p.data.slice(5, 7)} ${hora}`;
}

// "às 07:35" se a leitura foi hoje, "em 12/11 22:05" se foi em outro dia (o chamador põe "lido"/"Lido" antes).
export function lidoQuando(iso, agora, fuso) {
  const t = lidoAs(iso, agora, fuso);
  if (!t) return "";
  return t.includes("/") ? `em ${t}` : `às ${t}`;
}

// Nome de fuso aceito pelo navegador; senão o padrão.
export function fusoOuPadrao(nome, padrao = "America/Manaus") {
  if (typeof nome !== "string" || !nome) return padrao;
  try {
    new Intl.DateTimeFormat("pt-BR", { timeZone: nome });
    return nome;
  } catch {
    return padrao;
  }
}

// Numera as requisições: só a última emitida ainda vale (resposta atrasada não pode sobrescrever a nova).
export function sequenciador() {
  let n = 0;
  return { nova: () => ++n, vigente: (i) => i === n };
}

export function textoDesatualizado(lidoEm, agora, fuso) {
  const quando = lidoAs(lidoEm, agora, fuso);
  if (!quando) return "Ainda sem ler a nota.";
  return `Sem ler a nota desde ${quando}. Os avisos seguem com a última leitura.`;
}

// Subtítulo do cabeçalho dos lembretes conforme o carregamento.
export function subtituloLembretes({ tentou, falhou, dados }, agora, fuso) {
  if (falhou) return "Não foi possível carregar";
  if (!tentou || !dados) return "";
  if (!dados.lido_em) return "Ainda sem ler a nota";
  if (dados.desatualizado) return `Lido ${lidoQuando(dados.lido_em, agora, fuso)} · desatualizado`;
  return resumoLembretes(dados.itens);
}

export function tituloErros(n) {
  return n === 1 ? "Não entendi uma linha da nota Lembretes" : `Não entendi ${n} linhas da nota Lembretes`;
}

export function textoErros(n) {
  return `Os outros lembretes seguem normais. Peça ao Claude para corrigir ${n === 1 ? "a linha" : "as linhas"}.`;
}
