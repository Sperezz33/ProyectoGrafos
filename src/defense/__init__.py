"""Corridor defense simulation: graph structures, algorithms, simulation and Pygame UI.

Layers (dependencies only point downwards):
    ui          -> Pygame screens; never imported by the layers below.
    simulation  -> logical clock, events, soldiers, convoy, combat.
    algorithms  -> MST, tower selection, shortest paths, traversals.
    core        -> graph data structures and domain entities.
    scenario    -> JSON loading and validation into core objects.
"""
