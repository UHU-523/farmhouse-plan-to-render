"""Concept stair geometry in the same metres as floor plans and openings."""
from math import ceil

from shapely.geometry import box


def stair_geometry(net, storey):
    x0, y0, x1, y1 = net
    vertical = y1 - y0 >= x1 - x0
    across, along = ((x0, x1), (y0, y1)) if vertical else ((y0, y1), (x0, x1))
    width, depth = across[1] - across[0], along[1] - along[0]
    lower = upper = ceil(storey / .37)
    risers = lower + upper
    clearance = 1.0
    run = (max(lower, upper) - 1) * .26

    def rect(u, a, v, b):
        u, v = across[0] + u, across[0] + v
        a, b = along[0] + a, along[0] + b
        return [u, a, v, b] if vertical else [a, u, b, v]

    up, down = ('N', 'S') if vertical else ('E', 'W')
    if width >= 1.9 - 1e-6 and depth >= 2 * clearance + run - 1e-6:
        lane = (width - .1) / 2
        # The two flights share a turn, and both floors connect on the same side.
        turn = clearance + run
        return {'type': 'return', 'axis': 'y' if vertical else 'x', 'risers': risers,
                'rise': storey / risers, 'tread': .26, 'net_flight_width': lane,
                'straight_required_depth_m': 2*clearance + (risers-1)*.26,
                'arrival': rect(0, 0, width, clearance), 'turn': rect(0, turn, width, depth),
                'void': rect(0, clearance, width, depth),
                'flights': [{'rect': rect(0, turn - (lower - 1) * .26, lane, turn), 'up': up,
                             'first': 0, 'risers': lower},
                            {'rect': rect(width-lane, turn - (upper - 1) * .26, width, turn), 'up': down,
                             'first': lower, 'risers': upper}]}
    # The current hall template connects at one end. A straight stair would also
    # need a second accessible landing and a different upper-floor approach.
    return None


def landing_span(info, stairs, minimum_width):
    orient, a, b, fixed = info
    if not stairs:
        return info
    x0, y0, x1, y1 = stairs['arrival']
    lo, hi = (x0, x1) if orient == 'h' else (y0, y1)
    end_a, end_b = (y0, y1) if orient == 'h' else (x0, x1)
    # The net landing ends at the inside face, beside the room's wall centreline.
    if not end_a - .051 <= fixed <= end_b + .051:
        return None
    lo, hi = max(a, lo), min(b, hi)
    return (orient, lo, hi, fixed) if hi - lo >= minimum_width - 1e-6 else None


def stair_clearance(model):
    return [box(*part) for stair in model.get('stairs', ())
            for part in (stair['arrival'], stair['void'])]
