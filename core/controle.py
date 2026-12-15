"""
Planilha de controle do avanço: APP_3D/controle_avanco.xlsx

Abas:
    Projetos     dados transcritos dos desenhos (com a fonte de cada um)
    Desmontagem  itens do plano de corte: Corte 1, Corte 2 e retirada do trecho; 1 % por item
    Montagem     tubulação do projeto (DWG), com o % de cada etapa da especificação
    Etapas       pesos das etapas da montagem (especificação: 20/40/20/10/5/5)
    Parametros   data de corte (vazia = hoje)
    LEIA-ME      instruções

Cálculos:
    desmontagem do item  = % lançado
    montagem do item     = Σ(etapa × peso) / Σ pesos
    avanço do projeto    = média simples dos itens da fase (os desenhos não definem pesos entre itens)
    avanço da fase       = média simples dos projetos com itens lançados na planilha
    planejado            = linear entre Início Previsto e Data Prevista, na data de corte
                           (sem as duas datas o planejado não é calculado)
    atrasado             = Data Prevista anterior à data de corte e avanço < 100 %
"""
from __future__ import annotations

import logging
import re
import threading
from datetime import date, datetime
from pathlib import Path

from . import config as C
from .projetos import norm

log = logging.getLogger("pipetrack.controle")


class PlanilhaInvalida(Exception):
    """Planilha de controle com estrutura inválida (mensagem amigável)."""


# =============================================================================
# Transcrição dos desenhos (semente da planilha; depois disso, vale o que está na planilha)
# Lida em 11/12/2026 dos PDFs das pastas PJ-USIMINAS-UMSA-0054/0055/0056.
# =============================================================================
SEMENTE = [
    {
        "projeto": "PJ-USIMINAS-UMSA-0054",
        "titulo": "SISTEMA DE GÁS E COMBUSTÍVEL / LDG 05 - CALDEIRA 140 - DN 1200",
        "referencia": "ZU-8300-M-0001131",
        "titulo_referencia": "SISTEMA DE GÁS E COMBUSTÍVEL / SISTEMA DE TUBULAÇÃO EM GERAL / LDG GERAL / "
                             "REDE LDG 05 CALDEIRA 140 DN 1200 SAL-15 / ISOMÉTRICO 1/2",
        "diametro": 1200,
        "peso": "PESO APROXIMADO TUBULAÇÃO VELHA: TRECHO 1: 1870KG",
        "fonte": "PJ-USIMINAS-UMSA-0054: carimbo, folha 01/02 (nota 2 - desenho de referência) e folha 02/02 "
                 "(plano de corte). ZU-8300-M-0001131: carimbo.",
    },
    {
        "projeto": "PJ-USIMINAS-UMSA-0055",
        "titulo": "SISTEMA DE GÁS E COMBUSTÍVEL / REDE SAÍDA BOOSTER LDG - DN 1200",
        "referencia": "ZU-8300-M-0001179",
        "titulo_referencia": "SISTEMA DE GÁS E COMBUSTÍVEL / SISTEMA DE TUBULAÇÃO EM GERAL / LDG GERAL / "
                             "REDE LDG SAÍDA BOOSTER LDG - DN 1200 / ISOMÉTRICO",
        "diametro": 1200,
        "peso": "PESO APROXIMADO TUBULAÇÃO VELHA: TRECHO 1: 2685KG",
        "fonte": "PJ-USIMINAS-UMSA-0055: carimbo, folha 01/02 (nota 2 - desenho de referência) e folha 02/02 "
                 "(plano de corte). ZU-8300-M-0001179: carimbo.",
    },
    {
        "projeto": "PJ-USIMINAS-UMSA-0056",
        "titulo": "SISTEMA DE GÁS E COMBUSTÍVEL / U-309 - BOOSTER FAN DE O.G",
        "referencia": "ZU-8300-M-0001179",
        "titulo_referencia": "SISTEMA DE GÁS E COMBUSTÍVEL / SISTEMA DE TUBULAÇÃO EM GERAL / LDG GERAL / "
                             "REDE LDG SAÍDA BOOSTER LDG - DN 1200 / ISOMÉTRICO",
        "diametro": 800,
        "peso": "PESO APROXIMADO: 375KG",
        "fonte": "PJ-USIMINAS-UMSA-0056: carimbo e folha XX (plano de corte). Esta folha não cita desenho de "
                 "referência: foi usado o arquivo da pasta DESENHO DE REFERÊNCIA (ZU-8300-M-0001179, carimbo).",
    },
]

# =============================================================================
# Trechos da montagem: marcados pelo usuário sobre o modelo 3D (11/12/2026), entre as linhas de
# corte, e associados às peças (sólidos) do DWG cujos limites coincidem com essas linhas.
# Peças identificadas pelo handle do sólido no DWG.
# =============================================================================
TRECHO_FONTE = "Trecho marcado pelo usuário sobre o modelo 3D em 11/12/2026 (peças do DWG entre as linhas de corte)"
SEMENTE_TRECHOS = [
    {"projeto": "PJ-USIMINAS-UMSA-0054", "trecho": "Trecho 1 - curva", "pecas": "3A884"},
    {"projeto": "PJ-USIMINAS-UMSA-0054", "trecho": "Trecho 2 - reto", "pecas": "1CA56"},
    {"projeto": "PJ-USIMINAS-UMSA-0054", "trecho": "Trecho 3 - curva", "pecas": "2CFFD, 2CFE8, 2D001"},
    {"projeto": "PJ-USIMINAS-UMSA-0055", "trecho": "Trecho 1 - curva", "pecas": "1773F, 17733, 17736"},
    {"projeto": "PJ-USIMINAS-UMSA-0055", "trecho": "Trecho 2 - reto", "pecas": "17743"},
    {"projeto": "PJ-USIMINAS-UMSA-0055", "trecho": "Trecho 3 - curva", "pecas": "1DADF, 1DADC, 1DAE7"},
    # 0056: linhas de corte marcadas em 14/12/2026. De baixo para cima: início da redução (104C6) |
    # curva inferior | reto inclinado | curva superior | flange 32657. O ramal DN500 (1265F, 12677,
    # 1266E) foi separado na junção com o tubo principal e fica fora dos trechos, como as pontas.
    {"projeto": "PJ-USIMINAS-UMSA-0056", "trecho": "Trecho 1 - curva", "pecas": "104C2, 104BA, 12631",
     "fonte": TRECHO_FONTE.replace("11/12/2026", "14/12/2026")},
    {"projeto": "PJ-USIMINAS-UMSA-0056", "trecho": "Trecho 2 - reto", "pecas": "32DAC, 10416",
     "fonte": TRECHO_FONTE.replace("11/12/2026", "14/12/2026")},
    {"projeto": "PJ-USIMINAS-UMSA-0056", "trecho": "Trecho 3 - curva", "pecas": "12627, 103F4, 32657",
     "fonte": TRECHO_FONTE.replace("11/12/2026", "14/12/2026")},
]
# Atividades de cada trecho (pedido do usuário). Sem pesos informados: pesos iguais (editáveis na aba).
DEFAULT_ATIVIDADES = [("Posicionamento", 1.0), ("Ajuste", 1.0), ("Solda", 1.0)]

# Trechos da DESMONTAGEM: marcados pelo usuário sobre o desenho de referência (14/12/2026), entre as
# linhas de corte. Peças do modelo 3D montado das cotas desse desenho (core/isometrico.py).
TRECHO_FONTE_DESM = "Trecho marcado pelo usuário sobre o desenho de referência {ref} em 14/12/2026 (linhas de corte)"
FONTE_56_DESM = ("Plano de corte PJ-USIMINAS-UMSA-0056 (folha XX): CORTE 1 e CORTE 2; cotas 840, 560, curva 50°, "
                 "2028; PESO APROXIMADO: 375KG. Ramal DN 500 (1265F, 12677, 1266E) permanece e divisão em 2 "
                 "trechos no reto 32DAC (~37% a partir da curva inferior), informados pelo usuário em 14/12/2026.")
SEMENTE_TRECHOS_DESM = [
    {"projeto": "PJ-USIMINAS-UMSA-0054", "trecho": "Trecho 1 - até a entrada do equipamento", "pecas": "C1, R2, C2, R3",
     "fonte": TRECHO_FONTE_DESM.format(ref="ZU-8300-M-0001131")},
    {"projeto": "PJ-USIMINAS-UMSA-0054", "trecho": "Trecho 2 - saída do equipamento", "pecas": "R4, C3",
     "fonte": TRECHO_FONTE_DESM.format(ref="ZU-8300-M-0001131")},
    {"projeto": "PJ-USIMINAS-UMSA-0055", "trecho": "Trecho 1 - até a entrada do equipamento", "pecas": "C1, R2, C2, R3, R4",
     "fonte": TRECHO_FONTE_DESM.format(ref="ZU-8300-M-0001179")},
    {"projeto": "PJ-USIMINAS-UMSA-0055", "trecho": "Trecho 2 - saída do equipamento", "pecas": "R5, C3",
     "fonte": TRECHO_FONTE_DESM.format(ref="ZU-8300-M-0001179")},
    # 0056: o plano de corte do projeto (folha XX) define UM trecho, entre o CORTE 1 e o CORTE 2. Sem modelo
    # do trecho existente: usa as peças DN 800 do modelo do DWG. O ramal DN 500 (1265F, 12677, 1266E)
    # PERMANECE (informado pelo usuário em 14/12/2026) e fica fora do trecho.
    # Divisão em 2 trechos marcada pelo usuário sobre o modelo 3D (14/12/2026): linha no reto inclinado
    # 32DAC, a ~37% do comprimento a partir da curva inferior (posição lida na imagem: aproximada).
    # "32DAC:0-37" = parte da peça entre 0% e 37% do seu eixo, medido a partir da ponta mais baixa.
    # Boosters idênticos (informado pelo usuário em 15/12/2026). Só o Booster 1 e o Booster 2 serão trocados
    # (o Booster 3 foi retirado pelo usuário em 15/12/2026). Cada booster tem o SEU trecho removido; o resto
    # aparece no 3D como "permanece" (informado pelo usuário em 15/12/2026):
    #   Booster 1: Trecho 1 - superior (o trecho inferior permanece).
    #   Booster 2: Trecho 2 - inferior, marcado pelo usuário sobre o 3D do Booster 2 entre uma linha no reto
    #   inclinado 10416, a ~28% do seu eixo a partir de baixo (posição lida na imagem: aproximada), e o início
    #   da redução 104C6 (a redução e o 104BE permanecem).
    # Nome "Booster N | Trecho ...": o painel agrupa pelo texto antes de " | " (um 3D por booster).
    {"projeto": "PJ-USIMINAS-UMSA-0056", "trecho": "Booster 1 | Trecho 1 - superior",
     "pecas": "32653, 32657, 103F4, 12627, 10416, 32DAC:37-100",
     "fonte": FONTE_56_DESM + " Boosters idênticos; serão trocados só o Booster 1 e o Booster 2; no Booster 1"
                              " o trecho inferior permanece (informado pelo usuário em 15/12/2026)."},
    {"projeto": "PJ-USIMINAS-UMSA-0056", "trecho": "Booster 2 | Trecho 2 - inferior",
     "pecas": "10416:0-28, 32DAC, 12631, 104BA, 104C2",
     "fonte": FONTE_56_DESM + " Boosters idênticos; serão trocados só o Booster 1 e o Booster 2. Booster 2:"
                              " removido o trecho inferior, entre a linha no reto 10416 (~28% a partir de baixo,"
                              " lida na imagem: aproximada) e o início da redução 104C6, marcado pelo usuário"
                              " em 15/12/2026."},
]
# Trechos divididos ou renomeados depois de criados: (projeto, trecho antigo) -> trechos novos. Na migração,
# a linha antiga vira as novas, que herdam os % e as datas já lançados. O avanço lançado antes dos
# boosters fica com o Booster 1.
DIVISOES_TRECHOS_DESM = {
    ("PJ-USIMINAS-UMSA-0056", "Trecho 1 - entre o Corte 1 e o Corte 2"): ["Booster 1 | Trecho 1 - superior"],
    ("PJ-USIMINAS-UMSA-0056", "Trecho 1 - superior"): ["Booster 1 | Trecho 1 - superior"],
    # Booster 2 passou a remover o trecho inferior (usuário, 15/12/2026)
    ("PJ-USIMINAS-UMSA-0056", "Booster 2 | Trecho 1 - superior"): ["Booster 2 | Trecho 2 - inferior"],
}
# Trechos da semente acrescentados a projetos que já têm trechos (só se faltarem na planilha)
ACRESCIMOS_TRECHOS_DESM = {("PJ-USIMINAS-UMSA-0056", "Booster 2 | Trecho 2 - inferior")}
# Trechos retirados pelo usuário (15/12/2026): Booster 3 e o trecho inferior do Booster 1, que permanece. A
# migração apaga a linha só se ela estiver sem lançamento (0%, sem data); com lançamento, fica e o log avisa.
REMOCOES_TRECHOS_DESM = {("PJ-USIMINAS-UMSA-0056", t) for t in (
    "Trecho 2 - inferior", "Booster 1 | Trecho 2 - inferior",
    "Booster 3 | Trecho 1 - superior", "Booster 3 | Trecho 2 - inferior")}
# Passos de cada trecho da desmontagem (pedido do usuário). Sem pesos informados: pesos iguais (editáveis).
DEFAULT_ATIV_DESM = [("Marcação", 1.0), ("Corte", 1.0), ("Retirada", 1.0)]

# Configuração dos trechos de cada fase
TRECHO_CFG = {
    "montagem": {"aba": "Trechos", "aba_ativ": "Atividades", "ativ": DEFAULT_ATIVIDADES, "semente": SEMENTE_TRECHOS,
                 "fonte": TRECHO_FONTE, "pecas": "Peças do DWG (handle)", "aba_itens": "Montagem"},
    "desmontagem": {"aba": "Trechos Desmontagem", "aba_ativ": "Atividades Desmontagem", "ativ": DEFAULT_ATIV_DESM,
                    "semente": SEMENTE_TRECHOS_DESM, "fonte": TRECHO_FONTE_DESM.format(ref="de referência"),
                    "pecas": "Peças do modelo de referência", "aba_itens": "Desmontagem",
                    "divisoes": DIVISOES_TRECHOS_DESM, "acrescimos": ACRESCIMOS_TRECHOS_DESM,
                    "remocoes": REMOCOES_TRECHOS_DESM},
}
PECAS_LABELS = ("Peças do DWG (handle)", "Peças do DWG", "Peças do modelo de referência", "Peças", "Pecas")
TRECHO_COLS_BASE = [("projeto", "Projeto"), ("trecho", "Trecho"), ("pecas", "Peças do DWG (handle)"),
                    ("fonte", "Fonte")]

PROJ_COLS = [("projeto", "Projeto"), ("titulo", "Título no carimbo do projeto"),
             ("referencia", "Desenho de referência"),
             ("titulo_referencia", "Título no carimbo do desenho de referência"),
             ("diametro", "Diâmetro da tubulação (mm)"), ("peso", "Peso informado no plano de corte"),
             ("fonte", "Fonte")]
DATE_COLS = [("ini_prev", "Início Previsto"), ("fim_prev", "Data Prevista"),
             ("ini_real", "Início Real"), ("fim_real", "Data Realizada")]
DESM_COLS = ([("projeto", "Projeto"), ("item", "Item"), ("fonte", "Fonte no desenho"),
              ("avanco", "Avanço (%)")] + DATE_COLS + [("observacao", "Observação")])


def mont_cols(stages):
    return ([("projeto", "Projeto"), ("item", "Item"), ("fonte", "Fonte no desenho")]
            + [(f"etapa:{i}", f"{label} (%)") for i, (label, _w) in enumerate(stages)]
            + DATE_COLS + [("observacao", "Observação")])


def trecho_cols(atividades, pecas_label="Peças do DWG (handle)"):
    base = [(k, pecas_label if k == "pecas" else l) for k, l in TRECHO_COLS_BASE]
    return (base + [(f"etapa:{i}", f"{label} (%)") for i, (label, _w) in enumerate(atividades)]
            + DATE_COLS + [("observacao", "Observação")])


HIST_COLS = [("quando", "Data/hora"), ("projeto", "Projeto"), ("trecho", "Trecho"), ("atividade", "Atividade"),
             ("de", "De (%)"), ("para", "Para (%)"), ("origem", "Origem"), ("fase", "Fase")]


DEFAULT_STAGES = [(label, w) for _k, label, w in C.STAGES]


# =============================================================================
# Criação da planilha
# =============================================================================
def _write_sheet(ws, cols, rows, widths, inputs=()):
    """Escreve cabeçalho + linhas com o estilo da planilha de controle (células verdes = preenchimento)."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    head_fill = PatternFill("solid", fgColor="1B1B1B")
    input_fill = PatternFill("solid", fgColor="F3F8EC")
    input_head = PatternFill("solid", fgColor="4E7F14")
    thin = Side(style="thin", color="D5D9DE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    ws.append([label for _k, label in cols])
    for r in rows:
        ws.append([r.get(k) for k, _l in cols])
    for j, c in enumerate(ws[1], start=1):
        c.fill = input_head if cols[j - 1][0] in inputs or cols[j - 1][0].startswith("etapa:") else head_fill
        c.font = Font(bold=True, color="FFFFFF")
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.row_dimensions[1].height = 34
    for j, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(j)].width = w
    for row in ws.iter_rows(min_row=2, max_row=max(ws.max_row, 2)):
        for j, c in enumerate(row, start=1):
            key = cols[j - 1][0]
            c.border = border
            c.alignment = Alignment(vertical="center", wrap_text=True)
            if key in inputs or key.startswith("etapa:"):
                c.fill = input_fill
            if key in dict(DATE_COLS):
                c.number_format = "DD/MM/YYYY"
    ws.freeze_panes = "C2"


def _pct_validation(ws, cols):
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    dv = DataValidation(type="decimal", operator="between", formula1="0", formula2="100",
                        showErrorMessage=True, errorTitle="Percentual inválido",
                        error="Informe o avanço entre 0 e 100.")
    ws.add_data_validation(dv)
    for j, (k, _l) in enumerate(cols, start=1):
        if k == "avanco" or k.startswith("etapa:"):
            col = get_column_letter(j)
            dv.add(f"{col}2:{col}200")


def _add_trecho_sheet(wb, fase: str) -> None:
    """Abas de trechos e de atividades de uma fase (e a aba Historico, se faltar)."""
    cfg = TRECHO_CFG[fase]
    dates_inputs = {k for k, _l in DATE_COLS} | {"observacao"}
    tcols = trecho_cols(cfg["ativ"], cfg["pecas"])
    rows = [{"fonte": cfg["fonte"], **t, **{f"etapa:{i}": 0 for i in range(len(cfg["ativ"]))}}
            for t in cfg["semente"]]
    base = _sheet(wb, cfg["aba_itens"])
    pos = wb.sheetnames.index(base.title) + 1 if base is not None else len(wb.sheetnames)
    ws = wb.create_sheet(cfg["aba"], pos)
    _write_sheet(ws, tcols, rows, [24, 30, 26, 40] + [14] * len(cfg["ativ"]) + [13, 13, 13, 13, 40],
           inputs=dates_inputs | {"pecas"})
    _pct_validation(ws, tcols)
    ws = wb.create_sheet(cfg["aba_ativ"], pos + 1)
    _write_sheet(ws, [("atividade", "Atividade do trecho"), ("peso", "Peso relativo")],
           [{"atividade": l, "peso": w} for l, w in cfg["ativ"]], [28, 14], inputs={"peso"})
    if _sheet(wb, "Historico") is None:
        ws = wb.create_sheet("Historico")
        _write_sheet(ws, HIST_COLS, [], [18, 24, 30, 18, 10, 10, 14, 14])
        ws.delete_rows(2)                   # sem linha vazia: o histórico começa na linha 2


def _add_trecho_sheets(wb) -> None:
    """Abas de trechos das duas fases (montagem e desmontagem) e a aba Historico."""
    for fase in ("montagem", "desmontagem"):
        _add_trecho_sheet(wb, fase)


def create_template(path: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    sheet, pct_validation = _write_sheet, _pct_validation

    wb = Workbook()
    ws = wb.active
    ws.title = "Projetos"
    sheet(ws, PROJ_COLS, SEMENTE, [24, 46, 20, 60, 14, 44, 70])

    desm_rows, mont_rows = [], []
    with_trechos = {t["projeto"] for t in SEMENTE_TRECHOS}
    with_trechos_desm = {t["projeto"] for t in SEMENTE_TRECHOS_DESM}
    for p in SEMENTE:
        if p["projeto"] not in with_trechos_desm:  # senão: acompanhada pela aba Trechos Desmontagem
            for item in ("Corte 1", "Corte 2"):
                desm_rows.append({"projeto": p["projeto"], "item": item, "fonte": f"Plano de corte: {item.upper()}",
                                  "avanco": 0})
            desm_rows.append({"projeto": p["projeto"], "item": "Retirada do trecho",
                              "fonte": f"Plano de corte: {p['peso']}", "avanco": 0})
        if p["projeto"] in with_trechos:          # montagem acompanhada pelos trechos (aba Trechos)
            continue
        mont_rows.append({"projeto": p["projeto"], "item": f"Tubulação DN {p['diametro']}",
                          "fonte": f"Plano de corte: DIÂMETRO DA TUBULAÇÃO: {p['diametro']}MM",
                          **{f"etapa:{i}": 0 for i in range(len(DEFAULT_STAGES))}})
    dates_inputs = {k for k, _l in DATE_COLS} | {"observacao"}
    ws = wb.create_sheet("Desmontagem")
    sheet(ws, DESM_COLS, desm_rows, [24, 20, 52, 12, 13, 13, 13, 13, 40], inputs={"avanco"} | dates_inputs)
    pct_validation(ws, DESM_COLS)
    mcols = mont_cols(DEFAULT_STAGES)
    ws = wb.create_sheet("Montagem")
    sheet(ws, mcols, mont_rows, [24, 20, 44] + [12] * len(DEFAULT_STAGES) + [13, 13, 13, 13, 40],
          inputs=dates_inputs)
    pct_validation(ws, mcols)
    _add_trecho_sheets(wb)

    ws = wb.create_sheet("Etapas")
    sheet(ws, [("etapa", "Etapa da montagem"), ("peso", "Peso (%)")],
          [{"etapa": l, "peso": w} for l, w in DEFAULT_STAGES], [28, 12], inputs={"peso"})
    ws = wb.create_sheet("Parametros")
    sheet(ws, [("param", "Parâmetro"), ("valor", "Valor")], [{"param": "Data de corte", "valor": None}],
          [24, 18], inputs={"valor"})
    ws["B2"].number_format = "DD/MM/YYYY"

    ws = wb.create_sheet("LEIA-ME")
    for line in [
        "CONTROLE DE DESMONTAGEM E MONTAGEM — PipeTrack 4D",
        "",
        "Origem dos dados: somente os desenhos das pastas PJ-USIMINAS-UMSA-XXXX (aba Projetos, coluna Fonte).",
        "• Desmontagem por trecho (aba Trechos Desmontagem): % de Marcação, Corte e Retirada de cada trecho marcado",
        "  sobre o desenho de referência; avanço do trecho = média ponderada pelos pesos da aba Atividades Desmontagem.",
        "• Desmontagem sem trechos (aba Desmontagem): avanço (0 a 100) de Corte 1, Corte 2 e Retirada do trecho.",
        "• Montagem por trecho (aba Trechos): % de Posicionamento, Ajuste e Solda de cada trecho; avanço do trecho =",
        "  média ponderada pelos pesos da aba Atividades. Também pode ser lançado no painel (cada alteração vai para a aba Historico).",
        "• Montagem sem trechos (aba Montagem): % de cada etapa; avanço = média ponderada pelos pesos da aba Etapas.",
        "• Avanço do projeto em cada fase = média simples dos itens (os desenhos não definem pesos entre itens).",
        "• Início Previsto e Data Prevista habilitam o planejado e o desvio; Data Prevista vencida com avanço < 100% = atrasado.",
        "• Data de corte (aba Parametros): vazia = data de hoje.",
        "• Células verdes são de preenchimento. Salve a planilha: o painel atualiza sozinho em até 15 s.",
        "• Novo projeto: crie a pasta PJ-USIMINAS-UMSA-XXXX com o DWG, o PDF plotado e a subpasta DESENHO DE REFERÊNCIA,",
        "  e acrescente as linhas dele nas abas Projetos, Desmontagem e Montagem.",
    ]:
        ws.append([line])
    ws.column_dimensions["A"].width = 130
    ws["A1"].font = Font(bold=True, size=13)

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    log.info("Planilha de controle criada: %s", path)
    return path


# =============================================================================
# Leitura
# =============================================================================
def _txt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (datetime, date)):
        return v.strftime("%d/%m/%Y")
    return str(v).strip()


def _pct(cell) -> float | None:
    v = cell.value
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, (int, float)):
        x = float(v) * (100 if "%" in (cell.number_format or "") else 1)
    else:
        m = re.search(r"-?\d+(?:[.,]\d+)?", str(v))
        if not m:
            raise ValueError(f"valor '{v}' não é um percentual")
        x = float(m.group().replace(",", "."))
    return max(0.0, min(100.0, x))


def _date(v) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"data '{s}' inválida (use DD/MM/AAAA)")


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _rows(ws) -> tuple[dict[str, int], list[tuple]]:
    header = [norm(c.value) for c in ws[1]]
    idx = {h: i for i, h in enumerate(header) if h}
    rows = [r for r in ws.iter_rows(min_row=2) if any(c.value not in (None, "") for c in r)]
    return idx, rows


def _col(idx, *names):
    for n in names:
        if norm(n) in idx:
            return idx[norm(n)]
    return None


def _sheet(wb, name):
    return next((wb[s] for s in wb.sheetnames if norm(s) == norm(name)), None)


def _plan(ini: date | None, fim: date | None, cut: date) -> float | None:
    if not ini or not fim:
        return None
    total = (fim - ini).days + 1
    done = (cut - ini).days + 1
    return round(max(0.0, min(1.0, done / max(total, 1))) * 100, 1)


def _status(av):
    k = C.status_key(av)
    return {"status": k, "status_rotulo": C.STATUS_LABEL[k], "cor": C.STATUS_COLOR[k]}


def _mean(vals):
    vals = [v for v in vals if v is not None]
    return round(sum(vals) / len(vals), 1) if vals else None


def _read_items(ws, fase: str, stages, cut: date, warnings: list[str]) -> list[dict]:
    idx, rows = _rows(ws)
    c_proj, c_item = _col(idx, "Projeto"), _col(idx, "Item")
    if c_proj is None or c_item is None:
        raise PlanilhaInvalida(f"aba {ws.title}: faltam as colunas 'Projeto' e 'Item'.")
    c_fonte = _col(idx, "Fonte no desenho", "Fonte")
    c_obs = _col(idx, "Observação", "Observacao")
    c_dates = {k: _col(idx, label) for k, label in DATE_COLS}
    if fase == "desmontagem":
        c_av = _col(idx, "Avanço (%)", "Avanço", "Avanco")
        if c_av is None:
            raise PlanilhaInvalida("aba Desmontagem: falta a coluna 'Avanço (%)'.")
    else:
        c_st = [_col(idx, f"{label} (%)", label) for label, _w in stages]
        for (label, _w), c in zip(stages, c_st):
            if c is None:
                warnings.append(f"Aba Montagem: coluna da etapa '{label}' não encontrada (considerada 0%).")
    items = []
    for n, r in enumerate(rows, start=2):
        proj, item = _txt(r[c_proj].value).upper(), _txt(r[c_item].value)
        if not proj or not item:
            continue
        where = f"aba {ws.title}, linha {n}"
        try:
            dates = {k: _date(r[c].value) if c is not None else None for k, c in c_dates.items()}
            if fase == "desmontagem":
                v = _pct(r[c_av])
                av, etapas, lancado = (v or 0.0), [], v is not None
            else:
                vals = [(_pct(r[c]) if c is not None else None) for c in c_st]
                ws_ = sum(w for _l, w in stages)
                av = sum((v or 0.0) * w for v, (_l, w) in zip(vals, stages)) / ws_ if ws_ else 0.0
                etapas = [None if v is None else round(v, 1) for v in vals]
                lancado = any(v is not None for v in vals)
        except ValueError as exc:
            raise PlanilhaInvalida(f"{where}: {exc}") from exc
        items.append(_item(proj, item, _txt(r[c_fonte].value) if c_fonte is not None else "", av, lancado,
                           etapas, stages if fase != "desmontagem" else [], dates, cut,
                           _txt(r[c_obs].value) if c_obs is not None else "", n,
                           "corte" if fase == "desmontagem" else "etapas"))
    return items


def _item(proj, item, fonte, av, lancado, etapas, pesos, dates, cut, obs, linha, tipo, **extra) -> dict:
    av = round(av, 1)
    plan = _plan(dates["ini_prev"], dates["fim_prev"], cut)
    return {
        "projeto": proj, "item": item, "fonte": fonte, "tipo": tipo,
        "avanco": av, "lancado": lancado, "etapas": etapas,
        "atividades": [{"nome": l, "peso": w, "valor": v} for (l, w), v in zip(pesos, etapas)],
        "planejado": plan, "desvio": round(av - plan, 1) if plan is not None else None,
        "atrasado": bool(dates["fim_prev"] and dates["fim_prev"] < cut and av < 100),
        **{k: _iso(d) for k, d in dates.items()}, "observacao": obs, "linha": linha, **extra, **_status(av),
    }


def _read_trechos(ws, atividades, cut: date, warnings: list[str]) -> list[dict]:
    """Aba de trechos: avanço de cada trecho = média ponderada das atividades (aba de atividades da fase)."""
    idx, rows = _rows(ws)
    c_proj, c_tr = _col(idx, "Projeto"), _col(idx, "Trecho")
    if c_proj is None or c_tr is None:
        raise PlanilhaInvalida(f"aba {ws.title}: faltam as colunas 'Projeto' e 'Trecho'.")
    c_pecas = _col(idx, *PECAS_LABELS)
    c_fonte, c_obs = _col(idx, "Fonte"), _col(idx, "Observação", "Observacao")
    c_dates = {k: _col(idx, label) for k, label in DATE_COLS}
    c_at = [_col(idx, f"{label} (%)", label) for label, _w in atividades]
    for (label, _w), c in zip(atividades, c_at):
        if c is None:
            warnings.append(f"Aba {ws.title}: coluna da atividade '{label}' não encontrada (considerada 0%).")
    total_w = sum(w for _l, w in atividades)
    items = []
    for n, r in enumerate(rows, start=2):
        proj, nome = _txt(r[c_proj].value).upper(), _txt(r[c_tr].value)
        if not proj or not nome:
            continue
        try:
            dates = {k: _date(r[c].value) if c is not None else None for k, c in c_dates.items()}
            vals = [(_pct(r[c]) if c is not None else None) for c in c_at]
        except ValueError as exc:
            raise PlanilhaInvalida(f"aba {ws.title}, linha {n}: {exc}") from exc
        av = sum((v or 0.0) * w for v, (_l, w) in zip(vals, atividades)) / total_w if total_w else 0.0
        pecas = [p.strip().upper() for p in re.split(r"[,;\s]+", _txt(r[c_pecas].value) if c_pecas is not None else "")
                 if p.strip()]
        items.append(_item(proj, nome, _txt(r[c_fonte].value) if c_fonte is not None else "", av,
                           any(v is not None for v in vals), [None if v is None else round(v, 1) for v in vals],
                           atividades, dates, cut, _txt(r[c_obs].value) if c_obs is not None else "", n,
                           "trecho", pecas=pecas))
    return items


def _read_weights(wb, sheet, names, default):
    ws = _sheet(wb, sheet)
    if ws is None:
        return list(default)
    idx, rows = _rows(ws)
    ce, cp = _col(idx, *names), _col(idx, "Peso (%)", "Peso relativo", "Peso")
    found = []
    if ce is not None and cp is not None:
        for r in rows:
            label = _txt(r[ce].value)
            try:
                w = _pct(r[cp])
            except ValueError:
                w = None
            if label and w and w > 0:
                found.append((label, w))
    return found or list(default)


def summarize(items: list[dict]) -> dict:
    av = _mean([i["avanco"] for i in items])
    plans = [i["planejado"] for i in items]
    plan = _mean(plans) if items and all(p is not None for p in plans) else None
    return {"avanco": av, "planejado": plan,
            "desvio": round(av - plan, 1) if (av is not None and plan is not None) else None,
            "itens": len(items), "concluidos": sum(1 for i in items if i["avanco"] >= 100),
            "atrasados": sum(1 for i in items if i["atrasado"]), **_status(av)}


def load(path: Path) -> dict:
    """Lê a planilha de controle e devolve itens e resumos por fase e por projeto."""
    from openpyxl import load_workbook
    path = Path(path)
    try:
        wb = load_workbook(path, data_only=True, read_only=False)
    except Exception as exc:
        raise PlanilhaInvalida(f"não foi possível abrir {path.name}: {exc}") from exc
    warnings: list[str] = []

    cut, cut_src = date.today(), "data de hoje"
    ws = _sheet(wb, "Parametros")
    if ws is not None:
        for r in ws.iter_rows(min_row=1):
            if len(r) >= 2 and norm(r[0].value) == "datadecorte" and r[1].value not in (None, ""):
                try:
                    cut, cut_src = _date(r[1].value), "informada na planilha"
                except ValueError as exc:
                    raise PlanilhaInvalida(f"aba Parametros: {exc}") from exc

    stages = _read_weights(wb, "Etapas", ("Etapa da montagem", "Etapa"), DEFAULT_STAGES)
    ativ_fase = {f: _read_weights(wb, cfg["aba_ativ"], ("Atividade do trecho", "Atividade"), cfg["ativ"])
                 for f, cfg in TRECHO_CFG.items()}

    projetos = {}
    ws = _sheet(wb, "Projetos")
    if ws is not None:
        idx, rows = _rows(ws)
        cols = {k: _col(idx, label) for k, label in PROJ_COLS}
        for r in rows:
            rec = {k: (_txt(r[c].value) if c is not None else "") for k, c in cols.items()}
            if rec["projeto"]:
                rec["projeto"] = rec["projeto"].upper()
                projetos[rec["projeto"]] = rec

    fases = {}
    for fase, label, _origem in C.PHASES:
        ws = _sheet(wb, label)
        if ws is None:
            warnings.append(f"Aba {label} não encontrada na planilha.")
            fases[fase] = []
            continue
        fases[fase] = _read_items(ws, fase, stages, cut, warnings)

    # trechos: onde houver trechos de uma fase, eles são os itens daquela fase no projeto
    for fase, cfg in TRECHO_CFG.items():
        ws = _sheet(wb, cfg["aba"])
        trechos = _read_trechos(ws, ativ_fase[fase], cut, warnings) if ws is not None else []
        for t in trechos:
            t["fase"] = fase
        com_trechos = {t["projeto"] for t in trechos}
        for code in sorted(com_trechos):
            if any(i["projeto"] == code for i in fases[fase]):
                warnings.append(f"{code}: a {fase} é acompanhada pela aba {cfg['aba']}; as linhas da aba "
                                f"{cfg['aba_itens']} deste projeto não entram no avanço.")
        fases[fase] = [i for i in fases[fase] if i["projeto"] not in com_trechos] + trechos
    if not any(fases.values()):
        raise PlanilhaInvalida("nenhum item nas abas Desmontagem e Montagem.")

    st = path.stat()
    return {"arquivo": path.name, "modificado_em": datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M"),
            "versao": int(st.st_mtime), "data_corte": cut.isoformat(), "data_corte_origem": cut_src,
            "etapas_montagem": [{"nome": l, "peso": w} for l, w in stages],
            "atividades_trecho": [{"nome": l, "peso": w} for l, w in ativ_fase["montagem"]],
            "atividades_trecho_desmontagem": [{"nome": l, "peso": w} for l, w in ativ_fase["desmontagem"]],
            "projetos": projetos, "itens": fases, "avisos": warnings}


# =============================================================================
# Gravação pelo painel (avanço dos trechos) e migração da planilha
# =============================================================================
_write_lock = threading.Lock()


class PlanilhaOcupada(Exception):
    """A planilha está aberta no Excel (arquivo bloqueado)."""


def _save_atomic(wb, path: Path) -> None:
    tmp = path.with_name(f"~{path.stem}_gravando.xlsx")
    wb.save(tmp)
    try:
        tmp.replace(path)
    except PermissionError as exc:
        tmp.unlink(missing_ok=True)
        raise PlanilhaOcupada("a planilha está aberta no Excel; feche-a para salvar pelo painel") from exc


def save_trechos(path: Path, code: str, updates: list[dict], origem: str = "painel",
                 fase: str = "montagem") -> int:
    """Grava o % das atividades dos trechos de um projeto numa fase (montagem ou desmontagem).

    updates: [{"linha": n, "trecho": nome, "valores": {"Posicionamento": 50, ...}}]
    A linha é conferida pelo projeto e pelo nome do trecho (evita gravar em linha errada se a planilha
    tiver sido reorganizada). Cada alteração vai para a aba Historico. Devolve o nº de valores alterados.
    """
    from openpyxl import load_workbook
    if fase not in TRECHO_CFG:
        raise PlanilhaInvalida(f"fase desconhecida: {fase}")
    aba = TRECHO_CFG[fase]["aba"]
    with _write_lock:
        wb = load_workbook(path)
        ws = _sheet(wb, aba)
        if ws is None:
            raise PlanilhaInvalida(f"a planilha não tem a aba {aba}.")
        idx, _rows_ = _rows(ws)
        c_proj, c_tr = _col(idx, "Projeto"), _col(idx, "Trecho")
        hist = _sheet(wb, "Historico")
        if hist is None:
            hist = wb.create_sheet("Historico")
            _write_sheet(hist, HIST_COLS, [], [18, 24, 30, 18, 10, 10, 14, 14])
            hist.delete_rows(2)
        elif not _txt(hist.cell(1, len(HIST_COLS)).value):     # histórico antigo, sem a coluna Fase
            src = hist.cell(1, len(HIST_COLS) - 1)
            from copy import copy
            c = hist.cell(1, len(HIST_COLS), HIST_COLS[-1][1])
            c._style = copy(src._style)
        changed, now = 0, datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        for u in updates:
            n = int(u["linha"])
            proj = _txt(ws.cell(n, c_proj + 1).value).upper()
            nome = _txt(ws.cell(n, c_tr + 1).value)
            if proj != code.upper() or nome != str(u.get("trecho", "")):
                raise PlanilhaInvalida(f"linha {n} da aba {aba} não é mais '{u.get('trecho')}' de {code}; "
                                       "atualize o painel e lance de novo.")
            for atividade, valor in (u.get("valores") or {}).items():
                c = _col(idx, f"{atividade} (%)", atividade)
                if c is None:
                    raise PlanilhaInvalida(f"aba {aba} sem a coluna da atividade '{atividade}'.")
                try:
                    v = float(str(valor).replace(",", "."))
                except ValueError:
                    raise PlanilhaInvalida(f"valor inválido para {atividade}: {valor}") from None
                if not 0 <= v <= 100:
                    raise PlanilhaInvalida(f"{atividade} deve ficar entre 0 e 100 (recebido {valor}).")
                cell = ws.cell(n, c + 1)
                try:
                    old = _pct(cell)
                except ValueError:
                    old = None
                if old is not None and abs(old - v) < 1e-9:
                    continue
                cell.value = round(v, 1)
                cell.number_format = "0.0"
                hist.append([now, proj, nome, atividade, old, round(v, 1), origem, fase])
                changed += 1
        if changed:
            _save_atomic(wb, path)
            log.info("Avanço dos trechos de %s (%s) gravado pelo painel (%d valores)", code, fase, changed)
        return changed


def _projetos_sem_trecho(ws, semente) -> set[str]:
    """Projetos da semente que ainda não têm nenhuma linha na aba de trechos."""
    idx, rows = _rows(ws)
    c_proj = _col(idx, "Projeto")
    presentes = {_txt(r[c_proj].value).upper() for r in rows} if c_proj is not None else set()
    return {t["projeto"] for t in semente} - presentes


def _pecas_a_preencher(ws, semente) -> list[tuple[int, int, dict]]:
    """Linhas da semente cuja coluna de peças está VAZIA na planilha e que a semente já define.

    Devolve (linha, coluna base 1 das peças, trecho da semente). Só células vazias: nada preenchido
    pelo usuário é alterado.
    """
    idx, rows = _rows(ws)
    c_proj, c_tr, c_pecas = _col(idx, "Projeto"), _col(idx, "Trecho"), _col(idx, *PECAS_LABELS)
    if None in (c_proj, c_tr, c_pecas):
        return []
    seed = {(t["projeto"], t["trecho"]): t for t in semente if t.get("pecas")}
    out = []
    for r in rows:
        t = seed.get((_txt(r[c_proj].value).upper(), _txt(r[c_tr].value)))
        if t and not _txt(r[c_pecas].value):
            out.append((r[c_proj].row, c_pecas + 1, t))   # célula vazia (só leitura) não tem .row
    return out


def _divisoes_pendentes(ws, cfg) -> list[tuple[int, str, list[str]]]:
    """Linhas de trechos que foram divididos (cfg["divisoes"]) e ainda não foram trocados pelos novos."""
    div = cfg.get("divisoes") or {}
    if not div:
        return []
    idx, rows = _rows(ws)
    c_proj, c_tr = _col(idx, "Projeto"), _col(idx, "Trecho")
    if c_proj is None or c_tr is None:
        return []
    presentes = {(_txt(r[c_proj].value).upper(), _txt(r[c_tr].value)) for r in rows}
    out = []
    for r in rows:
        chave = (_txt(r[c_proj].value).upper(), _txt(r[c_tr].value))
        novos = div.get(chave)
        if novos and not any((chave[0], n) in presentes for n in novos):
            out.append((r[c_proj].row, chave[0], novos))
    return out


def _dividir_trechos(ws, cfg) -> list[str]:
    """Troca cada trecho dividido pelos novos trechos da semente; os novos herdam % e datas da linha antiga."""
    from copy import copy
    header = {norm(_txt(c.value)): j for j, c in enumerate(ws[1], start=1)}
    c_tr, c_fonte, c_obs = header.get(norm("Trecho")), header.get(norm("Fonte")), header.get(norm("Observação"))
    c_pecas = next((header[norm(l)] for l in PECAS_LABELS if norm(l) in header), None)
    seed = {(t["projeto"], t["trecho"]): t for t in cfg["semente"]}
    feitos = []
    for linha, proj, novos in sorted(_divisoes_pendentes(ws, cfg), reverse=True):
        antigo = _txt(ws.cell(linha, c_tr).value)
        if len(novos) > 1:
            ws.insert_rows(linha + 1, amount=len(novos) - 1)
        for k, nome in enumerate(novos):
            r = linha + k
            if k:                                            # cópia da linha antiga (valores e estilo)
                for j in range(1, ws.max_column + 1):
                    src, dst = ws.cell(linha, j), ws.cell(r, j)
                    dst.value = src.value
                    dst._style = copy(src._style)
            t = seed.get((proj, nome), {})
            ws.cell(r, c_tr, nome)
            if c_pecas and t.get("pecas") is not None:
                ws.cell(r, c_pecas, t["pecas"])
            if c_fonte and t.get("fonte"):
                ws.cell(r, c_fonte, t["fonte"])
            if c_obs:
                obs = _txt(ws.cell(r, c_obs).value)
                nota = f"Dividido de '{antigo}' em {datetime.now():%d/%m/%Y} (herdou o avanço lançado)."
                ws.cell(r, c_obs, f"{obs} {nota}".strip())
        feitos.append(f"{proj} / {antigo} -> {', '.join(novos)}")
    return feitos


def _acrescimos_pendentes(ws, cfg) -> set[tuple[str, str]]:
    """Trechos de cfg["acrescimos"] que ainda faltam na aba (o projeto já tem outros trechos)."""
    acr = cfg.get("acrescimos") or set()
    if not acr:
        return set()
    idx, rows = _rows(ws)
    c_proj, c_tr = _col(idx, "Projeto"), _col(idx, "Trecho")
    if c_proj is None or c_tr is None:
        return set()
    presentes = {(_txt(r[c_proj].value).upper(), _txt(r[c_tr].value)) for r in rows}
    return {a for a in acr if a not in presentes and a[0] in {p for p, _t in presentes}}


def _remocoes_pendentes(ws, cfg, avisar: bool = False) -> list[int]:
    """Linhas (base 1) de trechos de cfg["remocoes"] que ainda estão na aba SEM nenhum lançamento.

    Linha com algum % ou data lançado não é apagada (dado do usuário): só fica registrado no log.
    """
    rem = cfg.get("remocoes") or set()
    if not rem:
        return []
    idx, rows = _rows(ws)
    c_proj, c_tr = _col(idx, "Projeto"), _col(idx, "Trecho")
    if c_proj is None or c_tr is None:
        return []
    fixas = {norm(l) for l in ("Projeto", "Trecho", "Fonte", "Observação", *PECAS_LABELS)}
    keys = [k for k in idx if k not in fixas]
    out = []
    for r in rows:
        chave = (_txt(r[c_proj].value).upper(), _txt(r[c_tr].value))
        if chave not in rem:
            continue
        if all(r[idx[k]].value in (None, "", 0) for k in keys):
            out.append(r[c_proj].row)
        elif avisar:
            log.warning("Trecho retirado %s / %s tem avanço lançado e foi mantido na aba %s.",
                        chave[0], chave[1], cfg["aba"])
    return out


def needs_migration(path: Path) -> bool:
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True)
    try:
        for cfg in TRECHO_CFG.values():
            ws = _sheet(wb, cfg["aba"])
            if (ws is None or _projetos_sem_trecho(ws, cfg["semente"]) or _pecas_a_preencher(ws, cfg["semente"])
                    or _divisoes_pendentes(ws, cfg) or _acrescimos_pendentes(ws, cfg)
                    or _remocoes_pendentes(ws, cfg)):
                return True
        return False
    finally:
        wb.close()


def _append_trechos(ws, projetos: set[str], cfg: dict, itens: set | None = None) -> int:
    """Acrescenta à aba de trechos existente os trechos da semente dos projetos indicados (0% lançado)."""
    from copy import copy
    idx, rows = _rows(ws)
    header = [_txt(c.value) for c in ws[1]]
    modelo = rows[-1] if rows else None                     # copia o estilo da última linha preenchida
    r = (rows[-1][0].row if rows else 1) + 1
    n = 0
    pecas_cols = {norm(l) for l in PECAS_LABELS}
    for t in cfg["semente"]:
        fora = ((t["projeto"], t["trecho"]) not in itens) if itens is not None else (t["projeto"] not in projetos)
        if fora:
            continue
        vals = {"projeto": t["projeto"], "trecho": t["trecho"], "fonte": t.get("fonte", cfg["fonte"])}
        for j, h in enumerate(header, start=1):
            hl = h.lower()
            if norm(h) in pecas_cols:
                v = t["pecas"]
            else:
                v = vals.get(hl, 0 if hl.endswith("(%)") else None)
            c = ws.cell(r, j, v)
            if modelo is not None and j <= len(modelo):
                c._style = copy(modelo[j - 1]._style)
        r += 1
        n += 1
    return n


def migrate(path: Path) -> bool:
    """Atualiza a planilha para os trechos da semente (montagem e desmontagem).

    Para cada fase: cria as abas de trechos/atividades (e Historico) se faltarem; numa aba de trechos
    já existente, acrescenta apenas os trechos de projetos que ainda não têm nenhum (linhas existentes
    nunca são alteradas). As linhas da aba de itens da fase (Montagem/Desmontagem) dos projetos que
    passam a ter trechos são retiradas somente se ainda estiverem como foram criadas (sem % ou data).
    """
    from openpyxl import load_workbook
    wb = load_workbook(path)
    mudou = False
    for fase, cfg in TRECHO_CFG.items():
        ws_tr = _sheet(wb, cfg["aba"])
        if ws_tr is None:
            _add_trecho_sheet(wb, fase)
            log.info("Planilha de controle atualizada com as abas %s e %s.", cfg["aba"], cfg["aba_ativ"])
        else:
            divididos = _dividir_trechos(ws_tr, cfg)
            if divididos:
                log.info("Trechos divididos na aba %s: %s.", cfg["aba"], "; ".join(divididos))
                mudou = True
            retirar = _remocoes_pendentes(ws_tr, cfg, avisar=True)
            if retirar:
                for linha in sorted(retirar, reverse=True):
                    ws_tr.delete_rows(linha)
                log.info("Trechos retirados da aba %s (sem lançamento): %d linhas.", cfg["aba"], len(retirar))
                mudou = True
            acr = _acrescimos_pendentes(ws_tr, cfg)
            if acr:
                n = _append_trechos(ws_tr, set(), cfg, itens=acr)
                log.info("Trechos acrescentados na aba %s: %s (%d linhas).", cfg["aba"],
                         ", ".join(sorted(t for _p, t in acr)), n)
                mudou = True
            preencher = _pecas_a_preencher(ws_tr, cfg["semente"])
            if preencher:                          # peças vazias que a semente passou a definir
                idx_f = {norm(_txt(c.value)): j for j, c in enumerate(ws_tr[1], start=1)}
                for linha, col, t in preencher:
                    ws_tr.cell(linha, col, t["pecas"])
                    if "fonte" in t and norm("Fonte") in idx_f:
                        ws_tr.cell(linha, idx_f[norm("Fonte")], t["fonte"])
                log.info("Peças preenchidas na aba %s: %s.", cfg["aba"],
                         ", ".join(f"{t['projeto']} / {t['trecho']}" for _l, _c, t in preencher))
                mudou = True
            novos = _projetos_sem_trecho(ws_tr, cfg["semente"])
            if not novos:
                continue
            n = _append_trechos(ws_tr, novos, cfg)
            log.info("Trechos de %s acrescentados à planilha: %s (%d linhas).", fase, ", ".join(sorted(novos)), n)
        mudou = True
        com_trechos = {t["projeto"] for t in cfg["semente"]}
        ws = _sheet(wb, cfg["aba_itens"])
        if ws is not None:
            idx, rows = _rows(ws)
            c_proj, c_item = _col(idx, "Projeto"), _col(idx, "Item")
            keys = [k for k in idx if k not in (norm("Projeto"), norm("Item"), norm("Fonte no desenho"))]
            for r in reversed(rows):
                proj = _txt(r[c_proj].value).upper()
                untouched = all(r[idx[k]].value in (None, "", 0) for k in keys)
                if proj in com_trechos and untouched:
                    ws.delete_rows(r[c_item].row)
    if mudou:
        _save_atomic(wb, path)
    return mudou


class Store:
    """Lê a planilha sob demanda e guarda o resultado até o arquivo (ou o dia) mudar."""

    def __init__(self, path: Path = C.CONTROL_FILE):
        self.path = path
        self._sig = None
        self._data: dict | None = None
        self.erro: str | None = None
        self._lock = threading.Lock()

    def get(self) -> dict | None:
        with self._lock:
            if not self.path.exists():
                self.erro = f"Planilha {self.path.name} não encontrada em APP_3D."
                return self._data
            st = self.path.stat()
            sig = (st.st_mtime, st.st_size, date.today())
            if sig != self._sig:
                try:
                    self._data = load(self.path)
                    self.erro = None
                    log.info("Planilha de controle carregada: %s", self.path.name)
                except Exception as exc:          # salva com erro ou lida durante a gravação
                    self.erro = str(exc)
                    log.warning("Planilha de controle com erro: %s", exc)
                    return self._data             # mantém a última versão válida
                self._sig = sig
            return self._data

    def invalidate(self):
        with self._lock:
            self._sig = None
