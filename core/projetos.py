"""
Descoberta dos projetos na pasta do app e conversão das páginas dos desenhos em imagem.

Para cada pasta "PJ-USIMINAS-UMSA-XXXX - <rede>":
    referencia  PDFs da subpasta DESENHO DE REFERÊNCIA          (desmontagem)
    dwg         DWG cujo nome começa pelo código do projeto      (montagem)
    plotagem    PDF plotado desse DWG (mesmo nome-base)          (o app lê o DWG por ele)
Nada é inferido além dos nomes e datas dos arquivos.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import unicodedata
from datetime import datetime
from pathlib import Path

from . import config as C

log = logging.getLogger("pipetrack.projetos")

_CODE_RE = re.compile(r"^(PJ-USIMINAS-[A-Z]+-\d+)", re.I)
_render_lock = threading.Lock()


def norm(text) -> str:
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _fmt_mtime(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M")


def _pdf_pages(path: Path) -> int:
    import pypdfium2 as pdfium
    try:
        doc = pdfium.PdfDocument(str(path))
        try:
            return len(doc)
        finally:
            doc.close()
    except Exception as exc:                    # PDF aberto/corrompido não derruba a página
        log.warning("Não foi possível abrir %s: %s", path, exc)
        return 0


def _file_info(path: Path, pages: bool = False) -> dict:
    st = path.stat()
    info = {"arquivo": path.name, "pasta": str(path.parent.relative_to(C.PROJECTS_DIR)),
            "modificado_em": _fmt_mtime(st.st_mtime), "mtime": st.st_mtime,
            "tamanho_kb": round(st.st_size / 1024, 1)}
    if pages:
        info["paginas"] = _pdf_pages(path)
    return info


def discover() -> list[dict]:
    """Lista os projetos encontrados na pasta, com os arquivos de cada fase."""
    out = []
    for d in sorted(p for p in C.PROJECTS_DIR.glob(C.PROJECT_GLOB) if p.is_dir()):
        m = _CODE_RE.match(d.name)
        if not m:
            continue
        code = m.group(1).upper()
        rede = d.name[m.end():].strip(" -")
        avisos = []

        ref_dir = next((s for s in d.iterdir() if s.is_dir() and norm(s.name) == C.REFERENCE_DIR_NAME), None)
        refs = sorted(ref_dir.glob("*.pdf")) if ref_dir else []
        if not refs:
            avisos.append("Pasta DESENHO DE REFERÊNCIA sem PDF: relatório de desmontagem sem desenho.")

        dwgs = sorted(d.glob("*.dwg"))
        dwg = next((f for f in dwgs if f.name.upper().startswith(code)), dwgs[0] if dwgs else None)
        if dwg is None:
            avisos.append("Nenhum arquivo DWG na pasta do projeto.")
        pdfs = sorted(d.glob("*.pdf"))
        plot = None
        if dwg is not None:
            stem = norm(dwg.stem)
            plot = next((f for f in pdfs if norm(f.stem).startswith(stem)), None)
            if plot is None:
                avisos.append(f"Não há PDF plotado de {dwg.name}: plote o DWG em PDF na mesma pasta "
                              "para o relatório de montagem.")
            elif dwg.stat().st_mtime - plot.stat().st_mtime > C.PLOT_TOLERANCIA_MIN * 60:
                avisos.append(f"O DWG foi salvo em {_fmt_mtime(dwg.stat().st_mtime)}, depois da plotagem "
                              f"({_fmt_mtime(plot.stat().st_mtime)}): confira se o PDF está atualizado.")

        out.append({
            "codigo": code, "rede": rede, "pasta": d.name,
            "referencia": [_file_info(f, pages=True) for f in refs],
            "dwg": _file_info(dwg) if dwg else None,
            "plotagem": _file_info(plot, pages=True) if plot else None,
            "outros_dwg": [f.name for f in dwgs if f != dwg],
            "avisos": avisos,
        })
    return out


def find(code: str) -> dict | None:
    return next((p for p in discover() if p["codigo"] == code.upper()), None)


def source_pdf(project: dict, tipo: str, index: int = 0) -> Path | None:
    """Caminho do PDF de uma fase: tipo 'referencia' (índice do arquivo) ou 'projeto' (plotagem)."""
    if tipo == "referencia":
        refs = project["referencia"]
        if not 0 <= index < len(refs):
            return None
        info = refs[index]
    elif tipo == "projeto":
        info = project["plotagem"]
        if info is None:
            return None
    else:
        return None
    return C.PROJECTS_DIR / info["pasta"] / info["arquivo"]


def render_page(pdf: Path, page: int, width: int) -> Path:
    """Converte uma página do PDF em PNG (cache por arquivo, data de modificação e largura)."""
    import pypdfium2 as pdfium
    st = pdf.stat()
    key = hashlib.sha1(f"{pdf.resolve()}|{st.st_mtime}|{st.st_size}|{page}|{width}".encode()).hexdigest()[:20]
    out = C.CACHE_DIR / f"{key}.png"
    if out.exists():
        return out
    with _render_lock:
        if out.exists():
            return out
        doc = pdfium.PdfDocument(str(pdf))
        try:
            if not 0 <= page < len(doc):
                raise IndexError(f"página {page + 1} inexistente em {pdf.name}")
            pg = doc[page]
            scale = width / pg.get_width()
            img = pg.render(scale=scale).to_pil().convert("RGB")
        finally:
            doc.close()
        C.CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        img.save(tmp, format="PNG", optimize=True)
        tmp.replace(out)
        log.info("Página convertida: %s p.%d (%d px)", pdf.name, page + 1, width)
    return out


def phase_pages(project: dict, fase: str) -> list[dict]:
    """Páginas a exibir em cada fase: desenho de referência (desmontagem) ou plotagem do DWG (montagem)."""
    pages = []
    if fase == "desmontagem":
        for i, ref in enumerate(project["referencia"]):
            for p in range(ref["paginas"]):
                pages.append({"tipo": "referencia", "indice": i, "pagina": p, "arquivo": ref["arquivo"],
                              "rotulo": ref["arquivo"] + (f" — pág. {p + 1}" if ref["paginas"] > 1 else "")})
    elif project["plotagem"]:
        plot = project["plotagem"]
        for p in range(plot["paginas"]):
            pages.append({"tipo": "projeto", "indice": 0, "pagina": p, "arquivo": plot["arquivo"],
                          "rotulo": f"Página {p + 1} de {plot['paginas']} do PDF"})
    return pages
