import logging
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import anyio
import pytest

from alertas import banco
from alertas.gateway_cliente import ErroGateway
from alertas.lembretes import laco as laco_mod
from alertas.lembretes.laco import Laco
from alertas.lembretes.nota import interpretar

pytestmark = pytest.mark.anyio

FUSO = ZoneInfo("America/Manaus")
# Data no passado: a limpeza (agora − 7 dias) nunca alcança registros gravados com o relógio real.
DIA = date(2025, 11, 20)
LINHA = "| Qui 20/11/2025 | — | Comprar pão | |"
LINHA_B = "| Qui 20/11/2025 | — | Pagar conta | |"
RUIM = "| Qui 99/99/2025 | — | Linha quebrada | |"
ERRO_LINHA = {"tipo": "lembrete", "titulo": "Lembrete", "corpo": "Não consegui ler um lembrete da nota"}


def em(h, m=0, dia=DIA):
    return datetime.combine(dia, time(h, m), tzinfo=FUSO)


def nota(*linhas):
    return ("# Lembretes\n\n## Próximos\n\n| Data | Hora (Manaus) | O quê | Obs. |\n|---|---|---|---|\n"
            + "\n".join(linhas) + "\n\n## Feitos\n")


def lembrete(corpo, titulo="Lembrete"):
    return {"tipo": "lembrete", "titulo": titulo, "corpo": corpo}


class GwFalso:
    def __init__(self, texto):
        self.texto = texto
        self.falhar = False
        self.chamadas = []

    async def chamar(self, ferramenta, argumentos):
        self.chamadas.append((ferramenta, argumentos))
        if self.falhar:
            raise ErroGateway("Lembretes/Lembretes.md: arquivo não encontrado")
        return self.texto


class Ambiente:
    def __init__(self, caminho, texto):
        self.db = caminho / "alertas.db"
        self.gw = GwFalso(texto)
        self.sem_gateway = False
        self.enviados = []
        self.alertas = []

    def com_banco(self, fn, *args, **kw):
        con = banco.abrir(self.db)
        try:
            return fn(con, *args, **kw)
        finally:
            con.close()

    def laco(self):
        return Laco(com_banco=self.com_banco,
                    gateway=lambda: None if self.sem_gateway else self.gw,
                    fuso=FUSO,
                    enviar_lembrete=self.enviados.append,
                    alerta_servidor=lambda titulo, detalhes: self.alertas.append((titulo, detalhes)))


@pytest.fixture
def amb(tmp_path):
    return Ambiente(tmp_path, nota(LINHA))


# --- testes do brief ---

async def test_aviso_sai_na_hora_uma_vez(amb):
    l = amb.laco()
    await l.passo(em(7))
    assert amb.enviados == []
    await l.passo(em(8))
    assert amb.enviados == [lembrete("Hoje: Comprar pão")]
    await l.passo(em(8, 1))
    assert len(amb.enviados) == 1


async def test_item_novo_nao_recebe_aviso_ja_passado(amb):
    l = amb.laco()
    await l.passo(em(8, 10))
    assert amb.enviados == []
    await l.passo(em(12))
    assert amb.enviados == [lembrete("Hoje: Comprar pão")]


async def test_atraso_ate_30_min(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a = Ambiente(tmp_path / "a", nota(LINHA))
    la = a.laco()
    await la.passo(em(7))
    await la.passo(em(8, 25))
    assert a.enviados == [lembrete("Hoje: Comprar pão")]

    b = Ambiente(tmp_path / "b", nota(LINHA_B))
    lb = b.laco()
    await lb.passo(em(7))
    await lb.passo(em(8, 31))
    assert b.enviados == []


async def test_reinicio_nao_reenvia(amb):
    l = amb.laco()
    await l.passo(em(7))
    await l.passo(em(8))
    assert len(amb.enviados) == 1
    novo = amb.laco()
    await novo.passo(em(8, 5))
    assert len(amb.enviados) == 1


async def test_feito_silencia_e_desfazer_nao_manda_atrasado(amb):
    item_id = interpretar(nota(LINHA)).itens[0].id
    l = amb.laco()
    await l.passo(em(7))
    amb.com_banco(banco.marcar_feito, item_id, em(7, 30).timestamp())
    await l.passo(em(8))
    assert amb.enviados == []
    assert l.desfazer(item_id, em(8, 10)) is True
    await l.passo(em(8, 11))
    assert amb.enviados == []
    await l.passo(em(12))
    assert amb.enviados == [lembrete("Hoje: Comprar pão")]
    assert l.desfazer(item_id, em(12, 1)) is False  # já não estava feito


async def test_gateway_fora_usa_ultima_leitura_e_alerta_em_2h(amb):
    l = amb.laco()
    await l.passo(em(6))
    amb.gw.falhar = True
    await l.passo(em(8))
    assert amb.enviados == [lembrete("Hoje: Comprar pão")]
    assert amb.alertas == []
    await l.passo(em(8, 1))
    assert amb.alertas == [(
        "Lembretes desatualizados",
        "Faz mais de 2 horas que o app não consegue ler a nota Lembretes pelo gateway. "
        "Os avisos seguem com a última leitura boa.",
    )]
    await l.passo(em(9))
    await l.passo(em(12))
    assert len(amb.alertas) == 1
    assert len(amb.enviados) == 2  # o de 12h saiu com a leitura antiga
    # leitura boa encerra o episódio; uma nova falha longa gera outro alerta
    amb.gw.falhar = False
    await l.passo(em(12, 5))
    amb.gw.falhar = True
    await l.passo(em(14, 5))
    assert len(amb.alertas) == 1
    await l.passo(em(14, 6))
    assert len(amb.alertas) == 2


async def test_linha_ruim_um_push_por_dia(tmp_path):
    a = Ambiente(tmp_path, nota(RUIM))
    l = a.laco()
    await l.passo(em(8))
    await l.passo(em(8, 10))
    assert a.enviados == [ERRO_LINHA]
    await l.passo(em(8, dia=DIA + timedelta(days=1)))
    assert a.enviados == [ERRO_LINHA, ERRO_LINHA]


async def test_linha_ruim_nao_manda_push_de_madrugada(tmp_path):
    a = Ambiente(tmp_path, nota(RUIM))
    l = a.laco()
    await l.passo(em(0, 1))
    await l.passo(em(7, 59))
    assert a.enviados == []
    await l.passo(em(8))
    assert a.enviados == [ERRO_LINHA]
    await l.passo(em(15))
    assert a.enviados == [ERRO_LINHA]


async def test_item_que_some_para_de_avisar(amb):
    l = amb.laco()
    await l.passo(em(7))
    amb.gw.texto = nota()
    await l.passo(em(7, 55))
    await l.passo(em(8))
    assert amb.enviados == []


async def test_log_sem_texto(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    a = Ambiente(tmp_path, nota(LINHA, RUIM))
    l = a.laco()
    await l.passo(em(7))
    await l.passo(em(8))
    a.gw.falhar = True
    await l.passo(em(8, 10))
    await l.passo(em(10, 30))
    a.gw.falhar = False
    a.gw.texto = "Comprar pão sem tabela"
    await l.passo(em(10, 40))
    assert len(a.enviados) >= 2 and a.alertas
    assert caplog.records  # o laço registra algo (contagens, tipos de erro)
    for proibido in ("Comprar pão", "Linha quebrada", "99/99", "Lembretes.md", "não encontrado"):
        assert proibido not in caplog.text


async def test_atrasado_nao_sai_depois_do_evento(tmp_path):
    a = Ambiente(tmp_path, nota("| Qui 20/11/2025 | 09:00 | 🌐 Reunião | |"))
    l = a.laco()
    await l.passo(em(7))
    await l.passo(em(9, 10))  # o de 5 min (08:55) tem só 15 min de atraso, mas o evento já passou
    assert a.enviados == []


async def test_periodo_noite_atrasado_ainda_sai(tmp_path):
    a = Ambiente(tmp_path, nota("| Qui 20/11/2025 | noite | Palestra | |"))
    l = a.laco()
    await l.passo(em(7))
    a.enviados.clear()
    await l.passo(em(18, 10))
    assert a.enviados == [lembrete("Hoje à noite: Palestra")]


async def test_desfazer_com_agora_sem_fuso_usa_o_fuso(amb):
    item_id = interpretar(nota(LINHA)).itens[0].id
    l = amb.laco()
    await l.passo(em(7))
    amb.com_banco(banco.marcar_feito, item_id, em(7, 30).timestamp())
    assert l.desfazer(item_id, datetime.combine(DIA, time(8, 10))) is True
    await l.passo(em(8, 11))
    assert amb.enviados == []
    assert amb.com_banco(banco.ja_enviado, f"{item_id}:8h")


# --- extras ---

async def test_le_so_a_nota_com_a_ferramenta_ler_a_cada_5_min(amb):
    l = amb.laco()
    await l.passo(em(7))
    await l.passo(em(7, 4))
    assert amb.gw.chamadas == [("ler", {"caminho": "Lembretes/Lembretes.md"})]
    await l.passo(em(7, 5))
    assert len(amb.gw.chamadas) == 2


async def test_sem_gateway_configurado_nunca_alerta_e_loga_uma_vez(amb, caplog):
    amb.sem_gateway = True
    l = amb.laco()
    with caplog.at_level(logging.WARNING, logger="alertas.lembretes"):
        for h in range(24):
            for m in (0, 30):
                await l.passo(em(h, m))
    assert amb.alertas == []
    assert amb.enviados == []
    assert [r.getMessage() for r in caplog.records].count("lembretes: gateway não configurado") == 1


async def test_config_que_aparece_depois_le_normalmente(amb, caplog):
    amb.sem_gateway = True
    l = amb.laco()
    await l.passo(em(6))
    await l.passo(em(9))
    amb.sem_gateway = False
    await l.passo(em(9, 10))
    assert amb.gw.chamadas
    assert amb.alertas == []
    # gateway configurado que falha ainda alerta depois de 2 h
    amb.gw.falhar = True
    await l.passo(em(11, 11))
    await l.passo(em(11, 16))
    assert len(amb.alertas) == 1


async def test_aviso_de_config_ausente_repete_apos_config_sumir(amb, caplog):
    l = amb.laco()
    with caplog.at_level(logging.WARNING, logger="alertas.lembretes"):
        amb.sem_gateway = True
        await l.passo(em(6))
        amb.sem_gateway = False
        await l.passo(em(7))
        amb.sem_gateway = True
        await l.passo(em(8))
    assert [r.getMessage() for r in caplog.records].count("lembretes: gateway não configurado") == 2


async def test_nota_invalida_avisa_e_mantem_itens(amb):
    l = amb.laco()
    await l.passo(em(7))
    amb.gw.texto = "nota sem a seção"
    await l.passo(em(7, 5))
    assert amb.enviados == []  # madrugada: o aviso da linha espera as 08:00
    itens, erros, _ = amb.com_banco(banco.ultima_leitura)
    assert [i.texto for i in itens] == ["Comprar pão"] and erros == ["<nota inteira>"]
    await l.passo(em(8))
    assert amb.enviados == [ERRO_LINHA, lembrete("Hoje: Comprar pão")]
    assert amb.alertas == []  # o gateway respondeu: não é episódio de leitura


async def test_importante_usa_titulo_com_alerta(tmp_path):
    a = Ambiente(tmp_path, nota("| **Sex 21/11/2025** | — | ⚠️ Defesa do [[TCC]] | obs |"))
    l = a.laco()
    await l.passo(em(20))
    await l.passo(em(21))
    assert a.enviados == [lembrete("Amanhã: Defesa do TCC", titulo="⚠️ Lembrete")]


async def test_falhas_internas_nao_derrubam_o_passo(amb, caplog):
    def explode(_m):
        raise RuntimeError("Comprar pão")

    l = Laco(com_banco=amb.com_banco, gateway=lambda: amb.gw, fuso=FUSO,
             enviar_lembrete=explode, alerta_servidor=lambda t, d: None)
    await l.passo(em(7))
    await l.passo(em(8))  # o envio falha, mas o passo segue
    assert "Comprar pão" not in caplog.text
    assert amb.com_banco(banco.ja_enviado, f"{interpretar(nota(LINHA)).itens[0].id}:8h")


async def test_leitura_corrompida_no_banco_conta_como_sem_leitura(amb):
    amb.com_banco(lambda con: con.execute(
        "INSERT INTO lembretes_leitura (id, itens, erros, lido_em) VALUES (1, '{ruim', '[]', 0)"))
    amb.gw.falhar = True
    l = amb.laco()
    await l.passo(em(6))
    await l.passo(em(8, 1))
    assert amb.enviados == [] and len(amb.alertas) == 1


async def test_limpeza_diaria_mantem_itens_da_nota(amb):
    item_id = interpretar(nota(LINHA)).itens[0].id
    velho = em(7).timestamp() - 30 * 86400
    amb.com_banco(banco.registrar_enviado, f"{item_id}:8h", velho)
    amb.com_banco(banco.registrar_enviado, "sumiu:8h", velho)
    l = amb.laco()
    await l.passo(em(7))
    assert amb.com_banco(banco.ja_enviado, f"{item_id}:8h")
    assert not amb.com_banco(banco.ja_enviado, "sumiu:8h")


async def test_rodar_sobrevive_a_erro_num_tique(amb, monkeypatch):
    chamadas = []

    async def passo(agora):
        chamadas.append(agora)
        if len(chamadas) == 1:
            raise RuntimeError("tique ruim")

    monkeypatch.setattr(laco_mod, "INTERVALO", 0)
    l = amb.laco()
    monkeypatch.setattr(l, "passo", passo)
    async with anyio.create_task_group() as tg:
        tg.start_soon(l.rodar)
        with anyio.fail_after(2):
            while len(chamadas) < 3:
                await anyio.sleep(0.01)
        tg.cancel_scope.cancel()
    assert all(a.tzinfo is FUSO for a in chamadas)
