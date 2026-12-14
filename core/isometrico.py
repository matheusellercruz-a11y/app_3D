"""
Modelo 3D esquemático do trecho EXISTENTE (desmontagem), montado a partir do desenho de referência.

Os desenhos de referência são digitalizações (PDF de imagem, sem escala). O modelo usa somente:
    * as COTAS escritas no desenho (comprimentos e elevações);
    * os ÂNGULOS das curvas da LISTA DE MATERIAIS do desenho;
    * as DIREÇÕES dos eixos do isométrico (A: diagonal para baixo-direita, B: diagonal para cima-direita).
Nada é medido na imagem. O raio das curvas gomadas não está no desenho: cada curva é desenhada como
uma esfera no vértice (representação esquemática). Medida sem cota no desenho fica marcada como
"estimada", com a origem da estimativa, e aparece no painel.

Eixos do modelo (mm): X = eixo A do isométrico, Y = eixo B, Z = elevação (EL do desenho).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
from datetime import datetime
from pathlib import Path

import numpy as np

from . import config as C
from .modelo3d import _GlbWriter

log = logging.getLogger("pipetrack.isometrico")

FORMATO = "ref-1"
S45 = 4000 * math.sin(math.radians(45))          # projeção da perna inclinada de 4000 a 45°

# -----------------------------------------------------------------------------
# Transcrição dos desenhos de referência (14/12/2026)
# -----------------------------------------------------------------------------
ROTAS: dict[str, dict] = {
    "PJ-USIMINAS-UMSA-0054": {
        "desenho": "ZU-8300-M-0001131 (isométrico 1/2)",
        "diametro_mm": 1200,
        "regiao": "subida da curva 7 até o reto BFG DN 1200 EL 8850, passando pelo equipamento (entrada e saída)",
        "pontos": {
            "P7": ((0, -S45, 8850 - S45), "pé da perna inclinada: 4000 a 45° (curvas 3 de 45°, item 3) abaixo de P3"),
            "P3": ((0, 0, 8850), "curvas 3 e 5 no topo; EL 8850 (LDG EL 8850; pernas de 4000 a 45° voltam à mesma EL)"),
            "P6": ((0, 0, 8850 - 5000), "curva 6: cota vertical 5000 abaixo de P3"),
            "PE": ((0, 1500, 8850 - 5000), "entrada do equipamento: cota 1500 a partir do vertical"),
            "PS": ((0, 5200, 8850 - 2000), "saída do equipamento: cota 5200 entre os verticais; cota 2000 abaixo da EL 8850"),
            "P5": ((0, 5200, 8850), "curva 5 do reto BFG DN 1200 EL 8850"),
            "PF": ((3200, 5200, 8850), "cota 3200 do reto BFG (contexto)"),
        },
        "pecas": [
            {"id": "R1", "tipo": "reto", "de": "P7", "ate": "P3", "nome": "Reto inclinado (cota 4000)",
             "fonte": "cota 4000; inclinação de 45° pelas curvas 3 (item 3: curva gomada 45° DN 1200)"},
            {"id": "C1", "tipo": "curva", "em": "P3", "nome": "Curvas 3 (45°) e 5 (90°)",
             "fonte": "itens 3 e 5 da lista de materiais; sem trecho reto cotado entre elas"},
            {"id": "R2", "tipo": "reto", "de": "P3", "ate": "P6", "nome": "Vertical (cota 5000)", "fonte": "cota 5000"},
            {"id": "C2", "tipo": "curva", "em": "P6", "nome": "Curva 6 (90°)", "fonte": "item 6: curva gomada 90° DN 1200, 6 gomos"},
            {"id": "R3", "tipo": "reto", "de": "P6", "ate": "PE", "nome": "Horizontal até a entrada do equipamento (cota 1500)",
             "fonte": "cota 1500"},
            {"id": "R4", "tipo": "reto", "de": "PS", "ate": "P5", "nome": "Vertical da saída do equipamento (cota 2000)",
             "fonte": "cota 2000"},
            {"id": "C3", "tipo": "curva", "em": "P5", "nome": "Curva 5 (90°)", "fonte": "item 5: curva gomada 90° DN 1200, 5 gomos"},
            {"id": "R5", "tipo": "reto", "de": "P5", "ate": "PF", "nome": "Reto BFG DN 1200 EL 8850 (cota 3200)", "fonte": "cota 3200"},
        ],
        "avisos": [
            "Nota 2 do desenho: as medidas, ângulos e elevações devem ser conferidos em campo.",
            "Raio das curvas gomadas não informado: curvas representadas por esferas nos vértices.",
            "Corpo do equipamento sem dimensões no desenho: não representado (vão entre a entrada e a saída).",
        ],
    },
    "PJ-USIMINAS-UMSA-0055": {
        "desenho": "ZU-8300-M-0001179 (isométrico)",
        "diametro_mm": 1200,
        "regiao": "LDG DN 1200 EL +8800, descida pela curva 4 até a EL +1500, equipamento e saída pela curva 5",
        "pontos": {
            "PA": ((-2000, 0, 8800), "cota 2000 antes do vertical, no reto EL +8800 (contexto)"),
            "P4a": ((0, 0, 8800), "curva 4 superior: LDG DN 1200 EL +8800"),
            "P4b": ((0, 0, 1500), "curva 4 inferior: LDG DN 1200 EL +1500"),
            "PM": ((0, 2000, 1500), "cota 2000 no horizontal inferior"),
            "PE": ((0, 7500, 1500), "entrada do equipamento: cotas 2000 + 5500"),
            "PS": ((0, 11200, 8800 - 3000), "saída do equipamento: cota vertical 3000 abaixo da EL +8800; "
                                             "posição ao longo do eixo B ESTIMADA (ver aviso)"),
            "P5": ((0, 11200, 8800), "curva 5: EL +8800 (posição ao longo do eixo B estimada)"),
            "PF": ((8200, 11200, 8800), "cota 8200 do reto EL +8800 (contexto)"),
        },
        "pecas": [
            {"id": "R1", "tipo": "reto", "de": "PA", "ate": "P4a", "nome": "Reto LDG EL +8800 (cota 2000)", "fonte": "cota 2000"},
            {"id": "C1", "tipo": "curva", "em": "P4a", "nome": "Curva 4 superior (90°)",
             "fonte": "item 4: curva gomada 90° DN 1200, 6 gomos"},
            {"id": "R2", "tipo": "reto", "de": "P4a", "ate": "P4b", "nome": "Vertical EL +8800 a EL +1500 (7300)",
             "fonte": "elevações EL +8800 e EL +1500 do desenho"},
            {"id": "C2", "tipo": "curva", "em": "P4b", "nome": "Curva 4 inferior (90°)",
             "fonte": "item 4: curva gomada 90° DN 1200, 6 gomos"},
            {"id": "R3", "tipo": "reto", "de": "P4b", "ate": "PM", "nome": "Horizontal EL +1500 (cota 2000)", "fonte": "cota 2000"},
            {"id": "R4", "tipo": "reto", "de": "PM", "ate": "PE", "nome": "Horizontal até a entrada do equipamento (cota 5500)",
             "fonte": "cota 5500"},
            {"id": "R5", "tipo": "reto", "de": "PS", "ate": "P5", "nome": "Vertical da saída do equipamento (cota 3000)",
             "fonte": "cota 3000", "estimado": True},
            {"id": "C3", "tipo": "curva", "em": "P5", "nome": "Curva 5 (90°)", "fonte": "item 5: curva gomada 90° DN 1200, 4 gomos",
             "estimado": True},
            {"id": "R6", "tipo": "reto", "de": "P5", "ate": "PF", "nome": "Reto LDG EL +8800 (cota 8200)", "fonte": "cota 8200",
             "estimado": True},
        ],
        "avisos": [
            "Nota 2 do desenho: as medidas, ângulos e elevações devem ser conferidos em campo.",
            "Distância entre a entrada e a saída do equipamento NÃO cotada neste desenho: usada a do 0054 "
            "(5200 − 1500 = 3700 mm, mesma configuração de entrada lateral e saída superior), compatível com a "
            "proporção da folha. As peças R5, C3 e R6 estão nessa posição estimada.",
            "Raio das curvas gomadas não informado: curvas representadas por esferas nos vértices.",
            "Corpo do equipamento sem dimensões no desenho: não representado (vão entre a entrada e a saída).",
        ],
    },
}


# -----------------------------------------------------------------------------
# Geometria
# -----------------------------------------------------------------------------
def _cilindro(p0, p1, r, n=40):
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    d = p1 - p0; d /= np.linalg.norm(d)
    a = np.array([1.0, 0, 0]) if abs(d[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(d, a); u /= np.linalg.norm(u); v = np.cross(d, u)
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
    ring = np.outer(np.cos(ang), u) + np.outer(np.sin(ang), v)
    pos = np.vstack([p0 + r * ring, p1 + r * ring, p0, p1])
    idx = []
    for i in range(n):
        j = (i + 1) % n
        idx += [i, j, n + i, j, n + j, n + i]                    # lateral
        idx += [2 * n, j, i, 2 * n + 1, n + i, n + j]           # tampas
    return pos, np.array(idx)


def _esfera(c, r, nu=40, nv=20):
    c = np.asarray(c, float)
    th = np.linspace(0, np.pi, nv + 1); ph = np.linspace(0, 2 * np.pi, nu, endpoint=False)
    pos = np.array([c + r * np.array([np.sin(t) * np.cos(p), np.sin(t) * np.sin(p), np.cos(t)]) for t in th for p in ph])
    idx = []
    for i in range(nv):
        for j in range(nu):
            a, b = i * nu + j, i * nu + (j + 1) % nu
            idx += [a, a + nu, b, b, a + nu, b + nu]
    return pos, np.array(idx)


def _caixa(mn, mx):
    (x0, y0, z0), (x1, y1, z1) = mn, mx
    pos = np.array([[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
                    [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], float)
    idx = [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 1, 2, 6, 1, 6, 5, 2, 3, 7, 2, 7, 6, 3, 0, 4, 3, 4, 7]
    return pos, np.array(idx)


def _assinatura(rota: dict) -> str:
    js = json.dumps({"f": FORMATO, "r": rota}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(js.encode("utf-8")).hexdigest()[:16]


def paths(code: str) -> tuple[Path, Path]:
    return C.MODELS_DIR / f"{code}_referencia.glb", C.MODELS_DIR / f"{code}_referencia.json"


def _comprimento(rota, p) -> float:
    a, b = np.array(rota["pontos"][p["de"]][0], float), np.array(rota["pontos"][p["ate"]][0], float)
    return float(np.linalg.norm(b - a))


def build(code: str) -> dict:
    """Gera o GLB e o JSON do modelo do desenho de referência de um projeto."""
    rota = ROTAS[code]
    D = float(rota["diametro_mm"]); r = D / 2
    pts = {k: np.array(v[0], float) for k, v in rota["pontos"].items()}
    allp = np.array(list(pts.values()))
    mn, mx = allp.min(0) - r, allp.max(0) + r
    ctr = (mn + mx) / 2

    def to_gltf(v_mm):                       # Z para cima -> glTF Y para cima, metros; piso (EL 0) em y = 0
        v = np.asarray(v_mm, float)
        return np.column_stack([(v[:, 0] - ctr[0]) / 1000, v[:, 2] / 1000, -(v[:, 1] - ctr[1]) / 1000])

    w = _GlbWriter()
    mat = w.material("tubulacao", (0.5, 0.5, 0.5))
    pecas = []
    for p in rota["pecas"]:
        if p["tipo"] == "reto":
            pos, idx = _cilindro(pts[p["de"]], pts[p["ate"]], r)
            L = round(_comprimento(rota, p))
            dim = [D, D, L]
        else:
            pos, idx = _esfera(pts[p["em"]], r * 1.03)
            dim = [D, D, D]
        extras = {"id": "tubulacao", "tipo": "tubulacao", "handle": p["id"], "nome": p["nome"], "dim_mm": dim,
                  "fonte": p["fonte"], "estimado": bool(p.get("estimado"))}
        w.node(f"peca_{p['id']}", [w.primitive(to_gltf(pos), idx, mat)], extras)
        pecas.append({"handle": p["id"], "nome": p["nome"], "tipo": p["tipo"], "dim_mm": dim, "fonte": p["fonte"],
                      "estimado": bool(p.get("estimado"))})
    # piso na EL 0 (referência das elevações do desenho), só como contexto
    m = 1500
    pos, idx = _caixa((mn[0] - m, mn[1] - m, -30), (mx[0] + m, mx[1] + m, 0))
    w.node("piso", [w.primitive(to_gltf(pos), idx, w.material("piso", (0.62, 0.65, 0.69)))],
           {"id": "piso", "tipo": "contexto", "nome": "Piso (EL 0, referência das elevações do desenho)"})
    glb, js = paths(code)
    glb.parent.mkdir(parents=True, exist_ok=True)
    w.save(glb, {"unidade": "m", "origem": "desenho de referência"})
    meta = {
        "formato": FORMATO, "assinatura": _assinatura(rota), "gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "desenho": rota["desenho"], "regiao": rota["regiao"], "diametro_mm": D,
        "pontos": {k: {"mm": [round(float(x)) for x in v[0]], "fonte": v[1]} for k, v in rota["pontos"].items()},
        "pecas_tubulacao": pecas, "avisos": rota["avisos"],
        "estimado": any(p.get("estimado") for p in rota["pecas"]),
        "tamanho_kb": round(glb.stat().st_size / 1024),
    }
    js.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("Modelo 3D do desenho de referência gerado: %s (%d peças)", code, len(pecas))
    return meta


def read_meta(code: str) -> dict | None:
    glb, js = paths(code)
    if not (glb.exists() and js.exists()):
        return None
    try:
        return json.loads(js.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def garantir(codes) -> None:
    """Gera (ou atualiza) os modelos de referência que faltam ou cuja transcrição mudou. Rápido (sem AutoCAD)."""
    for code in codes:
        if code not in ROTAS:
            continue
        meta = read_meta(code)
        if meta is None or meta.get("assinatura") != _assinatura(ROTAS[code]):
            try:
                build(code)
            except Exception:                                   # noqa: BLE001 - o painel continua sem o modelo
                log.exception("Falha ao gerar o modelo do desenho de referência de %s", code)


def status(code: str) -> dict:
    meta = read_meta(code) if code in ROTAS else None
    if not meta:
        return {"disponivel": False}
    glb, _ = paths(code)
    return {"disponivel": True, "url": f"/modelos3d/referencia/{code}.glb?v={int(glb.stat().st_mtime)}",
            "por_peca": True, "origem": "referencia", "desenho": meta["desenho"], "regiao": meta["regiao"],
            "gerado_em": meta["gerado_em"], "pecas_tubulacao": meta["pecas_tubulacao"], "avisos": meta["avisos"],
            "estimado": meta.get("estimado", False)}
