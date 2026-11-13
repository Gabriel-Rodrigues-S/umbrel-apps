"""Laço dos lembretes: lê a nota pelo gateway e manda os avisos na hora certa.

Nunca loga o texto dos lembretes, o conteúdo da nota nem mensagens do gateway (podem ter caminhos
do vault): só contagens e nomes de tipos de erro.
"""
import hashlib
import logging
from datetime import date, datetime, timedelta
from functools import partial
from typing import Callable
from zoneinfo import ZoneInfo

import anyio

from alertas import banco
from alertas.gateway_cliente import ErroGateway, Gateway
from alertas.lembretes.nota import Item, NotaInvalida, interpretar
from alertas.lembretes.regras import Aviso, avisos, fim_do_evento

log = logging.getLogger("alertas.lembretes")

CAMINHO = "Lembretes/Lembretes.md"
INTERVALO = 60  # s entre tiques
LEITURA_A_CADA = timedelta(seconds=300)
DESATUALIZADO = timedelta(hours=2)
ATRASO_MAXIMO = timedelta(minutes=30)
RETENCAO = timedelta(days=7)
ERRO_NOTA_INTEIRA = "<nota inteira>"
HORA_MINIMA_ERRO = 8  # h locais: antes disso o aviso de linha ilegível espera

TITULO_DESATUALIZADO = "Lembretes desatualizados"
DETALHES_DESATUALIZADO = ("Faz mais de 2 horas que o app não consegue ler a nota Lembretes pelo gateway. "
                          "Os avisos seguem com a última leitura boa.")
MENSAGEM_ERRO_LINHA = {"tipo": "lembrete", "titulo": "Lembrete",
                       "corpo": "Não consegui ler um lembrete da nota"}


def _leitura(con) -> tuple[list[Item], list[str]] | None:
    """Última leitura boa; linha corrompida no banco conta como nenhuma."""
    try:
        r = banco.ultima_leitura(con)
    except Exception as e:
        log.warning("lembretes: última leitura ilegível no banco (%s)", type(e).__name__)
        return None
    return None if r is None else (r[0], r[1])


def _chave_erro(dia: date, linha: str) -> str:
    return f"{dia.isoformat()}:{hashlib.sha256(linha.encode()).hexdigest()[:16]}"


class Laco:
    def __init__(self, *, com_banco, gateway: Callable[[], Gateway | None], fuso: ZoneInfo,
                 enviar_lembrete: Callable[[dict], None], alerta_servidor: Callable[[str, str], None]):
        self._com_banco = com_banco
        self._gateway = gateway
        self._fuso = fuso
        self._enviar_lembrete = enviar_lembrete
        self._alerta_servidor = alerta_servidor
        self._ultima_tentativa: datetime | None = None
        # base do prazo de 2 h: última leitura boa deste processo, ou o primeiro tique
        self._base_desatualizado: datetime | None = None
        self._alertou_episodio = False
        self._avisou_sem_config = False
        self._ultima_limpeza: date | None = None

    async def _db(self, fn, *args, **kw):
        return await anyio.to_thread.run_sync(partial(self._com_banco, fn, *args, **kw))

    async def _chamar(self, fn, *args) -> bool:
        """Chama um callback de envio fora do event loop; falha vira log com o tipo só."""
        try:
            await anyio.to_thread.run_sync(partial(fn, *args))
            return True
        except Exception as e:
            log.warning("lembretes: envio falhou (%s)", type(e).__name__)
            return False

    async def passo(self, agora: datetime) -> None:
        """Um tique. Nunca levanta (menos cancelamento): cada etapa falha sozinha."""
        if self._base_desatualizado is None:
            self._base_desatualizado = agora
        for etapa in (self._ler_nota, self._alertar_desatualizado, self._avisar_erros,
                      self._avisar, self._limpar):
            try:
                await etapa(agora)
            except Exception as e:
                log.warning("lembretes: etapa %s falhou (%s)", etapa.__name__.lstrip("_"),
                            type(e).__name__)

    async def rodar(self) -> None:
        while True:
            try:
                await self.passo(datetime.now(self._fuso))
            except Exception as e:
                log.warning("lembretes: tique falhou (%s)", type(e).__name__)
            await anyio.sleep(INTERVALO)

    def desfazer(self, item_id: str, agora: datetime) -> bool:
        """Desfaz o Feito; os avisos que já passaram ficam como enviados (não saem atrasados).

        Tudo numa transação só. `agora` sem fuso é tomado como hora local do fuso do app."""
        if agora.tzinfo is None:
            agora = agora.replace(tzinfo=self._fuso)
        return self._com_banco(self._desfazer, item_id, agora)

    def _desfazer(self, con, item_id: str, agora: datetime) -> bool:
        con.execute("BEGIN IMMEDIATE")
        try:
            if not banco.desfazer_feito(con, item_id):
                con.execute("ROLLBACK")
                return False
            leitura = _leitura(con)
            for item in leitura[0] if leitura else []:
                if item.id != item_id:
                    continue
                for a in avisos(item, self._fuso):
                    if a.momento <= agora:
                        banco.registrar_enviado(con, a.chave, agora.timestamp())
            con.execute("COMMIT")
            return True
        except BaseException:
            con.execute("ROLLBACK")
            raise

    # --- etapas ---

    async def _ler_nota(self, agora: datetime) -> None:
        if self._ultima_tentativa is not None and agora - self._ultima_tentativa < LEITURA_A_CADA:
            return
        self._ultima_tentativa = agora
        gw = self._gateway()
        if gw is None:
            # ainda não configurado não é "gateway fora": não corre o prazo das 2 h
            self._base_desatualizado = agora
            if not self._avisou_sem_config:
                self._avisou_sem_config = True
                log.warning("lembretes: gateway não configurado")
            return
        self._avisou_sem_config = False
        try:
            md = await gw.chamar("ler", {"caminho": CAMINHO})
        except ErroGateway:
            log.warning("lembretes: leitura da nota falhou (ErroGateway)")
            return
        self._base_desatualizado = agora
        self._alertou_episodio = False
        try:
            leitura = interpretar(md)
        except NotaInvalida:
            anterior = await self._db(_leitura)
            itens = anterior[0] if anterior else []
            await self._db(banco.salvar_leitura, itens, [ERRO_NOTA_INTEIRA], agora.timestamp())
            log.warning("lembretes: nota fora do formato; mantidos %d itens da leitura anterior", len(itens))
            return
        await self._db(self._guardar, leitura.itens, leitura.erros, agora.timestamp())
        log.info("lembretes: nota lida (%d itens, %d linhas com erro)", len(leitura.itens), len(leitura.erros))

    @staticmethod
    def _guardar(con, itens: list[Item], erros: list[str], quando: float) -> None:
        banco.salvar_leitura(con, itens, erros, quando)
        for item in itens:
            banco.marcar_visto(con, item.id, quando)

    async def _alertar_desatualizado(self, agora: datetime) -> None:
        if self._alertou_episodio or agora - self._base_desatualizado <= DESATUALIZADO:
            return
        self._alertou_episodio = True
        log.warning("lembretes: mais de 2 h sem leitura boa da nota")
        await self._chamar(self._alerta_servidor, TITULO_DESATUALIZADO, DETALHES_DESATUALIZADO)

    async def _avisar_erros(self, agora: datetime) -> None:
        leitura = await self._db(_leitura)
        if not leitura:
            return
        local = agora.astimezone(self._fuso)
        if local.hour < HORA_MINIMA_ERRO:
            return  # sem push de madrugada; sai a partir das 08:00
        hoje = local.date()
        for linha in leitura[1]:
            chave = _chave_erro(hoje, linha)
            if await self._db(banco.erro_ja_avisado, chave):
                continue
            await self._chamar(self._enviar_lembrete, dict(MENSAGEM_ERRO_LINHA))
            await self._db(banco.registrar_erro_avisado, chave)
            log.info("lembretes: aviso de linha ilegível enviado")

    def _pendentes(self, con, agora: datetime) -> list[Aviso]:
        leitura = _leitura(con)
        if not leitura:
            return []
        feitos = banco.feitos(con)
        saida = []
        for item in leitura[0]:
            if item.id in feitos:
                continue
            visto = banco.visto_em(con, item.id)
            if visto is None or agora >= fim_do_evento(item, self._fuso):
                continue  # atrasado só sai se o evento ainda não passou
            for a in avisos(item, self._fuso):
                if (a.momento <= agora <= a.momento + ATRASO_MAXIMO
                        and visto <= a.momento.timestamp()
                        and not banco.ja_enviado(con, a.chave)):
                    saida.append(a)
        return saida

    async def _avisar(self, agora: datetime) -> None:
        pendentes = await self._db(self._pendentes, agora)
        for a in pendentes:
            await self._chamar(self._enviar_lembrete,
                               {"tipo": "lembrete", "titulo": a.titulo, "corpo": a.corpo})
            await self._db(banco.registrar_enviado, a.chave, agora.timestamp())
        if pendentes:
            log.info("lembretes: %d avisos enviados", len(pendentes))

    async def _limpar(self, agora: datetime) -> None:
        hoje = agora.astimezone(self._fuso).date()
        if self._ultima_limpeza == hoje:
            return
        self._ultima_limpeza = hoje
        leitura = await self._db(_leitura)
        manter = {i.id for i in leitura[0]} if leitura else set()
        n = await self._db(banco.limpar_lembretes, (agora - RETENCAO).timestamp(), manter)
        if n:
            log.info("lembretes: limpeza apagou %d registros antigos", n)
