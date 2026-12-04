# Manual técnico

**La derrota del dictador General P. Tardo** — Estructuras de Datos, Universidad de Caldas.
Equipo: Santiago Pérez, Jerónimo Jiménez Valencia, Camilo Salazar Zuluaga.

Este documento cubre lo que pide el §14 del enunciado: modelo de dominio, grafos,
responsabilidades, JSON, invariantes, decisiones, análisis de complejidad y reporte de uso de
inteligencia artificial.

## 1. Arquitectura

Python 3.12; Pygame solo en la interfaz. El código está en `src/defense/`, en cinco capas que solo
dependen de las de abajo:

```
ui/          Pygame: dibujo, entrada del usuario, explicación en pantalla      (única capa con Pygame)
simulation/  reloj lógico, eventos, transportes, puentes, convoy, combate, presupuesto
scenario/    lectura y validación del JSON → objetos del dominio
algorithms/  BFS, unión-búsqueda, Kruskal, Dijkstra, selección de torres, peligro, navegación
core/        grafo propio (multigrafo no dirigido) y entidades del dominio
```

Los algoritmos y la simulación se verifican sin abrir Pygame: `python -m pytest` ejecuta 95 pruebas
en `tests/`. Ningún módulo fuera de `ui/` importa Pygame.

| Módulo | Responsabilidad | Integrante |
|---|---|---|
| `core/graph.py`, `elevated.py`, `maze.py` | Multigrafo con listas de adyacencia; G<sub>E</sub> y G<sub>M</sub> | Jerónimo |
| `algorithms/traversal.py`, `union_find.py`, `mst.py`, `tower_selection.py` | BFS, conjuntos disjuntos, Kruskal, selección voraz de torres | Jerónimo |
| `algorithms/shortest_path.py`, `danger.py`, `convoy_navigation.py` | Dijkstra, peligro D(q)/P(e)/w(e), decisión reactiva del convoy | Jerónimo y Camilo |
| `scenario/loader.py` | Validación completa del JSON con ruta de cada error | Camilo |
| `simulation/` | Reloj, eventos, combate, convoy, transporte, puentes, presupuesto | Camilo |
| `ui/` | Interfaz Pygame, imágenes, explicación de operaciones | Santiago |
| `scenarios/`, `docs/` | Escenarios de prueba y documentación | Santiago |

La interfaz está dividida en `app.py` (ventana, bucle, acciones, botones), `inspector.py` (clics en
el mapa, objetivos válidos, paneles de inspección), `panels.py` (barra superior, pestañas, bitácora,
superposiciones), `renderer.py` (mapa), `sprites.py` y `assets.py` (figuras e imágenes),
`effects.py` (disparos y explosiones), `widgets.py` y `config.py` (tema, botones, textos, teclas).

## 2. Modelo de dominio

```mermaid
classDiagram
    class UndirectedGraph {
      _vertices: id → vértice
      _edges: id → arista
      _adjacency: id → (id arista → vecino)
    }
    UndirectedGraph <|-- ElevatedGraph
    UndirectedGraph <|-- MazeGraph
    ElevatedGraph "1" o-- "*" Position
    ElevatedGraph "1" o-- "*" ElevatedEdge
    ElevatedEdge "1" o-- "0..1" Bridge
    MazeGraph "1" o-- "*" MazeVertex
    MazeGraph "1" o-- "*" Corridor
    Simulation o-- ElevatedGraph
    Simulation o-- MazeGraph
    Simulation o-- SpanningTree
    Simulation o-- TowerPlan
    Simulation "1" o-- "*" Tower
    Simulation "1" o-- "*" Soldier
    Simulation o-- Convoy
    Convoy "1" o-- "*" Enemy
    Simulation o-- TransportManager
    TransportManager "1" o-- "*" GroundMove
    TransportManager "1" o-- "*" Helicopter
    Helicopter o-- FlightOperation
    Simulation o-- EventQueue
    Simulation o-- Budget
```

| Entidad | Qué guarda | Mutable |
|---|---|---|
| `Position` | id, (x, y), tipo (base, candidato, tránsito, helipuerto), altura z, radio R<sub>V</sub> | No |
| `ElevatedEdge` | id, extremos, tiempo a pie, tiempo en moto (None = no permitido), puente opcional | Solo su `Bridge` |
| `Bridge` | resistencia máxima y actual, tiempo y cuadrilla de reconstrucción, estado | Sí |
| `MazeVertex`, `Corridor` | id, coordenadas; longitud, velocidad, t(e) = l/v | No |
| `UnitSpec`, `EnemySpec` | tablas del enunciado (costo, daño, alcance, frecuencia; vida, recompensa) | No |
| `Soldier` | id (S01…), especialidad, posición, estado, tarea, siguiente ataque | Sí |
| `Tower` | posición, ocupantes, reservas, capacidad 3 | Sí |
| `Enemy` | id (E01…: tanques, camiones, robots), vida actual, viva | Sí |
| `Convoy` | máquinas, vértice actual, anterior, tramo en curso, decisiones | Sí |
| `GroundMove` | id (G1…), soldados, modo, ruta restante, tramo en curso, reserva | Sí |
| `FlightOperation` | id (V1…), pasajeros, etapa, reservas, costo | Sí |
| `Budget` | disponible, reservado, gastado, ganado | Sí |
| `Event` | (tiempo, secuencia, tipo, sujeto) | No |

Estados de un soldado: `en espera`, `en torre`, `en camino`, `detenido`, `en vuelo`,
`reconstruyendo`. Solo los dos primeros aceptan órdenes nuevas.

## 3. Los grafos

### Representación

`core/graph.py` implementa un **multigrafo no dirigido con listas de adyacencia** guardadas como
diccionarios:

- `_vertices`: id → vértice, consulta O(1);
- `_edges`: id → arista, consulta O(1);
- `_adjacency`: id de vértice → {id de arista → id del vecino}, recorrido de vecinos O(grado).

Se eligió frente a una matriz porque los dos grafos son dispersos (|E| = O(|V|)): la memoria es
O(V + E) y recorrer vecinos cuesta O(grado) en vez de O(V). Indexar la adyacencia por **id de
arista** permite aristas paralelas (un camino y un puente entre las mismas posiciones) y que cada
arista conserve su identidad toda la simulación, como exige el §3. No se admiten lazos.

### Cómo se actualizan

- **Vértices y aristas no se borran nunca.** La disponibilidad es una propiedad que los algoritmos
  consultan: `ElevatedEdge.is_available(modo)` es falso si el modo no está permitido o si el puente
  está destruido o en reconstrucción. Así un puente caído "deja de participar en búsquedas pero
  conserva sus datos" (§3) sin tocar la estructura.
- **G<sub>M</sub> no cambia de forma**; cambian los pesos w(e), que se recalculan en cada
  intersección a partir de las defensas activas.
- Los algoritmos reciben funciones `peso(arista)` y `arista_ok(arista)`, de modo que el mismo
  Dijkstra sirve para caminar, ir en moto (G<sub>E</sub>) o mover el convoy (G<sub>M</sub>).

### Estructuras auxiliares

| Estructura | Dónde | Por qué |
|---|---|---|
| Cola FIFO (`collections.deque`) | BFS de la componente de la base; raíz de T<sub>E</sub> | O(V + E) |
| Bosque de conjuntos disjuntos con compresión de caminos y unión por rango | Kruskal | Detectar ciclos en O(α(V)) amortizado |
| Montículo binario (`heapq`) con borrado perezoso | Dijkstra | O((V + E) log V); desempate por id del vértice |
| Montículo de eventos por (tiempo, secuencia) | Reloj lógico | Eventos simultáneos en el orden en que se programaron; reproducible |
| Diccionario id → soldado, id → torre | Simulación | Consultas O(1) |
| Contadores `occupants` y `reserved` por torre | Capacidad | Impiden sobreocupación por traslados o vuelos simultáneos |
| Lista de decisiones y bitácora | Convoy, interfaz | Explicar qué pasó y por qué |

## 4. Algoritmos

**Componente de la base y árbol mínimo T<sub>E</sub> (§4).** BFS desde la base solo por aristas que
se pueden recorrer a pie; Kruskal con peso = tiempo a pie sobre esa componente. Desempate de árboles
equivalentes: orden total (tiempo, id menor, id mayor, id de arista), así que el árbol es único. Una
segunda pasada por el árbol calcula D<sub>T</sub>(B, p) y el padre de cada vértice.

**Selección de torres (§4).** Un corredor está vigilado por p si su punto medio está a distancia
≤ R<sub>V</sub>(p). En cada iteración se calcula S(p) = C(p) / (1 + D<sub>T</sub>(B,p)/D<sub>0</sub>)
para los candidatos de T<sub>E</sub>, se elige el mayor positivo y se marcan sus corredores como
cubiertos. Para al llegar a K o cuando nadie aporta cobertura. Empates: menor D<sub>T</sub>, luego id.

**Peligro (§6).** D(q) = Σ d<sub>s</sub>·f<sub>s</sub> de los soldados en torre cuyo R<sub>ef</sub>
alcanza q (el artillero cuenta una vez). Para cada corredor: media de D en inicio, punto medio y fin;
P(e) = media · t(e); w(e) = t(e) + α·P(e).

**Navegación reactiva (§6).** En cada intersección: un Dijkstra **desde la salida** con los pesos
actuales da, en una sola pasada, la mejor distancia de todos los vértices a la salida. Cada primer
movimiento posible cuesta w(actual, n) + dist(n, salida); se toma el menor (empates: costo, id del
vecino, id del corredor). Si ese movimiento vuelve al vértice anterior y existe otro primer
movimiento que llega a la salida, se toma el mejor de ellos; si no, se permite el retroceso. El
convoy recorre el corredor completo sin dar la vuelta.

**Traslados terrestres (§7).** Dijkstra en G<sub>E</sub> con el tiempo del modo y solo aristas
disponibles. Antes de entrar en cada tramo el grupo comprueba toda la ruta restante: si algún tramo
dejó de estar disponible, recalcula desde el vértice en el que está; sin ruta queda detenido y
reintenta cuando se reconstruye un puente.

**Combate (§5).** En cada actualización, cada soldado en torre listo y con el convoy a distancia
≤ R<sub>ef</sub> ataca: infantería y francotirador a la máquina viva con menor vida (empate por id),
el artillero a todas. Después de disparar espera 1/f segundos. Cada eliminación paga su recompensa
una sola vez.

**Helicópteros (§9).** Duración = distancia euclidiana / velocidad. Al llegar a la torre desembarca
según la capacidad libre (contando reservas); los sobrantes van a la torre con cupo más cercana a la
posición actual del helicóptero (empate por id), sucesivamente; si ninguna tiene cupo vuelven a la
base. Todo es una sola operación: un uso y un cobro.

## 5. Reloj lógico y orden de un paso

`Simulation.step()` avanza el reloj `tick` segundos, sin depender de los cuadros por segundo de la
pantalla:

1. procesa los eventos con tiempo ≤ nuevo tiempo, en orden (tiempo, secuencia): llegadas terrestres,
   tramos de helicóptero, llegadas del convoy a una intersección (y su nueva decisión),
   reconstrucciones;
2. si el convoy llegó a la salida durante el paso, el paso termina en ese instante;
3. una actualización de combate;
4. condiciones de fin, en el orden del enunciado: todas destruidas (victoria por eliminación) →
   máquina viva en la salida (derrota) → límite de tiempo (victoria por resistencia).

## 6. Formato JSON

El esquema completo, con cada campo, su restricción y su valor por defecto, está en
[`esquema_json.md`](esquema_json.md). El usuario elige el archivo con un diálogo; no hay rutas fijas.
El cargador no se detiene en el primer error: devuelve la lista completa con la ruta JSON de cada
problema (por ejemplo `maze_graph.edges[0].speed: debe ser > 0`) y advertencias que no impiden
jugar.

## 7. Invariantes

Se comprueban en las pruebas y, además, en 150 partidas aleatorias (compras, traslados, vuelos y
reconstrucciones al azar) después de cada paso:

1. Hay exactamente una base; los ids de cada grafo son únicos; no hay aristas hacia vértices
   inexistentes ni lazos.
2. Al cargar existe un camino entre la entrada y la salida de G<sub>M</sub>; sus corredores nunca se
   eliminan.
3. Ocupantes + reservas ≤ 3 en cada torre.
4. Un soldado está en un solo estado y una sola posición; nunca en dos torres.
5. Los soldados en tránsito no atacan; uno que acaba de llegar ataca desde la siguiente
   actualización.
6. Un puente destruido o en reconstrucción no permite iniciar cruces; los ya iniciados terminan.
7. Una máquina eliminada no recibe ataques ni genera otra recompensa.
8. Disponible ≥ 0 y reservado ≥ 0 en todo momento.
9. Una orden rechazada no modifica el estado (todas las comprobaciones van antes de cualquier cambio).
10. Las torres no cambian después de iniciado el enfrentamiento.
11. Al terminar no se procesan más actualizaciones ni órdenes.

## 8. Decisiones de diseño

El enunciado deja abiertas varias reglas. Estas son las elegidas y su justificación:

| # | Decisión | Justificación |
|---|---|---|
| 1 | Python 3.12 + Pygame 2.6.1 | Pygame lo pide el enunciado; 3.12 es la versión más nueva con instaladores de pygame. |
| 2 | Multigrafo con listas de adyacencia indexadas por id de arista | Grafos dispersos; aristas paralelas; identidad estable (§3). |
| 3 | T<sub>E</sub> sobre la componente que se recorre **a pie** desde la base | El peso es el tiempo a pie: una arista solo en moto no tiene peso definido. Los candidatos fuera de ella generan una advertencia y no se pueden elegir. |
| 4 | Desempate de Kruskal por (tiempo, id menor, id mayor, id de arista) | Orden total: el mismo escenario da siempre el mismo árbol. |
| 5 | La selección voraz es una **propuesta**; antes de iniciar el usuario puede agregar o quitar candidatos de T<sub>E</sub> hasta K y restaurarla | El §4 habla de "propuesta" y el §10 solo prohíbe cambios después de iniciar. No se puede quitar una torre con soldados o reservas. |
| 6 | Las órdenes dadas en planificación salen en t = 0 | El reloj no corre antes de iniciar. |
| 7 | Un soldado ataca desde la actualización siguiente a la de su llegada | Lectura literal del §5 ("en el siguiente instante de actualización de combate"). |
| 8 | El combate se evalúa al final de cada `tick`; `tick` ≤ 0,5 s y divide 1 s en partes iguales | Así los periodos 1, 2 y 5 s de las unidades son exactos; el cargador rechaza otros valores. |
| 9 | El peligro solo cuenta soldados en torre | §5 y §11: los soldados en tránsito no atacan. |
| 10 | Navegación con Dijkstra inverso desde la salida y desempate (costo, id vecino, id corredor) | Una pasada por decisión en vez de una por vecino; resultados reproducibles. |
| 11 | Si cae un puente de la ruta, el grupo recalcula en el siguiente vértice; el grupo detenido conserva su reserva | §7. Conservar la reserva evita que otro ocupe el lugar mientras espera. |
| 12 | Puente con cuadrilla N = 0: se reconstruye solo; con N > 0: el jugador envía N soldados que estén en un extremo y quedan ocupados durante el tiempo de reconstrucción | §3 ("ocupará a N personas") y §8 (tiempo configurable). |
| 13 | Helicóptero: recoge en la base o un helipuerto (vuela allí si hace falta) y su destino es una torre | El reparto de excedentes del §9 se define al llegar "a una torre"; base y helipuertos son los puntos de embarque naturales. |
| 14 | El costo del vuelo se reserva al autorizar y se cobra al terminar la operación; el uso se consume al autorizar | §10 pide distinguir disponible y reservado; reparto y retorno no consumen usos extra (§9). |
| 15 | Los ids de soldados, máquinas, traslados y vuelos son S01, E01 (tanques, camiones, robots), G1, V1 | Empates "por orden de identificación" deterministas. |
| 16 | Las tablas de unidades y máquinas y el límite de 300 s pueden cambiarse en el JSON, con advertencia | Permite experimentar; los valores por defecto son los del enunciado y el cambio queda visible. |
| 17 | La ventana dibuja en un lienzo de 1360 × 820 y lo escala a la pantalla | Funciona en pantallas de 1366 × 768 y proyectores sin perder la bitácora. |

## 9. Análisis de complejidad

V<sub>E</sub>, E<sub>E</sub>: vértices y aristas de G<sub>E</sub>; V<sub>M</sub>, E<sub>M</sub> = M:
de G<sub>M</sub>; C: candidatos; K: máximo de torres; S: soldados en torre; N: máquinas; T: torres.

| Operación | Tiempo | Memoria |
|---|---|---|
| Insertar vértice o arista, consultar por id | O(1) | O(V + E) total |
| Recorrer vecinos | O(grado) | — |
| Cargar y validar el JSON | O(V + E) | O(V + E) |
| BFS de la componente de la base | O(V<sub>E</sub> + E<sub>E</sub>) | O(V<sub>E</sub>) |
| Kruskal (ordenar + unión-búsqueda) | O(E<sub>E</sub> log E<sub>E</sub>) | O(V<sub>E</sub> + E<sub>E</sub>) |
| D<sub>T</sub>(B, p) sobre el árbol | O(V<sub>E</sub>) | O(V<sub>E</sub>) |
| Selección de torres | O(C·M) precálculo + O(K·C·M) iteraciones | O(C·M) |
| Cobertura de las torres actuales (al editar) | O(T·M) | O(M) |
| Dijkstra (cualquier grafo) | O((V + E) log V) | O(V + E) |
| Peligro de todos los corredores | O(M·S) | O(M) |
| Decisión del convoy en una intersección | O(M·S + (V<sub>M</sub> + M) log V<sub>M</sub>) | O(V<sub>M</sub> + M) |
| Aceptar un traslado terrestre | O((V<sub>E</sub> + E<sub>E</sub>) log V<sub>E</sub>) | O(V<sub>E</sub>) |
| Reparto de excedentes del helicóptero | O(T) por parada | O(T) |
| Programar o sacar un evento | O(log n) | O(n) eventos |
| Actualización de combate | O(S·N) | O(S·N) ataques registrados |
| Alcance de una especialidad desde una posición (ayuda de la interfaz) | O(M) | O(M) |

Un paso completo cuesta O(eventos·log n + S·N), más una decisión del convoy cuando llega a una
intersección. En la práctica, 150 partidas completas de los siete escenarios se simulan en unos 3 s.

## 10. Pruebas

`python -m pytest` (95 pruebas, sin Pygame):

| Archivo | Qué cubre |
|---|---|
| `test_graph.py` | Estructura del grafo, aristas paralelas, invariantes. |
| `test_scenario_loader.py` | Validación: cada tipo de error, archivos inválidos de ejemplo. |
| `test_mst_and_towers.py` | Kruskal, desempates, componente de la base, S(p), parada en K. |
| `test_paths_and_convoy.py` | Dijkstra, peligro, w(e), regla de retroceso. |
| `test_combat_convoy.py` | Objetivos, artillería, recompensas únicas. |
| `test_simulation.py` | Presupuesto, capacidad y reservas, puentes, recálculo, helicópteros, edición de torres, orden de fin. |
| `test_complex_scenario.py` | Escenario grande de punta a punta. |
| `test_resistance_scenario.py` | Los tres finales en el escenario del desfiladero. |

## 11. Reporte de uso de inteligencia artificial

**Herramienta.** Claude (Anthropic), usado a través de Claude Code.

**En qué se usó.**

- Lectura del enunciado y lista de reglas ambiguas con una recomendación para cada una; el equipo
  aceptó las recomendaciones y tomó las decisiones de la sección 8 (por ejemplo, permitir editar
  las torres antes de iniciar).
- Escritura del código de las cinco capas, de las pruebas y de los escenarios JSON, por etapas que
  el equipo aprobó una a una.
- Ajuste de la dificultad de los escenarios simulando estrategias automáticas.
- Auditorías del proyecto contra el enunciado, que encontraron y corrigieron fallos (recálculo
  tardío al caer un puente, combate después de que el convoy llegaba a la salida, helicóptero que
  no podía recoger desde la interfaz, ventana que no cabía en pantallas de 1366 × 768).
- Búsqueda de imágenes con licencia CC0 para la interfaz y redacción de esta documentación.

**Cómo se controló.**

- Cada regla del enunciado tiene pruebas automáticas; los invariantes del §11 se comprobaron en
  150 partidas aleatorias.
- La interfaz se revisó con capturas generadas en cada cambio.
- Los commits se hicieron sin marcas de coautoría de la IA, a nombre del integrante responsable de
  cada módulo.

**Responsabilidad del equipo.** _(Completar por el equipo: qué partes revisó cada integrante, qué
aprendió y qué cambiaría; en la sustentación cada uno debe poder explicar las estructuras, las
decisiones y el costo de las operaciones de su módulo.)_
