# ProyectoGUIFuentes — Base (backend) para la GUI

`minpol_solver.py` es la **capa de orquestación** entre la interfaz gráfica y el modelo
`Proyecto.mzn`. Se encarga de: leer/convertir la entrada, generar el `.dzn`, invocar el
solver de MiniZinc y devolver la salida **ya parseada y estructurada**. La GUI solo construye
la entrada y muestra los campos del resultado — **no** interpreta texto.

## Requisitos

- **Python 3.8+** (sin dependencias externas; solo librería estándar).
- **MiniZinc** instalado. El script lo autodetecta en el `PATH`, en la variable de entorno
  `MINIZINC_PATH`, o en rutas típicas (`C:\Program Files\MiniZinc\minizinc.exe`).

## Uso por línea de comandos (demo)

```bash
# Instancia .mpl (formato del enunciado, Sección 3.1)
python minpol_solver.py ../mpl/MinPol1.mpl

# Datos .dzn ya generados
python minpol_solver.py DatosProyecto.dzn --mzn ../Proyecto.mzn

# Salida JSON (lo que consumiría una GUI web)
python minpol_solver.py ../mpl/MinPol1.mpl --json

# Otro solver / límite de tiempo
python minpol_solver.py ../mpl/MinPol1.mpl --solver highs --time-limit 30000
```

## Uso como backend desde la GUI

```python
from minpol_solver import Instance, parse_mpl, solve

# Opción A: datos capturados en el formulario de la GUI
inst = Instance(n=20, m=5,
                p=[12,4,0,4,0],
                v=[0,0.25,0.5,0.75,1],
                ce=[1,2,1,1,3],
                c=[[0,2,4,5,7],[1,0,3,4,6],[3,2,0,2,4],[4,2,1,0,2],[8,5,3,2,0]],
                ct=20, maxM=18)

# Opción B: leer un archivo .mpl
# inst = parse_mpl("MinPol1.mpl")

errores = inst.validate()          # valida antes de ejecutar (para avisar en la UI)
if not errores:
    sol = solve(inst)              # corre Proyecto.mzn y devuelve una Solution
    if sol.feasible:
        print(sol.polarization)            # 0.5
        print(sol.moves)                   # [(2,1,4),(4,1,2),(4,2,2)]
        print(sol.resulting_distribution)  # [18,2,0,0,0]
        print(sol.median_opinion)          # 1
        print(sol.cost_used, sol.movements_used)
    datos_ui = sol.to_dict()       # dict serializable a JSON para la vista
```

## API principal

| Elemento | Qué hace |
|---|---|
| `Instance` | Datos de una instancia. `validate()` devuelve errores; `unit_cost(i,j)` da `w_ij`. |
| `Solution` | Resultado estructurado. `to_dict()` (JSON) y `summary()` (texto legible). |
| `parse_mpl(path)` / `parse_dzn(path)` | Cargan una `Instance` desde archivo. |
| `instance_to_dzn(inst)` / `write_dzn(inst, path)` | Generan `DatosProyecto.dzn`. |
| `solve(inst, mzn_path, solver, time_limit_ms)` | Alto nivel: resuelve MinPol → `Solution`. |
| `run_minizinc(mzn, dzn, solver, ...)` | Runner **genérico** para cualquier `.mzn` + `.dzn`. |

## Campos de `Solution` (lo que la GUI muestra)

- `status`, `feasible`, `optimal` — estado de la corrida.
- `polarization` — valor de la función objetivo (Z).
- `moves` — lista `(origen, destino, cantidad)` (opiniones 1-based).
- `resulting_distribution` — `p'` (personas por opinión tras los movimientos).
- `median_opinion`, `median_value` — opinión mediana resultante.
- `cost_used` / `cost_limit`, `movements_used` / `movements_limit`.
- `nodes`, `solve_time`, `objective_bound` — estadísticas de Branch & Bound.
- `raw_output` — salida cruda del modelo (por si se quiere mostrar tal cual).

## Cómo conectar una GUI

El flujo que pide el enunciado (botón "resolver") es:

1. La GUI arma una `Instance` con los datos del formulario (o `parse_mpl` de un archivo).
2. `write_dzn(inst, "DatosProyecto.dzn")` — crea el archivo de datos.
3. `solve(inst)` — ejecuta `Proyecto.mzn` sobre esos datos.
4. La GUI muestra los campos de `Solution` (tabla de movimientos, distribución, costo, etc.).

Como `solve()` ya devuelve todo estructurado, la vista puede ser **Tkinter, PyQt, o una web
(Flask/FastAPI + `to_dict()`)** sin cambiar el backend.

## Notas

- Para una misma polarización óptima puede haber **varias** matrices de movimientos válidas;
  el solver devuelve una. Al comparar contra `valordesolucion.txt` se compara solo el valor Z.
- El solver por defecto es `coin-bc`; `highs` también sirve (ambos hacen Branch & Bound).
- El modelo (`Proyecto.mzn`) es *stateless*: cada llamada a `solve()` es una corrida
  independiente `modelo + datos → solución`.
