"""
Modelo 3D de cada projeto, gerado a partir do DWG da pasta do projeto.

    DWG --(AutoCAD Core Console + core/autocad/exportar_solidos.lsp)--> STL por sólido
        --(este módulo)--> APP_3D/modelos_3d/<código>.glb  +  <código>.json (metadados)

Nenhuma geometria é criada pelo app: o GLB contém exatamente os sólidos 3D (3DSOLID) do DWG,
inclusive os que estão dentro de blocos, nas coordenadas do desenho.

Tubulação: grupo de sólidos (mesma layer e cor do DWG) que contém peças cuja menor dimensão do
envelope corresponde ao diâmetro informado no plano de corte (aba Projetos da planilha). É a parte
que muda de cor conforme o avanço; os demais sólidos (estrutura, andaime, acessórios) são contexto.
"""
from __future__ import annotations

import csv
import glob
import json
import logging
import queue
import re
import shutil
import struct
import subprocess
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

from . import config as C

log = logging.getLogger("pipetrack.modelo3d")

# versão do formato do GLB/JSON; modelos de versão anterior são gerados de novo automaticamente
#   2: cada peça da tubulação é um nó separado (handle do DWG), para a cor por trecho
FORMATO = 2

# Cores AutoCAD (ACI) mais usadas, só para identificar os grupos na legenda
ACI_NOMES = {1: "vermelho", 2: "amarelo", 3: "verde", 4: "ciano", 5: "azul", 6: "magenta", 7: "branco/preto",
             8: "cinza escuro", 9: "cinza claro", 30: "laranja", 33: "laranja", 250: "cinza", 251: "cinza",
             252: "cinza", 253: "cinza", 254: "cinza", 255: "branco"}


# =============================================================================
# AutoCAD
# =============================================================================
def find_autocad() -> Path | None:
    """accoreconsole.exe do AutoCAD (o do DWG TrueView não exporta geometria)."""
    if C.AUTOCAD_CONSOLE:
        p = Path(C.AUTOCAD_CONSOLE)
        return p if p.exists() else None
    found = [Path(p) for p in glob.glob(r"C:\Program Files\Autodesk\AutoCAD *\accoreconsole.exe")]
    found.sort(key=lambda p: p.parent.name, reverse=True)          # versão mais nova primeiro
    return found[0] if found else None


def _run_autocad(exe: Path, dwg: Path, work: Path, tag: str) -> None:
    """Executa o script de exportação; o desenho é aberto a partir de uma cópia e descartado."""
    local = work / "modelo.dwg"
    shutil.copy2(dwg, local)
    lisp = C.AUTOCAD_LISP.as_posix()
    scr = work / "exportar.scr"
    # bytes exatos: em modo texto o Windows transformaria \r\n em \r\r\n (linha vazia = resposta errada)
    scr.write_bytes(("SECURELOAD\r\n0\r\n"
                     f'(load "{lisp}")\r\n'
                     f'(pt-exportar "{work.as_posix()}" "{tag}")\r\n'
                     "QUIT\r\nY\r\n").encode("ascii"))
    with open(work / "console.log", "wb") as out:
        proc = subprocess.Popen([str(exe), "/i", str(local), "/s", str(scr), "/l", "en-US"],
                                stdout=out, stderr=subprocess.STDOUT, cwd=str(work),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            proc.wait(timeout=C.AUTOCAD_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise RuntimeError(f"o AutoCAD não terminou em {C.AUTOCAD_TIMEOUT_S} s") from None
    steps = (work / "log.txt").read_text(encoding="latin1") if (work / "log.txt").exists() else ""
    err = re.search(r"ERRO: (.*)", steps)
    if err or "fim " not in steps:
        raise RuntimeError(f"exportação do AutoCAD incompleta ({err.group(1) if err else 'sem registro de fim'}); "
                           f"veja {work / 'console.log'}")


# =============================================================================
# STL -> GLB
# =============================================================================
def _read_stl(p: Path) -> np.ndarray:
    b = p.read_bytes()
    if b[:5].lower() == b"solid" and b"facet" in b[:400]:
        v = [l.split()[1:4] for l in b.decode("latin1").splitlines() if l.strip().startswith("vertex")]
        return np.asarray(v, dtype=np.float64).reshape(-1, 3, 3)
    n = struct.unpack("<I", b[80:84])[0]
    a = np.frombuffer(b[84:84 + n * 50], dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]))
    return a["v"].astype(np.float64).reshape(-1, 3, 3)


def _weld(tris_mm: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vértices únicos (0,1 mm) e índices dos triângulos."""
    v = tris_mm.reshape(-1, 3)
    q = np.round(v * 10).astype(np.int64)
    _u, first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    return v[first], inv.reshape(-1).astype(np.int64)


class _GlbWriter:
    def __init__(self):
        self.bin = bytearray()
        self.views, self.accessors, self.meshes, self.nodes, self.materials = [], [], [], [], []

    def _view(self, data: bytes, target: int) -> int:
        while len(self.bin) % 4:
            self.bin.append(0)
        self.views.append({"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data), "target": target})
        self.bin += data
        return len(self.views) - 1

    def primitive(self, pos: np.ndarray, idx: np.ndarray, material: int) -> dict:
        pos = pos.astype(np.float32)
        pv = self._view(pos.tobytes(), 34962)
        self.accessors.append({"bufferView": pv, "componentType": 5126, "count": len(pos), "type": "VEC3",
                               "min": pos.min(0).tolist(), "max": pos.max(0).tolist()})
        pa = len(self.accessors) - 1
        if len(pos) <= 65535:
            ib, ct = idx.astype(np.uint16).tobytes(), 5123
        else:
            ib, ct = idx.astype(np.uint32).tobytes(), 5125
        iv = self._view(ib, 34963)
        self.accessors.append({"bufferView": iv, "componentType": ct, "count": len(idx), "type": "SCALAR"})
        return {"attributes": {"POSITION": pa}, "indices": len(self.accessors) - 1, "material": material}

    def material(self, name: str, rgb: tuple[float, float, float]) -> int:
        self.materials.append({"name": name, "pbrMetallicRoughness": {
            "baseColorFactor": [*rgb, 1.0], "metallicFactor": 0.1, "roughnessFactor": 0.75}})
        return len(self.materials) - 1

    def node(self, name: str, prims: list[dict], extras: dict) -> None:
        self.meshes.append({"name": name, "primitives": prims})
        self.nodes.append({"name": name, "mesh": len(self.meshes) - 1, "extras": extras})

    def save(self, path: Path, extras: dict) -> None:
        while len(self.bin) % 4:
            self.bin.append(0)
        gltf = {"asset": {"version": "2.0", "generator": "PipeTrack 4D (sólidos do DWG via AutoCAD)"},
                "scene": 0, "scenes": [{"nodes": list(range(len(self.nodes))), "extras": extras}],
                "nodes": self.nodes, "meshes": self.meshes, "materials": self.materials,
                "accessors": self.accessors, "bufferViews": self.views,
                "buffers": [{"byteLength": len(self.bin)}]}
        js = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        js += b" " * ((4 - len(js) % 4) % 4)
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "wb") as f:
            f.write(struct.pack("<4sII", b"glTF", 2, total))
            f.write(struct.pack("<I4s", len(js), b"JSON")); f.write(js)
            f.write(struct.pack("<I4s", len(self.bin), b"BIN\x00")); f.write(self.bin)
        tmp.replace(path)


def _parse_diam(v) -> float | None:
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or ""))
    return float(m.group().replace(",", ".")) if m else None


def build_glb(work: Path, tag: str, diametro_mm: float | None, glb: Path) -> dict:
    """Monta o GLB a partir dos STLs exportados; devolve os metadados do modelo."""
    off = np.array([float(x) for x in (work / f"{tag}_offset.txt").read_text().split()[0].split(";")])
    rows = list(csv.DictReader(open(work / f"{tag}_solidos.csv", encoding="latin1", newline=""), delimiter=";"))
    solids = []
    for r in rows:
        p = work / r["stl"]
        if not p.exists():
            continue
        t = _read_stl(p)
        if len(t):
            t = t - off                                        # coordenadas do desenho (mm)
            ext = t.reshape(-1, 3).max(0) - t.reshape(-1, 3).min(0)
            solids.append({"layer": r["layer"], "aci": int(r["cor_aci"] or 7), "handle": r["handle"],
                           "bloco": r.get("bloco") == "1", "tris": t, "menor": float(np.sort(ext)[0])})
    if not solids:
        raise RuntimeError("o DWG não tem sólidos 3D (3DSOLID) no espaço do modelo")

    # tubulação: grupos (layer, cor) com peças do diâmetro do plano de corte
    hits = Counter()
    if diametro_mm:
        lo, hi = C.PIPE_DIAM_TOL
        for s in solids:
            if not s["bloco"] and lo * diametro_mm <= s["menor"] <= hi * diametro_mm:
                hits[(s["layer"], s["aci"])] += 1
    pipe_keys = set(hits)

    groups: dict[tuple, list] = defaultdict(list)
    for s in solids:
        k = (s["layer"], s["aci"], s["bloco"]) if (s["layer"], s["aci"]) not in pipe_keys else ("__tubo__",)
        groups[k].append(s)

    allv = np.concatenate([s["tris"].reshape(-1, 3) for s in solids])
    mn, mx = allv.min(0), allv.max(0)
    origin = np.array([(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2]])

    def to_gltf(v_mm):                                         # AutoCAD Z para cima -> glTF Y para cima, metros
        v = (v_mm - origin) / 1000.0
        return np.column_stack([v[:, 0], v[:, 2], -v[:, 1]])

    w = _GlbWriter()
    meta_groups = []
    pecas = []
    order = sorted(groups, key=lambda k: (k[0] != "__tubo__", -len(groups[k])))
    for k in order:
        members = groups[k]
        is_pipe = k[0] == "__tubo__"
        if is_pipe:
            # uma peça (sólido) por nó, identificada pelo handle do DWG: permite colorir por trecho
            mat = w.material("tubulacao", (0.5, 0.5, 0.5))
            for s in members:
                pos, idx = _weld(s["tris"])
                v = s["tris"].reshape(-1, 3)
                dim = np.sort(v.max(0) - v.min(0)).round(0).tolist()
                w.node(f"peca_{s['handle']}", [w.primitive(to_gltf(pos), idx, mat)],
                       {"id": "tubulacao", "tipo": "tubulacao", "handle": s["handle"], "layer": s["layer"],
                        "dim_mm": dim})
                pecas.append({"handle": s["handle"], "layer": s["layer"], "cor_aci": s["aci"], "dim_mm": dim,
                              "triangulos": len(s["tris"])})
            meta_groups.append({"id": "tubulacao", "tipo": "tubulacao", "nome": "Tubulação",
                                "layers": sorted({f"{s['layer']} (cor {s['aci']})" for s in members}),
                                "solidos": len(members), "triangulos": int(sum(len(s["tris"]) for s in members))})
            continue
        if is_pipe:
            name, gid = "Tubulação", "tubulacao"
            layers = sorted({f"{s['layer']} (cor {s['aci']})" for s in members})
            rgb = (0.5, 0.5, 0.5)
        else:
            layer, aci, bloco = k
            gid = f"g{len(meta_groups)}"
            name = f"Layer {layer} - cor {aci}" + (" - de blocos" if bloco else "")
            layers = [f"{layer} (cor {aci} {ACI_NOMES.get(aci, '')})".replace(" )", ")")]
            rgb = (0.62, 0.65, 0.69)
        mat = w.material(gid, rgb)
        prims, chunk, nverts = [], [], 0
        tri_total = 0

        def flush():
            nonlocal chunk, nverts
            if chunk:
                pos, idx = _weld(np.concatenate([c["tris"] for c in chunk]))
                prims.append(w.primitive(to_gltf(pos), idx, mat))
            chunk, nverts = [], 0

        for s in members:
            nv = len(s["tris"]) * 3
            if nverts + nv > 150_000:                          # após a solda fica bem abaixo de 65535
                flush()
            chunk.append(s); nverts += nv; tri_total += len(s["tris"])
        flush()
        extras = {"id": gid, "tipo": "contexto", "nome": name, "layers": layers,
                  "solidos": len(members), "triangulos": tri_total}
        w.node(gid, prims, extras)
        meta_groups.append(extras)

    size_mm = (mx - mn).round(0).tolist()
    w.save(glb, {"origem_mm": origin.round(2).tolist(), "unidade": "m"})
    pipe = next((g for g in meta_groups if g["tipo"] == "tubulacao"), None)
    return {
        "formato": FORMATO,
        "solidos": len(solids), "triangulos": int(sum(len(s["tris"]) for s in solids)),
        "dimensoes_mm": size_mm, "origem_mm": origin.round(2).tolist(),
        "grupos": meta_groups, "pecas_tubulacao": pecas,
        "tubulacao": {
            "encontrada": pipe is not None, "diametro_mm": diametro_mm,
            "solidos": pipe["solidos"] if pipe else 0,
            "pecas_no_diametro": int(sum(hits.values())),
            "layers": pipe["layers"] if pipe else [],
            "regra": ("grupo (layer e cor do DWG) que contém sólidos cuja menor dimensão corresponde ao diâmetro "
                      f"do plano de corte ({diametro_mm:g} mm, faixa {C.PIPE_DIAM_TOL[0]:.0%} a {C.PIPE_DIAM_TOL[1]:.0%})"
                      if diametro_mm else "diâmetro não informado na aba Projetos: tubulação não identificada"),
        },
    }


# =============================================================================
# Situação e conversão
# =============================================================================
def paths(code: str) -> tuple[Path, Path]:
    return C.MODELS_DIR / f"{code}.glb", C.MODELS_DIR / f"{code}.json"


def read_meta(code: str) -> dict | None:
    glb, js = paths(code)
    if not (glb.exists() and js.exists()):
        return None
    try:
        return json.loads(js.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _dwg_sig(dwg_info: dict | None) -> str | None:
    return f"{dwg_info['arquivo']}|{dwg_info['mtime']}" if dwg_info else None


class Conversor:
    """Fila de conversão DWG -> GLB (um projeto por vez, em segundo plano)."""

    def __init__(self):
        self.exe = find_autocad()
        self._q: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self.estado: dict[str, dict] = {}          # código -> {estado, mensagem, inicio, fim}
        self._thread = threading.Thread(target=self._worker, name="conversor-3d", daemon=True)
        self._thread.start()
        log.info("AutoCAD para o modelo 3D: %s", self.exe or "não encontrado")

    # ------------------------------------------------------------------ consulta
    def status(self, project: dict) -> dict:
        code = project["codigo"]
        meta = read_meta(code)
        with self._lock:
            st = dict(self.estado.get(code, {}))
        dwg = project.get("dwg")
        out = {"disponivel": meta is not None, "autocad": str(self.exe) if self.exe else None,
               "estado": st.get("estado"), "mensagem": st.get("mensagem"),
               "desatualizado": bool(meta and dwg and meta.get("dwg_assinatura") != _dwg_sig(dwg)),
               "sem_dwg": dwg is None}
        if meta:
            glb, _ = paths(code)
            out.update({"url": f"/modelos3d/{code}.glb?v={int(glb.stat().st_mtime)}",
                        "gerado_em": meta.get("gerado_em"), "dwg": meta.get("dwg"),
                        "solidos": meta.get("solidos"), "triangulos": meta.get("triangulos"),
                        "dimensoes_mm": meta.get("dimensoes_mm"), "grupos": meta.get("grupos"),
                        "tubulacao": meta.get("tubulacao"), "tamanho_kb": meta.get("tamanho_kb"),
                        "pecas_tubulacao": meta.get("pecas_tubulacao") or [],
                        "por_peca": meta.get("formato") == FORMATO,
                        "autocad_usado": meta.get("autocad")})
        return out

    def assinatura(self) -> str:
        with self._lock:
            return json.dumps({k: v.get("estado") for k, v in sorted(self.estado.items())})

    # ------------------------------------------------------------------ pedidos
    def pedir(self, project: dict, diametro, motivo: str = "pedido") -> str:
        code = project["codigo"]
        if not self.exe:
            return "AutoCAD não encontrado nesta máquina (defina PIPETRACK_AUTOCAD com o caminho do accoreconsole.exe)."
        if not project.get("dwg"):
            return "Projeto sem DWG na pasta."
        with self._lock:
            if self.estado.get(code, {}).get("estado") in ("fila", "convertendo"):
                return "Conversão já em andamento."
            self.estado[code] = {"estado": "fila", "mensagem": f"aguardando ({motivo})", "inicio": None}
        self._q.put((dict(project), _parse_diam(diametro)))
        return "Conversão iniciada."

    def automatico(self, projects: list[dict], diametros: dict[str, object]) -> None:
        """Converte o que estiver sem modelo ou com o DWG alterado depois da última conversão."""
        if not (C.AUTO_CONVERT_3D and self.exe):
            return
        for p in projects:
            if not p.get("dwg"):
                continue
            meta = read_meta(p["codigo"])
            with self._lock:
                st = self.estado.get(p["codigo"], {}).get("estado")
            if st in ("fila", "convertendo", "erro"):
                continue                                   # erro: só tenta de novo pelo botão
            if meta is None or meta.get("formato") != FORMATO or meta.get("dwg_assinatura") != _dwg_sig(p["dwg"]) \
                    or (meta.get("tubulacao", {}).get("diametro_mm") != _parse_diam(diametros.get(p["codigo"]))):
                self.pedir(p, diametros.get(p["codigo"]), "automático")

    # ------------------------------------------------------------------ execução
    def _worker(self):
        while True:
            project, diam = self._q.get()
            code = project["codigo"]
            with self._lock:
                self.estado[code] = {"estado": "convertendo", "mensagem": "AutoCAD exportando os sólidos do DWG",
                                     "inicio": time.time()}
            try:
                meta = self._convert(project, diam)
                with self._lock:
                    self.estado[code] = {"estado": "ok", "mensagem": f"modelo gerado ({meta['solidos']} sólidos)"}
            except Exception as exc:                        # noqa: BLE001 - registrado e exibido no painel
                log.exception("Falha ao gerar o modelo 3D de %s", code)
                with self._lock:
                    self.estado[code] = {"estado": "erro", "mensagem": str(exc)}

    def _convert(self, project: dict, diam: float | None) -> dict:
        code = project["codigo"]
        dwg = C.PROJECTS_DIR / project["dwg"]["pasta"] / project["dwg"]["arquivo"]
        work = C.MODELS_WORK_DIR / code
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True, exist_ok=True)
        C.MODELS_DIR.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        log.info("Modelo 3D %s: exportando %s pelo AutoCAD", code, dwg.name)
        _run_autocad(self.exe, dwg, work, "s")
        with self._lock:
            self.estado[code]["mensagem"] = "montando o modelo 3D"
        glb, js = paths(code)
        meta = build_glb(work, "s", diam, glb)
        st = dwg.stat()
        meta.update({
            "codigo": code, "gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
            "dwg": {"arquivo": dwg.name, "modificado_em": datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M")},
            "dwg_assinatura": _dwg_sig(project["dwg"]), "autocad": str(self.exe),
            "tamanho_kb": round(glb.stat().st_size / 1024), "duracao_s": round(time.time() - t0),
        })
        js.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        shutil.rmtree(work, ignore_errors=True)
        log.info("Modelo 3D %s: %d sólidos, tubulação %s, %d KB em %d s", code, meta["solidos"],
                 meta["tubulacao"]["layers"], meta["tamanho_kb"], meta["duracao_s"])
        return meta
