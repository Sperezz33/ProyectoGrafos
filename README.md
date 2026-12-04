# La derrota del dictador General P. Tardo

Segundo proyecto de Estructuras de Datos — Universidad de Caldas.

Simulación con interfaz gráfica (Pygame) de la defensa de un corredor estratégico usando grafos:
árbol de expansión mínima para la planificación de torres, caminos mínimos para el convoy enemigo
y los soldados, y actualización dinámica de la conectividad (puentes que colapsan y se reconstruyen).

> Repositorio en construcción.

## Requisitos

- **Python 3.12** (pygame 2.6.1 no publica instaladores para Python 3.14; el equipo usa 3.12).
- pygame 2.6.1 y pytest 9.2.0 (ver `requirements.txt`).

## Instalación (Windows / PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

En Linux/macOS: `python3.12 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`.

Para comprobar la instalación:

```powershell
python -c "import pygame; print(pygame.version.ver)"
```

## Ejecución

```powershell
python main.py
```

(o `python -m defense` con `src` en el `PYTHONPATH`). Pulsa **Cargar escenario** y elige un JSON,
por ejemplo `scenarios/basic.json`; la ruta no está fija en el código.

### Escenarios incluidos (`scenarios/`)

| Archivo | Qué ejercita |
|---|---|
| `tutorial.json` | Un corredor con un desvío y dos torres: para aprender los controles. |
| `basic.json` | Escenario pequeño: las defensas fijas pierden; hay que reinvertir recompensas y usar el helicóptero. |
| `bridges.json` | Torres alcanzables solo por puentes frágiles (resistencia 1–2) con cuadrillas de 0, 1 y 2 soldados. |
| `helicopters.json` | Torres lejanas a pie, tres helicópteros con distinta velocidad, costo y base; reparto de excedentes. |
| `reroute.json` | Laberinto con muchos caminos y α alto: el convoy esquiva las torres defendidas. |
| `complex.json` | Escenario grande: 4 puentes, tramos solo a pie / solo en moto, 2 helicópteros y un candidato inalcanzable a pie (advertencia). |
| `invalid/*.json` | Archivos con errores para mostrar la validación (muchos errores a la vez, laberinto sin camino, JSON malformado). |

Al terminar una partida, **Reiniciar escenario** (o la tecla `R`) vuelve a cargar el mismo archivo desde cero.

### Uso rápido

1. **Planificación** (pestaña *Planificación*): MST, torres propuestas con su puntuación S(p),
   cobertura y ruta inicial del convoy. Las capas *MST*, *Cobertura*, *Peligro* y *Ruta convoy*
   se activan en la barra superior.
2. **Operaciones**: compra soldados (aparecen en la base), selecciónalos en la lista y elige
   *Trasladar a pie*, *Trasladar en moto*, un helicóptero o *Reconstruir puente*; luego haz clic
   en el destino (posición, torre o puente) en el mapa.
3. **Iniciar** arranca el reloj lógico; **Paso** avanza un tick; x1…x8 cambia la velocidad.
4. *Inspeccionar* (clic en posición, arista o corredor) y *Consultar ruta* (clic en origen y destino)
   muestran los resultados algorítmicos. La **bitácora** explica cada operación y su causa.

Atajos: `Espacio` iniciar/pausar · `→` un paso · `R` reiniciar · `Esc` o clic derecho cancela la selección.

## Pruebas

Los algoritmos y la lógica se verifican sin abrir Pygame:

```powershell
python -m pytest
```

## Estructura

```
src/defense/
  core/         Grafos propios (lista de adyacencia) y entidades del dominio
  algorithms/   Algoritmos sobre grafos implementados por el equipo (sin NetworkX)
  scenario/     Carga y validación del JSON del escenario
  simulation/   Reloj lógico, eventos, transportes, puentes, convoy y combate
  ui/           Interfaz Pygame (única capa que importa Pygame)
scenarios/      Escenarios de ejemplo
docs/           Documentación (esquema JSON, manuales)
tests/          Pruebas con pytest
```

El esquema del archivo de escenario está documentado en [`docs/esquema_json.md`](docs/esquema_json.md).
