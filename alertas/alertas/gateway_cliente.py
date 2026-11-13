"""Cliente MCP (streamable HTTP) do gateway do vault. Só leitura de texto; nunca loga conteúdo."""
import json
from pathlib import Path

import anyio
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

INDISPONIVEL = "gateway indisponível"


class ErroGateway(Exception):
    """Falha ao falar com o gateway. A mensagem é neutra: nunca leva token nem conteúdo."""


class Gateway:
    def __init__(self, url: str, token: str, *, permitidas: frozenset[str], timeout: float = 20.0):
        self._url = url
        self._token = token
        self._permitidas = frozenset(permitidas)
        self._timeout = timeout

    async def chamar(self, ferramenta: str, argumentos: dict) -> str:
        if ferramenta not in self._permitidas:
            raise ErroGateway("ferramenta não permitida")
        try:
            with anyio.fail_after(self._timeout):
                resultado = await self._chamar(ferramenta, argumentos)
        except BaseException as e:
            # ExceptionGroup de rede/401/timeout vira erro neutro; cancelamento passa direto
            if isinstance(e, (KeyboardInterrupt, SystemExit)) or _e_cancelamento(e):
                raise
            raise ErroGateway(INDISPONIVEL) from None
        textos = [c.text for c in resultado.content if isinstance(c, TextContent)]
        texto = textos[0] if textos else ""
        if resultado.isError:
            raise ErroGateway(texto or "erro do gateway")
        return texto

    async def _chamar(self, ferramenta: str, argumentos: dict):
        cabecalhos = {"Authorization": f"Bearer {self._token}"}
        async with httpx.AsyncClient(headers=cabecalhos, timeout=self._timeout,
                                     follow_redirects=False) as http:
            async with streamable_http_client(self._url, http_client=http) as (leitura, escrita, _):
                async with ClientSession(leitura, escrita) as sessao:
                    await sessao.initialize()
                    return await sessao.call_tool(ferramenta, argumentos)


def _e_cancelamento(e: BaseException) -> bool:
    return isinstance(e, anyio.get_cancelled_exc_class())


def gateway_de_config(arquivo: Path, *, permitidas: frozenset[str]) -> Gateway | None:
    try:
        dados = json.loads(Path(arquivo).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(dados, dict):
        return None
    url, token = dados.get("gateway_url"), dados.get("gateway_token")
    if not isinstance(url, str) or not isinstance(token, str) or not url or not token:
        return None
    return Gateway(url, token, permitidas=permitidas)
