"""SQLite: alertas, inscrições de push e retenção.

Data guardada em segundos UTC (epoch, inteiro); a conversão para o fuso local
(TZ do contêiner) só acontece na saída.
"""
import json
import sqlite3
import time
from datetime import date, datetime, time as hora_do_dia
from pathlib import Path

from .lembretes.nota import Item

GRAVIDADES = ("grave", "normal", "info")

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS alertas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    origem TEXT NOT NULL,
    gravidade TEXT NOT NULL CHECK (gravidade IN ('grave', 'normal', 'info')),
    titulo TEXT NOT NULL,
    detalhes TEXT NOT NULL DEFAULT '',
    criado_em INTEGER NOT NULL,
    lido INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS alertas_criado_em ON alertas (criado_em);
CREATE TABLE IF NOT EXISTS inscricoes (
    endpoint TEXT PRIMARY KEY,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    criado_em INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS lembretes_leitura (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    itens TEXT NOT NULL,
    erros TEXT NOT NULL,
    lido_em REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS lembretes_vistos (
    item_id TEXT PRIMARY KEY,
    quando REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS lembretes_enviados (
    chave TEXT PRIMARY KEY,
    item_id TEXT NOT NULL,
    quando REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS lembretes_feitos (
    item_id TEXT PRIMARY KEY,
    quando REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS lembretes_erros (
    chave TEXT PRIMARY KEY,
    quando REAL NOT NULL
);
"""


def abrir(caminho) -> sqlite3.Connection:
    """Abre (e cria) o banco em modo WAL. Uma conexão por uso; autocommit."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=10000")
    # trocar para WAL exige trava exclusiva: só quando ainda não está (fica gravado no arquivo)
    if con.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
        con.execute("PRAGMA journal_mode=WAL")
    con.executescript(_ESQUEMA)
    return con


def inserir(con, origem, gravidade, titulo, detalhes, *, criado_em: float | None = None) -> int:
    agora = int(time.time() if criado_em is None else criado_em)
    cur = con.execute(
        "INSERT INTO alertas (origem, gravidade, titulo, detalhes, criado_em) VALUES (?, ?, ?, ?, ?)",
        (origem, gravidade, titulo, detalhes or "", agora),
    )
    return cur.lastrowid


def inserir_se_ausente(con, origem, gravidade, titulo, detalhes, *, janela_s: int) -> int | None:
    """Insere só se não houver alerta igual (origem+título) na janela. Atômico (um só comando)."""
    agora = int(time.time())
    cur = con.execute(
        "INSERT INTO alertas (origem, gravidade, titulo, detalhes, criado_em) "
        "SELECT ?, ?, ?, ?, ? WHERE NOT EXISTS ("
        "  SELECT 1 FROM alertas WHERE origem = ? AND titulo = ? AND criado_em > ?)",
        (origem, gravidade, titulo, detalhes or "", agora, origem, titulo, agora - janela_s),
    )
    return cur.lastrowid if cur.rowcount == 1 else None


def _iso_local(epoch: int) -> str:
    return datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")


def listar(con) -> list[dict]:
    """Graves não lidos primeiro; depois do mais novo para o mais antigo."""
    linhas = con.execute(
        "SELECT id, origem, gravidade, titulo, detalhes, criado_em, lido FROM alertas "
        "ORDER BY (gravidade = 'grave' AND lido = 0) DESC, criado_em DESC, id DESC"
    ).fetchall()
    return [
        {"id": r["id"], "origem": r["origem"], "gravidade": r["gravidade"], "titulo": r["titulo"],
         "detalhes": r["detalhes"], "criado_em": _iso_local(r["criado_em"]), "lido": bool(r["lido"])}
        for r in linhas
    ]


def marcar_lido(con, id_: int) -> bool:
    return con.execute("UPDATE alertas SET lido = 1 WHERE id = ?", (id_,)).rowcount == 1


def limpar_antigos(con, dias: int = 365) -> int:
    limite = int(time.time()) - dias * 86400
    return con.execute("DELETE FROM alertas WHERE criado_em < ?", (limite,)).rowcount


def salvar_inscricao(con, sub: dict) -> None:
    """Upsert pelo endpoint. `sub` já validado por quem chama."""
    con.execute(
        "INSERT INTO inscricoes (endpoint, p256dh, auth, criado_em) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(endpoint) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth",
        (sub["endpoint"], sub["keys"]["p256dh"], sub["keys"]["auth"], int(time.time())),
    )


def inscricoes(con) -> list[dict]:
    return [
        {"endpoint": r["endpoint"], "keys": {"p256dh": r["p256dh"], "auth": r["auth"]}}
        for r in con.execute("SELECT endpoint, p256dh, auth FROM inscricoes ORDER BY criado_em")
    ]


def remover_inscricao(con, endpoint: str) -> None:
    con.execute("DELETE FROM inscricoes WHERE endpoint = ?", (endpoint,))


# --- estado dos lembretes (tempos em epoch float) ---

def _item_para_dict(i: Item) -> dict:
    return {"data": i.data.isoformat(), "hora": i.hora.isoformat() if i.hora else None,
            "periodo": i.periodo, "texto": i.texto, "importante": i.importante, "online": i.online}


def _item_de_dict(d: dict) -> Item:
    return Item(data=date.fromisoformat(d["data"]),
                hora=hora_do_dia.fromisoformat(d["hora"]) if d["hora"] else None,
                periodo=d["periodo"], texto=d["texto"],
                importante=d["importante"], online=d["online"])


def salvar_leitura(con, itens: list[Item], erros: list[str], lido_em: float) -> None:
    """Guarda a última leitura boa da nota (uma linha só)."""
    con.execute(
        "INSERT OR REPLACE INTO lembretes_leitura (id, itens, erros, lido_em) VALUES (1, ?, ?, ?)",
        (json.dumps([_item_para_dict(i) for i in itens]), json.dumps(erros), lido_em),
    )


def ultima_leitura(con) -> tuple[list[Item], list[str], float] | None:
    r = con.execute("SELECT itens, erros, lido_em FROM lembretes_leitura WHERE id = 1").fetchone()
    if r is None:
        return None
    return [_item_de_dict(d) for d in json.loads(r["itens"])], json.loads(r["erros"]), r["lido_em"]


def marcar_visto(con, item_id: str, quando: float) -> None:
    con.execute("INSERT OR IGNORE INTO lembretes_vistos (item_id, quando) VALUES (?, ?)",
                (item_id, quando))


def visto_em(con, item_id: str) -> float | None:
    r = con.execute("SELECT quando FROM lembretes_vistos WHERE item_id = ?", (item_id,)).fetchone()
    return r["quando"] if r else None


def ja_enviado(con, chave: str) -> bool:
    return con.execute("SELECT 1 FROM lembretes_enviados WHERE chave = ?", (chave,)).fetchone() is not None


def registrar_enviado(con, chave: str, quando: float) -> None:
    """Chave `<item_id>:<tipo>`; o item_id fica em coluna própria para a limpeza."""
    con.execute("INSERT OR IGNORE INTO lembretes_enviados (chave, item_id, quando) VALUES (?, ?, ?)",
                (chave, chave.split(":", 1)[0], quando))


def marcar_feito(con, item_id: str, quando: float) -> None:
    con.execute("INSERT OR IGNORE INTO lembretes_feitos (item_id, quando) VALUES (?, ?)",
                (item_id, quando))


def desfazer_feito(con, item_id: str) -> bool:
    return con.execute("DELETE FROM lembretes_feitos WHERE item_id = ?", (item_id,)).rowcount > 0


def feitos(con) -> set[str]:
    return {r["item_id"] for r in con.execute("SELECT item_id FROM lembretes_feitos")}


def erro_ja_avisado(con, chave: str) -> bool:
    return con.execute("SELECT 1 FROM lembretes_erros WHERE chave = ?", (chave,)).fetchone() is not None


def registrar_erro_avisado(con, chave: str) -> None:
    con.execute("INSERT OR IGNORE INTO lembretes_erros (chave, quando) VALUES (?, ?)",
                (chave, time.time()))


def limpar_lembretes(con, antes_de: float, manter: set[str]) -> int:
    """Apaga vistos/enviados/feitos antigos, menos os itens ainda na nota (`manter`);
    erros avisados saem só por idade. Devolve quantas linhas apagou."""
    ids = json.dumps(sorted(manter))
    total = 0
    for tabela in ("lembretes_vistos", "lembretes_enviados", "lembretes_feitos"):
        total += con.execute(
            f"DELETE FROM {tabela} WHERE quando < ? AND item_id NOT IN (SELECT value FROM json_each(?))",
            (antes_de, ids),
        ).rowcount
    total += con.execute("DELETE FROM lembretes_erros WHERE quando < ?", (antes_de,)).rowcount
    return total
