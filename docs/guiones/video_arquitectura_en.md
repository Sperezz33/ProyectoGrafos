# Guion — Video de arquitectura (en inglés)

**Duración aproximada:** 9–10 minutos.
**Reparto:** Santiago lleva la introducción, la arquitectura general, la interfaz, las decisiones y
el cierre (las partes más largas). Jerónimo y Camilo tienen frases cortas y vocabulario sencillo.

Cómo leer este guion:

- **[EN PANTALLA]** es lo que se debe mostrar mientras se habla.
- Lo que va en *cursiva* entre paréntesis es ayuda de pronunciación en español: **no se lee**.
- Cada frase va en su propia línea para leerla con calma. Pausa corta entre líneas.

---

## Parte 1 — Introducción · Santiago (≈ 1 min)

**[EN PANTALLA]** Pantalla de inicio del juego.

> Hi. We are Santiago Pérez, Jerónimo Jiménez and Camilo Salazar,
> and this is our second Data Structures project at Universidad de Caldas:
> "The defeat of the dictator, General P. Tardo".
>
> It is a simulation built in Python 3.12 with Pygame.
> A convoy of autonomous machines moves through an underground maze towards the exit.
> The human resistance buys soldiers, moves them through a network of paths and bridges,
> and places them in towers to stop the convoy.
>
> Everything in the game is a graph problem.
> We use a minimum spanning tree to plan the towers,
> shortest paths for the soldiers and for the convoy,
> and dynamic connectivity, because bridges can collapse and be rebuilt.
> All the graph algorithms were written by us, without libraries like NetworkX.

---

## Parte 2 — Arquitectura general · Santiago (≈ 1 min 30 s)

**[EN PANTALLA]** Diagrama de capas del manual técnico (sección 1) y la carpeta `src/defense/`.

> The code is organized in five layers.
> Each layer only depends on the layers below it.
>
> At the bottom is **core**: our own graph structure and the domain entities.
> Above it is **algorithms**: BFS, union-find, Kruskal, Dijkstra, tower selection and the
> convoy's navigation.
> Then **scenario**, which reads and validates the JSON file.
> Then **simulation**: the logical clock, events, transport, bridges, the convoy and combat.
> And on top, **ui**: the Pygame interface.
>
> The interface is the only layer that imports Pygame.
> This means we can test all the logic without opening a window.
> We have 95 automated tests with pytest, and they run in less than one second.
>
> Now Jerónimo will explain the graphs and the algorithms.

---

## Parte 3 — Grafos y algoritmos · Jerónimo (≈ 2 min)

**[EN PANTALLA]** `src/defense/core/graph.py` y luego el juego con la capa **MST** encendida.

> Thank you, Santiago.
>
> We have two graphs.
> The first one is the elevated graph.
> The soldiers move on it. It has paths and bridges.
>
> The second one is the maze graph.
> The convoy moves on it.
>
> We use adjacency lists. *(a-YEI-sen-si lists)*
> We save them in dictionaries.
> Finding a vertex or an edge costs O of 1.
>
> We do not use a matrix.
> Our graphs have few edges, so lists use less memory.
>
> Our graph accepts two edges between the same points.
> For example, a path and a bridge.
>
> We never delete edges.
> When a bridge falls, the edge stays in the graph.
> The algorithms just skip it.

**[EN PANTALLA]** Pestaña **Planificación**: árbol de Kruskal y selección de torres.

> First, we run BFS from the base.
> Then we run Kruskal to build the minimum spanning tree.
> Kruskal uses union-find to detect cycles. *(iu-nion faind)*
>
> With the tree, we choose the towers.
> Each candidate gets a score.
> We take the best one, again and again, until we have K towers.

**[EN PANTALLA]** Partida en curso con la capa **Ruta del convoy** encendida.

> For the shortest paths we use Dijkstra with a heap. *(DAIK-stra)*
> The soldiers use it to find the fastest route.
> The convoy also uses it.
> At every intersection, the convoy calculates the danger of each corridor
> and chooses the safest and fastest way to the exit.
>
> Now Camilo will talk about the scenario and the simulation.

---

## Parte 4 — Escenario y simulación · Camilo (≈ 2 min)

**[EN PANTALLA]** Un archivo de `scenarios/` abierto y luego `scenarios/invalid/muchos_errores.json` cargado en el juego.

> Thank you, Jerónimo.
>
> Each game starts from a JSON file. *(YEI-son)*
> The file has the map, the money, the convoy and the helicopters.
>
> Our loader checks the whole file.
> It does not stop at the first error.
> It shows all the errors together,
> and it says where each error is.

**[EN PANTALLA]** Partida en curso, con la bitácora visible.

> The simulation has a logical clock.
> It does not depend on the screen speed.
>
> Every action is an event.
> For example: a soldier arrives, or a bridge is rebuilt.
> The events wait in a priority queue, ordered by time.
>
> In each step, we do three things.
> First, we process the events.
> Second, the soldiers in the towers attack.
> Third, we check if the game is over.

**[EN PANTALLA]** Un puente que colapsa y el mensaje en la bitácora.

> Bridges have a resistance.
> Each motorcycle that crosses a bridge makes it weaker.
> When the resistance is zero, the bridge falls.
> Then the soldiers look for a new route.
> A team of soldiers can rebuild it.
>
> The game has three endings.
> If all the machines are destroyed, we win.
> If one machine reaches the exit, we lose.
> If we resist for 300 seconds, we also win.
>
> Now Santiago will show the interface.

---

## Parte 5 — Interfaz · Santiago (≈ 1 min 30 s)

**[EN PANTALLA]** Recorrer la pantalla: barra superior, capas, panel lateral, bitácora. Hacer una
orden a pie y un vuelo en helicóptero.

> The interface has four areas.
> The top bar shows the money, the clock and how many machines are alive or destroyed.
> The map shows both graphs, and the buttons on top turn on layers:
> the minimum spanning tree, tower coverage, danger, and the convoy's predicted route.
>
> On the right side, the Operations tab is where you recruit soldiers and give orders.
> The Planning tab explains the spanning tree, the tower scores and the convoy's decisions.
> And the log at the bottom records every operation and its cause.
>
> When you choose an order, the valid destinations are highlighted on the map.
> An invalid order is rejected with the reason, and it does not change the state.
>
> The window is drawn on a fixed canvas and scaled to the screen,
> so it also works on small laptops and projectors.

---

## Parte 6 — Decisiones, complejidad y cierre · Santiago (≈ 1 min 30 s)

**[EN PANTALLA]** Tablas de decisiones de diseño y de complejidad del manual técnico.

> The assignment left some rules open, so we documented every decision.
> Three examples:
> First, Kruskal breaks ties by time and then by id, so the same scenario always gives the same tree.
> Second, the convoy runs one Dijkstra from the exit, which gives the distance from every vertex
> in a single pass, instead of one search per neighbour.
> Third, a soldier attacks starting from the next combat update after arriving, which is the
> literal reading of the rules.
>
> About complexity: Kruskal costs O(E log E), Dijkstra costs O((V + E) log V),
> and each simulation step costs O(events · log n + soldiers · machines).
> In practice, 150 full random games run in about three seconds,
> and after each step we check the invariants: tower capacity, budget never negative,
> and no soldier in two places at once.
>
> Everything is explained in the technical manual and the user manual.
> Thank you for watching.

**[TODOS, a cámara]**

> **Jerónimo:** Thank you!
> **Camilo:** Thank you!

---

## Consejos para grabar

- Jerónimo y Camilo pueden grabar su parte en tomas cortas: una toma por bloque de frases.
- Si una palabra cuesta, se puede cambiar por la de la columna derecha sin perder el sentido:

  | Si cuesta… | Se puede decir… |
  |---|---|
  | adjacency lists | lists of neighbours |
  | intersection | crossing |
  | resistance | strength |
  | priority queue | ordered queue |
