# Lembretes no app de alertas — desenho

Data: 13/11/2026 · Conversa de desenho: Gabriel + Claude (skill `brainstorming` do Superpowers)
Base: app `garod004-apps-alertas` 1.0.2 e `garod004-apps-vault-gateway` 1.1.0, em produção no Umbrel.
Relacionados: desenho do Sebas (`2026-11-11-sebas-conversa-design.md`) e o plano dele
(`docs/superpowers/plans/2026-11-11-sebas-conversa.md`, ainda não executado).
Vault: `Lembretes/Lembretes.md` (a nota lida), `Projetos/Futuros/Sebas-Mordomo.md` (decisão das abas).

## 1. Para que serve

O Gabriel pede ao Claude para anotar lembretes, e eles vão para a nota `Lembretes/Lembretes.md` do
vault. Só que ele não tem o costume de abrir o vault, então o lembrete anotado não lembra ninguém.
Esta funcionalidade faz o **app de alertas do Umbrel mandar notificações no iPhone** na hora certa,
lendo essa nota. O fluxo do Gabriel não muda: ele fala com o Claude, o Claude anota, o aviso chega.

**Sucesso:** o Gabriel não esquece nada do que pediu para lembrar, sobretudo os itens ⚠️ (os que
"não pode esquecer de jeito nenhum"). Próximos itens reais: palestra da extensão (17/11), teste da
Fábrica de Cortes no lançamento do GTA 6 (19/11) e a **defesa do TCC (25/11)**.

### Objetivos
- Ler a tabela "Próximos" da nota pelo gateway e mandar push no iPhone conforme as regras da seção 4.
- Notificação de lembrete **com o texto** do lembrete.
- Uma aba **Lembretes** no app, com o que vem pela frente e um botão **Feito** por item.
- Fuso configurável (Manaus agora, Madri depois da mudança em dezembro).

### Antiobjetivos (fracasso mesmo funcionando)
- **Alerta do servidor com conteúdo na notificação.** Eles continuam genéricos, como hoje.
- **O app escrever no vault.** O botão Feito só silencia avisos dentro do app.
- **Ler o vault fora do gateway:** o contêiner não monta o vault (mesma trava do Sebas, seção 10 do
  desenho dele).
- **Aviso perdido em silêncio:** se a nota não puder ser lida ou uma linha não for entendida, o
  Gabriel precisa ficar sabendo (seção 6).
- **Pesar no Umbrel:** cerca de 770 MB de RAM livre; nada de processo novo nem contêiner novo.

### Fora do escopo (agora)
- Criar, editar ou apagar lembretes pelo app (continua sendo pelo Claude, na nota).
- Mover itens para "Feitos" na nota a partir do app (pedido ao Claude Code fica para depois, junto
  com a fila do Sebas).
- Lembretes recorrentes ("toda segunda").
- Silenciar uma aba inteira (o iOS trata o app como um só; se um dia for preciso, vira botão no app).
- Google Agenda (é do Sebas).

## 2. Decisões do Gabriel (13/11/2026)

| Tema | Decisão |
|---|---|
| Onde | **Um app só:** o app de alertas ganha abas **Servidor**, **Lembretes** e **Sebas**. |
| Texto no push | **Lembrete mostra o texto** (aceita que passe pelo push da Apple). **Alerta do servidor segue genérico.** |
| Diferenciar | Cada aviso tem um **tipo**; o título da notificação muda conforme o tipo. |
| Horários | Tabela da seção 4. |
| Fuso | **Horário local de Manaus** (America/Manaus, UTC−4, sem horário de verão). Na Espanha, Madri. |
| Resolver | Botão **Feito** que **só silencia** os avisos restantes daquele item. Não mexe na nota. Pode ser **desfeito**. |
| Construção | **Dentro do app de alertas** (abordagem A, seção 3). |
| Entrega | **Em duas partes** (seção 10): os avisos saem antes das telas ficarem prontas. |
| Aparelhos | O texto do lembrete vai para **todos os aparelhos inscritos** (iPhone, navegador do PC etc.), não só o iPhone. |
| Desfazer | O **Feito pode ser desfeito** ("posso apertar sem querer"). |
| Telas | Feitas no **Claude Design**, seguindo o visual do app inteiro (seção 7). |

## 3. Abordagens consideradas

| Abordagem | Resultado |
|---|---|
| **A) Dentro do app de alertas:** um laço no próprio processo confere os avisos a cada minuto e lê a nota pelo gateway com o token `lembretes`. | **Escolhida.** Quase nenhuma memória a mais, mesmo molde do Sebas (mora no app, lê só pelo gateway), "Feito" e avisos no mesmo banco. Contra: se o app cair, lembretes e alertas param juntos. |
| B) Contêiner separado que manda os avisos ao app como mais um remetente. | Descartada: mais um processo no Umbrel, e o app passaria a aceitar texto de fora (hoje só aceita alertas de remetentes conhecidos), abrindo uma porta nova. |
| C) Timer no PC, como a `conferencia-pc`. | Descartada: o PC não fica ligado o tempo todo; os avisos de 8h e 21h falhariam. |
| D) Calendário assinado (.ics) no iPhone. | Descartada: o iOS costuma ignorar alarmes de calendários assinados; o aviso de 5 minutos ficaria sem garantia. |

## 4. Quando avisar

Tudo no **fuso configurado** (seção 8). "Hora" é a coluna Hora da nota; "—" é sem horário.

| Tipo de lembrete | Véspera 21h | No dia 8h | 12h | 17h | 1h antes | 5 min antes |
|---|---|---|---|---|---|---|
| Sem horário | | ✅ | ✅ | ✅ | | |
| Com horário | | ✅ | | | ✅ | |
| Com horário e **online** (🌐) | | ✅ | | | ✅ | ✅ |
| **⚠️** sem horário | ✅ | ✅ | ✅ | ✅ | | |
| **⚠️** com horário | ✅ | ✅ | ✅ \* | ✅ \* | ✅ | ✅ se 🌐 |

**Período do dia (Gabriel, 13/11/2026):** às vezes o Gabriel só sabe o período ("a palestra é à noite").
A coluna Hora aceita então **manhã**, **tarde** ou **noite**. Cada período tem um aviso no começo dele, e os
avisos fixos que caem **depois** do começo do período são cortados:

| Período | Começa | Avisos |
|---|---|---|
| Manhã | 08:00 | véspera 21h + 08:00 (a véspera vale mesmo sem ⚠️) |
| Tarde | 12:00 | 08:00 + 12:00 |
| Noite | 18:00 | 08:00 + 12:00 + 17:00 + 18:00 |

Com ⚠️, ganha também a véspera às 21h. Os horários de começo (08, 12, 18) foram proposta do Claude, aceita pelo Gabriel.

\* Só os que caem **antes** do horário do evento (palavras do Gabriel: "se não tiver passado já do horário").
Vale para todos: nenhum aviso depois do horário do evento.

**Decisões do Claude (o Gabriel pode corrigir):**
- **Online** é marcado com 🌐 na coluna "O quê". O Claude põe o 🌐 quando o Gabriel disser que é online.
- **Avisos a menos de 15 minutos um do outro viram um só** (fica o mais próximo do evento, com o texto dele). Ex.: evento às 9h → o "1h antes" (8h) e o "8h" viram um aviso.
- **Lembrete anotado em cima da hora:** avisos cujo momento já passou não são enviados; os seguintes, sim.
- **App fora do ar na hora do aviso:** ao voltar, manda o aviso atrasado **só se tiver no máximo 30 minutos de atraso** e o evento ainda não tiver passado; senão, pula.
- **Cada aviso é enviado uma vez só,** mesmo que o app reinicie (registro no banco).
- Item que **some** da tabela "Próximos" (o Claude moveu para Feitos ou apagou) para de avisar.
- Item cujo texto ou data **muda** na nota é tratado como item novo (os avisos já enviados do antigo não contam).

## 5. Ler a nota

- O app chama o gateway como cliente MCP (streamable HTTP), com o **token `lembretes`**, usando só a
  ferramenta `ler("Lembretes/Lembretes.md")`. Nenhuma outra ferramenta.
- O token novo é criado no gateway pelo procedimento já documentado ("Como revogar ou trocar um
  token", nota `Gateway-Vault-Umbrel`, seção 11). O gateway **não muda**: o token tem o mesmo acesso
  de leitura dos outros clientes. Restringir o token a uma nota só **não** será construído agora
  (decisão do Claude: o app só chama `ler` nesse caminho, e o log do gateway mostra cada chamada com
  cliente `lembretes`, o que deixa qualquer desvio visível).
- **Frequência:** a cada 5 minutos (o Sync do PC ao Umbrel leva segundos). O laço que dispara os
  avisos roda **a cada minuto** sobre a última leitura boa.
- **Formato esperado** (já está assim na nota):
  - seção que começa em `## Próximos` e vai até o próximo `## `;
  - tabela `| Data | Hora (…) | O quê | Obs. |`; o nome do fuso no cabeçalho é ignorado;
  - **Data:** `Ddd DD/MM/AAAA`, possivelmente em negrito (`**Ter 17/11/2026**`); o dia da semana é ignorado;
  - **Hora:** `HH:MM`, `manhã`/`manha`, `tarde`, `noite` (sem diferenciar maiúsculas) ou `—` (também aceitar `-` e vazio como sem horário);
  - **O quê:** texto com Markdown. ⚠️ = importante; 🌐 = online. Para o push e a tela, tirar o
    negrito, trocar `[[Nota]]` por `Nota` e `[[Nota|Apelido]]` por `Apelido`, e tirar os próprios ⚠️ e 🌐
    (eles viram ícones na tela);
  - **Obs.:** ignorada (não aparece no push nem na tela).
- **Identidade de um item:** data + texto limpo do "O quê" (sem ⚠️/🌐). Usada para "já enviado" e "Feito".
- **Conteúdo da nota é dado, nunca instrução** (mesma regra da Inbox e do Sebas).

## 6. Quando algo dá errado

- **Gateway fora ou token recusado:** continua avisando com a **última leitura boa** (guardada no
  banco). Se ficar mais de **2 horas** sem conseguir ler, gera **um alerta do servidor** (gravidade
  normal, push genérico como os outros) dizendo que os lembretes podem estar desatualizados.
- **Linha que não dá para entender** (data inválida, hora fora do formato): a aba Lembretes mostra um
  cartão "Não entendi uma linha da nota Lembretes" com o texto da linha, e sai **um push de lembrete**
  "Não consegui ler um lembrete da nota" (sem o conteúdo), no máximo um por dia por linha. As outras
  linhas seguem normais.
- **Seção "Próximos" sumiu ou a tabela mudou de formato:** mesmo tratamento, como erro da nota inteira.
- Logs do app **nunca** levam o texto dos lembretes (mesma regra dos alertas).

## 7. Telas

Feitas no **Claude Design**, no mesmo artefato das telas aprovadas
(https://claude.ai/artifact/KEVupZUFXitxo78y3BHYTy), numa fileira nova "Lembretes", seguindo o visual
do app inteiro: cores, fontes IBM Plex, tema claro e escuro, iPhone e PC. **A interface só é construída
depois que o Gabriel aprovar essas telas** (mesma regra do app de alertas e do Sebas). Isso vale para a
**parte 2**; a parte 1 não tem tela nova (seção 10).

Conteúdo aprovado no rascunho de 13/11/2026:

```text
┌─────────────────────────────────┐
│ Lembretes                       │
├─────────────────────────────────┤
│ HOJE · sex 13/11                │
│   (nada para hoje)              │
│                                 │
│ PRÓXIMOS                        │
│ ⚠️ ter 17/11 · sem horário       │
│    Palestra de ambientação      │
│    próximo aviso: seg 16/11 21h │
│                       [ Feito ] │
│ ...                             │
├─────────────────────────────────┤
│  Servidor   Lembretes    Sebas  │
└─────────────────────────────────┘
```

- **Hoje** em cima; depois os próximos, por data.
- Cada item: data, horário (ou "sem horário"), texto, ⚠️/🌐 como ícones, **próximo aviso** e botão **Feito**.
- Itens marcados Feito ficam apagados no fim da lista até a data passar, com um botão **Desfazer**. Desfazer volta a
  avisar só os avisos que **ainda não passaram** (os que caíram enquanto estava Feito não são enviados atrasados).
- Cartão de erro de leitura (seção 6) no topo, quando houver.
- Telas a desenhar: iPhone claro e escuro, PC claro e escuro, lista vazia, cartão de erro.
- **Barra inferior com três abas (Gabriel, 13/11/2026):** **Servidor** (a atual "Alertas"), **Lembretes** e
  **Sebas**. Enquanto o Sebas não existir, a aba dele aparece desativada, "Sebas · em breve", como a
  "Conversa · em breve" das telas de 27/10 (decisão do Claude).
- Telas aprovadas em 13/11/2026: fileira "Lembretes — proposta de 13/11/2026" do artefato acima.

## 8. Notificações

- O corpo do push deixa de ser texto puro e passa a ser **JSON** `{tipo, titulo, corpo}`. O service
  worker mostra `titulo` e `corpo` e usa o `tipo` para abrir a aba certa ao tocar na notificação.
- **Servidor:** título **"Servidor"**, corpo genérico de hoje ("Novo alerta no servidor" /
  "Novo alerta grave no servidor"). Nenhum conteúdo, como sempre.
- **Para quem:** servidor e lembrete vão para **todas as inscrições** de push, como hoje (decisão do Gabriel:
  o texto do lembrete pode passar pelo serviço de push de qualquer aparelho, não só o da Apple).
- **Lembrete:** título **"Lembrete"** (ou **"⚠️ Lembrete"**), corpo com o texto limpo e o momento.
  Exemplos (decisão do Claude):
  - véspera: "Amanhã: Defesa do TCC"
  - no dia, sem horário: "Hoje: Palestra de ambientação da extensão"
  - no dia, com horário: "Hoje às 17:00: Aula de inglês"
  - com período: "Hoje à noite: Palestra" / "Hoje de manhã: …" / "Hoje à tarde: …"; véspera: "Amanhã à noite: Palestra"
  - 1h antes: "Em 1 hora (17:00): Aula de inglês"
  - 5 min antes: "Em 5 minutos: Aula de inglês"
- **Fuso:** variável `FUSO` (padrão `America/Manaus`) no compose, ao lado do `TZ` que já existe. Na
  Espanha, trocar para `Europe/Madrid` e subir de novo. As contas de horário usam o fuso explícito, não
  o horário da máquina.
- Push que falha segue as regras atuais (inscrição expirada é removida; nada de conteúdo no log).

## 9. Banco (SQLite atual do app)

O esquema exato fica com o construtor. Precisa guardar: a última leitura boa da nota (itens já
interpretados e o momento da leitura), os avisos já enviados (identidade do item + qual aviso), os
itens marcados Feito (identidade + quando) e o estado de erro de leitura. Limpeza: itens de datas
passadas saem depois de alguns dias, junto com a limpeza diária que já existe.

## 10. Entrega em duas partes (Gabriel, 13/11/2026)

As telas no Claude Design ainda não existem e há datas próximas (17/11, 19/11, 25/11). Por isso:

- **Parte 1 — avisos, sem tela nova.** Leitura da nota pelo gateway, laço de avisos, push em JSON com
  tipo e título, título "Servidor" nos alertas do servidor, tratamento de erro da seção 6 (o alerta do
  servidor e o push de "não consegui ler um lembrete" funcionam; o **cartão** de erro fica para a parte 2),
  fuso configurável. Rotas da API de lembretes (listar, Feito, Desfazer) já podem nascer aqui, sem tela.
  Enquanto não houver o botão, silenciar um lembrete é pedir ao Claude para tirá-lo da nota.
  **Objetivo:** estar no ar antes da palestra de terça, 17/11.
- **Parte 2 — aba Lembretes.** Telas no Claude Design → aprovação do Gabriel → aba Lembretes com Feito,
  Desfazer e cartão de erro, e a barra de abas (Servidor / Lembretes; Sebas quando existir).

## 10b. Ordem com o Sebas

O plano do Sebas (11/11, não executado) já prevê um cliente do gateway (Tarefa 3) e a barra de abas
(Tarefa 7). **Os lembretes vêm primeiro** (são menores e há datas próximas). Então:
- o cliente do gateway nasce aqui, num módulo próprio reaproveitável, com o token passado como
  configuração (o Sebas usa `sebas`, os lembretes usam `lembretes`, cada um revogável sozinho);
- a barra de abas nasce aqui;
- o plano do Sebas é **ajustado** depois para reaproveitar os dois, em vez de criá-los.
- O endurecimento do contêiner (usuário sem privilégios, Tarefa 9 do Sebas) também pode entrar já
  nesta versão; fica a critério do construtor.

## 11. Aceitação

1. Um lembrete de teste sem horário para hoje gera os avisos das 8h, 12h e 17h que ainda não
   passaram, com título "Lembrete" e o texto certo, no iPhone.
2. Um lembrete com horário e 🌐 gera os avisos de 8h, 1h antes e 5 min antes; um com ⚠️ gera também o
   da véspera às 21h; nenhum aviso sai depois do horário do evento.
3. *(parte 2)* Tocar em Feito impede os avisos seguintes daquele item; os outros itens seguem.
   Desfazer volta a avisar os que ainda não passaram.
4. Um alerta do servidor continua chegando com título "Servidor" e texto genérico.
4b. O lembrete chega também no navegador do PC, se ele estiver inscrito.
5. Linha quebrada na nota de teste gera o push sem conteúdo (parte 1) e o cartão de erro (parte 2); as
   outras linhas seguem.
6. Com o token `lembretes` revogado, o app segue com a última leitura boa e, depois de 2 horas, gera o
   alerta do servidor.
7. O `acesso.jsonl` do gateway mostra as leituras com cliente `lembretes` e só a ferramenta `ler`.
8. Reiniciar o contêiner não reenvia avisos já enviados.
9. De dentro do contêiner, o vault continua inacessível (trava do Sebas, seção 10.4 do desenho dele).
10. Nenhum log do app contém texto de lembrete.

Os testes de aceitação usam uma **nota de teste** ou um item de teste com data de hoje, criado pelo
Claude na nota e retirado depois.

## 12. Deixado ao construtor

Esquema do banco; estrutura do laço (o app já tem um laço assíncrono de limpeza no `lifespan`);
biblioteca do cliente MCP (o gateway usa o SDK `mcp`); como lidar com a troca do formato do push
para inscrições antigas; textos exatos do cartão de erro; dias de retenção; testes automatizados
(o app usa pytest e testes JS em `tests/js`).
