"""Program-driven budgets for automatic building massing.

These values are *design guides* for the auto-generated preview mass, not statutory caps.
The legal limits stay in the project inputs / local rules and are reported separately.
"""
from __future__ import annotations

from math import sqrt


def auto_footprint_target(project, floors):
    """Target footprint area for an automatically fitted massing.

    A household needs roughly 30 m2 of floor area per person plus shared/public space.
    The result is divided by the number of storeys and bounded so an unconstrained parcel
    does not automatically produce a 200 m2+ footprint with dozens of over-sized rooms.
    """
    try:
        people = max(1, int(project.get('household_count') or 4))
    except (TypeError, ValueError):
        people = 4
    try:
        storeys = max(1, int(floors or 1))
    except (TypeError, ValueError):
        storeys = 1
    total_floor_budget = 210 + 20 * people
    # Extra explicitly requested non-bedroom rooms (study/storage etc.) need a modest allowance.
    extra = project.get('revision_rooms')
    if extra is None:
        try:
            from requirement_parser import parse_notes
            extra = parse_notes(project.get('notes')).get('rooms') or []
        except Exception:
            extra = []
    allowance = 0
    for name in extra:
        if name in ('露台', '阳台'):
            allowance += 12  # an open terrace still consumes top-floor footprint
        elif name not in ('老人房', '主卧', '次卧', '卧室', '客房', '儿童房', '客厅', '餐厅', '厨房'):
            allowance += 8
    target = (total_floor_budget + allowance) / storeys
    return round(max(70.0, min(130.0, target)), 1)


def target_seed_dimensions(target, aspect=1.0):
    """Square-ish preferred dimensions for a target footprint area."""
    aspect = max(.75, min(1.35, float(aspect)))
    width = sqrt(target * aspect)
    depth = target / width
    return round(width, 3), round(depth, 3)
