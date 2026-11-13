# Lembretes no app de alertas — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** O app `alertas` lê a nota `Lembretes/Lembretes.md` pelo gateway e manda push com o texto do lembrete nos horários combinados; depois ganha a aba Lembretes com Feito/Desfazer.

**Architecture:** Um pacote novo `alertas/alertas/lembretes/` com três peças: `nota.py` (interpreta a tabela, puro), `regras.py` (calcula os avisos de um item, puro) e `laco.py` (lê a nota a cada 5 min, dispara avisos a cada minuto, guarda estado no SQLite). O cliente MCP do gateway nasce em `alertas/alertas/gateway_cliente.py`, genérico, para o Sebas reaproveitar. O push passa a levar JSON `{tipo, titulo, corpo}`. Tudo roda no mesmo processo uvicorn (laço assíncrono no `lifespan`, como a limpeza diária).

**Tech Stack:** Python 3.12, FastAPI, SQLite (WAL), `zoneinfo`, `mcp==1.30.0` (cliente streamable HTTP), pywebpush, JS puro no PWA, pytest + `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-13-lembretes-design.md` (ler junto).

**Entrega:** Parte 1 = Tarefas 1 a 8 (versão **1.1.0**, sem tela nova, meta: no ar antes de 17/11/2026). Parte 2 = Tarefas 9 a 11 (versão **1.2.0**), só depois das telas aprovadas. O plano do Sebas (`2026-11-11-sebas-conversa.md`) passa a usar o `gateway_cliente.py` daqui e a barra de abas da Tarefa 10, e a versão dele sobe para a seguinte à 1.2.0 — ajustar aquele plano antes de executá-lo.

Trabalhar num branch `lembretes` a partir de `main`.

## Global Constraints

- Fuso: variável de ambiente `FUSO`, padrão `America/Manaus`, lida com `zoneinfo.ZoneInfo`. Toda conta de horário usa esse fuso explícito, nunca o relógio local da máquina.
- Horários fixos (hora local): véspera **21:00**; no dia **08:00**, **12:00**, **17:00**; com horário: **60 min** antes; online: **5 min** antes.
- Períodos (coluna Hora = `manhã`/`tarde`/`noite`): começo **08:00** / **12:00** / **18:00**.
- Avisos a **menos de 15 min** um do outro viram um só (fica o mais perto do evento).
- Aviso atrasado (app fora do ar) só sai com atraso **≤ 30 min**, e só se o item já era conhecido no momento do aviso.
- Leitura da nota a cada **300 s**; laço de avisos a cada **60 s**; sem leitura boa por mais de **2 h** → um alerta do servidor por episódio.
- Caminho lido: `Lembretes/Lembretes.md`, só com a ferramenta `ler`. Token do gateway: cliente `lembretes`, em `data/config/lembretes.json` (modo 600): `{"gateway_url": "http://garod004-apps-vault-gateway_server_1:8440/mcp", "gateway_token": "<token>"}`.
- Push de servidor: título **`Servidor`**, corpo inalterado (`Novo alerta no servidor` / `Novo alerta grave no servidor`).
- Push de lembrete: título **`Lembrete`** ou **`⚠️ Lembrete`**; corpos exatos na Tarefa 2. Vai para **todas** as inscrições.
- Push de erro de leitura: título `Lembrete`, corpo exato `Não consegui ler um lembrete da nota`, no máximo 1 por dia por linha.
- **Nenhum texto de lembrete em log.** Logs só com contagens e tipos de erro.
- Conteúdo da nota é dado, nunca instrução. O app nunca escreve no vault. O contêiner não monta o vault.
- Toda rota nova passa pelo middleware de identidade do Tailscale que já existe.

## Review Focus

1. **Item anotado depois da hora de um aviso** (o Claude anota às 08:10 algo para hoje): o aviso das 08:00 não sai atrasado; o das 12:00 sai. → Tarefa 5, `test_item_novo_nao_recebe_aviso_ja_passado`.
2. **Contêiner reinicia no meio do dia:** nada reenviado. → Tarefa 5, `test_reinicio_nao_reenvia`.
3. **Apelido de wikilink dentro da tabela** (`[[TCC\|Defesa]]`, que é como o Obsidian escreve em tabela): as colunas não quebram e o texto vira `Defesa`. → Tarefa 1, `test_wikilink_com_apelido_escapado`.
4. **Evento perto da meia-noite** (00:30): o "1h antes" cai às 23:30 da véspera; 08:00/12:00/17:00 do dia não saem (depois do evento). → Tarefa 2, `test_evento_meia_noite_e_meia`.
5. **Fuso com horário de verão** (`Europe/Madrid`, dia 29/03/2026): o aviso das 08:00 sai às 08:00 locais. → Tarefa 2, `test_madri_horario_de_verao`.

---

## Parte 1 — avisos (1.1.0)

### Task 1: Interpretar a nota

**Files:**
- Create: `alertas/alertas/lembretes/__init__.py` (vazio), `alertas/alertas/lembretes/nota.py`
- Test: `alertas/tests/test_lembretes_nota.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Item: data: date; hora: time | None; periodo: Literal["manha","tarde","noite"] | None; texto: str; importante: bool; online: bool` (`hora` e `periodo` nunca os dois) com propriedade `id: str` = primeiros 16 hex de `sha256(f"{data.isoformat()}|{texto}")`.
  - `@dataclass(frozen=True) class Leitura: itens: list[Item]; erros: list[str]` (`erros` = linhas cruas que não deram para entender).
  - `class NotaInvalida(Exception)` — seção `## Próximos` ausente, ou sem tabela, ou cabeçalho sem 4 colunas.
  - `def interpretar(md: str) -> Leitura`
  - `def limpar(texto_md: str) -> str` — tira `**`, troca `[[X]]`→`X` e `[[X|Y]]`/`[[X\|Y]]`→`Y`, tira ⚠️ (`U+26A0`, com ou sem `U+FE0F`) e 🌐, junta espaços.

Regras: a seção vai de `## Próximos` até o próximo `## ` ou fim. A primeira linha da tabela é o cabeçalho e a segunda a separadora; são puladas. Dividir colunas por `|` **não escapado e fora de `[[…]]`**. Data: primeiro `DD/MM/AAAA` da coluna 1. Hora: `HH:MM` na coluna 2 (pode ter `**`); `manhã`/`manha`/`tarde`/`noite` (sem diferenciar maiúsculas) → `periodo`; `—`, `-` ou vazio = ambos `None`. `importante`/`online` = ⚠️/🌐 presentes na coluna 3. Coluna 4 ignorada. Linha com número errado de colunas, data inválida ou hora fora do formato vai para `erros`.

- [ ] **Step 1: Write the failing tests** (usar como base o conteúdo real da seção Próximos da nota de 13/11/2026):
  - `test_nota_real_tres_itens`: três itens; o de 25/11 tem `texto == "Defesa do TCC"`, `importante is True`, `hora is None`.
  - `test_hora_e_online`: linha `| **Qui 19/11/2026** | **17:00** | 🌐 **Aula de inglês** | x |` → `hora == time(17,0)`, `online is True`, `importante is False`, `texto == "Aula de inglês"`.
  - `test_wikilink_com_apelido_escapado`: `| Qua 25/11/2026 | — | ⚠️ [[TCC\|Defesa]] | [[A\|B]] |` → um item, `texto == "Defesa"`, `erros == []`.
  - `test_periodo`: `| Ter 17/11/2026 | Noite | ⚠️ Palestra | |` → `periodo == "noite"`, `hora is None`; `manhã` e `MANHA` → `"manha"`.
  - `test_linha_quebrada_vai_para_erros`: `| 31/02/2026 | — | X | |` e `| 20/11/2026 | 25h | Y | |` → dois erros, os outros itens seguem.
  - `test_secao_feitos_ignorada`: itens em `## Feitos / Passados` não entram.
  - `test_sem_secao_proximos_levanta`: `NotaInvalida`.
  - `test_id_muda_com_texto_e_data`: ids diferentes para texto ou data diferentes; iguais para a mesma linha com negrito diferente.
- [ ] **Step 2: Rodar** `cd alertas && pytest tests/test_lembretes_nota.py -v` → FAIL.
- [ ] **Step 3: Implementar** `interpretar` e `limpar` em `nota.py`.
- [ ] **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `git commit -m "alertas: interpreta a tabela da nota Lembretes"`

### Task 2: Regras dos avisos

**Files:**
- Create: `alertas/alertas/lembretes/regras.py`
- Test: `alertas/tests/test_lembretes_regras.py`

**Interfaces:**
- Consumes: `Item` (Tarefa 1).
- Produces:
  - `@dataclass(frozen=True) class Aviso: item_id: str; tipo: Literal["vespera","8h","12h","17h","periodo","1h","5min"]; momento: datetime  # com tzinfo; titulo: str; corpo: str` com propriedade `chave: str = f"{item_id}:{tipo}"`.
  - `def avisos(item: Item, fuso: ZoneInfo) -> list[Aviso]` — ordenados por `momento`.

Tabela (spec, seção 4): sem hora → 8h, 12h, 17h. Com hora → 8h, 1h (+ 5min se online). ⚠️ → véspera + 8h, 12h, 17h (+ 1h se tem hora; + 5min se tem hora e online). Período: manhã → véspera + 8h + periodo (08:00); tarde → 8h + 12h + periodo (12:00); noite → 8h + 12h + 17h + periodo (18:00); ⚠️ acrescenta a véspera; descartar avisos fixos com `momento >` começo do período. Com hora: descartar todo aviso com `momento >= evento`. Depois, fundir: percorrer em ordem e, se `momento` do próximo − `momento` do atual < 15 min, manter só o **mais perto do evento** (o de momento maior; empate = o que vem depois na ordem `vespera, 8h, 12h, 17h, periodo, 1h, 5min`).

Textos (`X` = `item.texto`; `HH:MM` = hora do evento):
- título: `⚠️ Lembrete` se `importante`, senão `Lembrete`
- véspera: `Amanhã: X` ou `Amanhã às HH:MM: X`
- 8h/12h/17h/periodo: `Hoje: X` ou `Hoje às HH:MM: X`; com período: `Hoje de manhã: X` / `Hoje à tarde: X` / `Hoje à noite: X`
- véspera com período: `Amanhã de manhã: X` / `Amanhã à tarde: X` / `Amanhã à noite: X`
- 1h: `Em 1 hora (HH:MM): X`
- 5min: `Em 5 minutos: X`

- [ ] **Step 1: Write the failing tests** (fuso Manaus salvo indicação):
  - `test_sem_hora`: tipos `["8h","12h","17h"]`, momentos 08:00/12:00/17:00 do dia, corpo `Hoje: Palestra`.
  - `test_com_hora_online`: evento 17:00 🌐 → `["8h","1h","5min"]` em 08:00, 16:00, 16:55; corpos `Hoje às 17:00: Aula`, `Em 1 hora (17:00): Aula`, `Em 5 minutos: Aula`.
  - `test_importante_sem_hora`: `["vespera","8h","12h","17h"]`, véspera às 21:00 do dia anterior, título `⚠️ Lembrete`, corpo `Amanhã: Defesa do TCC`.
  - `test_importante_com_hora_corta_depois_do_evento`: ⚠️ às 10:00 → `["vespera","8h","1h"]` (12h e 17h somem; 1h = 09:00).
  - `test_fusao_15_min`: evento 09:00 sem ⚠️ → 8h (08:00) e 1h (08:00) viram um aviso só, tipo `1h`.
  - `test_evento_meia_noite_e_meia`: ⚠️ 🌐 às 00:30 → `["vespera","1h","5min"]` em 21:00 e 23:30 da véspera e 00:25.
  - `test_periodo_noite_importante`: ⚠️ noite → `["vespera","8h","12h","17h","periodo"]` em 21:00 da véspera, 08:00, 12:00, 17:00, 18:00; corpos `Amanhã à noite: Palestra` e `Hoje à noite: Palestra`.
  - `test_periodo_manha_tem_vespera_sem_importante`: manhã sem ⚠️ → `["vespera","periodo"]` (o 8h se funde com o periodo às 08:00).
  - `test_periodo_tarde`: tarde → `["8h","periodo"]` (12h fundido no periodo).
  - `test_madri_horario_de_verao`: `Europe/Madrid`, item sem hora em 29/03/2026 → 8h tem `momento.hour == 8` e `utcoffset == 2h`.
- [ ] **Step 2: Rodar** → FAIL.
- [ ] **Step 3: Implementar** `avisos`.
- [ ] **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `git commit -m "alertas: regras de horário dos avisos de lembrete"`

### Task 3: Cliente do gateway

**Files:**
- Create: `alertas/alertas/gateway_cliente.py`
- Modify: `alertas/requirements.txt` (`mcp==1.30.0`, `httpx==0.28.1`)
- Test: `alertas/tests/test_gateway_cliente.py`

**Interfaces:**
- Produces:
  - `class ErroGateway(Exception)` — mensagem neutra, sem conteúdo.
  - `class Gateway: def __init__(self, url: str, token: str, *, permitidas: frozenset[str], timeout: float = 20.0)` com `async def chamar(self, ferramenta: str, argumentos: dict) -> str`: abre sessão MCP streamable HTTP com `Authorization: Bearer <token>`, chama a ferramenta, devolve o texto do primeiro `TextContent`. Ferramenta fora de `permitidas` → `ErroGateway("ferramenta não permitida")` **sem rede**. Resultado `isError` → `ErroGateway(texto do gateway)`. Rede, timeout ou 401 → `ErroGateway("gateway indisponível")`.
  - `def gateway_de_config(arquivo: Path, *, permitidas: frozenset[str]) -> Gateway | None` — `None` se o arquivo faltar ou não tiver `gateway_url` e `gateway_token` como strings.
- Uso aqui: `gateway_de_config(dados/"config"/"lembretes.json", permitidas=frozenset({"ler"}))`. O Sebas usará `sebas.json` e as quatro de leitura.

- [ ] **Step 1: Write the failing tests** com um servidor MCP de teste em processo (`FastMCP(stateless_http=True, json_response=True)`, as opções do gateway em `vault-gateway/vault_gateway/servidor.py`), servido por `uvicorn` numa porta livre em fixture, com `ler` falso e checagem do Bearer:
  - `test_ler_devolve_texto`
  - `test_token_errado_vira_erro_gateway`
  - `test_porta_fechada_vira_indisponivel`
  - `test_ferramenta_fora_da_lista_sem_rede` (`buscar` com `permitidas={"ler"}`: nenhum pedido chega ao servidor de teste)
  - `test_config_ausente_ou_ruim_none`
- [ ] **Step 2: Rodar** → FAIL.
- [ ] **Step 3: Implementar** com `mcp.client.streamable_http` + `ClientSession` (conferir na documentação do `mcp` 1.30.0 o nome exato da função cliente).
- [ ] **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `git commit -m "alertas: cliente MCP do gateway com token e ferramentas por cliente"`

### Task 4: Banco dos lembretes

**Files:**
- Modify: `alertas/alertas/banco.py` (tabelas novas no mesmo `CREATE … IF NOT EXISTS` de `abrir`)
- Test: `alertas/tests/test_banco_lembretes.py`

**Interfaces:**
- Consumes: `Item` (Tarefa 1).
- Produces (todas recebem `con` primeiro, como o resto do `banco.py`; tempos em epoch `float`):
  - `salvar_leitura(con, itens: list[Item], erros: list[str], lido_em: float) -> None` e `ultima_leitura(con) -> tuple[list[Item], list[str], float] | None` (uma linha só; itens serializados em JSON).
  - `marcar_visto(con, item_id: str, quando: float) -> None` (só grava se ainda não existe) e `visto_em(con, item_id: str) -> float | None`.
  - `ja_enviado(con, chave: str) -> bool` e `registrar_enviado(con, chave: str, quando: float) -> None` (idempotente).
  - `marcar_feito(con, item_id: str, quando: float) -> None`, `desfazer_feito(con, item_id: str) -> bool`, `feitos(con) -> set[str]`.
  - `erro_ja_avisado(con, chave: str) -> bool` e `registrar_erro_avisado(con, chave: str) -> None` (chave = `sha256(linha)[:16] + ":" + data ISO local`).
  - `limpar_lembretes(con, antes_de: float) -> int` — apaga vistos, enviados, feitos e erros mais antigos que `antes_de`.
- [ ] **Step 1: Write the failing tests:** ida e volta da leitura com `date`/`time` preservados; `marcar_visto` não sobrescreve; `registrar_enviado` duas vezes não falha; feito/desfazer (`desfazer_feito` de item não marcado → `False`); limpeza apaga só o antigo.
- [ ] **Step 2: Rodar** → FAIL.
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar** `pytest tests/ -v` → PASS (inclusive os testes antigos do banco).
- [ ] **Step 5: Commit** `git commit -m "alertas: tabelas de estado dos lembretes"`

### Task 5: Push por tipo e laço dos lembretes

**Files:**
- Modify: `alertas/alertas/push.py`, `alertas/alertas/static/sw.js`
- Create: `alertas/alertas/lembretes/laco.py`
- Test: `alertas/tests/test_push.py` (ajustar), `alertas/tests/test_lembretes_laco.py`, `alertas/tests/js/sw.test.mjs` (acrescentar)

**Interfaces:**
- Consumes: Tarefas 1 a 4.
- Produces:
  - `push.mensagem_servidor(gravidade: str) -> dict | None` → `{"tipo": "servidor", "titulo": "Servidor", "corpo": texto(gravidade)}`, `None` para `info`. `push.texto` continua existindo.
  - `push.enviar_todos(con, mensagem: dict, chaves: dict, *, host, webpush=None) -> int` — envia `json.dumps(mensagem, ensure_ascii=False)`; resto do comportamento igual.
  - `class Laco` em `laco.py`:
    ```python
    def __init__(self, *, com_banco, gateway: Callable[[], Gateway | None], fuso: ZoneInfo,
                 enviar_lembrete: Callable[[dict], None], alerta_servidor: Callable[[str, str], None])
    async def passo(self, agora: datetime) -> None   # um tique; testes chamam direto
    async def rodar(self) -> None                     # while True: passo(now(fuso)); sleep(60)
    ```
    `alerta_servidor(titulo, detalhes)` grava um alerta `normal` de origem `lembretes` e manda o push de servidor.
- SW: o `push` tenta `JSON.parse`; se der certo usa `titulo`/`corpo` e guarda `tipo` em `data`; se falhar, título `Alertas` e o texto cru (inscrições antigas). `notificationclick` abre `/#lembretes` quando `tipo == "lembrete"`, senão `/`.

O que `passo(agora)` faz, em ordem:
1. Se passaram ≥ 300 s da última tentativa de leitura (ou nunca leu): `gateway()`; se `None` ou `ErroGateway` → conta como falha. Se ok → `interpretar`; `NotaInvalida` → trata como uma linha de erro `"<nota inteira>"` e **mantém** os itens da leitura anterior; senão `salvar_leitura` e `marcar_visto(item.id, agora)` para cada item.
2. Sem leitura boa há mais de 2 h (contando do início do processo se nunca leu) e ainda sem alerta neste episódio → `alerta_servidor("Lembretes desatualizados", "Faz mais de 2 horas que o app não consegue ler a nota Lembretes pelo gateway. Os avisos seguem com a última leitura boa.")`. O episódio termina na próxima leitura boa.
3. Para cada erro de linha ainda não avisado hoje → `enviar_lembrete({"tipo":"lembrete","titulo":"Lembrete","corpo":"Não consegui ler um lembrete da nota"})` e `registrar_erro_avisado`.
4. Para cada aviso de cada item da última leitura boa, fora de `feitos`: envia se `not ja_enviado(chave)` **e** `momento <= agora <= momento + 30 min` **e** `visto_em(item) <= momento`; depois `registrar_enviado`. Mensagem: `{"tipo":"lembrete","titulo": aviso.titulo,"corpo": aviso.corpo}`.
5. Uma vez por dia: `limpar_lembretes(antes_de=agora − 7 dias)`.

- [ ] **Step 1: Write the failing tests** (`passo` com `agora` controlado, gateway falso, `enviar_lembrete` que grava numa lista):
  - `test_aviso_sai_na_hora_uma_vez`: item sem hora visto às 07:00; passo 08:00 → 1 envio `Hoje: X`; passo 08:01 → nenhum novo.
  - `test_item_novo_nao_recebe_aviso_ja_passado`: item aparece às 08:10 → nada às 08:10; às 12:00 sai o `12h`.
  - `test_atraso_ate_30_min`: visto 07:00, primeiro passo às 08:25 → envia; outro item, primeiro passo às 08:31 → não envia.
  - `test_reinicio_nao_reenvia`: novo `Laco` sobre o mesmo banco depois de enviar → nada reenviado.
  - `test_feito_silencia_e_desfazer_nao_manda_atrasado`: feito às 07:30 → nada às 08:00; desfazer às 08:10 → o `8h` não sai; às 12:00 sai.
  - `test_gateway_fora_usa_ultima_leitura_e_alerta_em_2h`: leitura boa às 06:00, gateway falha depois → avisos seguem; `alerta_servidor` chamado uma vez depois de 08:00 e não de novo às 09:00.
  - `test_linha_ruim_um_push_por_dia`: o mesmo erro em dois passos no mesmo dia → 1 push; no dia seguinte → outro.
  - `test_item_que_some_para_de_avisar`.
  - `test_log_sem_texto` (`caplog` não contém o texto do item).
  - Em `test_push.py`: `mensagem_servidor("normal") == {"tipo":"servidor","titulo":"Servidor","corpo":"Novo alerta no servidor"}`; o `data` passado ao webpush é o JSON.
  - Em `sw.test.mjs`: JSON → `showNotification("Lembrete", {body: "Hoje: X", data: {tipo: "lembrete"}, ...})`; texto cru → título `Alertas`.
- [ ] **Step 2: Rodar** `pytest tests/ -v` e `node --test tests/js/` → FAIL.
- [ ] **Step 3: Implementar** `push.py`, `sw.js` e `laco.py`.
- [ ] **Step 4: Rodar** os dois → PASS.
- [ ] **Step 5: Commit** `git commit -m "alertas: laço dos lembretes e push com tipo e título"`

### Task 6: Rotas e ligação no app

**Files:**
- Modify: `alertas/alertas/main.py`
- Test: `alertas/tests/test_api_lembretes.py`

**Interfaces:**
- Consumes: `Laco`, `banco.*` dos lembretes, `regras.avisos`, `gateway_de_config`, `push.mensagem_servidor`.
- Produces:
  - `criar_app(..., enviar_push=None, enviar_lembrete=None, fuso: ZoneInfo | None = None, iniciar_laco: bool = True)`. `push_padrao(gravidade)` passa a mandar `mensagem_servidor(gravidade)`. O `lifespan` cria a tarefa `Laco(...).rodar()` ao lado da limpeza diária (testes passam `iniciar_laco=False`).
  - `GET /api/lembretes` → `{"itens": [{"id","data":"AAAA-MM-DD","hora":"HH:MM"|null,"periodo":"manha"|"tarde"|"noite"|null,"texto","importante","online","feito","proximo_aviso": ISO|null}], "erros": [linhas], "lido_em": ISO|null, "desatualizado": bool}`. Só itens com data ≥ hoje, ordenados por data e hora; `proximo_aviso` = o primeiro aviso futuro ainda não enviado (nulo se feito).
  - `POST /api/lembretes/{id}/feito` → 204; id desconhecido → 404.
  - `DELETE /api/lembretes/{id}/feito` (desfazer) → 204; ao desfazer, registrar como enviados os avisos daquele item com `momento <= agora` (spec: "não são enviados atrasados"); não marcado → 404.
- [ ] **Step 1: Write the failing tests** com `httpx.AsyncClient` + `asgi_lifespan` como nos testes atuais: sem identidade → 403 nas três rotas; listagem com um item feito (`feito: true`, `proximo_aviso: null`); feito/desfazer 204/404; desfazer depois das 08:00 não envia o `8h` no passo seguinte.
- [ ] **Step 2: Rodar** → FAIL.
- [ ] **Step 3: Implementar.** `FUSO` lido de `os.environ.get("FUSO", "America/Manaus")` no `app` do módulo.
- [ ] **Step 4: Rodar** `pytest tests/ -v` → PASS (todos).
- [ ] **Step 5: Commit** `git commit -m "alertas: rotas dos lembretes e laço no lifespan"`

### Task 7: Versão 1.1.0

**Files:**
- Modify: `garod004-apps-alertas/docker-compose.yml` (imagem `ghcr.io/gabriel-rodrigues-s/alertas:1.1.0`, `environment: FUSO: America/Manaus` ao lado do `TZ`), `garod004-apps-alertas/umbrel-app.yml` (`version: '1.1.0'`, notas de versão em português: "Avisos dos lembretes da nota Lembretes no iPhone; alertas do servidor com o título Servidor.")
- Test: `alertas/tests/test_isolamento.py` — `test_compose_nao_monta_vault` (único volume `${APP_DATA_DIR}/data:/app/data`, nenhuma menção a `vault-gateway` em volumes) e `test_compose_tem_fuso`.
- [ ] **Step 1: Write the failing tests.**
- [ ] **Step 2: Rodar** → FAIL.
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar** `pytest tests/ -v`, `node --test tests/js/` e `docker build -t alertas:teste alertas/` → PASS e build ok.
- [ ] **Step 5: Commit** `git commit -m "alertas 1.1.0: avisos de lembretes"`

### Task 8: Implantação e aceitação da parte 1 (com o Gabriel presente)

Sem código novo. O Gabriel digita a senha do `sudo`.

- [ ] **Step 1: Token `lembretes` no gateway:** `sudo docker exec garod004-apps-vault-gateway_server_1 python -m vault_gateway.tokens criar lembretes`. O token vai direto para `/home/umbrel/umbrel/app-data/garod004-apps-alertas/data/config/lembretes.json` (modo 600), sem passar pela conversa. O `inbox.json` não muda.
- [ ] **Step 2: Deploy** da 1.1.0 pelo método único do repositório (nota do vault `Umbrel` → "Deploy de nova versão").
- [ ] **Step 3: Aceitação** (registrar cada resultado na nota do vault `Sebas-Mordomo`, seção das abas, e na nota `Lembretes`):
  1. Item de teste sem hora para hoje na nota → os avisos de 12:00/17:00 que ainda não passaram chegam no iPhone com título `Lembrete`.
  2. Item de teste com hora e 🌐 daqui a ~70 min → chegam o "1h antes" e o "5 min antes"; nada depois do horário.
  3. Um alerta do servidor (ex.: rajada simulada) chega com título `Servidor` e texto genérico.
  4. Se o navegador do PC estiver inscrito, o lembrete chega lá também.
  5. Linha quebrada de teste → push `Não consegui ler um lembrete da nota`; os outros itens seguem.
  6. Token `lembretes` revogado → avisos seguem; depois de 2 h, alerta do servidor "Lembretes desatualizados". Criar o token de novo.
  7. `acesso.jsonl` do gateway mostra cliente `lembretes`, só `ler`, só `Lembretes/Lembretes.md`.
  8. `docker restart` do contêiner → nenhum aviso repetido.
  9. `sudo docker exec garod004-apps-alertas_server_1 ls /data/vault` → não existe.
  10. `sudo docker logs garod004-apps-alertas_server_1` não contém texto de lembrete.
- [ ] **Step 4:** O Claude tira os itens de teste da nota e marca na nota `Lembretes` que os avisos estão em uso.

---

## Parte 2 — aba Lembretes (1.2.0)

### Task 9: Telas no Claude Design (porta de aprovação)

Sem código. No artefato https://claude.ai/artifact/KEVupZUFXitxo78y3BHYTy, fileira nova "Lembretes", seguindo o visual do app inteiro: iPhone claro e escuro, PC claro e escuro, lista vazia, cartão de erro, item Feito com Desfazer, barra inferior **Servidor / Lembretes** (Sebas só quando existir). Conteúdo: spec, seção 7.

- [ ] **Step 1:** Fazer as telas.
- [ ] **Step 2:** **O Gabriel aprova.** Nada da Tarefa 10 começa antes disso.

### Task 10: Barra de abas e aba Lembretes

**Files:**
- Modify: `alertas/alertas/static/index.html`, `app.js`, `estilo.css`, `formato.js`
- Test: `alertas/tests/js/formato.test.mjs`, `alertas/tests/test_estatico.py`

**Interfaces:**
- Consumes: as rotas da Tarefa 6.
- Produces: `formato.js` exporta `rotuloProximoAviso(iso: string, agora: Date, fuso: string) -> string` (ex.: `seg 16/11 21h`, `hoje 16h55`) e `rotuloData(dataIso: string, hora: string|null) -> string` (ex.: `ter 17/11 · sem horário`, `qui 19/11 · 17:00`, `ter 17/11 · noite`). Barra de abas com três itens: `#servidor` (padrão), `#lembretes` e **Sebas desativado "Sebas · em breve"** (botão `disabled`, como o "Conversa · em breve" atual); a aba "Alertas" passa a se chamar **Servidor**. O plano do Sebas ativa o `#sebas` nessa mesma barra.
- [ ] **Step 1: Write the failing tests** para as duas funções de formato (inclusive virada de dia e `Europe/Madrid`) e, em `test_estatico.py`, que `index.html` tem as abas `Servidor` e `Lembretes`.
- [ ] **Step 2: Rodar** → FAIL.
- [ ] **Step 3: Implementar** seguindo as telas aprovadas: lista Hoje/Próximos, ícones ⚠️/🌐, próximo aviso, Feito (POST) e Desfazer (DELETE) com atualização otimista e volta em caso de erro, cartão de erro quando `erros` não está vazio, faixa de "desatualizado" quando `desatualizado`.
- [ ] **Step 4: Rodar** `node --test tests/js/` e `pytest tests/ -v` → PASS. Conferir no navegador (iPhone e PC, claro e escuro) contra as telas.
- [ ] **Step 5: Commit** `git commit -m "alertas: aba Lembretes e barra de abas"`

### Task 11: Versão 1.2.0, implantação e aceitação da parte 2

- [ ] **Step 1:** Imagem e manifesto `1.2.0` (notas: "Aba Lembretes com Feito e Desfazer; aba Alertas virou Servidor."), build ok, commit `alertas 1.2.0: aba Lembretes`.
- [ ] **Step 2:** Deploy (mesmo método).
- [ ] **Step 3: Aceitação com o Gabriel:** Feito num item de teste corta os avisos seguintes; Desfazer volta a avisar só os futuros; o cartão de erro aparece com uma linha quebrada; tocar numa notificação de lembrete abre a aba Lembretes; telas batem com o Claude Design.
- [ ] **Step 4:** Atualizar o vault (`Lembretes`, `Sebas-Mordomo`, histórico do `Gateway-Vault-Umbrel`) e ajustar o plano do Sebas (versão, reaproveitar `gateway_cliente.py` e a barra de abas).
