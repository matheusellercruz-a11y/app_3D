"""
Relatório PDF por fase (ReportLab), em A4 paisagem.

    Relatório de Desmontagem  desenho de referência de cada projeto + itens do plano de corte
    Relatório de Montagem     plotagem do DWG de cada projeto + etapas da tubulação

Estrutura: capa com o resumo -> uma seção por projeto (dados transcritos com a fonte,
desenho(s), itens) -> notas de cálculo e lista dos arquivos usados.
O relatório só mostra o que está nos desenhos e na planilha de controle.
"""
from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether, NextPageTemplate,
                                PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle)

from . import config as C
from . import projetos as P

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
        "caption": ParagraphStyle("caption", fontSize=7.6, leading=9.5, fontName="Helvetica-Oblique",
                                  textColor=TEXTO_SEC, alignment=TA_CENTER),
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


def _model3d(proj: dict, fase: str, img: Path | None, st) -> list:
    """Página com a imagem do modelo 3D capturada no painel na emissão.

    Montagem: sólidos do DWG. Desmontagem: modelo montado com as cotas do desenho de referência, quando houver.
    """
    ref = _modelo_ref(proj, fase)
    m = ref or proj.get("modelo3d") or {}
    ph = proj["fases"][fase]
    titulo = "modelo 3D do desenho de referência" if ref else "modelo 3D do DWG"
    out = [PageBreak(), Paragraph(escape(f"{proj['codigo']} — {titulo}"), st["h2"])]
    if not img:
        msg = ("Modelo 3D não incluído: o painel não estava com o modelo carregado na emissão."
               if m.get("disponivel") else "Modelo 3D ainda não gerado para este projeto.")
        return out + [Paragraph(escape(msg), st["warn"])]
    out += _image(img, PAGE_H - 2 * MARGIN - 4.4 * cm)
    if ref:
        est = [x["handle"] for x in ref.get("pecas_tubulacao") or [] if x.get("estimado")]
        out.append(Paragraph(escape(
            f"Trechos na cor da faixa de avanço de cada um; tubulação fora dos trechos em cinza claro; linhas de "
            f"corte em magenta; equipamento a ser removido futuramente em lilás (esquemático). Modelo esquemático "
            f"montado com as cotas escritas no desenho {ref.get('desenho', '-')} ({ref.get('regiao', '-')}), "
            f"gerado em {ref.get('gerado_em', '-')}. " + " ".join(ref.get("avisos") or [])
            + (f" Peças estimadas (sem cota no desenho): {', '.join(est)}." if est else "")), st["caption"]))
        return out
    tub = m.get("tubulacao") or {}
    out.append(Paragraph(escape(
        f"Tubulação na cor da faixa de {C.PHASE_LABEL[fase].lower()}: {fmt_pct(ph['avanco'])} — {ph['status_rotulo']}. "
        f"Demais sólidos do DWG em cinza (contexto). Modelo gerado em {m.get('gerado_em', '-')} a partir de "
        f"{(m.get('dwg') or {}).get('arquivo', '-')} (modificado em {(m.get('dwg') or {}).get('modificado_em', '-')}); "
        f"{m.get('solidos', '-')} sólidos 3D. Tubulação: {', '.join(tub.get('layers') or []) or '-'} "
        f"({tub.get('solidos', 0)} sólidos)."), st["caption"]))
    return out


def _image(png: Path, max_h: float) -> list:
    ir = ImageReader(str(png))
    iw, ih = ir.getSize()
    w = CONTENT_W
    h = w * ih / iw
    if h > max_h:
        h, w = max_h, max_h * iw / ih
    return [Image(str(png), width=w, height=h), Spacer(1, 3)]


def _drawing(pdf: Path, page: int, caption: str, st, max_h: float) -> list:
    png = P.render_page(pdf, page, C.RENDER_WIDTHS[-1])
    ir = ImageReader(str(png))
    iw, ih = ir.getSize()
    w = CONTENT_W
    h = w * ih / iw
    if h > max_h:
        h, w = max_h, max_h * iw / ih
    return [Image(str(png), width=w, height=h), Spacer(1, 3), Paragraph(escape(caption), st["caption"])]


def _project_section(story, proj: dict, fase: str, st, img3d: Path | None = None):
    ph = proj["fases"][fase]
    rec = proj.get("transcricao") or {}
    story.append(Paragraph(escape(f"{proj['codigo']} — {proj['rede']}"), st["h1"]))
    story.append(_kpis([
        ("Avanço da " + C.PHASE_LABEL[fase].lower(), fmt_pct(ph["avanco"])),
        ("Status", escape(ph["status_rotulo"])),
        ("Itens concluídos", f"{ph['concluidos']} de {ph['itens']}"),
        ("Planejado na data de corte", fmt_pct(ph["planejado"])),
        ("Desvio", fmt_pp(ph["desvio"])),
        ("Itens atrasados", str(ph["atrasados"])),
    ], st))

    # dados transcritos dos desenhos
    story.append(Paragraph("Dados do desenho", st["h2"]))
    rows = [["Campo", "Conteúdo"]]
    fields = [("Título no carimbo do projeto", "titulo")]
    if fase == "desmontagem":
        fields += [("Desenho de referência", "referencia"),
                   ("Título no carimbo do desenho de referência", "titulo_referencia")]
    fields += [("Diâmetro da tubulação (mm)", "diametro")]
    if fase == "desmontagem":                     # o peso do plano de corte é o da tubulação velha
        fields += [("Peso informado no plano de corte", "peso")]
    fields += [("Fonte", "fonte")]
    for label, k in fields:
        if rec.get(k):
            rows.append([label, Paragraph(escape(str(rec[k])), st["cell"])])
    if len(rows) == 1:
        rows.append(["-", Paragraph("Projeto sem linha na aba Projetos da planilha de controle.", st["cell"])])
    story.append(_table(rows, [CONTENT_W * 0.26, CONTENT_W * 0.74]))
    for a in proj["avisos"]:
        story.append(Paragraph(f"Atenção: {escape(a)}", st["warn"]))

    # itens
    story.append(Paragraph("Itens e avanço lançado", st["h2"]))
    items = ph["itens_lista"]
    head = ["Item", "Fonte no desenho", "Avanço", "Status", "Início\nprevisto", "Data\nprevista",
            "Início\nreal", "Data\nrealizada", "Desvio", "Observação", ""]
    widths = [0.12, 0.24, 0.06, 0.09, 0.065, 0.065, 0.065, 0.065, 0.065, 0.13, 0.02]
    rows = [head]
    for i in items:
        rows.append([Paragraph(f"<b>{escape(i['item'])}</b>{' (atrasado)' if i['atrasado'] else ''}", st["cell"]),
                     Paragraph(escape(i["fonte"]), st["cell"]), fmt_pct(i["avanco"]), i["status_rotulo"],
                     fmt_date(i["ini_prev"]), fmt_date(i["fim_prev"]), fmt_date(i["ini_real"]),
                     fmt_date(i["fim_real"]), fmt_pp(i["desvio"]), Paragraph(escape(i["observacao"]), st["cell"]), ""])
    if not items:
        rows.append(["-", Paragraph(f"Sem itens deste projeto na aba {C.PHASE_LABEL[fase]}.", st["cell"])]
                    + [""] * 9)
    t = _table(rows, [CONTENT_W * w for w in widths])
    if items:
        _band_cells(t, 10, [i["cor"] for i in items])
    story.append(t)
    if items:
        trechos = [i for i in items if i.get("tipo") == "trecho"]
        if trechos:                                   # fase por trecho: atividades lado a lado
            acts = trechos[0]["atividades"]
            titulo = Paragraph("Avanço por trecho", st["h2"])
            pecas_h = "Peças do modelo" if _modelo_ref(proj, fase) else "Peças do DWG"
            rows = [["Trecho", pecas_h] + [f"{a['nome']}\n(peso {fmt_num(a['peso'], 0)})" for a in acts]
                    + ["Avanço", "Status", ""]]
            for i in trechos:
                rows.append([Paragraph(f"<b>{escape(i['item'])}</b>", st["cell"]),
                             Paragraph(escape(", ".join(i.get("pecas") or []) or "-"), st["cell"])]
                            + [fmt_pct(a["valor"], 0) if a["valor"] is not None else "não lançado"
                               for a in i["atividades"]]
                            + [fmt_pct(i["avanco"]), i["status_rotulo"], ""])
            w_act = 0.4 / max(len(acts), 1)
            t = _table(rows, [CONTENT_W * w for w in [0.18, 0.2] + [w_act] * len(acts) + [0.08, 0.1, 0.02]],
                       align_right_from=2)
            _band_cells(t, len(rows[0]) - 1, [i["cor"] for i in trechos])
            story.append(KeepTogether([titulo, t]))     # título e tabela na mesma página
        for i in [i for i in items if fase == "montagem" and i.get("tipo") != "trecho"]:
            rows = [["Etapa da montagem", "Peso (%)", f"Lançado - {i['item']}"]]
            for a in i["atividades"]:
                rows.append([a["nome"], fmt_num(a["peso"], 0), fmt_pct(a["valor"], 0) if a["valor"] is not None else "não lançado"])
            story.append(Spacer(1, 6))
            story.append(_table(rows, [CONTENT_W * 0.25, CONTENT_W * 0.1, CONTENT_W * 0.2], align_right_from=1))

    # modelo 3D (imagem do painel) e desenho(s) - uma página por folha para manter a legibilidade
    story += _model3d(proj, fase, img3d, st)
    for pg in proj["fases"][fase]["paginas"]:
        pdf = P.source_pdf(proj, pg["tipo"], pg["indice"])
        if pdf is None:
            continue
        story.append(PageBreak())
        story.append(Paragraph(escape(f"{proj['codigo']} — "
                                      f"{'desenho de referência' if fase == 'desmontagem' else 'projeto (plotagem do DWG)'}"),
                               st["h2"]))
        info = (proj["referencia"][pg["indice"]] if pg["tipo"] == "referencia" else proj["plotagem"])
        prefix = "" if pg["rotulo"] == info["arquivo"] else f"{pg['rotulo']}  •  "
        caption = f"{prefix}arquivo {info['arquivo']}  •  modificado em {info['modificado_em']}"
        story += _drawing(pdf, pg["pagina"], caption, st, PAGE_H - 2 * MARGIN - 3.6 * cm)
    if not proj["fases"][fase]["paginas"]:
        story.append(Paragraph("Desenho não encontrado na pasta do projeto para esta fase.", st["warn"]))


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
    story.append(PageBreak())
    story.append(Paragraph("Notas de cálculo", st["h1"]))
    notes = [
        "Origem dos dados: somente os desenhos das pastas dos projetos e a planilha de controle "
        "(APP_3D/controle_avanco.xlsx). Os dados transcritos dos desenhos indicam a fonte (carimbo, nota ou folha).",
        "Desmontagem por trecho (aba Trechos Desmontagem): trechos marcados pelo usuário entre as linhas de corte "
        "sobre o desenho de referência; avanço do trecho = soma de (atividade x peso) / soma dos pesos, com os pesos "
        "da aba Atividades Desmontagem: " + ", ".join(f"{e['nome']} {fmt_num(e['peso'], 0)}"
                                                       for e in ctl.get("atividades_trecho_desmontagem", [])) + ".",
        "Desmontagem sem trechos (aba Desmontagem): itens do plano de corte (Corte 1, Corte 2 e retirada do "
        "trecho); o avanço de cada item é o percentual lançado na planilha.",
        "Modelo 3D da desmontagem: montado pelo app somente com as cotas escritas no desenho de referência, as "
        "curvas da lista de material e as direções do isométrico (o desenho é escaneado e fora de escala). O raio "
        "das curvas não é cotado (curvas como esferas) e o corpo do equipamento não é modelado; peças sem cota no "
        "desenho são marcadas como estimadas.",
        "Montagem por trecho (aba Trechos): trechos marcados entre as linhas de corte e associados às peças do DWG; "
        "avanço do trecho = soma de (atividade x peso) / soma dos pesos, com os pesos da aba Atividades: "
        + ", ".join(f"{e['nome']} {fmt_num(e['peso'], 0)}" for e in ctl.get("atividades_trecho", [])) + ".",
        "Montagem sem trechos (aba Montagem): avanço = soma de (etapa x peso) / soma dos "
        "pesos, com os pesos da aba Etapas: " + ", ".join(f"{e['nome']} {fmt_num(e['peso'], 0)}"
                                                          for e in ctl.get("etapas_montagem", [])) + ".",
        "Modelo 3D: sólidos 3D do DWG do projeto, exportados pelo AutoCAD instalado (nenhuma geometria é criada "
        "pelo app). Tubulação = grupo de sólidos (layer e cor do DWG) que contém as peças com o diâmetro informado "
        "no plano de corte; ela recebe a cor da faixa de avanço da fase. Os demais sólidos aparecem em cinza.",
        "Avanço do projeto na fase = média simples dos itens (os desenhos não definem pesos entre itens). "
        "Avanço da fase = média simples dos projetos.",
        "Planejado = distribuição linear entre Início Previsto e Data Prevista na data de corte; sem essas duas "
        "datas o planejado não é calculado. Atrasado = Data Prevista anterior à data de corte e avanço abaixo de 100%.",
        "Faixas de status: 0% Não Iniciado; 1-30% Baixo; 31-70% Médio; 71-99% Alto; 100% Concluído.",
    ]
    for n in notes:
        story.append(Paragraph(f"• {escape(n)}", st["body"]))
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
