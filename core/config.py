"""
Configuração central do PipeTrack 4D.

O painel acompanha a desmontagem e a montagem dos projetos que estão na pasta do app:
    <pasta do app>/PJ-USIMINAS-UMSA-XXXX - <rede>/
        DESENHO DE REFERÊNCIA/*.pdf    trecho existente  -> relatório de DESMONTAGEM
        PJ-USIMINAS-UMSA-XXXX ....dwg  projeto novo      -> relatório de MONTAGEM
        PJ-USIMINAS-UMSA-XXXX ....pdf  plotagem do DWG   (o app lê o DWG por esta plotagem)

O avanço é lançado em APP_3D/controle_avanco.xlsx. Nenhum dado é gerado pelo app.
"""
from __future__ import annotations

import os
from pathlib import Path

# -----------------------------------------------------------------------------
# Caminhos
# -----------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
PROJECTS_DIR = Path(os.environ.get("PIPETRACK_PROJETOS", str(BASE_DIR)))  # onde ficam as pastas PJ-*
PROJECT_GLOB = "PJ-USIMINAS-*"
REFERENCE_DIR_NAME = "desenhodereferencia"       # nome normalizado da subpasta do desenho de referência

APP3D_DIR = BASE_DIR / "APP_3D"
CONTROL_FILE = APP3D_DIR / "controle_avanco.xlsx"   # avanço lançado pela equipe
CACHE_DIR = APP3D_DIR / "cache_desenhos"            # páginas dos PDFs convertidas em imagem
APP3D_RELATORIOS_DIR = APP3D_DIR / "relatorios"     # cópia dos PDFs emitidos
REPORTS_DIR = BASE_DIR / "reports"
UPLOADS_DIR = BASE_DIR / "uploads"
LOGS_DIR = BASE_DIR / "logs"
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"

MODELS_DIR = APP3D_DIR / "modelos_3d"               # modelos 3D (GLB) gerados a partir dos DWGs
MODELS_WORK_DIR = APP3D_DIR / "conversao_3d"        # área temporária da conversão (apagada ao final)

ALL_DIRS = [APP3D_DIR, CACHE_DIR, APP3D_RELATORIOS_DIR, REPORTS_DIR, UPLOADS_DIR, LOGS_DIR, MODELS_DIR]

# -----------------------------------------------------------------------------
# Modelo 3D (DWG -> AutoCAD Core Console -> STL -> GLB)
# -----------------------------------------------------------------------------
# accoreconsole.exe do AutoCAD; vazio = procura em C:\Program Files\Autodesk\AutoCAD *
AUTOCAD_CONSOLE = os.environ.get("PIPETRACK_AUTOCAD", "")
AUTOCAD_LISP = BASE_DIR / "core" / "autocad" / "exportar_solidos.lsp"
AUTOCAD_TIMEOUT_S = int(os.environ.get("PIPETRACK_AUTOCAD_TIMEOUT", "900"))
# converte sozinho, ao iniciar e quando o DWG muda (0 = só pelo botão do painel)
AUTO_CONVERT_3D = os.environ.get("PIPETRACK_AUTO_3D", "1") == "1"
# tubulação = grupo (layer + cor) que contém sólidos cuja menor dimensão do envelope
# corresponde ao diâmetro informado no plano de corte (aba Projetos), nesta faixa:
PIPE_DIAM_TOL = (0.97, 1.10)

# -----------------------------------------------------------------------------
# Servidor
# -----------------------------------------------------------------------------
HOST = os.environ.get("PIPETRACK_HOST", "127.0.0.1")   # use 0.0.0.0 para acesso em rede
PORT = int(os.environ.get("PIPETRACK_PORT", "5000"))
DEBUG = os.environ.get("PIPETRACK_DEBUG", "0") == "1"
MAX_UPLOAD_MB = int(os.environ.get("PIPETRACK_MAX_UPLOAD_MB", "50"))

# Tolerância para avisar que o DWG foi salvo depois da plotagem em PDF
PLOT_TOLERANCIA_MIN = 15

# Larguras (px) em que as páginas dos desenhos são convertidas para exibição
RENDER_WIDTHS = (1600, 3600)

# -----------------------------------------------------------------------------
# Fases
# -----------------------------------------------------------------------------
PHASES = [
    # chave          rótulo          origem do desenho
    ("desmontagem", "Desmontagem", "Desenho de referência (trecho existente), com modelo 3D montado das suas cotas"),
    ("montagem",    "Montagem",    "Projeto em DWG (modelo 3D e plotagem em PDF)"),
]
PHASE_LABEL = {k: l for k, l, _ in PHASES}

# Montagem: etapas e pesos da especificação do painel (soma = 100). Editáveis na aba Etapas.
STAGES = [
    ("fabricacao", "Fabricação",         20.0),
    ("montagem",   "Montagem",           40.0),
    ("soldagem",   "Soldagem",           20.0),
    ("end",        "END",                10.0),
    ("teste",      "Teste Hidrostático",  5.0),
    ("liberacao",  "Liberação Final",     5.0),
]

# -----------------------------------------------------------------------------
# Faixas de status / cor  (avanço em %)
# -----------------------------------------------------------------------------
STATUS_BANDS = [
    # chave          rótulo            cor        faixa (texto)
    ("nao_iniciado", "Não Iniciado",  "#808080", "0%"),
    ("baixo",        "Baixo Avanço",  "#FF4D4D", "1% a 30%"),
    ("medio",        "Médio Avanço",  "#FFD700", "31% a 70%"),
    ("alto",         "Alto Avanço",   "#00BFFF", "71% a 99%"),
    ("concluido",    "Concluído",     "#00CC66", "100%"),
]
STATUS_LABEL = {b[0]: b[1] for b in STATUS_BANDS}
STATUS_COLOR = {b[0]: b[2] for b in STATUS_BANDS}


def status_key(avanco) -> str:
    """Classifica o avanço (0-100) na faixa de status."""
    if avanco is None or avanco != avanco or avanco <= 0:      # None/NaN/0
        return "nao_iniciado"
    if avanco >= 100:
        return "concluido"
    if avanco <= 30:
        return "baixo"
    if avanco <= 70:
        return "medio"
    return "alto"


# -----------------------------------------------------------------------------
# Identidade visual
# -----------------------------------------------------------------------------
BRAND = {
    "empresa": "Usiminas Mecânica",
    "cor": "#76B82A",              # verde do símbolo "U"
    "cor_2": "#86BD00",            # verde do logotipo "Mecânica USIMINAS"
    "cor_texto_claro": "#4E7F14",  # verde escurecido para texto sobre fundo branco (contraste 4,8:1)
    "logo_completo": STATIC_DIR / "imagens" / "marca" / "usiminas_mecanica_original.jpg",
    "logo_horizontal": STATIC_DIR / "imagens" / "marca" / "usiminas_mecanica_header.png",
    "simbolo": STATIC_DIR / "imagens" / "marca" / "usiminas_u.png",
}

THEME = {
    "grafite": "#1B1B1B",
    "marca": BRAND["cor"],
    "marca_texto": BRAND["cor_texto_claro"],
    "azul": "#0078D7",
    "verde": "#00CC66",
    "vermelho": "#FF4D4D",
    "cinza": "#808080",
}

APP_NAME = "PipeTrack 4D"
APP_SUBTITLE = "Acompanhamento de Desmontagem e Montagem de Tubulação"
