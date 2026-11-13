"""O contêiner não monta o vault e usa o fuso explícito (lê o compose como texto)."""
import re
from pathlib import Path

COMPOSE = Path(__file__).resolve().parents[2] / "garod004-apps-alertas" / "docker-compose.yml"


def _linhas():
    return [l for l in COMPOSE.read_text(encoding="utf-8").splitlines() if not l.strip().startswith("#")]


def test_compose_nao_monta_vault():
    linhas = _linhas()
    texto = "\n".join(linhas)
    i = next(n for n, l in enumerate(linhas) if l.strip() == "volumes:")
    itens = []
    for l in linhas[i + 1:]:
        if l.strip().startswith("- "):
            itens.append(l.strip()[2:].strip())
        elif l.strip():
            break
    assert itens == ["${APP_DATA_DIR}/data:/app/data"]
    assert "vault-gateway" not in texto.replace("garod004-apps-vault-gateway_server_1", "")


def test_compose_tem_fuso():
    texto = "\n".join(_linhas())
    assert re.search(r"^\s+FUSO:\s*America/Manaus\s*$", texto, re.M)
    assert re.search(r"^\s+TZ:\s*America/Manaus\s*$", texto, re.M)
