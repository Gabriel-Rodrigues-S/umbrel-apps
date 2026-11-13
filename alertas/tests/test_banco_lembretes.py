import sqlite3
import time
from datetime import date, time as hora

from alertas import banco
from alertas.lembretes.nota import Item


def _item(texto="Dentista", **kw):
    base = dict(data=date(2026, 11, 20), hora=hora(14, 30), periodo=None,
                texto=texto, importante=False, online=False)
    base.update(kw)
    return Item(**base)


def test_sem_leitura(con):
    assert banco.ultima_leitura(con) is None


def test_leitura_ida_e_volta(con):
    itens = [
        _item(),
        _item("Reunião", hora=None, periodo="tarde", importante=True, online=True),
        _item("Dia todo", hora=None, periodo=None),
    ]
    banco.salvar_leitura(con, itens, ["linha ruim"], 1000.5)
    assert banco.ultima_leitura(con) == (itens, ["linha ruim"], 1000.5)


def test_leitura_sobrescreve_uma_linha_so(con):
    banco.salvar_leitura(con, [_item("A")], [], 1.0)
    banco.salvar_leitura(con, [_item("B")], ["x"], 2.0)
    assert banco.ultima_leitura(con) == ([_item("B")], ["x"], 2.0)
    assert con.execute("SELECT COUNT(*) FROM lembretes_leitura").fetchone()[0] == 1


def test_marcar_visto_nao_sobrescreve(con):
    assert banco.visto_em(con, "a") is None
    banco.marcar_visto(con, "a", 10.0)
    banco.marcar_visto(con, "a", 99.0)
    assert banco.visto_em(con, "a") == 10.0


def test_registrar_enviado_idempotente(con):
    assert not banco.ja_enviado(con, "abc:vespera")
    banco.registrar_enviado(con, "abc:vespera", 5.0)
    banco.registrar_enviado(con, "abc:vespera", 6.0)
    assert banco.ja_enviado(con, "abc:vespera")
    assert not banco.ja_enviado(con, "abc:dia")


def test_feito_e_desfazer(con):
    assert banco.feitos(con) == set()
    assert banco.desfazer_feito(con, "x") is False
    banco.marcar_feito(con, "x", 1.0)
    banco.marcar_feito(con, "x", 2.0)
    banco.marcar_feito(con, "y", 3.0)
    assert banco.feitos(con) == {"x", "y"}
    assert banco.desfazer_feito(con, "x") is True
    assert banco.feitos(con) == {"y"}
    assert banco.desfazer_feito(con, "x") is False


def test_erro_avisado(con):
    chave = "0123456789abcdef:2026-11-13"
    assert not banco.erro_ja_avisado(con, chave)
    banco.registrar_erro_avisado(con, chave)
    banco.registrar_erro_avisado(con, chave)
    assert banco.erro_ja_avisado(con, chave)


def test_limpar_apaga_so_o_antigo(con):
    agora = time.time()
    velho, novo = agora - 100 * 86400, agora
    banco.marcar_visto(con, "v_velho", velho)
    banco.marcar_visto(con, "v_novo", novo)
    banco.registrar_enviado(con, "e_velho:dia", velho)
    banco.registrar_enviado(con, "e_novo:dia", novo)
    banco.marcar_feito(con, "f_velho", velho)
    banco.marcar_feito(con, "f_novo", novo)
    con.execute("INSERT INTO lembretes_erros (chave, quando) VALUES ('e1', ?)", (velho,))
    banco.registrar_erro_avisado(con, "e2")
    apagados = banco.limpar_lembretes(con, agora - 30 * 86400, set())
    assert apagados == 4
    assert banco.visto_em(con, "v_velho") is None and banco.visto_em(con, "v_novo") == novo
    assert not banco.ja_enviado(con, "e_velho:dia") and banco.ja_enviado(con, "e_novo:dia")
    assert banco.feitos(con) == {"f_novo"}
    assert not banco.erro_ja_avisado(con, "e1") and banco.erro_ja_avisado(con, "e2")


def test_limpar_mantem_ids_ainda_na_nota(con):
    velho = time.time() - 100 * 86400
    for i in ("a", "b"):
        banco.marcar_feito(con, i, velho)
        banco.marcar_visto(con, i, velho)
        banco.registrar_enviado(con, f"{i}:vespera", velho)
    con.execute("INSERT INTO lembretes_erros (chave, quando) VALUES ('e1', ?)", (velho,))
    apagados = banco.limpar_lembretes(con, time.time() - 30 * 86400, {"a"})
    assert apagados == 4  # b: feito, visto, enviado; erro por idade
    assert banco.feitos(con) == {"a"}
    assert banco.visto_em(con, "a") == velho and banco.visto_em(con, "b") is None
    assert banco.ja_enviado(con, "a:vespera") and not banco.ja_enviado(con, "b:vespera")
    assert not banco.erro_ja_avisado(con, "e1")


def test_banco_antigo_ganha_tabelas(tmp_path):
    caminho = tmp_path / "velho.db"
    c = sqlite3.connect(caminho)
    c.execute("CREATE TABLE alertas (id INTEGER PRIMARY KEY, origem TEXT NOT NULL, "
              "gravidade TEXT NOT NULL, titulo TEXT NOT NULL, detalhes TEXT NOT NULL DEFAULT '', "
              "criado_em INTEGER NOT NULL, lido INTEGER NOT NULL DEFAULT 0)")
    c.close()
    novo = banco.abrir(caminho)
    assert banco.ultima_leitura(novo) is None
    novo.close()
