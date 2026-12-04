# Esquema JSON del escenario

El usuario selecciona el archivo desde la interfaz (no hay rutas fijas). El cargador
(`src/defense/scenario/loader.py`) reporta **todos** los errores encontrados, cada uno con su ruta
dentro del JSON (por ejemplo `elevated_graph.edges[3].foot_time: debe ser > 0`), y solo construye el
escenario si no hay ninguno. Las observaciones que no impiden simular se devuelven como advertencias.

## Unidades

Todas las magnitudes usan unidades consistentes: coordenadas, longitudes y alcances en **metros**
(unidades de mapa), velocidades en **m/s**, tiempos en **segundos** del reloj lógico.

## Raíz

| Clave | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `name` | string | no | Nombre mostrado en la interfaz. |
| `parameters` | objeto | sí | Parámetros de ejecución. |
| `elevated_graph` | objeto | sí | Grafo elevado G<sub>E</sub>. |
| `maze_graph` | objeto | sí | Grafo del laberinto G<sub>M</sub>. |
| `convoy` | objeto | sí | Cantidad de máquinas por tipo. |
| `helicopters` | lista | no | Helicópteros disponibles (por defecto ninguno). |
| `units` | objeto | no | Sobrescribe el catálogo de soldados del enunciado. |
| `enemy_types` | objeto | no | Sobrescribe resistencia y recompensa de las máquinas. |

## `parameters`

| Clave | Tipo | Regla | Por defecto |
|---|---|---|---|
| `budget` | entero | ≥ 0 | — |
| `max_towers` | entero | > 0 (K) | — |
| `d0` | número | > 0 (D<sub>0</sub>) | — |
| `alpha` | número | ≥ 0 (α) | — |
| `beta` | número | ≥ 0 (β) | — |
| `time_limit` | número | > 0; el enunciado fija 300 (otro valor genera una advertencia) | 300 |
| `tick` | número | paso del reloj lógico: ≤ 0.5 y divide 1 s en partes iguales (0.1, 0.2, 0.25, 0.5…), para que los periodos de ataque de 1, 2 y 5 s sean exactos | 0.1 |

## `elevated_graph`

`vertices`: lista de posiciones.

| Clave | Tipo | Regla |
|---|---|---|
| `id` | string | Único en G<sub>E</sub>, inmutable. |
| `x`, `y` | número | Finitos y **> 0**. |
| `type` | string | `base`, `tower_candidate`, `transit` o `helipad`. Exactamente una `base`. |
| `height` | número | Solo candidatos: z ≥ 0. |
| `watch_radius` | número | Solo candidatos: R<sub>V</sub> > 0. |

`edges`: lista de caminos o puentes, **no dirigidos**.

| Clave | Tipo | Regla |
|---|---|---|
| `id` | string | Único en G<sub>E</sub>. |
| `from`, `to` | string | Vértices existentes y distintos. Se permiten aristas paralelas. |
| `foot_time` | número o `null` | > 0. Ausente o `null` = no se permite ir a pie. |
| `moto_time` | número o `null` | > 0. Ausente o `null` = no se permite moto. |
| `bridge` | objeto | Opcional; si está, la arista es un puente. |

Al menos uno de `foot_time` / `moto_time` es obligatorio.

`bridge`:

| Clave | Tipo | Regla | Por defecto |
|---|---|---|---|
| `max_resistance` | entero | > 0 | — |
| `resistance` | entero | 1 … `max_resistance` | `max_resistance` |
| `rebuild_time` | número | > 0, segundos | — |
| `rebuild_crew` | entero | ≥ 0, soldados que debe ocupar la reconstrucción (0 = automática) | 0 |

## `maze_graph`

| Clave | Tipo | Regla |
|---|---|---|
| `entrance`, `exit` | string | Vértices existentes y **distintos**. Debe existir camino entre ellos. |
| `vertices[].id` | string | Único en G<sub>M</sub>. |
| `vertices[].x`, `y` | número | Finitos (pueden ser negativos). |
| `edges[].id` | string | Único en G<sub>M</sub>. |
| `edges[].from`, `to` | string | Vértices existentes y distintos. |
| `edges[].length` | número | > 0. |
| `edges[].speed` | número | > 0. Tiempo del corredor t(e) = length / speed. |

Los corredores siempre están habilitados; nunca se destruyen.

## `convoy`

Claves `tank`, `truck`, `robot` con enteros ≥ 0 (ausente = 0). El total debe ser > 0.

## `helicopters`

| Clave | Tipo | Regla |
|---|---|---|
| `id` | string | Único. |
| `home` | string | Base o helipuerto de G<sub>E</sub>: punto de espera y recogida. |
| `speed` | número | > 0. Duración del vuelo = distancia euclidiana / speed. |
| `cost` | entero | ≥ 0, costo por operación. |
| `max_uses` | entero | ≥ 0, operaciones permitidas a ese helicóptero. |

## `units` (opcional)

Claves `infantry`, `sniper`, `artillery`; cada una con `cost`, `damage`, `range`, `frequency`.
Los campos omitidos toman los valores del enunciado. Es una extensión para experimentar: si un valor difiere
del enunciado, el cargador lo acepta pero muestra una advertencia al abrir el escenario (lo mismo con `enemy_types`).

| Unidad | cost | damage | range | frequency |
|---|---|---|---|---|
| infantry | 100 | 10 | 5 | 1.0 |
| sniper | 300 | 50 | 20 | 0.5 |
| artillery | 500 | 100 | 15 | 0.2 |

## `enemy_types` (opcional)

Claves `tank`, `truck`, `robot`; cada una con `max_hp` y `reward`.
Valores por defecto: tank 200/150, truck 100/100, robot 50/50.

## Advertencias (no bloquean la carga)

- No hay candidatos a torre.
- Un candidato queda fuera de la componente de la base recorrible a pie, así que no podrá seleccionarse.

## Ejemplo

Ver [`scenarios/basic.json`](../scenarios/basic.json) (escenario pequeño) y [`scenarios/complex.json`](../scenarios/complex.json) (4 puentes con distintas cuadrillas, tramos solo a pie y solo en moto, 2 helicópteros y un candidato alcanzable solo en moto que genera una advertencia).
