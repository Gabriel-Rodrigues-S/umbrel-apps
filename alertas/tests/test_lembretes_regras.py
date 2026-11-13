from datetime import date, time, timedelta
from zoneinfo import ZoneInfo

from alertas.lembretes.nota import Item
from alertas.lembretes.regras import avisos, fim_do_evento

MANAUS = ZoneInfo("America/Manaus")
D = date(2026, 11, 20)


def item(hora=None, periodo=None, texto="X", importante=False, online=False, data=D):
    return Item(data=data, hora=hora, periodo=periodo, texto=texto,
                importante=importante, online=online)


def resumo(av):
    return [(a.tipo, a.momento.day, a.momento.hour, a.momento.minute) for a in av]


def test_sem_hora():
    av = avisos(item(texto="Palestra"), MANAUS)
    assert [a.tipo for a in av] == ["8h", "12h", "17h"]
    assert [(a.momento.hour, a.momento.minute) for a in av] == [(8, 0), (12, 0), (17, 0)]
    assert all(a.momento.tzinfo is not None for a in av)
    assert av[0].corpo == "Hoje: Palestra"
    assert av[0].titulo == "Lembrete"
    assert av[0].chave == f"{av[0].item_id}:8h"


def test_com_hora_online():
    av = avisos(item(hora=time(17, 0), texto="Aula", online=True), MANAUS)
    assert [a.tipo for a in av] == ["8h", "1h", "5min"]
    assert [(a.momento.hour, a.momento.minute) for a in av] == [(8, 0), (16, 0), (16, 55)]
    assert [a.corpo for a in av] == [
        "Hoje às 17:00: Aula", "Em 1 hora (17:00): Aula", "Em 5 minutos: Aula"]


def test_importante_sem_hora():
    av = avisos(item(texto="Defesa do TCC", importante=True), MANAUS)
    assert [a.tipo for a in av] == ["vespera", "8h", "12h", "17h"]
    assert (av[0].momento.day, av[0].momento.hour) == (19, 21)
    assert av[0].titulo == "⚠️ Lembrete"
    assert av[0].corpo == "Amanhã: Defesa do TCC"


def test_importante_com_hora_corta_depois_do_evento():
    av = avisos(item(hora=time(10, 0), importante=True), MANAUS)
    assert [a.tipo for a in av] == ["vespera", "8h", "1h"]
    assert (av[2].momento.hour, av[2].momento.minute) == (9, 0)
    assert av[0].corpo == "Amanhã às 10:00: X"


def test_fusao_15_min():
    av = avisos(item(hora=time(9, 0)), MANAUS)
    assert [a.tipo for a in av] == ["1h"]
    assert (av[0].momento.hour, av[0].momento.minute) == (8, 0)


def test_evento_meia_noite_e_meia():
    av = avisos(item(hora=time(0, 30), importante=True, online=True), MANAUS)
    assert resumo(av) == [("vespera", 19, 21, 0), ("1h", 19, 23, 30), ("5min", 20, 0, 25)]


def test_periodo_noite_importante():
    av = avisos(item(periodo="noite", texto="Palestra", importante=True), MANAUS)
    assert [a.tipo for a in av] == ["vespera", "8h", "12h", "17h", "periodo"]
    assert [(a.momento.hour, a.momento.minute) for a in av] == [
        (21, 0), (8, 0), (12, 0), (17, 0), (18, 0)]
    assert av[0].corpo == "Amanhã à noite: Palestra"
    assert av[-1].corpo == "Hoje à noite: Palestra"


def test_periodo_manha_tem_vespera_sem_importante():
    av = avisos(item(periodo="manha", texto="Y"), MANAUS)
    assert [a.tipo for a in av] == ["vespera", "periodo"]
    assert av[0].corpo == "Amanhã de manhã: Y"
    assert av[1].corpo == "Hoje de manhã: Y"


def test_periodo_tarde():
    av = avisos(item(periodo="tarde", texto="Y"), MANAUS)
    assert [a.tipo for a in av] == ["8h", "periodo"]
    assert av[1].corpo == "Hoje à tarde: Y"
    assert (av[1].momento.hour) == 12


def test_madri_horario_de_verao():
    fuso = ZoneInfo("Europe/Madrid")
    av = avisos(item(data=date(2026, 3, 29)), fuso)
    assert av[0].tipo == "8h"
    assert av[0].momento.hour == 8
    assert av[0].momento.utcoffset() == timedelta(hours=2)


def test_periodo_tarde_importante():
    av = avisos(item(periodo="tarde", texto="X", importante=True), MANAUS)
    assert [a.tipo for a in av] == ["vespera", "8h", "periodo"]
    assert (av[0].momento.day, av[0].momento.hour) == (19, 21)
    assert av[0].corpo == "Amanhã à tarde: X"


def test_periodo_manha_importante():
    av = avisos(item(periodo="manha", texto="X", importante=True), MANAUS)
    assert [a.tipo for a in av] == ["vespera", "periodo"]


def test_fim_do_evento():
    from datetime import datetime
    def f(**kw):
        return fim_do_evento(item(**kw), MANAUS)
    assert f(hora=time(9, 0)) == datetime(2026, 11, 20, 9, 0, tzinfo=MANAUS)
    assert f(periodo="manha") == datetime(2026, 11, 20, 12, 0, tzinfo=MANAUS)
    assert f(periodo="tarde") == datetime(2026, 11, 20, 18, 0, tzinfo=MANAUS)
    assert f(periodo="noite") == datetime(2026, 11, 21, 0, 0, tzinfo=MANAUS)
    assert f() == datetime(2026, 11, 21, 0, 0, tzinfo=MANAUS)
