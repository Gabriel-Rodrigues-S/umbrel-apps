"""Leitura de anexos do vault (PDF e Word): texto e imagem de página de PDF. Só leitura."""
import io
import re
import threading
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from .caminhos import ANEXOS, resolver

LIMITE_ARQUIVO = 50 * 1024 * 1024       # anexo maior que isso não é aberto
LIMITE_XML_DOCX = 20 * 1024 * 1024      # word/document.xml descompactado (contra zip bomba)
MAX_PAGINAS_POR_CHAMADA = 20
MAX_CARACTERES = 150_000
LADO_MAXIMO_PX = 1600                   # maior lado da imagem de página
ESCALA_MAXIMA = 2.0                     # 144 dpi
QUALIDADE_JPEG = 80

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# o pdfium não é seguro entre threads: uma operação por vez
_TRAVA_PDFIUM = threading.Lock()


class NaoEhAnexo(Exception):
    """Pedido de anexo para arquivo de texto (o cliente deve usar 'ler')."""


class AnexoIlegivel(Exception):
    """Anexo que não pôde ser lido; a mensagem é segura para o cliente (sem caminho absoluto)."""


class PaginaInvalida(Exception):
    """Intervalo de páginas inválido; a mensagem é segura para o cliente."""


def _resolver_anexo(raiz: Path, caminho: str) -> Path:
    """Resolve com as regras de sempre (fora do vault e pastas excluídas negam antes)."""
    real = resolver(Path(raiz), caminho, para_ler=True)
    if Path(caminho).suffix.lower() not in ANEXOS or real.suffix.lower() not in ANEXOS:
        raise NaoEhAnexo(caminho)
    return real


def _bytes_do_arquivo(real: Path) -> bytes:
    try:
        with open(real, "rb") as f:
            dados = f.read(LIMITE_ARQUIVO + 1)
    except OSError:
        raise AnexoIlegivel("Não foi possível abrir o anexo.") from None
    if len(dados) > LIMITE_ARQUIVO:
        raise AnexoIlegivel("Anexo maior que 50 MB.")
    return dados


def _intervalo(paginas: str, total: int) -> tuple[int, int]:
    """'' → começo; '3' → só a 3; '2-5' → 2 a 5. Devolve (primeira, última), base 1."""
    paginas = (paginas or "").strip()
    try:
        if not paginas:
            a, b = 1, min(total, MAX_PAGINAS_POR_CHAMADA)
        elif "-" in paginas:
            x, _, y = paginas.partition("-")
            a, b = int(x), int(y)
        else:
            a = b = int(paginas)
    except ValueError:
        raise PaginaInvalida("Páginas inválidas: use '3' ou '2-5'.") from None
    if total == 0:
        raise PaginaInvalida("O PDF não tem páginas.")
    if a < 1 or b < a or a > total:
        raise PaginaInvalida(f"Páginas inválidas: o PDF tem {total} página(s).")
    b = min(b, total, a + MAX_PAGINAS_POR_CHAMADA - 1)
    return a, b


def _abrir_pdf(dados: bytes):
    import pypdfium2 as pdfium
    try:
        return pdfium.PdfDocument(dados)
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower():
            raise AnexoIlegivel("PDF protegido por senha.") from None
        raise AnexoIlegivel("PDF inválido ou corrompido.") from None


def _texto_pdf(dados: bytes, paginas: str) -> str:
    with _TRAVA_PDFIUM:
        pdf = _abrir_pdf(dados)
        try:
            total = len(pdf)
            a, b = _intervalo(paginas, total)
            partes, usados, ultima = [], 0, a - 1
            for n in range(a, b + 1):
                pagina = pdf[n - 1]
                try:
                    tp = pagina.get_textpage()
                    try:
                        texto = tp.get_text_range().replace("\r\n", "\n").replace("\r", "\n")
                    finally:
                        tp.close()
                finally:
                    pagina.close()
                bloco = f"--- página {n} ---\n{texto.strip() or '(página sem texto; use ver_pagina_pdf)'}\n"
                if partes and usados + len(bloco) > MAX_CARACTERES:
                    break
                partes.append(bloco[:MAX_CARACTERES])
                usados += len(bloco)
                ultima = n
        finally:
            pdf.close()
    cab = f"PDF com {total} página(s). Mostrando {a} a {ultima}."
    if ultima < total:
        cab += f" Para continuar, peça paginas='{ultima + 1}-{min(total, ultima + MAX_PAGINAS_POR_CHAMADA)}'."
    return cab + "\n\n" + "\n".join(partes)


def _texto_docx(dados: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > LIMITE_XML_DOCX:
                raise AnexoIlegivel("Documento Word grande demais.")
            with z.open(info) as f:
                xml = f.read(LIMITE_XML_DOCX + 1)
        if len(xml) > LIMITE_XML_DOCX:
            raise AnexoIlegivel("Documento Word grande demais.")
        # ElementTree não resolve entidades externas; expat moderno limita expansão de entidades
        raiz = ElementTree.fromstring(xml)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, OSError, EOFError):
        raise AnexoIlegivel("Documento Word inválido ou corrompido.") from None
    paragrafos = []
    for p in raiz.iter(f"{_W}p"):
        pedacos = []
        for el in p.iter():
            if el.tag == f"{_W}t" and el.text:
                pedacos.append(el.text)
            elif el.tag == f"{_W}tab":
                pedacos.append("\t")
            elif el.tag in (f"{_W}br", f"{_W}cr"):
                pedacos.append("\n")
        paragrafos.append("".join(pedacos))
    texto = re.sub(r"\n\s*\n(\s*\n)+", "\n\n", "\n".join(paragrafos)).strip()
    if len(texto) > MAX_CARACTERES:
        texto = texto[:MAX_CARACTERES] + "\n\n[cortado: o documento passa de 150 mil caracteres]"
    return "Documento Word.\n\n" + (texto or "(documento sem texto)")


def ler_anexo(raiz, caminho: str, paginas: str = "") -> str:
    real = _resolver_anexo(raiz, caminho)
    dados = _bytes_do_arquivo(real)
    if real.suffix.lower() == ".pdf":
        return _texto_pdf(dados, paginas)
    return _texto_docx(dados)


def ver_pagina_pdf(raiz, caminho: str, pagina: int) -> bytes:
    """JPEG de uma página do PDF (maior lado até 1600 px)."""
    real = _resolver_anexo(raiz, caminho)
    if real.suffix.lower() != ".pdf":
        raise NaoEhAnexo(caminho)
    dados = _bytes_do_arquivo(real)
    with _TRAVA_PDFIUM:
        pdf = _abrir_pdf(dados)
        try:
            total = len(pdf)
            if total == 0:
                raise PaginaInvalida("O PDF não tem páginas.")
            if not isinstance(pagina, int) or not 1 <= pagina <= total:
                raise PaginaInvalida(f"Página inválida: o PDF tem {total} página(s).")
            pg = pdf[pagina - 1]
            try:
                largura, altura = pg.get_size()
                maior = max(largura, altura, 1)
                escala = min(ESCALA_MAXIMA, LADO_MAXIMO_PX / maior)
                bitmap = pg.render(scale=escala)
                try:
                    imagem = bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
            finally:
                pg.close()
        finally:
            pdf.close()
    saida = io.BytesIO()
    imagem.save(saida, format="JPEG", quality=QUALIDADE_JPEG)
    return saida.getvalue()
