import io
import zipfile

import pytest
from PIL import Image as PILImage

from vault_gateway import anexos
from vault_gateway.anexos import AnexoIlegivel, NaoEhAnexo, PaginaInvalida, ler_anexo, ver_pagina_pdf
from vault_gateway.caminhos import Negado
from vault_gateway.ferramentas import EhAnexo, buscar, ler, listar, recentes


def pdf_com_paginas(textos):
    """PDF mínimo válido, uma página por texto (Helvetica)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None,
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for t in textos:
        corpo = f"BT /F1 24 Tf 72 700 Td ({t}) Tj ET".encode()
        objs.append(f"<< /Length {len(corpo)} >>\nstream\n{corpo.decode()}\nendstream")
        conteudo = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Resources << /Font << /F1 3 0 R >> >> /Contents {conteudo} 0 R >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    saida = io.BytesIO()
    saida.write(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(saida.tell())
        saida.write(f"{i} 0 obj\n{o}\nendobj\n".encode())
    xref = saida.tell()
    saida.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        saida.write(f"{off:010d} 00000 n \n".encode())
    saida.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return saida.getvalue()


def docx_com(paragrafos):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    corpo = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragrafos)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="{w}"><w:body>{corpo}</w:body></w:document>'
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr("word/document.xml", xml)
    return saida.getvalue()


@pytest.fixture
def com_anexos(vault):
    (vault / "Anexos").mkdir()
    (vault / "Anexos" / "TCC versão final.pdf").write_bytes(
        pdf_com_paginas([f"Pagina {i} do TCC" for i in range(1, 26)]))
    (vault / "Anexos" / "parecer.docx").write_bytes(docx_com(["Parecer da banca", "Aprovado"]))
    (vault / "Anexos" / "quebrado.pdf").write_bytes(b"%PDF-1.4 lixo")
    (vault / ".obsidian" / "escondido.pdf").write_bytes(pdf_com_paginas(["x"]))
    return vault


def test_listar_e_recentes_mostram_anexos(com_anexos):
    nomes = [i["nome"] for i in listar(com_anexos, "Anexos")]
    assert "TCC versão final.pdf" in nomes and "parecer.docx" in nomes
    assert "a.mp3" not in [i["nome"] for i in listar(com_anexos)]
    assert "Anexos/parecer.docx" in [r["caminho"] for r in recentes(com_anexos, 100)]


def test_buscar_ignora_anexos(com_anexos):
    assert buscar(com_anexos, "TCC") == []


def test_ler_pdf_pede_ler_anexo(com_anexos):
    with pytest.raises(EhAnexo):
        ler(com_anexos, "Anexos/parecer.docx")


def test_ler_anexo_pdf_comeco(com_anexos):
    t = ler_anexo(com_anexos, "Anexos/TCC versão final.pdf")
    assert t.startswith("PDF com 25 página(s). Mostrando 1 a 20.")
    assert "paginas='21-25'" in t
    assert "--- página 1 ---\nPagina 1 do TCC" in t and "Pagina 21" not in t


@pytest.mark.parametrize("pedido,tem,nao_tem", [("3", "Pagina 3 do", "Pagina 4 do"),
                                                ("21-99", "Pagina 25 do", "Pagina 20 do")])
def test_ler_anexo_pdf_intervalo(com_anexos, pedido, tem, nao_tem):
    t = ler_anexo(com_anexos, "Anexos/TCC versão final.pdf", pedido)
    assert tem in t and nao_tem not in t


@pytest.mark.parametrize("pedido", ["0", "26", "5-2", "abc", "-3"])
def test_ler_anexo_intervalo_invalido(com_anexos, pedido):
    with pytest.raises(PaginaInvalida):
        ler_anexo(com_anexos, "Anexos/TCC versão final.pdf", pedido)


def test_ler_anexo_docx(com_anexos):
    t = ler_anexo(com_anexos, "Anexos/parecer.docx")
    assert "Parecer da banca\nAprovado" in t


def test_ler_anexo_corrompido(com_anexos):
    with pytest.raises(AnexoIlegivel):
        ler_anexo(com_anexos, "Anexos/quebrado.pdf")


def test_docx_zip_bomba_recusado(com_anexos, monkeypatch):
    monkeypatch.setattr(anexos, "LIMITE_XML_DOCX", 10)
    with pytest.raises(AnexoIlegivel):
        ler_anexo(com_anexos, "Anexos/parecer.docx")


def test_anexo_grande_demais(com_anexos, monkeypatch):
    monkeypatch.setattr(anexos, "LIMITE_ARQUIVO", 100)
    with pytest.raises(AnexoIlegivel):
        ler_anexo(com_anexos, "Anexos/TCC versão final.pdf")


def test_ler_anexo_em_nota_de_texto(com_anexos):
    with pytest.raises(NaoEhAnexo):
        ler_anexo(com_anexos, "Pasta/b.txt")


@pytest.mark.parametrize("rel,motivo", [(".obsidian/escondido.pdf", "excluido"),
                                        ("../fora/x.pdf", "fora_do_vault"),
                                        ("a.mp3", "excluido")])
def test_ler_anexo_mantem_fronteira(com_anexos, rel, motivo):
    with pytest.raises(Negado) as e:
        ler_anexo(com_anexos, rel)
    assert e.value.motivo == motivo


def test_link_para_pdf_fora_negado(com_anexos, tmp_path):
    (tmp_path / "fora" / "x.pdf").write_bytes(pdf_com_paginas(["segredo"]))
    (com_anexos / "atalho.pdf").symlink_to(tmp_path / "fora" / "x.pdf")
    with pytest.raises(Negado):
        ler_anexo(com_anexos, "atalho.pdf")


def test_link_md_para_pdf_nao_vira_texto(com_anexos):
    (com_anexos / "disfarce.md").symlink_to(com_anexos / "Anexos" / "parecer.docx")
    with pytest.raises(Negado):
        ler(com_anexos, "disfarce.md")


def test_ver_pagina_pdf(com_anexos):
    jpeg = ver_pagina_pdf(com_anexos, "Anexos/TCC versão final.pdf", 2)
    img = PILImage.open(io.BytesIO(jpeg))
    assert img.format == "JPEG" and max(img.size) <= anexos.LADO_MAXIMO_PX


@pytest.mark.parametrize("pagina", [0, 26])
def test_ver_pagina_invalida(com_anexos, pagina):
    with pytest.raises(PaginaInvalida):
        ver_pagina_pdf(com_anexos, "Anexos/TCC versão final.pdf", pagina)


def test_ver_pagina_de_docx(com_anexos):
    with pytest.raises(NaoEhAnexo):
        ver_pagina_pdf(com_anexos, "Anexos/parecer.docx", 1)
