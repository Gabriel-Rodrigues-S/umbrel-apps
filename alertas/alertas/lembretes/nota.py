"""Interpreta a tabela `## Próximos` da nota Lembretes.md (Obsidian).

Função pura: recebe o Markdown e devolve os itens entendidos e as linhas cruas
que não deu para entender. Só levanta NotaInvalida quando a estrutura (seção,
tabela, cabeçalho) está errada.
"""
import hashlib
import re
from dataclasses import dataclass
from datetime import date, time
from typing import Literal

Periodo = Literal["manha", "tarde", "noite"]

_COLUNAS = 4
_DATA = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
_HORA = re.compile(r"(\d{1,2}):(\d{2})")
_PERIODOS: dict[str, Periodo] = {
    "manhã": "manha",
    "manha": "manha",
    "tarde": "tarde",
    "noite": "noite",
}
_VAZIOS = ("", "—", "-")
_WIKILINK = re.compile(r"\[\[([^\]|\\]*)(?:\\?\|([^\]]*))?\]\]")
_ALERTA = re.compile("\u26a0\ufe0f?")


class NotaInvalida(Exception):
    """A nota não tem a estrutura esperada (seção, tabela ou cabeçalho)."""


@dataclass(frozen=True)
class Item:
    data: date
    hora: time | None
    periodo: Periodo | None
    texto: str
    importante: bool
    online: bool

    @property
    def id(self) -> str:
        """Identidade estável: mesma data e mesmo texto limpo, mesmo id."""
        bruto = f"{self.data.isoformat()}|{self.texto}"
        return hashlib.sha256(bruto.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Leitura:
    itens: list[Item]
    erros: list[str]


def limpar(texto_md: str) -> str:
    """Tira marcação Markdown/emoji de aviso e junta espaços."""
    t = texto_md.replace("**", "")
    t = _WIKILINK.sub(lambda m: m.group(2) if m.group(2) is not None else m.group(1), t)
    t = _ALERTA.sub("", t).replace("🌐", "")
    return " ".join(t.split())


def _colunas(linha: str) -> list[str]:
    """Divide por `|` não escapado e fora de `[[…]]`; ignora as bordas."""
    celulas: list[str] = []
    atual: list[str] = []
    fundo = 0  # profundidade de [[ ]]
    i = 0
    while i < len(linha):
        c = linha[i]
        if c == "\\" and i + 1 < len(linha):
            atual.append(linha[i : i + 2])
            i += 2
            continue
        if linha.startswith("[[", i):
            fundo += 1
            atual.append("[[")
            i += 2
            continue
        if linha.startswith("]]", i) and fundo:
            fundo -= 1
            atual.append("]]")
            i += 2
            continue
        if c == "|" and not fundo:
            celulas.append("".join(atual))
            atual = []
        else:
            atual.append(c)
        i += 1
    celulas.append("".join(atual))
    # a linha começa e termina com `|`: descarta as células vazias das bordas
    if celulas and not celulas[0].strip():
        celulas = celulas[1:]
    if celulas and not celulas[-1].strip():
        celulas = celulas[:-1]
    return [c.strip() for c in celulas]


def _secao_proximos(md: str) -> list[str]:
    linhas = md.splitlines()
    for i, linha in enumerate(linhas):
        if linha.strip() == "## Próximos":
            corpo: list[str] = []
            for resto in linhas[i + 1 :]:
                if resto.startswith("## "):
                    break
                corpo.append(resto)
            return corpo
    raise NotaInvalida("seção '## Próximos' ausente")


def _hora_periodo(celula: str) -> tuple[time | None, Periodo | None]:
    """Levanta ValueError se a célula não está em nenhum formato aceito."""
    t = celula.replace("**", "").strip()
    if t in _VAZIOS:
        return None, None
    if t.lower() in _PERIODOS:
        return None, _PERIODOS[t.lower()]
    m = _HORA.fullmatch(t)
    if not m:
        raise ValueError(celula)
    return time(int(m.group(1)), int(m.group(2))), None


def _item(celulas: list[str]) -> Item:
    m = _DATA.search(celulas[0])
    if not m:
        raise ValueError(celulas[0])
    data = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    hora, periodo = _hora_periodo(celulas[1])
    texto = limpar(celulas[2])
    if not texto:
        raise ValueError("texto vazio")
    return Item(
        data=data,
        hora=hora,
        periodo=periodo,
        texto=texto,
        importante=bool(_ALERTA.search(celulas[2])),
        online="🌐" in celulas[2],
    )


def interpretar(md: str) -> Leitura:
    """Lê a tabela da seção `## Próximos`."""
    tabela = [ln.strip() for ln in _secao_proximos(md) if ln.strip().startswith("|")]
    if not tabela:
        raise NotaInvalida("tabela ausente em '## Próximos'")
    if len(_colunas(tabela[0])) != _COLUNAS:
        raise NotaInvalida(f"cabeçalho precisa de {_COLUNAS} colunas")
    itens: list[Item] = []
    erros: list[str] = []
    for linha in tabela[2:]:  # pula cabeçalho e separadora
        celulas = _colunas(linha)
        try:
            if len(celulas) != _COLUNAS:
                raise ValueError(linha)
            itens.append(_item(celulas))
        except ValueError:
            erros.append(linha)
    return Leitura(itens=itens, erros=erros)
