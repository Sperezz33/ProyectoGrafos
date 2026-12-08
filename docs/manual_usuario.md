# Manual de usuario

**La derrota del dictador General P. Tardo** — simulación de la defensa de un corredor.
Estructuras de Datos, Universidad de Caldas.

## 1. Qué es

Un convoy de máquinas autónomas avanza por un laberinto subterráneo hacia la salida. La
resistencia humana compra soldados, los sube a torres y los mueve por una red elevada de caminos y
puentes a pie, en moto o en helicóptero. Las torres disparan al convoy cuando pasa en su alcance.

La partida termina de una de tres formas:

| Resultado | Cuándo |
|---|---|
| Victoria por eliminación | Todas las máquinas destruidas. |
| Derrota | Al menos una máquina viva llega a la salida. |
| Victoria por resistencia | Se llega a 300 s sin que ninguna máquina salga. |

## 2. Instalación y arranque

Requisitos: **Python 3.12** (pygame 2.6.1 no tiene instaladores para versiones más nuevas).

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

En Linux/macOS: `python3.12 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`.

La ventana mide 1360 × 820. En pantallas más pequeñas (por ejemplo 1366 × 768) se abre más
pequeña y conserva las proporciones; también puede redimensionarse arrastrando el borde.

## 3. Cargar un escenario

En la pantalla de inicio pulsa **Cargar escenario** (o el ícono de carpeta de la barra superior) y
elige un archivo `.json`. La ruta nunca está fija: puede estar en cualquier carpeta.

![Pantalla de inicio](img/inicio.png)

| Archivo | Para qué sirve |
|---|---|
| `scenarios/tutorial.json` | Aprender los controles: un corredor con un desvío y pocas máquinas. |
| `scenarios/basic.json` | Escenario pequeño de la entrega: hay que reinvertir recompensas y usar el helicóptero. |
| `scenarios/complex.json` | Escenario grande de la entrega: 4 puentes, tramos solo a pie o solo en moto, 2 helicópteros. |
| `scenarios/bridges.json` | Puentes frágiles que colapsan y se reconstruyen. |
| `scenarios/helicopters.json` | Tres helicópteros y reparto de soldados sobrantes. |
| `scenarios/reroute.json` | El convoy esquiva las torres defendidas. |
| `scenarios/resistencia.json` | Desfiladero y desvío largo: se puede ganar por resistencia. |
| `scenarios/invalid/*.json` | Archivos con errores para ver la validación. |

Si el archivo tiene errores, aparece la lista completa, cada uno con su ubicación en el JSON
(por ejemplo `elevated_graph.edges[2].foot_time: debe ser > 0`). Corrige el archivo y vuelve a
cargarlo. Las advertencias (por ejemplo, un candidato inalcanzable a pie) no impiden jugar.

![Lista de errores al cargar un escenario inválido](img/errores.png)

## 4. La pantalla

![Pantalla durante el combate en el escenario básico](img/operaciones.png)

La pantalla tiene cuatro zonas:

- **Barra superior:** escenario y fase, dinero (disponible y reservado), reloj, máquinas vivas,
  máquinas destruidas y los controles (cargar, reiniciar, iniciar/pausar, un paso, x1…x8).
- **Mapa** (izquierda), con los botones de capas *MST*, *Cobertura*, *Peligro* y *Ruta del convoy*
  y, debajo, la barra de instrucción del modo actual.
- **Panel lateral** (derecha), con las pestañas *Operaciones*, *Planificación* e *Indicadores*.
- **Bitácora** (abajo): qué ocurrió y por qué.

**Mapa.** Arriba, la red elevada de los soldados: base (tienda azul con bandera), torres
(torretas con anillo ámbar), candidatos sin torre (bases grises), helipuertos (H), caminos y puentes
(líneas ámbar con su resistencia, por ejemplo `g5 3/3`). Abajo, el laberinto del convoy en túneles
oscuros, con la entrada (verde) y la salida (roja). Los círculos grises son el radio de vigilancia de
cada torre.

**Capas.** Los botones sobre el mapa encienden o apagan el árbol de expansión mínima (verde), la
cobertura de las torres, el peligro estimado de cada corredor y la ruta prevista del convoy.

**Bitácora.** Cada compra, traslado, decisión del convoy, ataque, colapso o reconstrucción queda
registrado con su causa. Usa la rueda del ratón sobre ella para ver entradas anteriores.

## 5. Cómo jugar

1. **Revisa la planificación.** La pestaña *Planificación* muestra el árbol mínimo (Kruskal), la
   selección de torres con su puntuación S(p), la cobertura y la ruta inicial del convoy.

   ![Pestaña Planificación](img/planificacion.png)
2. **Ajusta las torres (opcional).** Antes de iniciar, *Editar torres* (tecla `6`) permite quitar
   una torre o agregar otro candidato del árbol, sin pasar de K. *Restaurar propuesta* vuelve a la
   selección del algoritmo. Al iniciar, las torres quedan fijas.
3. **Recluta.** Las tarjetas *Infantería*, *Francotirador* y *Artillero* (teclas `Q`, `W`, `E`)
   compran un soldado, que aparece en la base.

   | Unidad | Costo | Daño | Alcance base | Frecuencia |
   |---|---|---|---|---|
   | Infantería | 100 | 10 | 5 | 1 ataque/s |
   | Francotirador | 300 | 50 | 20 | 0,5 ataques/s |
   | Artillero | 500 | 100 (a todas las máquinas en alcance) | 15 | 0,2 ataques/s |

   El alcance real crece con la altura de la torre: R_ef = R_base · (1 + β·z). Pasa el ratón por
   una torre para ver qué especialidades alcanzan el laberinto desde ahí; si envías a un soldado que
   no alcanzará ningún corredor, la interfaz lo avisa.
4. **Selecciona soldados.** Haz clic sobre ellos en el mapa o en la lista *Tropas*.
   *Libres en base* (`B`) selecciona a todos los que esperan en la base.
5. **Da la orden.** Elige el modo y luego haz clic en un destino que brille en verde (en rojo, la
   orden se rechazaría):

   | Modo | Tecla | Regla |
   |---|---|---|
   | A pie | `2` | Un soldado por traslado. No desgasta los puentes. |
   | En moto | `3` | Uno o dos soldados en la misma posición. Cada moto que cruza un puente le resta 1 de resistencia. |
   | Helicóptero | `H` o su tarjeta | Hasta 4 soldados en la base o un helipuerto; si el helicóptero está en otro lugar, vuela a recogerlos. Cuesta dinero y tiene usos limitados. Si la torre de destino se llena, reparte a los sobrantes en las torres libres más cercanas o los devuelve a la base. |
   | Reconstruir | `4` | Elige la cuadrilla (N soldados en un extremo del puente caído) y haz clic en el puente. Si N = 0 el puente se reconstruye solo. |

   Una orden que no cumple las reglas se rechaza con el motivo y no cambia nada.
6. **Inicia el combate.** El botón amarillo o `Espacio` inicia y pausa; `→` avanza un paso;
   x1…x8 cambian la velocidad. Durante el combate puedes seguir comprando con las recompensas y
   moviendo tropas.
7. **Analiza.** *Inspeccionar* (`1`): clic en una posición, puente o corredor para ver sus datos
   (tiempos, resistencia, peligro, alcance). *Consultar ruta* (`5`): clic en el origen y en el
   destino para ver el camino más corto. *Indicadores* muestra el estado del convoy, los soldados,
   los puentes, los helicópteros y la cobertura.

   ![Pestaña Indicadores con la capa Peligro encendida](img/indicadores.png)

Al terminar aparece el resultado y el botón **Jugar de nuevo** (o `R`), que vuelve a cargar el
mismo escenario desde cero.

![Fin de la partida](img/resultado.png)

## 6. Atajos

| Tecla | Acción |
|---|---|
| `Q` `W` `E` | Reclutar infantería, francotirador, artillero |
| `1`…`6` | Inspeccionar, a pie, en moto, reconstruir, consultar ruta, editar torres |
| `B` | Seleccionar los soldados libres en la base |
| `H` | Modo vuelo con el primer helicóptero libre |
| `Espacio` | Iniciar / pausar |
| `→` | Avanzar un paso |
| `R` | Reiniciar el escenario |
| `Esc` o clic derecho | Cancelar la selección y volver a inspeccionar |

## 7. Preguntas frecuentes

**¿Por qué mi soldado no dispara?** Puede estar en camino (los soldados en tránsito no atacan),
haber llegado en este mismo instante (ataca desde la siguiente actualización) o estar en una torre
desde la que su especialidad no alcanza el laberinto: pasa el ratón sobre la torre para comprobarlo.

**¿Por qué el convoy cambió de camino?** En cada intersección recalcula su ruta con
w(e) = t(e) + α·P(e): el tiempo del corredor más el daño que espera recibir. La bitácora muestra los
valores de la decisión.

**¿Por qué no puedo usar un puente?** Está destruido o en reconstrucción (rojo o naranja en el
mapa). Los soldados que lo necesitaban buscan otro camino o quedan detenidos hasta que se reconstruya.

**¿Puedo crear mis propios escenarios?** Sí: el formato está en [`esquema_json.md`](esquema_json.md).
