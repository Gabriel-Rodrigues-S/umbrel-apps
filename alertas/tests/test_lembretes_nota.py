from datetime import date, time

import pytest

from alertas.lembretes.nota import Item, NotaInvalida, interpretar, limpar

CAB = "| Data | Hora (Manaus) | O quê | Obs. |\n|---|---|---|---|\n"


def nota(linhas: str) -> str:
    return f"# Lembretes\n\n## Próximos\n\n{CAB}{linhas}\n\n## Feitos / Passados\n"


NOTA_REAL = """# Lembretes

## Próximos

| Data | Hora (Manaus) | O quê | Obs. |
|---|---|---|---|
| **Ter 17/11/2026** | noite | ⚠️ **Palestra de ambientação da extensão** | Participação obrigatória. À noite (Gabriel, 13/11); horário exato não informado. Corrigido em 11/11 (antes anotado como "negócio da faculdade"). |
| **Qui 19/11/2026** | — | ⚠️ **Teste máximo da [[Fabrica-de-Cortes]]: lançamento do GTA 6** | Pedido em 13/11. Gravar lives de criadores de GTA 6 (a definir; **não é o Forever**) e preparar os cortes. Regras de corte desses criadores: Gabriel vai confirmar. Horário não informado. |
| **Qua 25/11/2026** | — | ⚠️ **Defesa do [[TCC]]** | Data confirmada por Gabriel em 11/11. Horário não informado. Roteiro: [[TCC-Roteiro-Defesa]]. |

## Feitos / Passados

| Data | O quê | Resultado |
|---|---|---|
| Qui 12/11/2026 | ⚠️ Aula de inglês, 17:00 (horário de Brasília) | Data passou; resultado não informado. Movido em 13/11. |
"""


def test_nota_real_tres_itens():
    r = interpretar(NOTA_REAL)
    assert r.erros == []
    assert len(r.itens) == 3
    palestra, gta, tcc = r.itens
    assert palestra.data == date(2026, 11, 17)
    assert palestra.periodo == "noite"
    assert palestra.hora is None
    assert gta.texto == "Teste máximo da Fabrica-de-Cortes: lançamento do GTA 6"
    assert tcc.data == date(2026, 11, 25)
    assert tcc.texto == "Defesa do TCC"
    assert tcc.importante is True
    assert tcc.hora is None
    assert tcc.periodo is None


def test_hora_e_online():
    r = interpretar(nota("| **Qui 19/11/2026** | **17:00** | 🌐 **Aula de inglês** | x |"))
    (i,) = r.itens
    assert i.hora == time(17, 0)
    assert i.periodo is None
    assert i.online is True
    assert i.importante is False
    assert i.texto == "Aula de inglês"


def test_wikilink_com_apelido_escapado():
    r = interpretar(nota(r"| Qua 25/11/2026 | — | ⚠️ [[TCC\|Defesa]] | [[A\|B]] |"))
    assert r.erros == []
    (i,) = r.itens
    assert i.texto == "Defesa"
    assert i.importante is True


def test_periodo():
    r = interpretar(
        nota(
            "| Ter 17/11/2026 | Noite | ⚠️ Palestra | |\n"
            "| Ter 17/11/2026 | manhã | A | |\n"
            "| Ter 17/11/2026 | MANHA | B | |\n"
            "| Ter 17/11/2026 | Tarde | C | |"
        )
    )
    assert r.erros == []
    assert [i.periodo for i in r.itens] == ["noite", "manha", "manha", "tarde"]
    assert all(i.hora is None for i in r.itens)


def test_hora_vazia_ou_hifen():
    r = interpretar(nota("| 20/11/2026 | - | A | |\n| 20/11/2026 |  | B | |"))
    assert r.erros == []
    assert all(i.hora is None and i.periodo is None for i in r.itens)


def test_linha_quebrada_vai_para_erros():
    r = interpretar(
        nota(
            "| 31/02/2026 | — | X | |\n"
            "| 20/11/2026 | 25h | Y | |\n"
            "| 21/11/2026 | — | Z | |\n"
            "| 22/11/2026 | — | colunas a menos |"
        )
    )
    assert len(r.erros) == 3
    assert [i.texto for i in r.itens] == ["Z"]


def test_secao_feitos_ignorada():
    r = interpretar(NOTA_REAL)
    assert all(i.data != date(2026, 11, 12) for i in r.itens)


def test_sem_secao_proximos_levanta():
    with pytest.raises(NotaInvalida):
        interpretar("# Lembretes\n\n## Feitos\n\n" + CAB)


def test_sem_tabela_levanta():
    with pytest.raises(NotaInvalida):
        interpretar("## Próximos\n\nnada aqui\n")


def test_cabecalho_sem_quatro_colunas_levanta():
    with pytest.raises(NotaInvalida):
        interpretar("## Próximos\n\n| Data | O quê |\n|---|---|\n| 20/11/2026 | X |\n")


def test_id_muda_com_texto_e_data():
    def um(linha: str) -> Item:
        return interpretar(nota(linha)).itens[0]

    base = um("| 20/11/2026 | — | **Aula** | |")
    assert base.id == um("| 20/11/2026 | — | Aula | |").id
    assert len(base.id) == 16
    assert base.id != um("| 20/11/2026 | — | Outra | |").id
    assert base.id != um("| 21/11/2026 | — | Aula | |").id


def test_limpar():
    assert limpar("⚠️ **A** [[B]] [[C|D]]  🌐 e") == "A B D e"


def test_alerta_sem_seletor_de_emoji_tambem_vale():
    from alertas.lembretes.nota import limpar
    r = interpretar(nota("| Qua 25/11/2026 | — | \u26a0 Defesa | |"))
    assert r.erros == []
    (i,) = r.itens
    assert i.importante is True
    assert i.texto == "Defesa"
    assert limpar("\u26a0 Defesa") == "Defesa"
    assert limpar("\u26a0\ufe0f Defesa") == "Defesa"
