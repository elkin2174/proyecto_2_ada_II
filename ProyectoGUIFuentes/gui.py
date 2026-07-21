#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gui.py — Interfaz gráfica de operario para MinPol (Proyecto 2, ADA II).

Cumple el enunciado (Sección 3):
  - Configurar o leer una entrada del problema.
  - Convertir la entrada a formato .dzn.
  - Botón que: (1) crea DatosProyecto.dzn, (2) ejecuta Proyecto.mzn,
    (3) despliega los resultados de la solución.

Uso:
  python gui.py
  python gui.py --mpl ../mpl/MinPol1.mpl
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import List, Optional

from minpol_solver import (
    Instance,
    Solution,
    parse_mpl,
    solve,
    write_dzn,
    find_minizinc,
)


# ---------------------------------------------------------------------------
# Rutas del proyecto
# ---------------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)
DEFAULT_MZN = os.path.join(PROJECT_ROOT, "Proyecto.mzn")
DEFAULT_DZN = os.path.join(PROJECT_ROOT, "DatosProyecto.dzn")
DEFAULT_MPL_DIR = os.path.join(PROJECT_ROOT, "mpl")


# ---------------------------------------------------------------------------
# Paleta y tipografía (look profesional, sobrio)
# ---------------------------------------------------------------------------

COLORS = {
    "bg": "#f0f2f5",
    "panel": "#ffffff",
    "header": "#1b2a4a",
    "header_fg": "#f5f7fb",
    "accent": "#2c5aa0",
    "accent_hover": "#234a84",
    "success": "#1b7a4e",
    "warning": "#9a6b12",
    "error": "#a3283a",
    "muted": "#5c6b7a",
    "border": "#d0d7de",
    "row_alt": "#f7f9fc",
    "input_bg": "#ffffff",
}


def _font(size: int = 10, weight: str = "normal", family: str = "Segoe UI") -> tuple:
    """Fuente preferida con fallbacks razonables (Linux / Windows / macOS)."""
    return (family, size, weight)


# ---------------------------------------------------------------------------
# Widgets auxiliares
# ---------------------------------------------------------------------------

class ScrollableFrame(ttk.Frame):
    """Frame con scroll vertical (para matrices grandes)."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self.canvas = tk.Canvas(self, highlightthickness=0, bg=COLORS["panel"])
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.hsb = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.inner = ttk.Frame(self.canvas)

        self.inner.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vsb.set, xscrollcommand=self.hsb.set)

        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.vsb.grid(row=0, column=1, sticky="ns")
        self.hsb.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", self._on_mousewheel_linux)
        self.canvas.bind_all("<Button-5>", self._on_mousewheel_linux)

    def _on_canvas_configure(self, event):
        self.canvas.itemconfig(self._win, width=max(event.width, self.inner.winfo_reqwidth()))

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_mousewheel_linux(self, event):
        self.canvas.yview_scroll(-1 if event.num == 4 else 1, "units")


class VectorEditor(ttk.Frame):
    """Fila de Entry para un vector de longitud m (p, v, ce)."""

    def __init__(self, parent, label: str, kind: str = "float", **kwargs):
        super().__init__(parent, **kwargs)
        self.kind = kind  # "int" | "float"
        self._entries: List[ttk.Entry] = []
        self._label = ttk.Label(self, text=label, width=18, anchor="w")
        self._label.grid(row=0, column=0, sticky="w", padx=(0, 8))
        self._cells = ttk.Frame(self)
        self._cells.grid(row=0, column=1, sticky="w")

    def rebuild(self, m: int, values: Optional[List] = None):
        for w in self._cells.winfo_children():
            w.destroy()
        self._entries.clear()
        values = values or []
        for j in range(m):
            e = ttk.Entry(self._cells, width=8, justify="center")
            e.grid(row=0, column=j, padx=2, pady=2)
            if j < len(values):
                e.insert(0, self._fmt(values[j]))
            else:
                e.insert(0, "0")
            self._entries.append(e)

    def _fmt(self, x) -> str:
        if self.kind == "int":
            return str(int(x))
        # quitar ceros innecesarios
        s = f"{float(x):.6f}".rstrip("0").rstrip(".")
        return s if s else "0"

    def get(self) -> List:
        out = []
        for e in self._entries:
            raw = e.get().strip().replace(",", ".")
            if self.kind == "int":
                out.append(int(float(raw)))
            else:
                out.append(float(raw))
        return out

    def set_values(self, values: List):
        self.rebuild(len(values), values)


class MatrixEditor(ttk.Frame):
    """Editor m×m para la matriz de costos c[i][j]."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self._entries: List[List[ttk.Entry]] = []
        self._scroll = ScrollableFrame(self)
        self._scroll.pack(fill="both", expand=True)

    def rebuild(self, m: int, values: Optional[List[List[float]]] = None):
        for w in self._scroll.inner.winfo_children():
            w.destroy()
        self._entries = []
        values = values or [[0.0] * m for _ in range(m)]

        # encabezados de columna
        ttk.Label(self._scroll.inner, text="i \\ j", width=6, anchor="center").grid(
            row=0, column=0, padx=2, pady=2
        )
        for j in range(m):
            ttk.Label(
                self._scroll.inner, text=str(j + 1), width=7, anchor="center",
                foreground=COLORS["muted"],
            ).grid(row=0, column=j + 1, padx=2, pady=2)

        for i in range(m):
            ttk.Label(
                self._scroll.inner, text=str(i + 1), width=6, anchor="center",
                foreground=COLORS["muted"],
            ).grid(row=i + 1, column=0, padx=2, pady=2)
            row_entries = []
            for j in range(m):
                e = ttk.Entry(self._scroll.inner, width=7, justify="center")
                e.grid(row=i + 1, column=j + 1, padx=2, pady=2)
                val = values[i][j] if i < len(values) and j < len(values[i]) else 0.0
                if i == j:
                    e.insert(0, "0")
                    e.configure(state="disabled")
                else:
                    s = f"{float(val):.6f}".rstrip("0").rstrip(".")
                    e.insert(0, s if s else "0")
                row_entries.append(e)
            self._entries.append(row_entries)

    def get(self) -> List[List[float]]:
        mat = []
        for i, row in enumerate(self._entries):
            r = []
            for j, e in enumerate(row):
                if i == j:
                    r.append(0.0)
                else:
                    raw = e.get().strip().replace(",", ".")
                    r.append(float(raw))
            mat.append(r)
        return mat

    def set_values(self, values: List[List[float]]):
        self.rebuild(len(values), values)


# ---------------------------------------------------------------------------
# Aplicación principal
# ---------------------------------------------------------------------------

class MinPolApp(tk.Tk):
    """Ventana principal de la interfaz de operario MinPol."""

    def __init__(self, initial_mpl: Optional[str] = None):
        super().__init__()
        self.title("MinPol — Minimizar Polarización | Operario")
        self.geometry("1180x760")
        self.minsize(960, 640)
        self.configure(bg=COLORS["bg"])

        self._mzn_path = DEFAULT_MZN
        self._dzn_path = DEFAULT_DZN
        self._solver = tk.StringVar(value="coin-bc")
        self._time_limit = tk.StringVar(value="")  # ms, vacío = sin límite
        self._status = tk.StringVar(value="Listo. Cargue un .mpl o configure la entrada.")
        self._solving = False
        self._loaded_path: Optional[str] = None
        self._current_m = 5

        self._setup_style()
        self._build_layout()
        self._load_defaults()

        if initial_mpl and os.path.isfile(initial_mpl):
            self._load_mpl_path(initial_mpl)

        # Atajos
        self.bind("<Control-o>", lambda e: self.on_load_mpl())
        self.bind("<Control-Return>", lambda e: self.on_solve())
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    # ---- estilo ----------------------------------------------------------

    def _setup_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", font=_font(10), background=COLORS["bg"])
        style.configure("TFrame", background=COLORS["bg"])
        style.configure("Panel.TFrame", background=COLORS["panel"])
        style.configure("Header.TFrame", background=COLORS["header"])
        style.configure(
            "Header.TLabel",
            background=COLORS["header"],
            foreground=COLORS["header_fg"],
            font=_font(16, "bold"),
        )
        style.configure(
            "SubHeader.TLabel",
            background=COLORS["header"],
            foreground="#b8c4d6",
            font=_font(9),
        )
        style.configure(
            "Section.TLabelframe",
            background=COLORS["panel"],
            bordercolor=COLORS["border"],
            relief="solid",
        )
        style.configure(
            "Section.TLabelframe.Label",
            background=COLORS["panel"],
            foreground=COLORS["header"],
            font=_font(10, "bold"),
        )
        style.configure("TLabel", background=COLORS["panel"], foreground="#1a2332")
        style.configure("Muted.TLabel", background=COLORS["panel"], foreground=COLORS["muted"])
        style.configure("BG.TLabel", background=COLORS["bg"])
        style.configure(
            "Status.TLabel",
            background=COLORS["header"],
            foreground="#dce4f0",
            font=_font(9),
        )
        style.configure(
            "Accent.TButton",
            font=_font(11, "bold"),
            foreground="#ffffff",
            background=COLORS["accent"],
            padding=(16, 8),
        )
        style.map(
            "Accent.TButton",
            background=[("active", COLORS["accent_hover"]), ("disabled", "#8aa0bf")],
        )
        style.configure("TButton", padding=(10, 5), font=_font(10))
        style.configure("TEntry", fieldbackground=COLORS["input_bg"], padding=3)
        style.configure("Treeview", font=_font(10), rowheight=24, background=COLORS["panel"])
        style.configure("Treeview.Heading", font=_font(10, "bold"), background=COLORS["row_alt"])
        style.configure("TNotebook", background=COLORS["bg"])
        style.configure("TNotebook.Tab", padding=(12, 6), font=_font(10))

    # ---- layout ----------------------------------------------------------

    def _build_layout(self):
        # Header
        header = ttk.Frame(self, style="Header.TFrame", padding=(18, 12))
        header.pack(fill="x")
        ttk.Label(header, text="MinPol", style="Header.TLabel").pack(side="left")
        ttk.Label(
            header,
            text="  ·  Minimizar la polarización de una población  ·  Panel de operario",
            style="SubHeader.TLabel",
        ).pack(side="left", padx=(4, 0))
        ttk.Label(header, textvariable=self._status, style="Status.TLabel").pack(side="right")

        # Toolbar
        toolbar = ttk.Frame(self, padding=(12, 8))
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Cargar .mpl…", command=self.on_load_mpl).pack(side="left")
        ttk.Button(toolbar, text="Ejemplo 2.4", command=self.on_load_example_24).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(toolbar, text="Limpiar resultados", command=self._clear_results).pack(
            side="left", padx=(6, 0)
        )

        ttk.Label(toolbar, text="Solver:", style="BG.TLabel").pack(side="left", padx=(18, 4))
        ttk.Combobox(
            toolbar,
            textvariable=self._solver,
            values=("coin-bc", "highs", "cbc"),
            width=10,
            state="readonly",
        ).pack(side="left")

        ttk.Label(toolbar, text="Límite ms:", style="BG.TLabel").pack(side="left", padx=(12, 4))
        ttk.Entry(toolbar, textvariable=self._time_limit, width=8).pack(side="left")

        self._btn_solve = ttk.Button(
            toolbar, text="▶  Resolver", style="Accent.TButton", command=self.on_solve
        )
        self._btn_solve.pack(side="right")

        # Cuerpo: paneles izquierda (entrada) / derecha (salida)
        body = ttk.Frame(self, padding=(12, 4, 12, 8))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3, uniform="cols")
        body.columnconfigure(1, weight=2, uniform="cols")
        body.rowconfigure(0, weight=1)

        left = ttk.Frame(body, style="Panel.TFrame")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right = ttk.Frame(body, style="Panel.TFrame")
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        self._build_input_panel(left)
        self._build_output_panel(right)

        # Footer
        footer = ttk.Frame(self, style="Header.TFrame", padding=(12, 6))
        footer.pack(fill="x", side="bottom")
        self._footer_var = tk.StringVar(
            value=f"Modelo: {self._mzn_path}   |   DatosProyecto.dzn → {self._dzn_path}"
        )
        ttk.Label(footer, textvariable=self._footer_var, style="Status.TLabel").pack(anchor="w")

    def _build_input_panel(self, parent: ttk.Frame):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        title = ttk.Frame(parent, style="Panel.TFrame", padding=(12, 10, 12, 4))
        title.grid(row=0, column=0, sticky="ew")
        ttk.Label(
            title, text="Entrada del problema", font=_font(12, "bold")
        ).pack(side="left")
        self._file_label = ttk.Label(title, text="(sin archivo)", style="Muted.TLabel")
        self._file_label.pack(side="right")

        nb = ttk.Notebook(parent)
        nb.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

        # --- Tab Parámetros ---
        tab_params = ttk.Frame(nb, style="Panel.TFrame", padding=12)
        nb.add(tab_params, text="  Parámetros  ")

        form = ttk.Frame(tab_params, style="Panel.TFrame")
        form.pack(fill="x")

        self.var_n = tk.StringVar(value="20")
        self.var_m = tk.StringVar(value="5")
        self.var_ct = tk.StringVar(value="20")
        self.var_maxM = tk.StringVar(value="18")

        def row(r, label, var, hint=""):
            ttk.Label(form, text=label, width=22, anchor="w").grid(
                row=r, column=0, sticky="w", pady=4
            )
            ttk.Entry(form, textvariable=var, width=14).grid(
                row=r, column=1, sticky="w", pady=4
            )
            if hint:
                ttk.Label(form, text=hint, style="Muted.TLabel").grid(
                    row=r, column=2, sticky="w", padx=8
                )

        row(0, "n  (personas)", self.var_n, "entero positivo")
        row(1, "m  (opiniones)", self.var_m, "entero ≥ 1")
        row(2, "ct  (presupuesto)", self.var_ct, "costo total máximo")
        row(3, "maxM  (movimientos)", self.var_maxM, "tope de |i−j|·x")

        btns = ttk.Frame(tab_params, style="Panel.TFrame")
        btns.pack(fill="x", pady=(12, 4))
        ttk.Button(
            btns, text="Aplicar m (reconstruir vectores/matriz)", command=self.on_apply_m
        ).pack(side="left")
        ttk.Label(
            btns,
            text="Cambie m y pulse Aplicar antes de editar p, v, ce y c.",
            style="Muted.TLabel",
        ).pack(side="left", padx=10)

        # --- Tab Distribución ---
        tab_dist = ttk.Frame(nb, style="Panel.TFrame", padding=12)
        nb.add(tab_dist, text="  Distribución p, v, ce  ")
        ttk.Label(
            tab_dist,
            text="p = personas por opinión  ·  v = valor de la opinión [0,1]  ·  ce = costo extra si destino vacío",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(0, 8))
        self.vec_p = VectorEditor(tab_dist, "p  (enteros)", kind="int")
        self.vec_p.pack(fill="x", pady=4)
        self.vec_v = VectorEditor(tab_dist, "v  (reales)", kind="float")
        self.vec_v.pack(fill="x", pady=4)
        self.vec_ce = VectorEditor(tab_dist, "ce  (reales)", kind="float")
        self.vec_ce.pack(fill="x", pady=4)

        # --- Tab Costos ---
        tab_c = ttk.Frame(nb, style="Panel.TFrame", padding=12)
        nb.add(tab_c, text="  Matriz de costos c  ")
        ttk.Label(
            tab_c,
            text="c[i][j] = costo individual de mover una persona de la opinión i a la j. Diagonal fija en 0.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(0, 8))
        self.mat_c = MatrixEditor(tab_c)
        self.mat_c.pack(fill="both", expand=True)

        self._input_notebook = nb

    def _build_output_panel(self, parent: ttk.Frame):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(2, weight=1)

        title = ttk.Frame(parent, style="Panel.TFrame", padding=(12, 10, 12, 4))
        title.grid(row=0, column=0, sticky="ew")
        ttk.Label(title, text="Resultados de la solución", font=_font(12, "bold")).pack(
            side="left"
        )

        # KPIs
        kpi = ttk.Frame(parent, style="Panel.TFrame", padding=(12, 4))
        kpi.grid(row=1, column=0, sticky="ew")
        for col in range(3):
            kpi.columnconfigure(col, weight=1)

        self.kpi_z = self._kpi_card(kpi, 0, "Polarización Z")
        self.kpi_cost = self._kpi_card(kpi, 1, "Costo usado")
        self.kpi_movs = self._kpi_card(kpi, 2, "Movimientos")

        # Detalle
        detail = ttk.Frame(parent, style="Panel.TFrame", padding=(12, 8))
        detail.grid(row=2, column=0, sticky="nsew")
        detail.columnconfigure(0, weight=1)
        detail.rowconfigure(1, weight=2)
        detail.rowconfigure(3, weight=1)

        ttk.Label(detail, text="Movimientos xᵢⱼ  (origen → destino)", font=_font(10, "bold")).grid(
            row=0, column=0, sticky="w"
        )

        cols = ("origen", "destino", "cantidad")
        self.tree_moves = ttk.Treeview(
            detail, columns=cols, show="headings", height=8, selectmode="browse"
        )
        for c, w, t in zip(cols, (80, 80, 100), ("Origen i", "Destino j", "Personas")):
            self.tree_moves.heading(c, text=t)
            self.tree_moves.column(c, width=w, anchor="center")
        self.tree_moves.grid(row=1, column=0, sticky="nsew", pady=(4, 8))
        sb = ttk.Scrollbar(detail, orient="vertical", command=self.tree_moves.yview)
        sb.grid(row=1, column=1, sticky="ns", pady=(4, 8))
        self.tree_moves.configure(yscrollcommand=sb.set)

        ttk.Label(detail, text="Resumen", font=_font(10, "bold")).grid(
            row=2, column=0, sticky="w"
        )
        self.txt_summary = tk.Text(
            detail,
            height=10,
            wrap="word",
            font=_font(9, family="Consolas"),
            bg=COLORS["row_alt"],
            fg="#1a2332",
            relief="flat",
            borderwidth=1,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            padx=8,
            pady=8,
        )
        self.txt_summary.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=(4, 0))
        self.txt_summary.configure(state="disabled")

    def _kpi_card(self, parent, col: int, title: str):
        frame = ttk.Frame(parent, style="Panel.TFrame", padding=8)
        frame.grid(row=0, column=col, sticky="ew", padx=4)
        frame.configure(relief="solid")
        box = tk.Frame(
            frame,
            bg=COLORS["row_alt"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        box.pack(fill="x")
        tk.Label(
            box, text=title, bg=COLORS["row_alt"], fg=COLORS["muted"], font=_font(8)
        ).pack(anchor="w")
        value = tk.Label(
            box, text="—", bg=COLORS["row_alt"], fg=COLORS["header"], font=_font(14, "bold")
        )
        value.pack(anchor="w")
        return value

    # ---- datos por defecto / ejemplo -------------------------------------

    def _load_defaults(self):
        """Carga el ejemplo de la Sección 2.4 del enunciado."""
        self.on_load_example_24()

    def on_load_example_24(self):
        inst = Instance(
            n=20,
            m=5,
            p=[12, 4, 0, 4, 0],
            v=[0.0, 0.25, 0.5, 0.75, 1.0],
            ce=[1.0, 2.0, 1.0, 1.0, 3.0],
            c=[
                [0, 2, 4, 5, 7],
                [1, 0, 3, 4, 6],
                [3, 2, 0, 2, 4],
                [4, 2, 1, 0, 2],
                [8, 5, 3, 2, 0],
            ],
            ct=20.0,
            maxM=18,
        )
        self._populate_from_instance(inst)
        self._loaded_path = None
        self._file_label.configure(text="Ejemplo enunciado §2.4")
        self._set_status("Ejemplo de la Sección 2.4 cargado. Pulse Resolver para optimizar.")
        self._clear_results()

    # ---- carga / población -----------------------------------------------

    def on_load_mpl(self):
        initial = DEFAULT_MPL_DIR if os.path.isdir(DEFAULT_MPL_DIR) else PROJECT_ROOT
        path = filedialog.askopenfilename(
            title="Cargar instancia MinPol (.mpl)",
            initialdir=initial,
            filetypes=[
                ("Instancias MinPol", "*.mpl"),
                ("Datos MiniZinc", "*.dzn"),
                ("Todos", "*.*"),
            ],
        )
        if path:
            self._load_mpl_path(path)

    def _load_mpl_path(self, path: str):
        try:
            if path.lower().endswith(".dzn"):
                from minpol_solver import parse_dzn
                inst = parse_dzn(path)
            else:
                inst = parse_mpl(path)
            errs = inst.validate()
            if errs:
                messagebox.showwarning(
                    "Instancia con advertencias",
                    "Se cargó el archivo, pero la validación reportó:\n\n• "
                    + "\n• ".join(errs),
                )
            self._populate_from_instance(inst)
            self._loaded_path = path
            self._file_label.configure(text=os.path.basename(path))
            self._set_status(f"Cargado: {path}")
            self._clear_results()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Error al cargar", f"No se pudo leer el archivo:\n{exc}")

    def _populate_from_instance(self, inst: Instance):
        self.var_n.set(str(inst.n))
        self.var_m.set(str(inst.m))
        self.var_ct.set(str(inst.ct))
        self.var_maxM.set(str(inst.maxM))
        self._current_m = inst.m
        self.vec_p.set_values(inst.p)
        self.vec_v.set_values(inst.v)
        self.vec_ce.set_values(inst.ce)
        self.mat_c.set_values(inst.c)

    def on_apply_m(self):
        try:
            m = int(self.var_m.get().strip())
            if m < 1:
                raise ValueError("m debe ser ≥ 1")
        except ValueError as exc:
            messagebox.showerror("m inválido", str(exc))
            return
        # preservar lo que quepa
        try:
            old_p, old_v, old_ce, old_c = (
                self.vec_p.get(),
                self.vec_v.get(),
                self.vec_ce.get(),
                self.mat_c.get(),
            )
        except Exception:  # noqa: BLE001
            old_p, old_v, old_ce, old_c = [], [], [], []

        def pad_vec(old, fill):
            return (old + [fill] * m)[:m]

        def pad_mat(old):
            mat = []
            for i in range(m):
                row = []
                for j in range(m):
                    if i < len(old) and j < len(old[i]):
                        row.append(0.0 if i == j else old[i][j])
                    else:
                        row.append(0.0)
                mat.append(row)
            return mat

        self._current_m = m
        self.vec_p.rebuild(m, pad_vec(old_p, 0))
        self.vec_v.rebuild(m, pad_vec(old_v, 0.0))
        self.vec_ce.rebuild(m, pad_vec(old_ce, 0.0))
        self.mat_c.rebuild(m, pad_mat(old_c))
        self._set_status(f"Vectores y matriz reconstruidos para m = {m}.")

    # ---- construir Instance desde el formulario --------------------------

    def _read_instance_from_form(self) -> Instance:
        n = int(self.var_n.get().strip())
        m = int(self.var_m.get().strip())
        ct = float(self.var_ct.get().strip().replace(",", "."))
        maxM = int(float(self.var_maxM.get().strip().replace(",", ".")))

        if m != self._current_m:
            raise ValueError(
                f"m del formulario ({m}) no coincide con los editores ({self._current_m}). "
                "Pulse «Aplicar m» primero."
            )

        p = self.vec_p.get()
        v = self.vec_v.get()
        ce = self.vec_ce.get()
        c = self.mat_c.get()

        if len(p) != m or len(v) != m or len(ce) != m or len(c) != m:
            raise ValueError("Las dimensiones de p/v/ce/c no coinciden con m.")

        return Instance(n=n, m=m, p=p, v=v, ce=ce, c=c, ct=ct, maxM=maxM)

    # ---- resolver (requisito del enunciado) ------------------------------

    def on_solve(self):
        if self._solving:
            return

        # Verificar MiniZinc y modelo
        if not os.path.isfile(self._mzn_path):
            messagebox.showerror(
                "Modelo no encontrado",
                f"No se encuentra Proyecto.mzn en:\n{self._mzn_path}",
            )
            return
        try:
            find_minizinc()
        except FileNotFoundError as exc:
            messagebox.showerror("MiniZinc no encontrado", str(exc))
            return

        try:
            inst = self._read_instance_from_form()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Entrada inválida", f"Revise el formulario:\n{exc}")
            return

        errs = inst.validate()
        if errs:
            messagebox.showerror(
                "Validación fallida",
                "Corrija estos problemas antes de resolver:\n\n• " + "\n• ".join(errs),
            )
            return

        # (1) Crear DatosProyecto.dzn — requisito explícito del enunciado
        try:
            write_dzn(inst, self._dzn_path)
        except OSError as exc:
            messagebox.showerror(
                "No se pudo escribir DatosProyecto.dzn",
                f"Ruta: {self._dzn_path}\n{exc}",
            )
            return

        time_limit = None
        raw_tl = self._time_limit.get().strip()
        if raw_tl:
            try:
                time_limit = int(raw_tl)
            except ValueError:
                messagebox.showerror("Límite de tiempo", "Debe ser un entero en milisegundos.")
                return

        self._solving = True
        self._btn_solve.configure(state="disabled")
        self._set_status(
            f"Resolviendo…  (escribió {os.path.basename(self._dzn_path)}, ejecutando Proyecto.mzn)"
        )
        self.update_idletasks()

        solver = self._solver.get()
        mzn = self._mzn_path

        def worker():
            try:
                sol = solve(
                    inst,
                    mzn_path=mzn,
                    solver=solver,
                    time_limit_ms=time_limit,
                )
                self.after(0, lambda: self._on_solve_done(sol, None))
            except Exception as exc:  # noqa: BLE001
                self.after(0, lambda: self._on_solve_done(None, exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_solve_done(self, sol: Optional[Solution], error: Optional[BaseException]):
        self._solving = False
        self._btn_solve.configure(state="normal")

        if error is not None:
            self._set_status("Error durante la ejecución.")
            messagebox.showerror("Error al resolver", str(error))
            return

        assert sol is not None
        self._display_solution(sol)

        if sol.status == "ERROR":
            self._set_status("El solver reportó ERROR.")
            messagebox.showerror("Error del solver", sol.error or "Error desconocido")
        elif not sol.feasible:
            self._set_status(f"Sin solución factible ({sol.status}).")
            messagebox.showinfo(
                "Sin solución",
                f"El modelo no encontró solución factible.\nEstado: {sol.status}",
            )
        elif sol.optimal:
            self._set_status(
                f"Óptimo encontrado. Z = {sol.polarization}  ·  DatosProyecto.dzn actualizado."
            )
        else:
            self._set_status(
                f"Solución factible ({sol.status}). Z = {sol.polarization}"
            )

    # ---- visualización de salida -----------------------------------------

    def _clear_results(self):
        self.kpi_z.configure(text="—", fg=COLORS["header"])
        self.kpi_cost.configure(text="—", fg=COLORS["header"])
        self.kpi_movs.configure(text="—", fg=COLORS["header"])
        for item in self.tree_moves.get_children():
            self.tree_moves.delete(item)
        self._set_text(self.txt_summary, "")

    def _display_solution(self, sol: Solution):
        self._clear_results()

        if sol.polarization is not None:
            color = COLORS["success"] if sol.optimal else COLORS["header"]
            self.kpi_z.configure(text=f"{sol.polarization:.3f}", fg=color)
        if sol.cost_used is not None:
            self.kpi_cost.configure(
                text=f"{sol.cost_used:.3f} / {sol.cost_limit}",
                fg=COLORS["header"],
            )
        if sol.movements_used is not None:
            self.kpi_movs.configure(
                text=f"{sol.movements_used} / {sol.movements_limit}",
                fg=COLORS["header"],
            )

        for i, j, q in sol.moves:
            self.tree_moves.insert("", "end", values=(i, j, q))

        lines = [
            f"Estado          : {sol.status}"
            + ("  (óptimo probado)" if sol.optimal else ""),
            f"Archivo .dzn    : {self._dzn_path}",
            f"Modelo .mzn     : {self._mzn_path}",
            f"Solver          : {self._solver.get()}",
            "",
            sol.summary(),
        ]
        if sol.raw_output:
            lines += ["", "—— Salida cruda del modelo ——", sol.raw_output.strip()]
        self._set_text(self.txt_summary, "\n".join(lines))

    @staticmethod
    def _set_text(widget: tk.Text, text: str):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _set_status(self, msg: str):
        self._status.set(msg)


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="GUI de operario MinPol")
    ap.add_argument("--mpl", default=None, help="ruta a un .mpl para cargar al inicio")
    ap.add_argument("--mzn", default=None, help="ruta alternativa a Proyecto.mzn")
    args = ap.parse_args(argv)

    app = MinPolApp(initial_mpl=args.mpl)
    if args.mzn:
        app._mzn_path = os.path.abspath(args.mzn)
        app._footer_var.set(
            f"Modelo: {app._mzn_path}   |   DatosProyecto.dzn → {app._dzn_path}"
        )
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
