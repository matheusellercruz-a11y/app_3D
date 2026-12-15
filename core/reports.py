"""
Relatório PDF por fase (ReportLab), em A4 paisagem.

    Relatório de Desmontagem  desenho de referência de cada projeto + itens do plano de corte
    Relatório de Montagem     plotagem do DWG de cada projeto + etapas da tubulação

Estrutura: capa com o resumo -> uma página por projeto no formato do painel (3D, dados do desenho e
avanço por trecho com as atividades) -> notas resumidas e lista dos arquivos usados.
O relatório só mostra o que está nos desenhos e na planilha de controle.
"""
from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, Image, KeepInFrame, NextPageTemplate,
                                PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle)

from . import config as C

log = logging.getLogger("pipetrack.relatorio")

T = C.THEME
MARCA = colors.HexColor(T["marca"])
MARCA_TEXTO = colors.HexColor(T["marca_texto"])
GRAFITE = colors.HexColor(T["grafite"])
CINZA_LINHA = colors.HexColor("#D5D9DE")
ZEBRA = colors.HexColor("#F3F5F8")
TEXTO = colors.HexColor("#1F2328")
TEXTO_SEC = colors.HexColor("#5A6270")

PAGE_W, PAGE_H = landscape(A4)
MARGIN = 1.3 * cm
CONTENT_W = PAGE_W - 2 * MARGIN
BODY_H = PAGE_H - 2 * MARGIN - 1.3 * cm          # altura do quadro das páginas internas


# =============================================================================
# Formatação
# =============================================================================
def fmt_num(x, d=1) -> str:
    if x is None:
        return "-"
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_pct(x, d=1) -> str:
    return "-" if x is None else f"{fmt_num(x, d)}%"


def fmt_pp(x) -> str:
    return "-" if x is None else f"{'+' if x > 0 else ''}{fmt_num(x, 1)} p.p."


def fmt_date(iso) -> str:
    if not iso:
        return "-"
    y, m, d = str(iso)[:10].split("-")
    return f"{d}/{m}/{y}"


def _styles():
    ss = getSampleStyleSheet()
    base = dict(fontName="Helvetica", textColor=TEXTO)
    return {
        "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=24, leading=29, textColor=GRAFITE),
        "subtitle": ParagraphStyle("subtitle", fontName="Helvetica", fontSize=12.5, leading=16, textColor=TEXTO_SEC),
        "h1": ParagraphStyle("h1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=15,
                             textColor=GRAFITE, spaceBefore=2, spaceAfter=6),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=11,
                             textColor=MARCA_TEXTO, spaceBefore=8, spaceAfter=4),
        "body": ParagraphStyle("body", parent=ss["BodyText"], fontSize=9, leading=12, **base),
        "small": ParagraphStyle("small", parent=ss["BodyText"], fontSize=7.6, leading=9.6,
                                fontName="Helvetica", textColor=TEXTO_SEC),
        "warn": ParagraphStyle("warn", parent=ss["BodyText"], fontSize=8.2, leading=10.5,
                               fontName="Helvetica-Bold", textColor=colors.HexColor("#9A6700")),
        "cell": ParagraphStyle("cell", fontSize=7.8, leading=9.6, **base),
        "cellb": ParagraphStyle("cellb", fontSize=7.8, leading=9.6, fontName="Helvetica-Bold", textColor=TEXTO),
        "kpi_v": ParagraphStyle("kpi_v", fontSize=17, leading=21, fontName="Helvetica-Bold",
                                textColor=GRAFITE, alignment=TA_CENTER),
        "kpi_l": ParagraphStyle("kpi_l", fontSize=7.6, leading=9.4, fontName="Helvetica",
                                textColor=TEXTO_SEC, alignment=TA_CENTER),
        "caption": ParagraphStyle("caption", fontSize=7.2, leading=9, fontName="Helvetica-Oblique",
                                  textColor=TEXTO_SEC, alignment=TA_CENTER),
        # página de painel por projeto
        "eyebrow": ParagraphStyle("eyebrow", fontSize=7.2, leading=9, fontName="Helvetica", textColor=TEXTO_SEC),
        "ptitle": ParagraphStyle("ptitle", fontSize=13, leading=16, fontName="Helvetica", textColor=GRAFITE),
        "pav": ParagraphStyle("pav", fontSize=20, leading=23, fontName="Helvetica-Bold", textColor=GRAFITE,
                              alignment=TA_RIGHT),
        "pstatus": ParagraphStyle("pstatus", fontSize=8.5, leading=10.5, fontName="Helvetica", textColor=TEXTO,
                                  alignment=TA_RIGHT),
        "sec": ParagraphStyle("sec", fontSize=7.6, leading=9.5, fontName="Helvetica-Bold", textColor=TEXTO_SEC,
                              spaceBefore=2, spaceAfter=4),
        "unit": ParagraphStyle("unit", fontSize=8.6, leading=11, fontName="Helvetica", textColor=TEXTO,
                               spaceBefore=2, spaceAfter=3),
        "cardt": ParagraphStyle("cardt", fontSize=8.6, leading=10.5, fontName="Helvetica", textColor=TEXTO),
        "cardv": ParagraphStyle("cardv", fontSize=10, leading=12, fontName="Helvetica", textColor=GRAFITE,
                                alignment=TA_RIGHT),
        "tiny": ParagraphStyle("tiny", fontSize=6.8, leading=8.4, fontName="Helvetica", textColor=TEXTO_SEC),
        "tinyb": ParagraphStyle("tinyb", fontSize=6.8, leading=8.4, fontName="Helvetica-Bold", textColor=TEXTO),
        "tinyr": ParagraphStyle("tinyr", fontSize=6.8, leading=8.4, fontName="Helvetica", textColor=TEXTO,
                                alignment=TA_RIGHT),
    }


def _table(data, col_widths, align_right_from: int | None = None, font_size=7.8):
    t = Table(data, colWidths=col_widths, repeatRows=1)
    style = [
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), font_size),
        ("TEXTCOLOR", (0, 0), (-1, -1), TEXTO), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, CINZA_LINHA),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("BACKGROUND", (0, 0), (-1, 0), MARCA_TEXTO), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
    ]
    for r in range(1, len(data)):
        if r % 2 == 0:
            style.append(("BACKGROUND", (0, r), (-1, r), ZEBRA))
    if align_right_from is not None:
        style.append(("ALIGN", (align_right_from, 0), (-1, -1), "RIGHT"))
    t.setStyle(TableStyle(style))
    return t


def _band_cells(t: Table, col: int, hexes: list[str]):
    """Pinta a célula da coluna `col` com a cor da faixa de avanço de cada linha (cor = status)."""
    t.setStyle(TableStyle([("BACKGROUND", (col, r + 1), (col, r + 1), colors.HexColor(h))
                           for r, h in enumerate(hexes)]))


_BRAND_CACHE: dict = {}


def _brand_image(key: str):
    if key not in _BRAND_CACHE:
        p = C.BRAND.get(key)
        _BRAND_CACHE[key] = ImageReader(str(p)) if p and Path(p).exists() else None
    return _BRAND_CACHE[key]


# =============================================================================
# Página
# =============================================================================
def _make_page_callbacks(title: str, cut_txt: str):
    stamp = datetime.now().strftime("%d/%m/%Y %H:%M")

    def cover(canv, doc):
        canv.saveState()
        canv.setFillColor(GRAFITE)
        canv.rect(0, PAGE_H - 2.6 * cm, PAGE_W, 2.6 * cm, stroke=0, fill=1)
        canv.setFillColor(MARCA)
        canv.rect(0, PAGE_H - 2.75 * cm, PAGE_W, 0.15 * cm, stroke=0, fill=1)
        logo = _brand_image("logo_completo")
        if logo is not None:
            iw, ih = logo.getSize()
            h = 1.7 * cm
            canv.drawImage(logo, PAGE_W - MARGIN - h * iw / ih, PAGE_H - 2.15 * cm, h * iw / ih, h, mask="auto")
        canv.setFillColor(colors.white)
        canv.setFont("Helvetica-Bold", 15)
        canv.drawString(MARGIN, PAGE_H - 1.45 * cm, C.APP_NAME)
        canv.setFont("Helvetica", 9.5)
        canv.drawString(MARGIN, PAGE_H - 2.0 * cm, f"{C.APP_SUBTITLE}  |  {C.BRAND['empresa']}")
        canv.setFillColor(TEXTO_SEC)
        canv.setFont("Helvetica", 7.5)
        canv.drawString(MARGIN, 0.8 * cm, f"{C.BRAND['empresa']}  •  {C.APP_NAME}  •  Emitido em {stamp}")
        canv.restoreState()

    def page(canv, doc):
        canv.saveState()
        canv.setFillColor(GRAFITE)
        canv.rect(0, PAGE_H - 1.25 * cm, PAGE_W, 1.25 * cm, stroke=0, fill=1)
        canv.setFillColor(MARCA)
        canv.rect(0, PAGE_H - 1.32 * cm, PAGE_W, 0.07 * cm, stroke=0, fill=1)
        x = MARGIN
        logo = _brand_image("logo_horizontal")
        if logo is not None:
            iw, ih = logo.getSize()
            h = 0.75 * cm
            canv.drawImage(logo, x, PAGE_H - 1.0 * cm, h * iw / ih, h, mask="auto")
            x += h * iw / ih + 0.4 * cm
        canv.setFillColor(colors.white)
        canv.setFont("Helvetica-Bold", 10)
        canv.drawString(x, PAGE_H - 0.78 * cm, title)
        canv.setFont("Helvetica", 8.5)
        canv.drawRightString(PAGE_W - MARGIN, PAGE_H - 0.78 * cm, cut_txt)
        canv.setFillColor(TEXTO_SEC)
        canv.setFont("Helvetica", 7.5)
        canv.drawString(MARGIN, 0.8 * cm, f"{C.BRAND['empresa']}  •  {C.APP_NAME}  •  Emitido em {stamp}")
        canv.drawRightString(PAGE_W - MARGIN, 0.8 * cm, f"Página {doc.page}")
        canv.restoreState()

    return cover, page


# =============================================================================
# Seções
# =============================================================================
def _kpis(items: list[tuple[str, str]], st) -> Table:
    cells = [[Paragraph(v, st["kpi_v"]), Paragraph(l, st["kpi_l"])] for l, v in items]
    w = CONTENT_W / len(cells)
    t = Table([[Table([[c[0]], [c[1]]], colWidths=[w - 8]) for c in cells]], colWidths=[w] * len(cells))
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, CINZA_LINHA),
                           ("INNERGRID", (0, 0), (-1, -1), 0.5, CINZA_LINHA),
                           ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return t


def _modelo_ref(proj: dict, fase: str) -> dict | None:
    """Modelo do desenho de referência usado na desmontagem (None quando não há)."""
    m = proj.get("modelo_ref") or {}
    return m if fase == "desmontagem" and m.get("disponivel") else None


class _Barra(Flowable):
    """Barra de avanço (trilho cinza + parte preenchida na cor da faixa), como no painel."""

    def __init__(self, width: float, pct, cor: str, height: float = 4.5):
        super().__init__()
        self.width, self.height, self.pct, self.cor = width, height, pct, cor

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.setFillColor(colors.HexColor("#E3E6EA"))
        c.roundRect(0, 0, self.width, self.height, self.height / 2, stroke=0, fill=1)
        p = max(0.0, min(100.0, float(self.pct or 0)))
        if p > 0:
            c.setFillColor(colors.HexColor(self.cor))
            c.roundRect(0, 0, max(self.width * p / 100, self.height), self.height, self.height / 2, stroke=0, fill=1)


def _ponto(cor: str) -> str:
    return f'<font color="{cor}">●</font>'


def _cor_av(av) -> str:
    return C.STATUS_COLOR[C.status_key(av)]


def _cabecalho_projeto(proj: dict, fase: str, st) -> Table:
    """Cabeçalho do painel: fase e desenho, código e rede, avanço da fase em destaque."""
    ph = proj["fases"][fase]
    ref = fase == "desmontagem"
    arquivos = (", ".join(r["arquivo"] for r in proj["referencia"]) if ref
                else (proj["plotagem"]["arquivo"] if proj.get("plotagem") else "-"))
    extra = []
    if ph.get("planejado") is not None:
        extra.append(f"planejado {fmt_pct(ph['planejado'])} · desvio {fmt_pp(ph['desvio'])}")
    if ph.get("atrasados"):
        extra.append(f"{ph['atrasados']} item(ns) atrasado(s)")
    esq = [Paragraph(escape(f"{C.PHASE_LABEL[fase].upper()} — "
                            + ("DESENHO DE REFERÊNCIA E MODELO 3D" if ref else "PROJETO E MODELO 3D DO DWG")), st["eyebrow"]),
           Paragraph(f"<b>{escape(proj['codigo'])}</b> — {escape(proj['rede'])}", st["ptitle"]),
           Paragraph(escape(arquivos + (" · " + " · ".join(extra) if extra else "")), st["small"])]
    dir_ = [Paragraph(fmt_pct(ph["avanco"]), st["pav"]),
            Paragraph(f"{_ponto(ph['cor'])} {escape(ph['status_rotulo'])}", st["pstatus"])]
    t = Table([[esq, dir_]], colWidths=[CONTENT_W * 0.8, CONTENT_W * 0.2])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 0.6, CINZA_LINHA),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return t


def _cartao(i: dict, w: float, st, pecas_h: str) -> Table:
    """Cartão de um trecho/item como no painel: nome, peças, avanço e status, barra e atividades."""
    av, cor = i["avanco"], i["cor"]
    nome = i["item"].split(" | ", 1)[1] if " | " in i["item"] else i["item"]
    pecas = ", ".join(i.get("pecas") or [])
    head = [[Paragraph(f"<b>{escape(nome)}</b>", st["cardt"]),
             Paragraph(f"<b>{fmt_pct(av)}</b>", st["cardv"])],
            [Paragraph(escape(f"{pecas_h}: {pecas}" if pecas else (i.get("fonte") or "")), st["tiny"]),
             Paragraph(f"{_ponto(cor)} {escape(i['status_rotulo'])}", st["tinyr"])]]
    inner = w - 30                           # largura útil no cartão: colunas (w - 14) menos recuos e a faixa
    rows = head + [[_Barra(inner, av, cor, 4), ""]]
    acts = i.get("atividades") or []
    if acts:
        sub = []
        for a in acts:
            v = a.get("valor")
            sub.append([Paragraph(escape(f"{a['nome']} (peso {fmt_num(a['peso'], 0)})"), st["tiny"]),
                        _Barra(inner * 0.44, v or 0, _cor_av(v or 0), 4),
                        Paragraph(fmt_pct(v, 0) if v is not None else "não lançado", st["tinyr"])])
        ta = Table(sub, colWidths=[inner * 0.38, inner * 0.48, inner * 0.14])
        ta.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
        rows.append([ta, ""])
    t = Table(rows, colWidths=[w * 0.72 - 7, w * 0.28 - 7])
    style = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("SPAN", (0, 2), (1, 2)),
             ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
             ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
             ("TOPPADDING", (0, 0), (-1, 0), 5), ("BOTTOMPADDING", (0, -1), (-1, -1), 5),
             ("BOX", (0, 0), (-1, -1), 0.5, CINZA_LINHA), ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor(cor)),
             ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FAFBFC"))]
    if acts:
        style.append(("SPAN", (0, 3), (1, 3)))
    t.setStyle(TableStyle(style))
    return t


def _painel_avanco(proj: dict, fase: str, st, w: float, colunas: bool = False) -> list:
    """Coluna 'avanço por trecho' do painel; com unidades (ex.: boosters), um grupo por unidade."""
    items = proj["fases"][fase]["itens_lista"]
    pecas_h = "Peças do modelo" if _modelo_ref(proj, fase) else "Peças do DWG"
    trechos = [i for i in items if i.get("tipo") == "trecho"]
    titulo = ("AVANÇO POR TRECHO — " + ", ".join(a["nome"].lower() for a in trechos[0]["atividades"])
              if trechos else "ITENS E AVANÇO LANÇADO")
    if not items:
        return [Paragraph(titulo, st["sec"]),
                Paragraph(escape(f"Sem itens deste projeto na aba {C.PHASE_LABEL[fase]}."), st["small"])]
    grupos: dict[str, list] = {}
    for i in items:
        grupos.setdefault(i["item"].split(" | ", 1)[0] if " | " in i["item"] else "", []).append(i)
    if colunas and len(grupos) > 1:                   # unidades lado a lado (embaixo do 3D largo)
        gw = (w - 8 * (len(grupos) - 1)) / len(grupos)
        cols = [_grupo(u, its, gw, st, pecas_h) for u, its in grupos.items()]
        t = Table([cols], colWidths=[gw + 8] * (len(cols) - 1) + [gw])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (-1, 0), (-1, 0), 0)]))
        return [Paragraph(titulo, st["sec"]), t]
    out = [Paragraph(titulo, st["sec"])]
    for u, its in grupos.items():
        out += _grupo(u, its, w, st, pecas_h)
    return out


def _grupo(u: str, its: list, w: float, st, pecas_h: str) -> list:
    out = []
    if u:
        av = round(sum(i["avanco"] or 0 for i in its) / len(its), 1)
        out.append(Paragraph(f"{_ponto(_cor_av(av))} <b>{escape(u)}</b>  <b>{fmt_pct(av)}</b>  "
                             f"{escape(C.STATUS_LABEL[C.status_key(av)])}", st["unit"]))
    for i in its:
        out += [_cartao(i, w, st, pecas_h), Spacer(1, 5)]
    return out


def _dados_desenho(proj: dict, fase: str, st, w: float) -> list:
    rec = proj.get("transcricao") or {}
    fields = [("Título no carimbo do projeto", "titulo")]
    if fase == "desmontagem":
        fields += [("Desenho de referência", "referencia")]
    fields += [("Diâmetro da tubulação (mm)", "diametro")]
    if fase == "desmontagem":                     # o peso do plano de corte é o da tubulação velha
        fields += [("Peso informado no plano de corte", "peso")]
    rows = [[Paragraph(escape(l), st["tiny"]), Paragraph(escape(str(rec[k])), st["tinyb"])]
            for l, k in fields if rec.get(k)]
    out = [Paragraph("DADOS DO DESENHO", st["sec"])]
    if rows:
        t = Table(rows, colWidths=[w * 0.34, w * 0.66])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, CINZA_LINHA),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        out.append(t)
    else:
        out.append(Paragraph("Projeto sem linha na aba Projetos da planilha de controle.", st["tiny"]))
    if rec.get("fonte"):
        out.append(Paragraph(escape("Fonte: " + str(rec["fonte"])), st["tiny"]))
    for a in proj["avisos"]:
        out.append(Paragraph(f"Atenção: {escape(a)}", st["warn"]))
    return out


def _legenda_3d(proj: dict, fase: str) -> str:
    """Legenda curta da imagem 3D (as limitações do modelo vão nas notas, no fim do relatório)."""
    ref = _modelo_ref(proj, fase)
    if ref:
        return (f"Modelo esquemático montado com as cotas do desenho {ref.get('desenho', '-')}. Trechos na cor da faixa "
                "de avanço; o que permanece em cinza claro; linhas de corte em magenta; equipamento (remoção futura) "
                "em lilás. Limitações do modelo: ver Notas.")
    m = proj.get("modelo3d") or {}
    ph = proj["fases"][fase]
    trechos = any(i.get("tipo") == "trecho" for i in ph["itens_lista"])
    cor = "Trechos na cor da faixa de avanço de cada um" if trechos else \
        f"Tubulação na cor da faixa de {C.PHASE_LABEL[fase].lower()} ({fmt_pct(ph['avanco'])})"
    return (f"{cor}; {'o que permanece' if fase == 'desmontagem' else 'fora dos trechos'} em cinza claro; demais "
            f"sólidos do DWG como contexto. Modelo 3D de {(m.get('dwg') or {}).get('arquivo', '-')} "
            f"(gerado em {m.get('gerado_em', '-')}).")


def _project_section(story, proj: dict, fase: str, st, img3d: Path | None = None):
    """Uma página por projeto, como o painel: 3D e dados do desenho à esquerda, avanço por trecho à direita."""
    story.append(_cabecalho_projeto(proj, fase, st))
    story.append(Spacer(1, 6))
    m = _modelo_ref(proj, fase) or proj.get("modelo3d") or {}
    alt = BODY_H - 2.4 * cm                                  # altura útil abaixo do cabeçalho
    iw = ih = None
    if img3d:
        iw, ih = ImageReader(str(img3d)).getSize()
    if img3d and iw / ih > 2.2:                              # 3D lado a lado (ex.: boosters): imagem larga em cima
        h = min(CONTENT_W * ih / iw, alt * 0.5)
        story.append(Image(str(img3d), width=h * iw / ih, height=h))
        story.append(Paragraph(escape(_legenda_3d(proj, fase)), st["caption"]))
        story.append(Spacer(1, 4))
        baixo = Table([[KeepInFrame(CONTENT_W * 0.64, alt - h - 1 * cm, _painel_avanco(proj, fase, st, CONTENT_W * 0.64, True), mode="shrink"),
                        KeepInFrame(CONTENT_W * 0.33, alt - h - 1 * cm, _dados_desenho(proj, fase, st, CONTENT_W * 0.33), mode="shrink")]],
                      colWidths=[CONTENT_W * 0.66, CONTENT_W * 0.34])
        baixo.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(baixo)
        return
    we, wd = CONTENT_W * 0.575, CONTENT_W * 0.405
    esq = []
    if img3d:
        h = min(we * ih / iw, alt * 0.62)
        esq += [Image(str(img3d), width=h * iw / ih, height=h), Spacer(1, 2),
                Paragraph(escape(_legenda_3d(proj, fase)), st["caption"]), Spacer(1, 4)]
    else:
        esq.append(Paragraph(escape("Modelo 3D não incluído: o painel não estava com o modelo carregado na emissão."
                                    if m.get("disponivel") else "Modelo 3D ainda não gerado para este projeto."), st["warn"]))
    esq += _dados_desenho(proj, fase, st, we)
    t = Table([[KeepInFrame(we, alt, esq, mode="shrink"),
                KeepInFrame(wd, alt, _painel_avanco(proj, fase, st, wd), mode="shrink")]],
              colWidths=[CONTENT_W - wd, wd])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(t)


def generate_pdf(payload: dict, fase: str, codes: list[str] | None = None,
                 out_dir: Path = C.REPORTS_DIR, archive_dir: Path | None = C.APP3D_RELATORIOS_DIR,
                 imagens_3d: dict[str, Path] | None = None) -> Path:
    """Gera o relatório da fase para os projetos indicados (todos quando `codes` é vazio)."""
    if fase not in C.PHASE_LABEL:
        raise ValueError(f"fase inválida: {fase}")
    projs = [p for p in payload["projetos"] if not codes or p["codigo"] in codes]
    if not projs:
        raise ValueError("nenhum projeto selecionado")
    label = C.PHASE_LABEL[fase]
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = out_dir / f"Relatorio_{label}_{stamp}.pdf"
    st = _styles()
    ctl = payload.get("controle") or {}
    cut_txt = (f"Data de corte {fmt_date(ctl.get('data_corte'))} ({ctl.get('data_corte_origem', '')})"
               if ctl.get("data_corte") else "")
    cover_cb, page_cb = _make_page_callbacks(f"Relatório de {label}", cut_txt)

    doc = BaseDocTemplate(str(path), pagesize=landscape(A4), leftMargin=MARGIN, rightMargin=MARGIN,
                          topMargin=MARGIN + 1.0 * cm, bottomMargin=MARGIN + 0.3 * cm,
                          title=f"Relatório de {label}", author=C.BRAND["empresa"])
    frame_cover = Frame(MARGIN, MARGIN + 0.3 * cm, CONTENT_W, PAGE_H - 2 * MARGIN - 2.9 * cm, id="cover")
    frame = Frame(MARGIN, MARGIN + 0.3 * cm, CONTENT_W, PAGE_H - 2 * MARGIN - 1.3 * cm, id="body")
    doc.addPageTemplates([PageTemplate(id="Cover", frames=[frame_cover], onPage=cover_cb),
                          PageTemplate(id="Body", frames=[frame], onPage=page_cb)])

    story = [Spacer(1, 0.4 * cm), Paragraph(f"Relatório de {label}", st["title"]),
             Paragraph(escape(dict((k, o) for k, _l, o in C.PHASES)[fase]), st["subtitle"]), Spacer(1, 0.3 * cm)]
    # avanço sobre os projetos DESTE relatório (média simples dos que têm itens lançados)
    vals = [p["fases"][fase]["avanco"] for p in projs if p["fases"][fase]["itens"]]
    av_rel = round(sum(vals) / len(vals), 1) if vals else None
    av_label = (f"Avanço da {label.lower()} - {projs[0]['codigo']}" if len(projs) == 1
                else f"Avanço da {label.lower()} (média dos projetos)")
    story.append(_kpis([
        (av_label, fmt_pct(av_rel)),
        ("Projetos no relatório", str(len(projs))),
        ("Itens concluídos", f"{sum(p['fases'][fase]['concluidos'] for p in projs)} de "
                             f"{sum(p['fases'][fase]['itens'] for p in projs)}"),
        ("Itens atrasados", str(sum(p["fases"][fase]["atrasados"] for p in projs))),
    ], st))
    story.append(Paragraph("Resumo por projeto", st["h2"]))
    rows = [["Projeto", "Rede (nome da pasta)", "Desenho usado", "Avanço", "Status", "Concluídos",
             "Planejado", "Desvio", "Atrasados", ""]]
    for p in projs:
        ph = p["fases"][fase]
        used = (", ".join(r["arquivo"] for r in p["referencia"]) if fase == "desmontagem"
                else (p["plotagem"]["arquivo"] if p["plotagem"] else "-"))
        rows.append([p["codigo"], Paragraph(escape(p["rede"]), st["cell"]), Paragraph(escape(used), st["cell"]),
                     fmt_pct(ph["avanco"]), ph["status_rotulo"], f"{ph['concluidos']}/{ph['itens']}",
                     fmt_pct(ph["planejado"]), fmt_pp(ph["desvio"]), str(ph["atrasados"]), ""])
    t = _table(rows, [CONTENT_W * w for w in (0.14, 0.20, 0.24, 0.06, 0.09, 0.07, 0.065, 0.065, 0.055, 0.02)])
    _band_cells(t, 9, [p["fases"][fase]["cor"] for p in projs])
    story.append(t)
    story.append(Spacer(1, 6))
    story.append(Paragraph(escape(f"Planilha de controle: {ctl.get('arquivo', '-')} (salva em "
                                  f"{ctl.get('modificado_em', '-')})."), st["small"]))
    story.append(NextPageTemplate("Body"))

    for p in projs:
        story.append(PageBreak())
        _project_section(story, p, fase, st, (imagens_3d or {}).get(p["codigo"]))

    # notas e fontes
    # notas resumidas: só o necessário para ler os números e os modelos 3D
    story.append(PageBreak())
    story.append(Paragraph("Notas", st["h1"]))
    if fase == "desmontagem":
        pesos = ", ".join(f"{e['nome']} {fmt_num(e['peso'], 0)}" for e in ctl.get("atividades_trecho_desmontagem", []))
        notes = [f"Avanço do trecho = soma de (atividade x peso) / soma dos pesos (aba Atividades Desmontagem: {pesos}). "
                 "Trechos marcados pelo usuário entre as linhas de corte."]
    else:
        pesos = ", ".join(f"{e['nome']} {fmt_num(e['peso'], 0)}" for e in ctl.get("atividades_trecho", []))
        notes = [f"Avanço do trecho = soma de (atividade x peso) / soma dos pesos (aba Atividades: {pesos}). "
                 "Trechos associados às peças do DWG."]
    notes += [
        "Avanço do projeto = média simples dos itens; avanço do relatório = média simples dos projetos. "
        "Faixas: 0% Não Iniciado; 1-30% Baixo; 31-70% Médio; 71-99% Alto; 100% Concluído.",
        "Origem dos dados: somente os desenhos das pastas dos projetos e a planilha de controle "
        "(APP_3D/controle_avanco.xlsx). Imagens 3D capturadas do painel na emissão, com os valores salvos.",
    ]
    for p in projs:
        ref = _modelo_ref(p, fase)
        if ref:
            est = [x["handle"] for x in ref.get("pecas_tubulacao") or [] if x.get("estimado")]
            notes.append(f"{p['codigo']} — modelo 3D esquemático ({ref.get('desenho', '-')}): "
                         + " ".join(ref.get("avisos") or [])
                         + (f" Peças estimadas (sem cota no desenho): {', '.join(est)}." if est else ""))
    for n in notes:
        story.append(Paragraph(f"• {escape(n)}", st["small"]))
    story.append(Paragraph("Arquivos usados", st["h2"]))
    rows = [["Projeto", "Arquivo", "Pasta", "Modificado em"]]
    for p in projs:
        files = p["referencia"] if fase == "desmontagem" else [f for f in (p["dwg"], p["plotagem"]) if f]
        for f in files:
            rows.append([p["codigo"], Paragraph(escape(f["arquivo"]), st["cell"]),
                         Paragraph(escape(f["pasta"]), st["cell"]), f["modificado_em"]])
    story.append(_table(rows, [CONTENT_W * w for w in (0.16, 0.36, 0.36, 0.12)]))
    for w in ctl.get("avisos", []):
        story.append(Paragraph(f"Aviso da planilha: {escape(w)}", st["small"]))

    doc.build(story)
    log.info("Relatório gerado: %s", path)
    if archive_dir is not None:
        try:
            archive_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, archive_dir / path.name)
        except OSError as exc:
            log.warning("Não foi possível arquivar o relatório em %s: %s", archive_dir, exc)
    return path
