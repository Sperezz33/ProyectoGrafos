# La derrota del dictador General P. Tardo

Segundo proyecto de Estructuras de Datos — Universidad de Caldas.

Simulación con interfaz gráfica (Pygame) de la defensa de un corredor estratégico usando grafos:
árbol de expansión mínima para la planificación de torres, caminos mínimos para el convoy enemigo
y los soldados, y actualización dinámica de la conectividad (puentes que colapsan y se reconstruyen).

> Repositorio en construcción. Las instrucciones de ejecución se completarán durante el desarrollo.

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
scenarios/      Escenarios de ejemplo
docs/           Documentación (esquema JSON, manuales)
tests/          Pruebas con pytest
```

El esquema del archivo de escenario está documentado en [`docs/esquema_json.md`](docs/esquema_json.md).
