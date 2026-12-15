"""
Modelo 3D esquemático do trecho EXISTENTE (desmontagem), montado a partir do desenho de referência.

Os desenhos de referência são digitalizações (PDF de imagem, sem escala). O modelo usa somente:
    * as COTAS escritas no desenho (comprimentos e elevações);
    * os ÂNGULOS das curvas da LISTA DE MATERIAIS do desenho;
    * as DIREÇÕES dos eixos do isométrico (A: diagonal para baixo-direita, B: diagonal para cima-direita).
Nada é medido na imagem. O raio das curvas gomadas não está no desenho: as curvas são desenhadas com
raio esquemático de 1 x DN. O equipamento (a ser removido futuramente) também não tem cotas: aparece com
a forma do desenho (corpo cilíndrico com face gradeada, sobre base) e tamanho definido pelas conexões.
As linhas de corte marcadas pelo usuário aparecem como anéis. Medida sem cota no desenho fica marcada
como "estimada", com a origem da estimativa, e aparece no painel.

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

FORMATO = "ref-4"
# Raio das curvas: NÃO cotado nos desenhos. Valor ESQUEMÁTICO (1 x DN) só para desenhar a curva.
R_CURVA = 1.0
CORTE_FONTE = "Linha de corte marcada pelo usuário sobre o desenho {d} (imagem enviada em 14/12/2026)"
S45 = 4000 * math.sin(math.radians(45))          # projeção da perna inclinada de 4000 a 45°

# -----------------------------------------------------------------------------
# Transcrição dos desenhos de referência (14/12/2026)
# -----------------------------------------------------------------------------
ROTAS: dict[str, dict] = {
    "PJ-USIMINAS-UMSA-0054": {
        "desenho": "ZU-8300-M-0001131 (isométrico 1/2)",
        "diametro_mm": 1200,
        "regiao": "LDG DN 1200 EL 8850 (curva 4), descida e subida pelas pernas de 4000 (curva 7, SAL-15), "
                  "equipamento (entrada e saída) e reto BFG DN 1200 EL 8850 até o item 9 e a torre \"CONT. EM A\"",
        "pontos": {
            "PA": ((-S45, -S45 - 3000, 8850), "reto LDG DN 1200 EL 8850 antes da curva 4 (contexto; comprimento "
                                             "ilustrativo, sem cota no desenho)"),
            "P4": ((-S45, -S45, 8850), "curva 4: LDG DN 1200 EL 8850; perna de 4000 até a curva 7 (eixo A do isométrico)"),
            "P7": ((0, -S45, 8850 - S45), "pé da perna inclinada: 4000 a 45° (curvas 3 de 45°, item 3) abaixo de P3"),
            "P3": ((0, 0, 8850), "curvas 3 e 5 no topo; EL 8850 (LDG EL 8850; pernas de 4000 a 45° voltam à mesma EL)"),
            "P6": ((0, 0, 8850 - 5000), "curva 6: cota vertical 5000 abaixo de P3"),
            "PE": ((0, 1500, 8850 - 5000), "entrada do equipamento: cota 1500 a partir do vertical"),
            "PS": ((0, 5200, 8850 - 2000), "saída do equipamento: cota 5200 entre os verticais; cota 2000 abaixo da EL 8850"),
            "P5": ((0, 5200, 8850), "curva 5 do reto BFG DN 1200 EL 8850"),
            "PF": ((3200, 5200, 8850), "cota 3200 do reto BFG (contexto)"),
            "PG": ((3200 + 13200, 5200, 8850), "cota 13200 do reto BFG até o item 9 (contexto)"),
            # continuação do reto depois do item 9, até a torre "CONT. EM A" (cotas da folha)
            "PH": ((16400 + 1500, 5200, 8850), "cota 1500 depois do item 9 (contexto)"),
            "PI": ((17900 + 12000, 5200, 8850), "cota 12000 (contexto)"),
            "PJ": ((29900 + 15300, 5200, 8850), "cota 15300 (contexto)"),
            "PK": ((45200 + 16500, 5200, 8850), "cota 16500 (contexto)"),
            "PL": ((61700 + 1300, 5200, 8850), "cota 1300 até a torre \"CONT. EM A\" (contexto)"),
        },
        "pecas": [
            {"id": "RA", "tipo": "reto", "de": "PA", "ate": "P4", "nome": "Reto LDG DN 1200 EL 8850 (contexto)",
             "fonte": "LDG DN 1200 EL 8850; comprimento ilustrativo (sem cota no desenho)", "estimado": True},
            {"id": "C4", "tipo": "curva", "em": "P4", "nome": "Curva 4",
             "fonte": "curva 4 do desenho; ângulo pela geometria: do LDG horizontal para a descida de 4000"},
            {"id": "RB", "tipo": "reto", "de": "P4", "ate": "P7", "nome": "Reto inclinado de descida (cota 4000)",
             "fonte": "cota 4000; desce da EL 8850 até a EL da curva 7 (2828 = 4000 x sen 45°)"},
            {"id": "C7", "tipo": "curva", "em": "P7", "nome": "Curva 7 (suporte SAL-15)",
             "fonte": "curva 7 do desenho; ângulo pela geometria das duas pernas de 4000 a 45°"},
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
            {"id": "R6", "tipo": "reto", "de": "PF", "ate": "PG", "nome": "Reto BFG DN 1200 EL 8850 (cota 13200) até o item 9",
             "fonte": "cota 13200"},
            *[{"id": pid, "tipo": "reto", "de": a, "ate": b, "nome": f"Reto DN 1200 EL 8850 (cota {cota})",
               "fonte": f"cota {cota} do desenho (continuação até \"CONT. EM A\")"}
              for pid, a, b, cota in (("R7", "PG", "PH", 1500), ("R8", "PH", "PI", 12000), ("R9", "PI", "PJ", 15300),
                                      ("R10", "PJ", "PK", 16500), ("R11", "PK", "PL", 1300))],
        ],
        "cortes": [(pid, lado, CORTE_FONTE.format(d="ZU-8300-M-0001131"))
                   for pid, lado in (("C1", "inicio"), ("R3", "fim"), ("R4", "inicio"), ("C3", "fim"))],
        "equipamento": {"entrada": "PE", "saida": "PS", "peca_entrada": "R3"},
        # suportes que aparecem no desenho. Na linha BFG ficam nas marcas das cotas (fim da 3200, item 9, fim
        # da 12000 e da 15300, torre "CONT. EM A"); os da região das curvas não têm cota: posição aproximada
        # lida na folha. Dimensões dos suportes: esquemáticas (aviso correspondente em "avisos")
        "suportes": [
            {"tipo": "poste", "peca": "RA", "f": 0.6, "nome": "Suporte do LDG perto da curva 4 (posição aproximada)"},
            {"tipo": "portico", "peca": "C7", "f": 0.5, "nome": "Suporte SAL-15 (curva 7)"},
            {"tipo": "poste", "peca": "C1", "f": 0.5, "nome": "Suporte junto às curvas 3 e 5 (posição aproximada)"},
            {"tipo": "portico", "peca": "R6", "f": 0.0, "nome": "Suporte do reto BFG no fim da cota 3200"},
            {"tipo": "torre", "peca": "R6", "f": 1.0, "nome": "Torre de suporte no item 9 (fim da cota 13200)"},
            {"tipo": "portico", "peca": "R8", "f": 1.0, "nome": "Suporte no fim da cota 12000"},
            {"tipo": "portico", "peca": "R9", "f": 1.0, "nome": "Suporte no fim da cota 15300"},
            {"tipo": "torre", "peca": "R11", "f": 1.0, "nome": "Torre \"CONT. EM A\" (fim da cota 1300)"},
        ],
        "avisos": [
            "Nota 2 do desenho: as medidas, ângulos e elevações devem ser conferidos em campo.",
            "Raio das curvas gomadas não informado: curvas desenhadas com raio esquemático de 1 x DN "
            "(menor onde o reto entre duas curvas é curto).",
            "Equipamento sem dimensões no desenho: representado de forma esquemática (corpo cilíndrico com face "
            "gradeada sobre base, como no desenho), com tamanho definido pelas conexões de entrada e saída.",
            "Suportes com dimensões esquemáticas (não cotadas). Na linha BFG estão nas marcas das cotas; os da "
            "região das curvas (LDG perto da curva 4 e curvas 3 e 5) em posição aproximada lida na folha. O reto "
            "LDG antes da curva 4 tem comprimento ilustrativo.",
            "A linha LDG de cima da folha (cotas 18000, 13000, 14700, 16200 e 3000) não aparece: a distância "
            "entre ela e este trecho não está cotada.",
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
        "cortes": [(pid, lado, CORTE_FONTE.format(d="ZU-8300-M-0001179"))
                   for pid, lado in (("C1", "inicio"), ("R4", "fim"), ("R5", "inicio"), ("C3", "fim"))],
        "equipamento": {"entrada": "PE", "saida": "PS", "peca_entrada": "R4"},
        "avisos": [
            "Nota 2 do desenho: as medidas, ângulos e elevações devem ser conferidos em campo.",
            "Distância entre a entrada e a saída do equipamento NÃO cotada neste desenho: usada a do 0054 "
            "(5200 − 1500 = 3700 mm, mesma configuração de entrada lateral e saída superior), compatível com a "
            "proporção da folha. As peças R5, C3 e R6 estão nessa posição estimada.",
            "Raio das curvas gomadas não informado: curvas desenhadas com raio esquemático de 1 x DN "
            "(menor onde o reto entre duas curvas é curto).",
            "Equipamento sem dimensões no desenho: representado de forma esquemática (corpo cilíndrico com face "
            "gradeada sobre base, como no desenho), com tamanho definido pelas conexões de entrada e saída.",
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


def _varrer(centros, tangentes, r, n=48):
    """Tubo varrido ao longo de um caminho (curva): anéis perpendiculares à tangente, sem tampas."""
    centros = [np.asarray(c, float) for c in centros]; tangentes = [np.asarray(t, float) for t in tangentes]
    t0 = tangentes[0] / np.linalg.norm(tangentes[0])
    a = np.array([1.0, 0, 0]) if abs(t0[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(t0, a); u /= np.linalg.norm(u)
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
    rings = []
    for c, t in zip(centros, tangentes):
        t = t / np.linalg.norm(t)
        u = u - np.dot(u, t) * t; u /= np.linalg.norm(u)          # transporte paralelo do referencial
        v = np.cross(t, u)
        rings.append(c + r * (np.outer(np.cos(ang), u) + np.outer(np.sin(ang), v)))
    pos = np.vstack(rings)
    idx = []
    for k in range(len(rings) - 1):
        o0, o1 = k * n, (k + 1) * n
        for i in range(n):
            j = (i + 1) % n
            idx += [o0 + i, o0 + j, o1 + i, o0 + j, o1 + j, o1 + i]
    return pos, np.array(idx)


def _caixa_orient(c, ex, ey, ez, h):
    """Caixa centrada em c com eixos ex, ey, ez (unitários, ortogonais, mão direita) e meias medidas h."""
    c = np.asarray(c, float); E = [np.asarray(e, float) for e in (ex, ey, ez)]
    pos = np.array([c + sx * h[0] * E[0] + sy * h[1] * E[1] + sz * h[2] * E[2]
                    for sz in (-1, 1) for sy in (-1, 1) for sx in (-1, 1)])
    # mesma ordem de vértices de _caixa: (x0,y0),(x1,y0),(x1,y1),(x0,y1) em z0 e z1
    pos = pos[[0, 1, 3, 2, 4, 5, 7, 6]]
    _p, idx = _caixa((0, 0, 0), (1, 1, 1))
    return pos, idx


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


def _equipamento(w, rota, pts, ends, D, to_gltf) -> dict:
    """Equipamento a ser removido futuramente — representação ESQUEMÁTICA.

    Forma tirada do desenho de referência: corpo cilíndrico horizontal, com a face voltada para a entrada
    gradeada, apoiado numa base. O desenho não cota o equipamento; o envelope é definido só pelas conexões:
      * eixo do corpo na direção do tubo de entrada; face frontal no ponto de entrada;
      * topo do corpo na elevação da saída (o tubo de saída nasce no topo);
      * fundo um DN abaixo da entrada (o bocal de entrada cabe na face);
      * comprimento até um DN além do eixo da saída.
    """
    eq = rota["equipamento"]
    r = D / 2
    pe, ps = pts[eq["entrada"]], pts[eq["saida"]]
    ax = ends[eq["peca_entrada"]][1][1]                         # direção do tubo de entrada
    ax = ax / np.linalg.norm(ax)
    up = np.array([0, 0, 1.0])
    lat = np.cross(ax, up); lat /= np.linalg.norm(lat)
    topo, fundo = ps[2], pe[2] - D
    Rb = (topo - fundo) / 2
    zc = (topo + fundo) / 2
    comp = float(np.dot(ps - pe, ax)) + D
    frente = np.array([pe[0], pe[1], zc])                      # eixo do corpo alinhado com o bocal de entrada
    tras = frente + ax * comp
    corpo = w.material("equipamento", (0.45, 0.4, 0.7))
    detalhe = w.material("equipamento_detalhe", (0.25, 0.22, 0.4))
    prims_corpo, prims_det = [], []
    prims_corpo.append(_cilindro(frente, tras, Rb, 64))
    # face gradeada (como no desenho): aro e barras na face voltada para a entrada
    Rg = 0.82 * Rb
    prims_det.append(_cilindro(frente - ax * 60, frente, Rb * 1.02, 64))          # aro da face
    for s in (-0.5, 0.0, 0.5):
        hv = math.sqrt(max(Rg ** 2 - (s * Rg) ** 2, 0))
        prims_det.append(_caixa_orient(frente - ax * 110 + lat * s * Rg, lat, ax, up, (45, 50, hv)))   # verticais
        prims_det.append(_caixa_orient(frente - ax * 110 + up * s * Rg, lat, ax, up, (hv, 50, 45)))   # horizontais
    # bocais com flange na entrada e na saída
    prims_det.append(_cilindro(pe - ax * 160, pe - ax * 60, r * 1.3, 48))
    prims_det.append(_cilindro(ps + up * 80, ps + up * 180, r * 1.3, 48))
    # base: bloco único do piso (EL 0) até o fundo do corpo, um pouco mais longo que ele (como no desenho)
    c = frente + ax * comp / 2
    h = zc - 0.55 * Rb
    prims_det.append(_caixa_orient(np.array([c[0], c[1], h / 2]), lat, ax, up, (Rb * 0.75, comp * 0.55, h / 2)))
    fonte = ("Forma do desenho de referência (corpo cilíndrico horizontal com face gradeada, sobre base). "
             "Sem cotas no desenho: tamanho definido pelas conexões de entrada e saída e pelo DN (esquemático).")
    for nome, prims, m in (("corpo", prims_corpo, corpo), ("detalhes", prims_det, detalhe)):
        gl = [w.primitive(to_gltf(pos), idx, m) for pos, idx in prims]
        w.node(f"equipamento_{nome}", gl, {"id": "equipamento", "tipo": "equipamento", "handle": "EQ",
                                           "nome": "Equipamento — remoção futura (esquemático)", "fonte": fonte})
    allp = np.vstack([pos for pos, _i in prims_corpo + prims_det])
    return {"nome": "Equipamento — remoção futura", "fonte": fonte, "esquematico": True,
            "envelope_mm": {"diametro": round(2 * Rb), "comprimento": round(comp), "eixo_el": round(zc)},
            "_min": allp.min(0), "_max": allp.max(0)}


def _ponto_linha(linha, f):
    """Ponto a uma fração f do comprimento de uma linha de centro (polilinha)."""
    seg = [float(np.linalg.norm(q - p)) for p, q in zip(linha, linha[1:])]
    alvo = f * sum(seg)
    for (p, q), L in zip(zip(linha, linha[1:]), seg):
        if alvo <= L or L == seg[-1]:
            return p + (q - p) * (min(alvo, L) / L if L else 0)
        alvo -= L
    return linha[-1]


def _suportes(w, rota, linhas, D, to_gltf):
    """Suportes ESQUEMÁTICOS (o desenho não os cota): postes, pórtico e torre do piso (EL 0) até o tubo."""
    r = D / 2
    up = np.array([0, 0, 1.0])
    prims, nomes = [], []
    for s in rota["suportes"]:
        linha = linhas[s["peca"]]
        q = _ponto_linha(linha, s["f"])
        k = min(range(len(linha) - 1), key=lambda i: np.linalg.norm((linha[i] + linha[i + 1]) / 2 - q))
        d = linha[k + 1] - linha[k]
        dh = np.array([d[0], d[1], 0.0])
        dh = dh / np.linalg.norm(dh) if np.linalg.norm(dh) > 1e-6 else np.array([1.0, 0, 0])
        lat = np.cross(up, dh)
        topo = q[2] - r                               # apoio sob o tubo
        if s["tipo"] == "poste":
            pes = [q]
        elif s["tipo"] == "portico":
            pes = [q + lat * 0.8 * D, q - lat * 0.8 * D]
        else:                                         # torre: 4 montantes
            pes = [q + lat * sl * 0.7 * D + dh * sd * 0.7 * D for sl in (-1, 1) for sd in (-1, 1)]
        for p in pes:
            prims.append(_caixa_orient(np.array([p[0], p[1], topo / 2]), dh, lat, up, (110, 110, topo / 2)))
        # travessa de apoio sob o tubo
        larg = 0.8 * D + 150 if len(pes) > 1 else 0.6 * D
        prof = 0.7 * D + 150 if s["tipo"] == "torre" else 150
        prims.append(_caixa_orient(np.array([q[0], q[1], topo - 100]), dh, lat, up, (prof, larg, 100)))
        if s["tipo"] == "torre":                      # treliça: travessas a cada 1500 mm e diagonais em X
            a = 0.7 * D
            niveis = [0.0, *np.arange(1500, topo - 300, 1500), topo - 200]
            for z in niveis[1:]:
                for sl in (-1, 1):
                    c = q + lat * sl * a
                    prims.append(_caixa_orient(np.array([c[0], c[1], z]), dh, lat, up, (a, 50, 50)))
                    c = q + dh * sl * a
                    prims.append(_caixa_orient(np.array([c[0], c[1], z]), dh, lat, up, (50, a, 50)))
            for z0, z1 in zip(niveis, niveis[1:]):
                h = z1 - z0; zc = (z0 + z1) / 2
                for face, normal in ((dh, lat), (lat, dh)):           # 4 faces da torre
                    for sl in (-1, 1):
                        c = q + normal * sl * a
                        for sx in (-1, 1):                            # as duas diagonais do X
                            ex = face * (2 * a) * sx + up * h
                            L = float(np.linalg.norm(ex)); ex = ex / L
                            ez = np.cross(ex, normal); ez = ez / np.linalg.norm(ez)
                            prims.append(_caixa_orient(np.array([c[0], c[1], zc]), ex, normal, ez, (L / 2, 30, 30)))
        nomes.append(s["nome"])
    mat = w.material("suporte", (0.55, 0.58, 0.62))
    w.node("suportes", [w.primitive(to_gltf(pos), idx, mat) for pos, idx in prims],
           {"id": "suporte", "tipo": "suporte", "nome": "Suportes (esquemáticos, sem cota no desenho)",
            "itens": nomes})
    allp = np.vstack([pos for pos, _i in prims])
    return allp.min(0), allp.max(0)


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
    unit = lambda v: v / np.linalg.norm(v)                                   # noqa: E731
    retos = [p for p in rota["pecas"] if p["tipo"] == "reto"]

    # curvas: raio ESQUEMÁTICO (o desenho não cota o raio); os retos são encurtados na tangente da curva
    curvas = {}
    for c in (p for p in rota["pecas"] if p["tipo"] == "curva"):
        V = pts[c["em"]]
        pin = next(p for p in retos if p["ate"] == c["em"])
        pout = next(p for p in retos if p["de"] == c["em"])
        d1, d2 = unit(V - pts[pin["de"]]), unit(pts[pout["ate"]] - V)
        th = float(np.arccos(np.clip(np.dot(d1, d2), -1, 1)))
        Rc = R_CURVA * D
        t = Rc * math.tan(th / 2)
        curvas[c["em"]] = {"d1": d1, "d2": d2, "th": th, "Rc": Rc, "t": t, "V": V}
    # reto curto entre curvas fechadas: reduz o raio esquemático das curvas para caberem (90% do reto)
    for p in retos:
        L = _comprimento(rota, p)
        ks = [curvas[v] for v in (p["de"], p["ate"]) if v in curvas]
        soma = sum(k["t"] for k in ks)
        if soma > 0.9 * L:
            f = 0.9 * L / soma
            for k in ks:
                k["Rc"] *= f
                k["t"] *= f

    ends = {}                                    # início/fim desenhados de cada peça: (ponto, direção)
    linhas = {}                                  # linha de centro desenhada de cada peça (pontos)
    pecas = []
    for p in rota["pecas"]:
        if p["tipo"] == "reto":
            a, b = pts[p["de"]], pts[p["ate"]]
            d = unit(b - a)
            a2 = a + d * (curvas[p["de"]]["t"] if p["de"] in curvas else 0)
            b2 = b - d * (curvas[p["ate"]]["t"] if p["ate"] in curvas else 0)
            if np.dot(b2 - a2, d) <= 0:
                raise ValueError(f"{code}: reto {p['id']} curto demais para o raio esquemático das curvas")
            # saída do equipamento: o tubo entra um pouco no corpo (fecha a fresta da superfície curva)
            a_vis = a2 - d * 0.25 * D if p["de"] == (rota.get("equipamento") or {}).get("saida") else a2
            pos, idx = _cilindro(a_vis, b2, r, 48)
            ends[p["id"]] = ((a2, d), (b2, d))
            linhas[p["id"]] = [a2, b2]
            dim = [D, D, round(_comprimento(rota, p))]
        else:
            k = curvas[p["em"]]
            n = unit(k["d2"] - np.dot(k["d2"], k["d1"]) * k["d1"])         # para o centro da curva
            T1 = k["V"] - k["d1"] * k["t"]
            O = T1 + n * k["Rc"]
            fis = np.linspace(0, k["th"], max(16, int(math.degrees(k["th"]) / 4)))
            cs = [O - k["Rc"] * (n * math.cos(f) - k["d1"] * math.sin(f)) for f in fis]
            ts = [k["d1"] * math.cos(f) + n * math.sin(f) for f in fis]
            pos, idx = _varrer(cs, ts, r, 48)
            ends[p["id"]] = ((cs[0], k["d1"]), (cs[-1], k["d2"]))
            linhas[p["id"]] = cs
            dim = [D, D, round(k["Rc"])]
        extras = {"id": "tubulacao", "tipo": "tubulacao", "handle": p["id"], "nome": p["nome"], "dim_mm": dim,
                  "fonte": p["fonte"], "estimado": bool(p.get("estimado"))}
        w.node(f"peca_{p['id']}", [w.primitive(to_gltf(pos), idx, mat)], extras)
        pecas.append({"handle": p["id"], "nome": p["nome"], "tipo": p["tipo"], "dim_mm": dim, "fonte": p["fonte"],
                      "estimado": bool(p.get("estimado"))})

    # linhas de corte marcadas pelo usuário: anel fino no limite das peças
    mat_corte = w.material("corte", (0.8, 0.1, 0.5))
    for n_corte, (pid, lado, fonte) in enumerate(rota.get("cortes", []), start=1):
        c, d = ends[pid][0 if lado == "inicio" else 1]
        pos, idx = _varrer([c - d * 60, c + d * 60], [d, d], r * 1.08, 48)        # cinta aberta (sem tampas)
        w.node(f"corte_{n_corte}", [w.primitive(to_gltf(pos), idx, mat_corte)],
               {"id": "corte", "tipo": "corte", "handle": f"Corte {n_corte}", "nome": f"Linha de corte {n_corte}",
                "fonte": fonte})

    eq = rota.get("equipamento")
    equip_meta = _equipamento(w, rota, pts, ends, D, to_gltf) if eq else None

    if equip_meta:
        mn, mx = np.minimum(mn, equip_meta["_min"]), np.maximum(mx, equip_meta["_max"])
        equip_meta = {k: v for k, v in equip_meta.items() if not k.startswith("_")}
    if rota.get("suportes"):
        smin, smax = _suportes(w, rota, linhas, D, to_gltf)
        mn, mx = np.minimum(mn, smin), np.maximum(mx, smax)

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
        "pecas_tubulacao": pecas, "avisos": rota["avisos"], "equipamento": equip_meta,
        "cortes": [{"numero": i, "peca": pid, "lado": lado, "fonte": f}
                   for i, (pid, lado, f) in enumerate(rota.get("cortes", []), start=1)],
        "raio_curva_esquematico_mm": R_CURVA * D,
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
            "estimado": meta.get("estimado", False), "equipamento": meta.get("equipamento"),
            "cortes": len(meta.get("cortes") or [])}
