"""
PipeTrack 4D - Acompanhamento de Desmontagem e Montagem de Tubulação
=====================================================================

Fontes de dados (nada é gerado pelo app):
    * pastas PJ-USIMINAS-UMSA-XXXX na pasta do app
        - DESENHO DE REFERÊNCIA/*.pdf  -> relatório de DESMONTAGEM (trecho existente)
        - DWG do projeto + PDF plotado -> relatório de MONTAGEM (o DWG é lido pela plotagem)
    * APP_3D/controle_avanco.xlsx      -> avanço lançado pela equipe
    * modelo 3D: sólidos do DWG exportados pelo AutoCAD da máquina (core/modelo3d.py)
      -> APP_3D/modelos_3d/<código>.glb; a tubulação recebe a cor da faixa de avanço

Execução:
    iniciar_pipetrack.bat            (Windows: cria o ambiente, instala e abre o navegador)
    python app.py                    -> http://127.0.0.1:5000

Opções:
    python app.py --host 0.0.0.0 --port 8080   (acesso pela rede)
    python app.py --debug                      (log detalhado)
"""
from __future__ import annotations

import argparse
import hashlib
import logging
import re
import shutil
import sys
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask, abort, g, jsonify, render_template, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException

from core import __version__
from core import config as C
from core import controle as CT
from core import isometrico as ISO
from core import modelo3d as M3
from core import projetos as P
from core.reports import generate_pdf

log = logging.getLogger("pipetrack")


# =============================================================================
# Logs
# =============================================================================
def setup_logging(debug: bool = False) -> None:
    C.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    level = logging.DEBUG if debug else logging.INFO
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)-20s | %(message)s", "%Y-%m-%d %H:%M:%S")
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)
    try:
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    fileh = RotatingFileHandler(C.LOGS_DIR / "pipetrack.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    fileh.setFormatter(fmt)
    root.addHandler(console)
    root.addHandler(fileh)
    for noisy in ("werkzeug", "PIL", "pypdfium2"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _backup(path: Path) -> Path | None:
    if not path.exists():
        return None
    dest_dir = C.UPLOADS_DIR / "backup"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}{path.suffix}"
    shutil.copy2(path, dest)
    log.info("Backup criado: %s", dest)
    return dest


def _snapshots(images: dict) -> dict[str, Path]:
    """Imagens do modelo 3D enviadas pelo painel (data URL PNG) -> arquivos temporários validados."""
    import base64
    import io

    from PIL import Image
    out = {}
    for code, url in list(images.items())[:20]:
        try:
            raw = base64.b64decode(str(url).split(",", 1)[1], validate=True)
            img = Image.open(io.BytesIO(raw))
            img.verify()
            if img.format != "PNG":
                continue
            dest = C.UPLOADS_DIR / f"snap_{re.sub(r'[^A-Z0-9-]', '', str(code).upper())}_{time.time_ns()}.png"
            dest.write_bytes(raw)
            out[str(code).upper()] = dest
        except Exception:                           # noqa: BLE001 - imagem inválida é ignorada
            log.warning("Imagem 3D inválida recebida para %s", code)
    return out


def bootstrap() -> None:
    for d in C.ALL_DIRS:
        d.mkdir(parents=True, exist_ok=True)
    if not C.CONTROL_FILE.exists():
        log.warning("Planilha de controle não encontrada: criando %s com os dados transcritos dos desenhos.",
                    C.CONTROL_FILE.name)
        CT.create_template(C.CONTROL_FILE)
    else:
        try:
            if CT.needs_migration(C.CONTROL_FILE):
                _backup(C.CONTROL_FILE)
                CT.migrate(C.CONTROL_FILE)
        except Exception:                           # noqa: BLE001 - segue com a planilha como está
            log.exception("Não foi possível acrescentar as abas de trechos à planilha de controle")
    ISO.garantir(ISO.ROTAS)                         # modelos dos desenhos de referência (desmontagem)


# =============================================================================
# Montagem dos dados para a API
# =============================================================================
def diametros(store: CT.Store) -> dict[str, str]:
    """Diâmetro da tubulação de cada projeto (aba Projetos, transcrito do plano de corte)."""
    ctl = store.get()
    return {k: v.get("diametro") for k, v in (ctl["projetos"] if ctl else {}).items()}


def build_payload(store: CT.Store, conv: M3.Conversor | None = None) -> dict:
    ctl = store.get()
    projs = P.discover()
    items = ctl["itens"] if ctl else {k: [] for k, _l, _o in C.PHASES}
    trans = ctl["projetos"] if ctl else {}
    etapas = ctl["etapas_montagem"] if ctl else [{"nome": l, "peso": w} for _k, l, w in C.STAGES]
    avisos = list(ctl["avisos"]) if ctl else []

    codes = {p["codigo"] for p in projs}
    in_sheet = {i["projeto"] for lst in items.values() for i in lst} | set(trans)
    for code in sorted(in_sheet - codes):
        avisos.append(f"{code} está na planilha, mas não há pasta {code} na pasta do app.")

    for p in projs:
        p["transcricao"] = trans.get(p["codigo"])
        if ctl and not p["transcricao"]:
            p["avisos"].append("Projeto sem linha na aba Projetos da planilha de controle.")
        p["etapas_montagem"] = etapas
        p["modelo3d"] = conv.status(p) if conv else None
        p["modelo_ref"] = ISO.status(p["codigo"])
        p["fases"] = {}
        for fase, label, _o in C.PHASES:
            lst = [i for i in items[fase] if i["projeto"] == p["codigo"]]
            summ = CT.summarize(lst)
            summ["itens_lista"] = lst
            summ["paginas"] = P.phase_pages(p, fase)
            if ctl and not lst:
                p["avisos"].append(f"Sem itens deste projeto na aba {label} da planilha.")
            p["fases"][fase] = summ

    fases = {}
    for fase, label, origem in C.PHASES:
        vals = [p["fases"][fase]["avanco"] for p in projs if p["fases"][fase]["itens"]]
        av = round(sum(vals) / len(vals), 1) if vals else None
        k = C.status_key(av)
        fases[fase] = {"chave": fase, "rotulo": label, "origem": origem, "avanco": av,
                       "projetos_com_itens": len(vals), "status": k, "status_rotulo": C.STATUS_LABEL[k],
                       "cor": C.STATUS_COLOR[k]}

    controle = None
    if ctl:
        controle = {k: ctl[k] for k in ("arquivo", "modificado_em", "versao", "data_corte",
                                        "data_corte_origem", "etapas_montagem", "atividades_trecho",
                                        "atividades_trecho_desmontagem")}
        controle["avisos"] = avisos
    return {"app": C.APP_NAME, "versao_app": __version__, "controle": controle, "erro_planilha": store.erro,
            "avisos": avisos, "projetos": projs, "fases": fases,
            "faixas": [{"chave": k, "rotulo": l, "cor": c, "faixa": f} for k, l, c, f in C.STATUS_BANDS],
            "versao": signature(conv)}


def signature(conv: M3.Conversor | None = None) -> str:
    """Assinatura dos arquivos monitorados (planilha, desenhos, modelos 3D e conversões em andamento)."""
    parts = [conv.assinatura()] if conv else []
    files = [C.CONTROL_FILE] if C.CONTROL_FILE.exists() else []
    files += list(C.MODELS_DIR.glob("*.json"))
    for d in C.PROJECTS_DIR.glob(C.PROJECT_GLOB):
        if d.is_dir():
            files += [f for f in d.rglob("*") if f.suffix.lower() in (".pdf", ".dwg")]
    for f in sorted(files):
        try:
            st = f.stat()
            parts.append(f"{f}|{st.st_mtime}|{st.st_size}")
        except OSError:
            pass
    return hashlib.sha1("\n".join(parts).encode()).hexdigest()[:16]


# =============================================================================
# Aplicação Flask
# =============================================================================
def create_app() -> Flask:
    app = Flask(__name__, static_folder=str(C.STATIC_DIR), template_folder=str(C.TEMPLATES_DIR))
    app.config["MAX_CONTENT_LENGTH"] = C.MAX_UPLOAD_MB * 1024 * 1024
    app.config["TEMPLATES_AUTO_RELOAD"] = True      # template sempre em dia com os arquivos do disco
    app.jinja_env.auto_reload = True
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    store = CT.Store(C.CONTROL_FILE)
    conv = M3.Conversor()
    last_auto = [0.0]

    def auto_3d(force: bool = False) -> None:
        """Converte (em segundo plano) os DWGs sem modelo 3D ou alterados; no máximo a cada 60 s."""
        if force or time.time() - last_auto[0] > 60:
            last_auto[0] = time.time()
            try:
                conv.automatico(P.discover(), diametros(store))
            except Exception:                       # noqa: BLE001
                log.exception("Verificação automática dos modelos 3D")

    auto_3d(force=True)

    def project_or_404(code: str) -> dict:
        p = P.find(code)
        if p is None:
            abort(404, description=f"Projeto {code} não encontrado na pasta.")
        return p

    @app.before_request
    def _start_timer():
        g.t0 = time.perf_counter()

    @app.after_request
    def _after(resp):
        if request.path.startswith("/api"):
            dt = (time.perf_counter() - getattr(g, "t0", time.perf_counter())) * 1000
            if request.path != "/api/versao":
                log.info("%s %s -> %s (%.0f ms)", request.method, request.full_path.rstrip("?"),
                         resp.status_code, dt)
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(HTTPException)
    def _http_error(exc: HTTPException):
        if request.path.startswith("/api"):
            return jsonify({"erro": exc.description, "codigo": exc.code}), exc.code
        return exc

    @app.errorhandler(Exception)
    def _unhandled(exc: Exception):
        log.exception("Erro não tratado em %s", request.path)
        return jsonify({"erro": f"Erro interno: {exc}", "codigo": 500}), 500

    # ------------------------------------------------------------- página
    @app.get("/")
    def index():
        return render_template("index.html", app_name=C.APP_NAME, subtitle=C.APP_SUBTITLE,
                               empresa=C.BRAND["empresa"], version=__version__, cache_bust=int(time.time()))

    # ------------------------------------------------------------- dados
    @app.get("/api/dados")
    def api_dados():
        return jsonify(build_payload(store, conv))

    @app.get("/api/versao")
    def api_versao():
        store.get()
        auto_3d()
        return jsonify({"versao": signature(conv), "erro_planilha": store.erro})

    @app.post("/api/recarregar")
    def api_recarregar():
        store.invalidate()
        return jsonify(build_payload(store, conv))

    # ------------------------------------------------------------- desenhos
    @app.get("/desenhos/<code>/<tipo>/<int:indice>/<int:pagina>.png")
    def desenho_png(code: str, tipo: str, indice: int, pagina: int):
        width = request.args.get("w", type=int) or C.RENDER_WIDTHS[0]
        if width not in C.RENDER_WIDTHS:
            abort(400, description="largura não permitida")
        pdf = P.source_pdf(project_or_404(code), tipo, indice)
        if pdf is None:
            abort(404)
        try:
            png = P.render_page(pdf, pagina, width)
        except IndexError:
            abort(404)
        return send_file(png, mimetype="image/png", max_age=3600)

    @app.get("/arquivos/<code>/<tipo>/<int:indice>")
    def arquivo_pdf(code: str, tipo: str, indice: int):
        pdf = P.source_pdf(project_or_404(code), tipo, indice)
        if pdf is None:
            abort(404)
        return send_file(pdf, mimetype="application/pdf", as_attachment=False, download_name=pdf.name, max_age=0)

    # ------------------------------------------------------------- modelo 3D
    @app.get("/modelos3d/<code>.glb")
    def modelo_glb(code: str):
        project_or_404(code)
        glb, _js = M3.paths(code)
        if not glb.exists():
            abort(404, description="Modelo 3D ainda não gerado.")
        return send_file(glb, mimetype="model/gltf-binary", max_age=3600)

    @app.get("/modelos3d/referencia/<code>.glb")
    def modelo_referencia_glb(code: str):
        """Modelo esquemático montado com as cotas do desenho de referência (desmontagem)."""
        project_or_404(code)
        glb, _js = ISO.paths(code)
        if not glb.exists():
            abort(404, description="Modelo do desenho de referência não gerado.")
        return send_file(glb, mimetype="model/gltf-binary", max_age=3600)

    @app.post("/api/modelo3d/<code>/converter")
    def api_converter(code: str):
        p = project_or_404(code)
        msg = conv.pedir(p, diametros(store).get(code), "pedido pelo painel")
        return jsonify({"mensagem": msg, "modelo3d": conv.status(p)})

    # ------------------------------------------------------------- avanço por trecho (lançado no painel)
    @app.post("/api/trechos/<code>")
    def api_trechos(code: str):
        project_or_404(code)
        body = request.get_json(silent=True) or {}
        updates = body.get("trechos") or []
        fase = body.get("fase") or "montagem"
        if not isinstance(updates, list) or not updates:
            abort(400, description="Nenhum avanço informado.")
        try:
            n = CT.save_trechos(C.CONTROL_FILE, code, updates, fase=fase)
        except CT.PlanilhaOcupada as exc:
            abort(409, description=f"Não foi possível salvar: {exc}.")
        except (CT.PlanilhaInvalida, KeyError, ValueError, TypeError) as exc:
            abort(400, description=f"Não foi possível salvar: {exc}")
        store.invalidate()
        payload = build_payload(store, conv)
        payload["gravados"] = n
        return jsonify(payload)

    # ------------------------------------------------------------- planilha
    @app.get("/api/planilha")
    def api_planilha():
        if not C.CONTROL_FILE.exists():
            abort(404, description="Planilha de controle não encontrada.")
        return send_file(C.CONTROL_FILE, as_attachment=True, download_name=C.CONTROL_FILE.name, max_age=0)

    @app.post("/api/upload/planilha")
    def api_upload_planilha():
        f = request.files.get("arquivo")
        if not f or Path(f.filename or "").suffix.lower() != ".xlsx":
            abort(400, description="Envie a planilha de controle no formato .xlsx.")
        tmp = C.UPLOADS_DIR / f"controle_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
        f.save(tmp)
        try:
            CT.load(tmp)                          # valida antes de substituir
        except Exception as exc:
            abort(422, description=f"Planilha rejeitada: {exc}")
        _backup(C.CONTROL_FILE)
        shutil.copy2(tmp, C.CONTROL_FILE)
        store.invalidate()
        log.info("Planilha de controle substituída por upload (%s)", f.filename)
        return jsonify(build_payload(store, conv))

    # ------------------------------------------------------------- relatórios
    @app.post("/api/relatorio/pdf")
    def api_pdf():
        body = request.get_json(silent=True) or {}
        fase = body.get("fase")
        if fase not in C.PHASE_LABEL:
            abort(400, description="Informe a fase: desmontagem ou montagem.")
        codes = [str(c).upper() for c in body.get("projetos") or []]
        payload = build_payload(store, conv)
        images = _snapshots(body.get("imagens") or {})
        try:
            path = generate_pdf(payload, fase, codes, imagens_3d=images)
        except ValueError as exc:
            abort(400, description=str(exc))
        finally:
            for img in images.values():
                img.unlink(missing_ok=True)
        return jsonify({"arquivo": path.name, "url": f"/relatorios/{path.name}",
                        "tamanho_kb": round(path.stat().st_size / 1024, 1)})

    @app.get("/api/relatorios")
    def api_relatorios():
        files = sorted(C.REPORTS_DIR.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]
        return jsonify({"itens": [{"arquivo": f.name, "url": f"/relatorios/{f.name}",
                                   "data": datetime.fromtimestamp(f.stat().st_mtime).strftime("%d/%m/%Y %H:%M"),
                                   "tamanho_kb": round(f.stat().st_size / 1024, 1)} for f in files]})

    @app.get("/relatorios/<path:filename>")
    def relatorio(filename: str):
        if Path(filename).suffix.lower() != ".pdf":
            abort(404)
        return send_from_directory(C.REPORTS_DIR, filename, as_attachment=True, max_age=0)

    return app


# =============================================================================
# Ponto de entrada
# =============================================================================
def main() -> None:
    parser = argparse.ArgumentParser(description=f"{C.APP_NAME} - {C.APP_SUBTITLE}")
    parser.add_argument("--host", default=C.HOST, help="endereço (0.0.0.0 para acesso em rede)")
    parser.add_argument("--port", type=int, default=C.PORT, help="porta HTTP (padrão 5000)")
    parser.add_argument("--debug", action="store_true", help="log detalhado")
    args = parser.parse_args()

    setup_logging(args.debug or C.DEBUG)
    log.info("=" * 70)
    log.info("%s v%s - %s", C.APP_NAME, __version__, C.APP_SUBTITLE)
    log.info("Pasta dos projetos: %s", C.PROJECTS_DIR)
    try:
        bootstrap()
        app = create_app()
        for p in P.discover():
            log.info("Projeto: %s - %s", p["codigo"], p["rede"])
    except Exception:
        log.exception("Falha na inicialização")
        sys.exit(1)

    url_host = "127.0.0.1" if args.host in ("0.0.0.0", "") else args.host
    log.info("Painel disponível em  http://%s:%d", url_host, args.port)
    log.info("Pressione CTRL+C para encerrar.")
    log.info("=" * 70)
    try:
        from waitress import serve          # servidor de produção (opcional)
        serve(app, host=args.host, port=args.port, threads=8)
    except ImportError:
        app.run(host=args.host, port=args.port, debug=False, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
