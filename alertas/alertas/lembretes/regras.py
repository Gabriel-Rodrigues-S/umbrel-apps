"""Regras de horário dos avisos de um lembrete (função pura)."""
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from alertas.lembretes.nota import Item

Tipo = Literal["vespera", "8h", "12h", "17h", "periodo", "1h", "5min"]

_ORDEM: tuple[Tipo, ...] = ("vespera", "8h", "12h", "17h", "periodo", "1h", "5min")
_FIXOS: dict[str, time] = {
    "vespera": time(21, 0),
    "8h": time(8, 0),
    "12h": time(12, 0),
    "17h": time(17, 0),
}
_INICIO_PERIODO = {"manha": time(8, 0), "tarde": time(12, 0), "noite": time(18, 0)}
_NOME_PERIODO = {"manha": "de manhã", "tarde": "à tarde", "noite": "à noite"}
_FUSAO = timedelta(minutes=15)


@dataclass(frozen=True)
class Aviso:
    item_id: str
    tipo: Tipo
    momento: datetime  # com tzinfo
    titulo: str
    corpo: str

    @property
    def chave(self) -> str:
        return f"{self.item_id}:{self.tipo}"


def _tipos(item: Item) -> list[Tipo]:
    if item.periodo == "manha":
        base: list[Tipo] = ["vespera", "8h", "periodo"]
    elif item.periodo == "tarde":
        base = ["8h", "12h", "periodo"]
        if item.importante:
            base.insert(0, "vespera")
    elif item.periodo == "noite":
        base = ["8h", "12h", "17h", "periodo"]
        if item.importante:
            base.insert(0, "vespera")
    elif item.hora is not None:
        if item.importante:
            base = ["vespera", "8h", "12h", "17h", "1h"]
            if item.online:
                base.append("5min")
        else:
            base = ["8h", "1h"]
            if item.online:
                base.append("5min")
    else:
        base = ["8h", "12h", "17h"]
        if item.importante:
            base.insert(0, "vespera")
    return base


def _corpo(item: Item, tipo: Tipo) -> str:
    x = item.texto
    if tipo == "1h":
        return f"Em 1 hora ({item.hora:%H:%M}): {x}"
    if tipo == "5min":
        return f"Em 5 minutos: {x}"
    prefixo = "Amanhã" if tipo == "vespera" else "Hoje"
    if item.periodo:
        return f"{prefixo} {_NOME_PERIODO[item.periodo]}: {x}"
    if item.hora is not None:
        return f"{prefixo} às {item.hora:%H:%M}: {x}"
    return f"{prefixo}: {x}"


_FIM_PERIODO = {"manha": time(12, 0), "tarde": time(18, 0)}  # noite: meia-noite do dia seguinte


def fim_do_evento(item: Item, fuso: ZoneInfo) -> datetime:
    """Até quando o evento conta como "não passou" (limite dos avisos atrasados)."""
    if item.hora is not None:
        return datetime.combine(item.data, item.hora, tzinfo=fuso)
    if item.periodo in _FIM_PERIODO:
        return datetime.combine(item.data, _FIM_PERIODO[item.periodo], tzinfo=fuso)
    return datetime.combine(item.data + timedelta(days=1), time(0, 0), tzinfo=fuso)


def avisos(item: Item, fuso: ZoneInfo) -> list[Aviso]:
    """Avisos do item, ordenados por momento, já cortados e fundidos."""

    def em(dia, hora: time) -> datetime:
        return datetime.combine(dia, hora, tzinfo=fuso)

    evento: datetime | None = None
    if item.hora is not None:
        evento = em(item.data, item.hora)
    elif item.periodo:
        evento = em(item.data, _INICIO_PERIODO[item.periodo])

    candidatos: list[tuple[int, Tipo, datetime]] = []
    for tipo in _tipos(item):
        if tipo == "vespera":
            momento = em(item.data - timedelta(days=1), _FIXOS["vespera"])
        elif tipo in _FIXOS:
            momento = em(item.data, _FIXOS[tipo])
        else:
            assert evento is not None
            if tipo == "periodo":
                momento = evento
            elif tipo == "1h":
                momento = evento - timedelta(hours=1)
            else:
                momento = evento - timedelta(minutes=5)
        if evento is not None and tipo != "periodo":
            if item.hora is not None and momento >= evento:
                continue
            if item.hora is None and momento > evento:
                continue
        candidatos.append((_ORDEM.index(tipo), tipo, momento))

    candidatos.sort(key=lambda c: (c[2], c[0]))
    fundidos: list[tuple[int, Tipo, datetime]] = []
    for c in candidatos:
        if fundidos and c[2] - fundidos[-1][2] < _FUSAO:
            fundidos[-1] = c
        else:
            fundidos.append(c)

    titulo = "⚠️ Lembrete" if item.importante else "Lembrete"
    return [Aviso(item.id, tipo, momento, titulo, _corpo(item, tipo))
            for _, tipo, momento in fundidos]
