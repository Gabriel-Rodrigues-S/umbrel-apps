import json
import socket
import threading
import time

import pytest
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from alertas.gateway_cliente import ErroGateway, Gateway, gateway_de_config

TOKEN = "token-de-teste"
pytestmark = pytest.mark.anyio


def _porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _ServidorTeste:
    def __init__(self):
        self.pedidos = 0
        self.porta = _porta_livre()
        mcp = FastMCP("teste", stateless_http=True, json_response=True, log_level="WARNING",
                      transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

        @mcp.tool(name="ler", structured_output=False)
        async def ler(caminho: str) -> str:
            if caminho == "falta.md":
                raise ValueError("Não encontrado.")
            return f"conteúdo de {caminho}"

        interno = mcp.streamable_http_app()

        async def app(scope, receive, send):
            if scope["type"] == "http":
                self.pedidos += 1
                auth = dict(scope["headers"]).get(b"authorization", b"").decode()
                if auth != f"Bearer {TOKEN}":
                    await send({"type": "http.response.start", "status": 401,
                                "headers": [(b"content-type", b"application/json")]})
                    await send({"type": "http.response.body", "body": b'{"erro":"nao"}'})
                    return
            await interno(scope, receive, send)

        self.server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=self.porta, log_level="warning", lifespan="on"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.porta}/mcp"

    def iniciar(self):
        self.thread.start()
        limite = time.time() + 10
        while not self.server.started and time.time() < limite:
            time.sleep(0.02)
        assert self.server.started

    def parar(self):
        self.server.should_exit = True
        self.thread.join(10)


@pytest.fixture
def servidor():
    s = _ServidorTeste()
    s.iniciar()
    yield s
    s.parar()


async def test_ler_devolve_texto(servidor):
    g = Gateway(servidor.url, TOKEN, permitidas=frozenset({"ler"}))
    assert await g.chamar("ler", {"caminho": "a.md"}) == "conteúdo de a.md"


async def test_erro_da_ferramenta_vira_erro_gateway(servidor):
    g = Gateway(servidor.url, TOKEN, permitidas=frozenset({"ler"}))
    with pytest.raises(ErroGateway) as e:
        await g.chamar("ler", {"caminho": "falta.md"})
    assert "Não encontrado." in str(e.value)


async def test_token_errado_vira_erro_gateway(servidor):
    g = Gateway(servidor.url, "errado", permitidas=frozenset({"ler"}))
    with pytest.raises(ErroGateway, match="gateway indisponível") as e:
        await g.chamar("ler", {"caminho": "a.md"})
    assert "errado" not in str(e.value)


async def test_porta_fechada_vira_indisponivel():
    g = Gateway(f"http://127.0.0.1:{_porta_livre()}/mcp", TOKEN,
                permitidas=frozenset({"ler"}), timeout=5)
    with pytest.raises(ErroGateway, match="gateway indisponível"):
        await g.chamar("ler", {"caminho": "a.md"})


async def test_ferramenta_fora_da_lista_sem_rede(servidor):
    g = Gateway(servidor.url, TOKEN, permitidas=frozenset({"ler"}))
    with pytest.raises(ErroGateway, match="ferramenta não permitida"):
        await g.chamar("buscar", {"texto": "x"})
    assert servidor.pedidos == 0


def test_config_ausente_ou_ruim_none(tmp_path):
    p = tmp_path / "lembretes.json"
    perm = frozenset({"ler"})
    assert gateway_de_config(p, permitidas=perm) is None
    p.write_text("não é json")
    assert gateway_de_config(p, permitidas=perm) is None
    p.write_text(json.dumps({"gateway_url": "http://x/mcp"}))
    assert gateway_de_config(p, permitidas=perm) is None
    p.write_text(json.dumps({"gateway_url": "http://x/mcp", "gateway_token": 5}))
    assert gateway_de_config(p, permitidas=perm) is None
    p.write_text("[]")
    assert gateway_de_config(p, permitidas=perm) is None


def test_config_boa_devolve_gateway(tmp_path):
    p = tmp_path / "lembretes.json"
    p.write_text(json.dumps({"gateway_url": "http://x/mcp", "gateway_token": "t"}))
    assert isinstance(gateway_de_config(p, permitidas=frozenset({"ler"})), Gateway)
