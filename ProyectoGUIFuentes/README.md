# ProyectoGUIFuentes — Interfaz gráfica MinPol

Interfaz de operario (Tkinter) + backend de orquestación MiniZinc para el problema **MinPol**.

## Contenido

| Archivo | Descripción |
|---|---|
| `gui.py` | Interfaz gráfica (entrada, botón Resolver, resultados). |
| `minpol_solver.py` | Backend: parseo `.mpl`/`.dzn`, generación de `DatosProyecto.dzn`, ejecución de `Proyecto.mzn`. |
| `explainGUI.md` | Documentación detallada para exposición (pantallas, flujos, decisiones). |
| `README.md` | Este archivo (arranque rápido). |

## Requisitos

- Python 3.8+ con **Tkinter**
- **MiniZinc** en el `PATH` (o variable `MINIZINC_PATH`)
- `Proyecto.mzn` en el directorio padre (`../Proyecto.mzn`)

## Ejecutar la GUI

```bash
cd ProyectoGUIFuentes
python gui.py
```

Con una instancia precargada:

```bash
python gui.py --mpl ../mpl/MinPol1.mpl
```

### Flujo del botón Resolver (enunciado)

1. Crea/actualiza `../DatosProyecto.dzn` con los datos de la interfaz  
2. Ejecuta `../Proyecto.mzn` vía MiniZinc  
3. Muestra polarización, movimientos, distribución resultante, costo y límites  

## Uso solo del backend (CLI)

```bash
python minpol_solver.py ../mpl/MinPol1.mpl
python minpol_solver.py ../mpl/MinPol1.mpl --json
```
