% =====================================================================
%  Proyecto.mzn  -  El Problema de Minimizar la Polarizacion (MinPol)
%  Analisis de Algoritmos II - Proyecto 2
%
%  Modelo de programacion lineal entera mixta (MILP), resuelto por
%  Branch & Bound. La mediana de la funcion objetivo se lineariza por
%  minimizacion directa usando la identidad:
%       Pol(p',v) = min_k  sum_i p'_i * |v_i - v_k|
%  (la mediana ponderada es el punto que minimiza la desviacion
%   absoluta ponderada; ver Informe, seccion Modelo).
%
%  Solver recomendado (objetivo real => MIP con floats):
%       minizinc --solver coin-bc Proyecto.mzn DatosProyecto.dzn
% =====================================================================

% ------------------------- Parametros (entrada) -----------------------
int: n;                                   % numero total de personas
int: m;                                   % numero de opiniones posibles
array[1..m]      of int:   p;             % distribucion inicial (sum(p)=n)
array[1..m]      of float: v;             % valores de las opiniones en [0,1]
array[1..m]      of float: ce;            % costo extra por llegar a opinion vacia
array[1..m,1..m] of float: c;             % costo individual i->j  (c[i,i]=0)
float: ct;                                % costo total maximo permitido
int:   maxM;                              % maximo de movimientos permitido

% ------------- Validaciones basicas de la entrada (asserts) -----------
constraint assert(sum(p) == n, "La suma de p debe ser igual a n");
constraint assert(forall(i in 1..m)(v[i] >= 0.0 /\ v[i] <= 1.0),
                  "Los valores v[i] deben estar en [0,1]");
constraint assert(forall(i in 2..m)(v[i-1] <= v[i]),
                  "Supuesto S1: los valores v deben venir ordenados de forma ascendente");

% ------ Constantes precalculadas (solo datos => modelo lineal) --------
% Costo unitario del arco i->j: c_ij*(1+p_i/n) + ce_j si la opinion
% destino estaba inicialmente vacia (se usa la poblacion ORIGINAL p_j).
array[1..m,1..m] of float: w =
  array2d(1..m, 1..m,
    [ c[i,j] * (1.0 + int2float(p[i]) / int2float(n))
      + (if p[j] = 0 then ce[j] else 0.0 endif)
    | i in 1..m, j in 1..m ]);

% Desviaciones |v_i - v_k| (constantes): peso de polarizacion.
array[1..m,1..m] of float: dev =
  array2d(1..m, 1..m, [ abs(v[i] - v[k]) | i in 1..m, k in 1..m ]);

% big-M: cota superior de la polarizacion.
float: M = int2float(n) * (max(v) - min(v));

% ------------------------ Variables de decision -----------------------
array[1..m,1..m] of var 0..n: x;          % personas que pasan de i a j
array[1..m]      of var 0..1: y;          % y[k]=1 <=> opinion k es la mediana
var 0.0..M: Z;                            % polarizacion (funcion objetivo)
array[1..m]      of var 0..n: pp;         % p'_i: distribucion resultante

% --------------------- Distribucion resultante ------------------------
constraint forall(i in 1..m)( x[i,i] = 0 );          % nadie "se mueve a si mismo"
constraint forall(i in 1..m)(
  pp[i] = p[i]
        - sum(j in 1..m where j != i)( x[i,j] )       % salidas de i
        + sum(j in 1..m where j != i)( x[j,i] )       % entradas a i
);

% ----------------------------- Restricciones --------------------------
% R1: de una opinion no pueden salir mas personas de las que tiene.
constraint forall(i in 1..m)( sum(j in 1..m where j != i)( x[i,j] ) <= p[i] );

% R3: presupuesto (costo total <= ct).
constraint sum(i in 1..m, j in 1..m where i != j)( w[i,j] * int2float(x[i,j]) ) <= ct;

% R4: limite de movimientos ( |i-j| por persona movida ).
constraint sum(i in 1..m, j in 1..m where i != j)( abs(i - j) * x[i,j] ) <= maxM;

% R5: se elige exactamente una opinion como mediana.
constraint sum(k in 1..m)( y[k] ) = 1;

% R6: linealizacion del objetivo. Con min Z, el optimo activa y[k]=1 en la
% opinion de menor desviacion ponderada y fija Z = Pol(p',v).
constraint forall(k in 1..m)(
  Z >= sum(i in 1..m)( dev[i,k] * int2float(pp[i]) ) - M * (1.0 - int2float(y[k]))
);

% ---------------------------- Objetivo --------------------------------
solve minimize Z;

% ----------------------- Salida (informe / GUI) -----------------------
output [
  "Polarizacion Z = ", show_float(0, 3, Z), "\n",
  "Movimientos x  = ",
     show([ (i,j,fix(x[i,j])) | i,j in 1..m where fix(x[i,j]) > 0 ]), "\n",
  "Distribucion p'= ", show(pp), "\n",
  "Opinion mediana= ", show([ k | k in 1..m where fix(y[k]) = 1 ]), "\n",
  "Costo usado    = ",
     show_float(0, 3, sum(i in 1..m, j in 1..m where i != j)( w[i,j] * int2float(x[i,j]) )),
     "  (ct = ", show_float(0,3,ct), ")\n",
  "Movs usados    = ",
     show(sum(i in 1..m, j in 1..m where i != j)( abs(i - j) * x[i,j] )),
     "  (maxM = ", show(maxM), ")\n"
];
