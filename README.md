# La derrota del dictador General P. Tardo

Segundo proyecto de Estructuras de Datos — Universidad de Caldas.

Simulación con interfaz gráfica (Pygame) de la defensa de un corredor estratégico usando grafos:
árbol de expansión mínima para la planificación de torres, caminos mínimos para el convoy enemigo
y los soldados, y actualización dinámica de la conectividad (puentes que colapsan y se reconstruyen).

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
| `resistencia.json` | Desfiladero lento y un desvío largo (más de 300 s). Con francotiradores en ambos extremos del desfiladero el convoy toma el desvío y se gana por resistencia; si también se defiende el desvío, vuelve al desfiladero. |
| `complex.json` | Escenario grande: 4 puentes, tramos solo a pie / solo en moto, 2 helicópteros y un candidato inalcanzable a pie (advertencia). |
| `invalid/*.json` | Archivos con errores para mostrar la validación (muchos errores a la vez, laberinto sin camino, JSON malformado). |

Al terminar una partida aparece **Jugar de nuevo** (o la tecla `R`), que vuelve a cargar el mismo archivo desde cero.

### Uso rápido

La pantalla tiene cuatro zonas: la barra superior (presupuesto, reloj, máquinas vivas y destruidas,
controles de juego), el mapa con las capas *MST*, *Cobertura*, *Peligro* y *Ruta del convoy*, el panel
lateral con las pestañas *Operaciones*, *Planificación* e *Indicadores*, y la bitácora abajo.

1. **Ajustar torres (opcional)**: el algoritmo propone hasta K torres. Antes de iniciar, *Editar torres*
   (`6`) permite quitar una torre o agregar otro candidato del árbol mínimo, sin pasar de K;
   *Restaurar propuesta* vuelve a la selección del algoritmo. La cobertura se recalcula y la bitácora
   registra cada cambio. Al iniciar el enfrentamiento las torres quedan fijas.
2. **Reclutar**: las tarjetas de *Infantería*, *Francotirador* y *Artillero* (teclas `Q`, `W`, `E`)
   compran un soldado, que aparece en la base.
3. **Seleccionar**: haz clic en un soldado del mapa o de la lista *Tropas*; *Libres en base* (`B`)
   selecciona todos los que esperan en la base.
4. **Ordenar**: elige *A pie* (`2`), *En moto* (`3`), un helicóptero (`H`) o *Reconstruir* (`4`).
   Los destinos válidos se iluminan en el mapa; haz clic en uno. La barra bajo el mapa dice qué falta.
5. **Combatir**: el botón amarillo o `Espacio` inicia y pausa; `→` avanza un paso; x1…x8 cambia la
   velocidad. Las torres disparan (trazadoras de colores por especialidad) y las recompensas se pueden
   reinvertir durante la partida.
6. **Analizar**: *Inspeccionar* (`1`) muestra los datos de una posición, puente o corredor;
   *Consultar ruta* (`5`) calcula el camino más corto entre dos posiciones. La pestaña
   *Planificación* explica el MST, la selección de torres y las decisiones del convoy, y la
   bitácora registra cada operación y su causa.

Atajos: `Q` `W` `E` reclutar · `1`–`6` modos · `B` libres en base · `H` vuelo · `Espacio` iniciar/pausar ·
`→` un paso · `R` reiniciar · `Esc` o clic derecho cancela la selección.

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
docs/           Manual de usuario, manual técnico y esquema JSON
tests/          Pruebas con pytest
```

Documentación:

- [`docs/manual_usuario.md`](docs/manual_usuario.md): instalación, pantalla, cómo jugar, atajos y preguntas frecuentes.
- [`docs/manual_tecnico.md`](docs/manual_tecnico.md): arquitectura, modelo de dominio, grafos, algoritmos,
  invariantes, decisiones de diseño, análisis de complejidad, pruebas y reporte de uso de IA.
- [`docs/esquema_json.md`](docs/esquema_json.md): formato del archivo de escenario.
- [`docs/pdf/`](docs/pdf): los dos manuales y los guiones de los videos en PDF para la entrega.
- [`docs/guiones/`](docs/guiones): guiones de los videos (arquitectura en inglés, demostración en español).

## Créditos de imágenes

Las figuras e íconos usan imágenes con licencia CC0 (dominio público):

- [Kenney](https://www.kenney.nl): [Tower Defense (Top-Down)](https://kenney.nl/assets/tower-defense-top-down)
  (torres, tanques, efectos), [Top-down Shooter](https://kenney.nl/assets/top-down-shooter) (soldados y
  robot), [Racing Pack](https://kenney.nl/assets/racing-pack) (moto y tienda de la base) y
  [Game Icons](https://kenney.nl/assets/game-icons) (botones).
- sujit1717 / Unlucky Studio: [Dark War Pack](https://opengameart.org/content/dark-war-pack) (helicóptero).

Están en `src/defense/ui/assets/` (ver `LICENSE.txt`). El helipuerto se dibuja con primitivas de
Pygame, y cualquier figura cuya imagen falte también.
