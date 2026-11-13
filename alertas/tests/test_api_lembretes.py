import time
from datetime import date, datetime, time as hora_do_dia
from zoneinfo import ZoneInfo

import httpx
import pytest
from asgi_lifespan import LifespanManager

from alertas import banco
from alertas.lembretes.laco import Laco
from alertas.lembretes.nota import Item
from alertas.lembretes.regras import avisos
from alertas.main import criar_app

pytestmark = pytest.mark.anyio

IP_HOST = "10.21.0.1"
GABRIEL = "g@x"
FUSO = ZoneInfo("America/Manaus")
AGORA = datetime(2026, 11, 13, 7, 0, tzinfo=FUSO)

ONTEM = Item(data=date(2026, 11, 12), hora=None, periodo=None, texto="ja passou",
             importante=False, online=False)
HOJE = Item(data=date(2026, 11, 13), hora=hora_do_dia(14, 0), periodo=None, texto="dentista",
            importante=True, online=False)
DEPOIS = Item(data=date(2026, 11, 20), hora=None, periodo="tarde", texto="reuniao",
              importante=False, online=True)
DIA_TODO = Item(data=date(2026, 11, 13), hora=None, periodo=None, texto="aniversario",
                importante=False, online=False)


class Relogio:
    def __init__(self, agora):
        self.agora = agora

    def __call__(self):
        return self.agora


@pytest.fixture
def dados(tmp_path):
    d = tmp_path / "dados"
    (d / "config").mkdir(parents=True)
    return d


@pytest.fixture
def relogio():
    return Relogio(AGORA)


@pytest.fixture
def app(dados, relogio):
    return criar_app(dados, ip_host=IP_HOST, usuario_permitido=GABRIEL, enviar_push=lambda g: None,
                     enviar_lembrete=lambda m: None, fuso=FUSO, iniciar_laco=False, relogio=relogio)


def semear(dados, itens, erros=(), lido_em=None):
    con = banco.abrir(dados / "alertas.db")
    try:
        banco.salvar_leitura(con, itens, list(erros), (lido_em or AGORA).timestamp())
    finally:
        con.close()


@pytest.fixture
async def gabriel(app):
    async with LifespanManager(app) as m:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(m.app, client=(IP_HOST, 5)),
                                     base_url="http://alertas.teste",
                                     headers={"Tailscale-User-Login": GABRIEL}) as c:
            yield c


@pytest.fixture
async def estranho(app):
    async with LifespanManager(app) as m:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(m.app, client=("10.21.0.7", 5)),
                                     base_url="http://alertas.teste") as c:
            yield c


async def test_sem_identidade_403_nas_tres_rotas(estranho):
    assert (await estranho.get("/api/lembretes")).status_code == 403
    assert (await estranho.post("/api/lembretes/abc/feito")).status_code == 403
    assert (await estranho.delete("/api/lembretes/abc/feito")).status_code == 403


async def test_listagem_sem_leitura(gabriel):
    r = await gabriel.get("/api/lembretes")
    assert r.status_code == 200
    assert r.json() == {"itens": [], "erros": [], "lido_em": None, "desatualizado": True,
                    "fuso": "America/Manaus"}


async def test_listagem_filtra_ordena_e_formata(gabriel, dados):
    semear(dados, [DEPOIS, HOJE, ONTEM, DIA_TODO], erros=["| linha | ruim |"])
    j = (await gabriel.get("/api/lembretes")).json()
    assert [i["texto"] for i in j["itens"]] == ["aniversario", "dentista", "reuniao"]
    assert j["erros"] == ["| linha | ruim |"]
    assert j["desatualizado"] is False
    assert j["lido_em"] == AGORA.isoformat()
    assert j["fuso"] == "America/Manaus"
    dent = j["itens"][1]
    assert dent == {"id": HOJE.id, "data": "2026-11-13", "hora": "14:00", "periodo": None,
                    "texto": "dentista", "importante": True, "online": False, "feito": False,
                    "proximo_aviso": dent["proximo_aviso"]}
    prox = datetime.fromisoformat(dent["proximo_aviso"])
    futuros = [a.momento for a in avisos(HOJE, FUSO) if a.momento > AGORA]
    assert prox == min(futuros)
    assert j["itens"][2]["periodo"] == "tarde" and j["itens"][2]["hora"] is None


async def test_proximo_aviso_pula_enviados(gabriel, dados):
    semear(dados, [HOJE])
    futuros = sorted((a for a in avisos(HOJE, FUSO) if a.momento > AGORA), key=lambda a: a.momento)
    assert len(futuros) >= 2
    con = banco.abrir(dados / "alertas.db")
    banco.registrar_enviado(con, futuros[0].chave, time.time())
    con.close()
    item = (await gabriel.get("/api/lembretes")).json()["itens"][0]
    assert datetime.fromisoformat(item["proximo_aviso"]) == futuros[1].momento


async def test_item_feito_na_listagem(gabriel, dados):
    semear(dados, [HOJE])
    assert (await gabriel.post(f"/api/lembretes/{HOJE.id}/feito")).status_code == 204
    item = (await gabriel.get("/api/lembretes")).json()["itens"][0]
    assert item["feito"] is True and item["proximo_aviso"] is None


async def test_feito_id_desconhecido_404(gabriel, dados):
    semear(dados, [HOJE])
    assert (await gabriel.post("/api/lembretes/naoexiste/feito")).status_code == 404
    assert (await gabriel.delete("/api/lembretes/naoexiste/feito")).status_code == 404


async def test_desfazer_nao_marcado_404(gabriel, dados):
    semear(dados, [HOJE])
    assert (await gabriel.delete(f"/api/lembretes/{HOJE.id}/feito")).status_code == 404


async def test_desatualizado_depois_de_2h(gabriel, dados, relogio):
    semear(dados, [HOJE])
    relogio.agora = AGORA.replace(hour=9, minute=1)
    assert (await gabriel.get("/api/lembretes")).json()["desatualizado"] is True
    relogio.agora = AGORA.replace(hour=8, minute=59)
    assert (await gabriel.get("/api/lembretes")).json()["desatualizado"] is False


async def test_desfazer_depois_das_8h_nao_envia_o_8h(dados, relogio):
    enviados = []
    item = DIA_TODO
    semear(dados, [item])
    app = criar_app(dados, ip_host=IP_HOST, usuario_permitido=GABRIEL, enviar_push=lambda g: None,
                    enviar_lembrete=enviados.append, fuso=FUSO, iniciar_laco=False, relogio=relogio)
    relogio.agora = AGORA.replace(hour=8, minute=30)
    con = banco.abrir(dados / "alertas.db")
    banco.marcar_visto(con, item.id, AGORA.timestamp() - 86400)
    con.close()
    async with LifespanManager(app) as m:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(m.app, client=(IP_HOST, 5)),
                                     base_url="http://alertas.teste",
                                     headers={"Tailscale-User-Login": GABRIEL}) as c:
            assert (await c.post(f"/api/lembretes/{item.id}/feito")).status_code == 204
            assert (await c.delete(f"/api/lembretes/{item.id}/feito")).status_code == 204
    con = banco.abrir(dados / "alertas.db")
    try:
        assert banco.ja_enviado(con, f"{item.id}:8h")
        assert item.id not in banco.feitos(con)
        laco = Laco(com_banco=lambda fn, *a, **k: fn(con, *a, **k), gateway=lambda: None, fuso=FUSO,
                    enviar_lembrete=enviados.append, alerta_servidor=lambda t, d: None)
        await laco.passo(relogio.agora)
    finally:
        con.close()
    assert enviados == []


async def test_app_com_laco_liga_e_desliga_limpo(dados):
    app = criar_app(dados, ip_host=IP_HOST, usuario_permitido=GABRIEL, iniciar_laco=True)
    async with LifespanManager(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            r = await c.get("/saude")
            assert r.status_code == 200
