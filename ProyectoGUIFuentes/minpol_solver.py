#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
minpol_solver.py -- Base (backend) para la GUI del Proyecto 2 (MinPol).

Resuelve el problema de minimizar la polarizacion ejecutando el modelo
MiniZinc (Proyecto.mzn) sobre una instancia, y devuelve la salida ya
PARSEADA y ESTRUCTURADA (sin que la GUI tenga que interpretar texto).

Piezas principales
------------------
  Instance            : datos de una instancia (n, m, p, v, ce, c, ct, maxM).
  Solution            : resultado estructurado de una corrida.
  parse_mpl(path)     : lee una instancia desde un archivo .mpl (Seccion 3.1).
  parse_dzn(path)     : lee una instancia desde un archivo .dzn.
  instance_to_dzn(i)  : genera el texto .dzn a partir de una Instance.
  run_minizinc(...)   : runner GENERICO de cualquier .mzn + datos -> dict.
  solve(instance,...) : corre Proyecto.mzn y devuelve una Solution.

Uso desde la GUI
----------------
    from minpol_solver import Instance, solve
    inst = Instance(n=20, m=5, p=[...], v=[...], ce=[...], c=[[...]], ct=20, maxM=18)
    sol  = solve(inst)                 # o solve(parse_mpl("MinPol1.mpl"))
    if sol.optimal:
        print(sol.polarization, sol.moves, sol.resulting_distribution)
    datos_para_ui = sol.to_dict()      # serializable a JSON

Uso por linea de comandos
-------------------------
    python minpol_solver.py MinPol1.mpl
    python minpol_solver.py datos.dzn --mzn ../Proyecto.mzn --solver highs
    python minpol_solver.py MinPol1.mpl --json      # salida JSON para la GUI
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Tuple, Dict, Any


# =====================================================================
#  Localizacion del ejecutable de MiniZinc
# =====================================================================

def find_minizinc() -> str:
    """Devuelve la ruta al ejecutable minizinc. Busca, en orden:
    variable de entorno MINIZINC_PATH, el PATH del sistema, y ubicaciones
    de instalacion tipicas por sistema operativo. Lanza si no lo encuentra."""
    env = os.environ.get("MINIZINC_PATH")
    if env and os.path.isfile(env):
        return env
    found = shutil.which("minizinc")
    if found:
        return found
    candidates = [
        r"C:\Program Files\MiniZinc\minizinc.exe",
        r"C:\Program Files (x86)\MiniZinc\minizinc.exe",
        "/usr/bin/minizinc",
        "/usr/local/bin/minizinc",
        "/opt/minizinc/bin/minizinc",
        "/Applications/MiniZincIDE.app/Contents/Resources/minizinc",
    ]
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    raise FileNotFoundError(
        "No se encontro 'minizinc'. Agreguelo al PATH o defina la variable "
        "de entorno MINIZINC_PATH con la ruta al ejecutable."
    )


# =====================================================================
#  Modelo de datos
# =====================================================================

@dataclass
class Instance:
    """Instancia del problema MinPol (los mismos datos del archivo .mpl)."""
    n: int
    m: int
    p: List[int]           # distribucion inicial, len m, sum = n
    v: List[float]         # valores de opiniones en [0,1], len m
    ce: List[float]        # costo extra por opinion vacia, len m
    c: List[List[float]]   # costos i->j, m x m, c[i][i]=0
    ct: float              # costo total maximo
    maxM: int              # maximo de movimientos

    def validate(self) -> List[str]:
        """Devuelve una lista de mensajes de error (vacia si la instancia es
        consistente). Util para que la GUI valide antes de ejecutar."""
        errs = []
        if len(self.p) != self.m:  errs.append("p debe tener m elementos")
        if len(self.v) != self.m:  errs.append("v debe tener m elementos")
        if len(self.ce) != self.m: errs.append("ce debe tener m elementos")
        if len(self.c) != self.m or any(len(row) != self.m for row in self.c):
            errs.append("c debe ser una matriz m x m")
        if sum(self.p) != self.n:  errs.append(f"sum(p)={sum(self.p)} debe ser n={self.n}")
        if any(not (0.0 <= vi <= 1.0) for vi in self.v):
            errs.append("los valores v deben estar en [0,1]")
        if any(self.v[i-1] > self.v[i] for i in range(1, self.m)):
            errs.append("Supuesto S1: v debe venir ordenado ascendentemente")
        return errs

    def unit_cost(self, i: int, j: int) -> float:
        """Costo unitario w_ij del arco i->j (indices 0-based)."""
        extra = self.ce[j] if self.p[j] == 0 else 0.0
        return self.c[i][j] * (1.0 + self.p[i] / self.n) + extra


@dataclass
class Solution:
    """Resultado estructurado de resolver una instancia."""
    status: str                              # OPTIMAL_SOLUTION / UNSATISFIABLE / UNKNOWN / ERROR ...
    optimal: bool = False                    # optimalidad probada
    feasible: bool = False                   # se encontro al menos una solucion factible
    polarization: Optional[float] = None     # Z (funcion objetivo)
    moves: List[Tuple[int, int, int]] = field(default_factory=list)   # (i, j, cantidad) 1-based
    resulting_distribution: Optional[List[int]] = None                # p'
    median_opinion: Optional[int] = None     # 1-based
    median_value: Optional[float] = None     # v de la opinion mediana
    cost_used: Optional[float] = None
    cost_limit: Optional[float] = None
    movements_used: Optional[int] = None
    movements_limit: Optional[int] = None
    solve_time: Optional[float] = None       # segundos (estadistica del solver)
    nodes: Optional[int] = None              # nodos del arbol Branch & Bound
    objective_bound: Optional[float] = None  # cota de la relajacion
    raw_output: str = ""                     # salida cruda del modelo (output item)
    error: Optional[str] = None              # mensaje si status == ERROR

    def to_dict(self) -> Dict[str, Any]:
        """Diccionario serializable a JSON (para una GUI web o para logs)."""
        return asdict(self)

    def summary(self) -> str:
        """Resumen legible para consola o para un panel de texto de la GUI."""
        if self.status == "ERROR":
            return f"ERROR: {self.error}"
        if not self.feasible:
            return f"Sin solucion factible (estado: {self.status})."
        estado = "OPTIMA (probada)" if self.optimal else f"factible (estado: {self.status})"
        lines = [f"Estado          : {estado}",
                 f"Polarizacion    : {self.polarization:.3f}"]
        if self.median_opinion is not None:
            lines.append(f"Opinion mediana : {self.median_opinion} (valor {self.median_value})")
        lines.append(f"Distribucion p' : {self.resulting_distribution}")
        if self.moves:
            lines.append("Movimientos     :")
            for (i, j, q) in self.moves:
                lines.append(f"    - mover {q} persona(s) de la opinion {i} a la {j}")
        else:
            lines.append("Movimientos     : (ninguno)")
        lines.append(f"Costo usado     : {self.cost_used:.3f}  (limite {self.cost_limit})")
        lines.append(f"Movimientos     : {self.movements_used}  (limite {self.movements_limit})")
        if self.nodes is not None:
            lines.append(f"Nodos B&B       : {self.nodes}   Tiempo: {self.solve_time} s")
        return "\n".join(lines)


# =====================================================================
#  Lectura / escritura de instancias
# =====================================================================

def parse_mpl(path: str) -> Instance:
    """Lee una instancia desde un archivo .mpl con el formato de la Seccion 3.1."""
    with open(path, "r", encoding="utf-8") as f:
        lines = [ln.strip() for ln in f if ln.strip() != ""]
    n = int(lines[0])
    m = int(lines[1])
    p  = [int(x)   for x in lines[2].split(",")]
    v  = [float(x) for x in lines[3].split(",")]
    ce = [float(x) for x in lines[4].split(",")]
    c  = [[float(x) for x in lines[5 + i].split(",")] for i in range(m)]
    ct = float(lines[5 + m])
    maxM = int(float(lines[6 + m]))
    return Instance(n=n, m=m, p=p, v=v, ce=ce, c=c, ct=ct, maxM=maxM)


def parse_dzn(path: str) -> Instance:
    """Lee una instancia desde un archivo .dzn (formato generado por este modulo
    o equivalente: 'nombre = valor;' con arreglos [..] y array2d(..))."""
    text = open(path, "r", encoding="utf-8").read()

    def scalar(name: str) -> str:
        mt = re.search(rf"\b{name}\s*=\s*([^;]+);", text, re.S)
        if not mt:
            raise ValueError(f"No se encontro el parametro '{name}' en el .dzn")
        return mt.group(1).strip()

    def num_list(s: str) -> List[float]:
        # Toma solo los numeros DENTRO de los corchetes [...], para no capturar
        # los rangos de array2d(1..m, 1..m, [ ... ]) ni otros indices.
        mt = re.search(r"\[(.*)\]", s, re.S)
        body = mt.group(1) if mt else s
        return [float(t) for t in re.findall(r"-?\d+(?:\.\d+)?", body)]

    n = int(float(scalar("n")))
    m = int(float(scalar("m")))
    p  = [int(x) for x in num_list(scalar("p"))]
    v  = num_list(scalar("v"))
    ce = num_list(scalar("ce"))
    c_flat = num_list(scalar("c"))         # array2d aplana en fila-mayor
    c = [c_flat[i * m:(i + 1) * m] for i in range(m)]
    ct = float(scalar("ct"))
    maxM = int(float(scalar("maxM")))
    return Instance(n=n, m=m, p=p, v=v, ce=ce, c=c, ct=ct, maxM=maxM)


def load_instance(path: str) -> Instance:
    """Carga una instancia detectando el formato por la extension."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".mpl":
        return parse_mpl(path)
    if ext == ".dzn":
        return parse_dzn(path)
    # por defecto intentamos .mpl (formato del enunciado)
    return parse_mpl(path)


def instance_to_dzn(inst: Instance) -> str:
    """Genera el texto .dzn correspondiente a una instancia. La GUI usa esto
    para crear DatosProyecto.dzn a partir de los datos del formulario."""
    def farr(a): return "[" + ", ".join(f"{x:.6f}" for x in a) + "]"
    def iarr(a): return "[" + ", ".join(str(int(x)) for x in a) + "]"
    flat = ", ".join(f"{float(inst.c[i][j]):.6f}"
                     for i in range(inst.m) for j in range(inst.m))
    return (
        f"n = {inst.n};\n"
        f"m = {inst.m};\n"
        f"p = {iarr(inst.p)};\n"
        f"v = {farr(inst.v)};\n"
        f"ce = {farr(inst.ce)};\n"
        f"c = array2d(1..{inst.m}, 1..{inst.m}, [{flat}]);\n"
        f"ct = {float(inst.ct):.6f};\n"
        f"maxM = {inst.maxM};\n"
    )


def write_dzn(inst: Instance, path: str) -> None:
    """Escribe DatosProyecto.dzn (sin BOM). Lo usa la GUI antes de ejecutar."""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(instance_to_dzn(inst))


# =====================================================================
#  Ejecucion de MiniZinc (runner generico)
# =====================================================================

def run_minizinc(mzn_path: str,
                 dzn_path: str,
                 solver: str = "coin-bc",
                 time_limit_ms: Optional[int] = None,
                 minizinc_exe: Optional[str] = None) -> Dict[str, Any]:
    """Ejecuta un modelo .mzn con datos .dzn y devuelve un dict con:
        status       : cadena de estado de MiniZinc
        solutions    : lista de soluciones; cada una {'json': {...}, 'text': "..."}
        statistics   : estadisticas combinadas (nodes, solveTime, ...)
        returncode   : codigo de salida del proceso
        stderr       : texto de error (si hubo)
    Es GENERICO: sirve para cualquier modelo MiniZinc, no solo MinPol.
    Usa --json-stream para una salida robusta y facil de parsear."""
    exe = minizinc_exe or find_minizinc()
    cmd = [exe, "--solver", solver,
           "--json-stream", "--output-mode", "json", "--statistics"]
    if time_limit_ms:
        cmd += ["--time-limit", str(time_limit_ms)]
    cmd += [mzn_path, dzn_path]

    proc = subprocess.run(cmd, capture_output=True, text=True)

    solutions: List[Dict[str, Any]] = []
    statistics: Dict[str, Any] = {}
    status = "UNKNOWN"
    errors: List[str] = []

    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = obj.get("type")
        if t == "solution":
            out = obj.get("output", {})
            solutions.append({"json": out.get("json", {}),
                              "text": out.get("default", "")})
        elif t == "status":
            status = obj.get("status", status)
        elif t == "statistics":
            statistics.update(obj.get("statistics", {}))
        elif t == "error":
            errors.append(obj.get("message", json.dumps(obj)))

    if proc.returncode != 0 and not solutions and status not in ("UNSATISFIABLE",):
        status = "ERROR"
        if proc.stderr.strip():
            errors.append(proc.stderr.strip())

    return {
        "status": status,
        "solutions": solutions,
        "statistics": statistics,
        "returncode": proc.returncode,
        "stderr": proc.stderr,
        "errors": errors,
    }


# =====================================================================
#  Resolucion de alto nivel (especifica de MinPol)
# =====================================================================

def _default_model_path() -> str:
    """Resuelve la ruta a Proyecto.mzn buscando en: cwd, carpeta del script y
    la carpeta padre del script (layout tipico del proyecto)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(os.getcwd(), "Proyecto.mzn"),
                 os.path.join(here, "Proyecto.mzn"),
                 os.path.join(os.path.dirname(here), "Proyecto.mzn")):
        if os.path.isfile(cand):
            return cand
    # ultimo recurso: la ruta relativa (deja que MiniZinc reporte el error)
    return os.path.join(os.path.dirname(here), "Proyecto.mzn")


def solve(instance: Instance,
          mzn_path: Optional[str] = None,
          solver: str = "coin-bc",
          time_limit_ms: Optional[int] = None,
          minizinc_exe: Optional[str] = None) -> Solution:
    """Resuelve una instancia MinPol con Proyecto.mzn y devuelve una Solution
    ya interpretada. Las cantidades derivadas (movimientos, costo, mediana) se
    calculan en Python a partir de las variables del modelo, de modo que la
    interpretacion es robusta e independiente del texto de salida del .mzn."""
    mzn_path = mzn_path or _default_model_path()

    errs = instance.validate()
    if errs:
        return Solution(status="ERROR", error="Instancia invalida: " + "; ".join(errs))

    # Escribir el .dzn en un archivo temporal.
    tmp = tempfile.NamedTemporaryFile("w", suffix=".dzn", delete=False,
                                      encoding="utf-8", newline="\n")
    try:
        tmp.write(instance_to_dzn(instance))
        tmp.close()
        res = run_minizinc(mzn_path, tmp.name, solver=solver,
                           time_limit_ms=time_limit_ms, minizinc_exe=minizinc_exe)
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass

    return _interpret(instance, res)


def _interpret(inst: Instance, res: Dict[str, Any]) -> Solution:
    """Construye una Solution a partir del resultado crudo del runner."""
    status = res["status"]
    stats = res.get("statistics", {})

    if status == "ERROR":
        return Solution(status="ERROR",
                        error="; ".join(res.get("errors")) or res.get("stderr", ""))

    sol = Solution(status=status,
                   cost_limit=inst.ct, movements_limit=inst.maxM,
                   solve_time=stats.get("solveTime"),
                   nodes=stats.get("nodes"),
                   objective_bound=stats.get("objectiveBound"))

    if status == "UNSATISFIABLE":
        sol.feasible = False
        return sol

    if not res["solutions"]:
        # Sin solucion (p. ej. timeout sin factible).
        sol.feasible = False
        return sol

    sol.feasible = True
    sol.optimal = (status == "OPTIMAL_SOLUTION")

    last = res["solutions"][-1]["json"]
    sol.raw_output = res["solutions"][-1]["text"]

    m = inst.m
    x = last.get("x")           # matriz m x m
    pp = last.get("pp")
    y = last.get("y")
    Z = last.get("Z")

    if Z is not None:
        sol.polarization = round(float(Z), 3)

    if x is not None:
        sol.moves = [(i + 1, j + 1, int(x[i][j]))
                     for i in range(m) for j in range(m)
                     if i != j and int(x[i][j]) > 0]
        # cantidades derivadas calculadas en Python (robustas)
        sol.cost_used = round(sum(inst.unit_cost(i, j) * int(x[i][j])
                                  for i in range(m) for j in range(m) if i != j), 3)
        sol.movements_used = sum(abs(i - j) * int(x[i][j])
                                 for i in range(m) for j in range(m) if i != j)

    if pp is not None:
        sol.resulting_distribution = [int(v) for v in pp]

    if y is not None:
        for k in range(m):
            if int(y[k]) == 1:
                sol.median_opinion = k + 1
                sol.median_value = inst.v[k]
                break

    return sol


# =====================================================================
#  Interfaz de linea de comandos (demo / base de la GUI)
# =====================================================================

def _main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Resuelve una instancia de MinPol con MiniZinc y muestra "
                    "la salida parseada. Base para la GUI del Proyecto 2.")
    ap.add_argument("entrada", help="archivo de instancia (.mpl) o de datos (.dzn)")
    ap.add_argument("--mzn", default=None,
                    help="ruta a Proyecto.mzn (por defecto se autodetecta)")
    ap.add_argument("--solver", default="coin-bc",
                    help="solver MIP: coin-bc (def.) o highs")
    ap.add_argument("--time-limit", type=int, default=None,
                    help="limite de tiempo en milisegundos")
    ap.add_argument("--json", action="store_true",
                    help="imprime la solucion como JSON (para la GUI)")
    args = ap.parse_args(argv)

    try:
        inst = load_instance(args.entrada)
    except Exception as e:  # noqa: BLE001
        print(f"Error leyendo la entrada: {e}", file=sys.stderr)
        return 2

    sol = solve(inst, mzn_path=args.mzn, solver=args.solver,
                time_limit_ms=args.time_limit)

    if args.json:
        print(json.dumps(sol.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"== {os.path.basename(args.entrada)}  (n={inst.n}, m={inst.m}) ==")
        print(sol.summary())
    return 0 if sol.feasible or sol.status == "UNSATISFIABLE" else 1


if __name__ == "__main__":
    raise SystemExit(_main())
