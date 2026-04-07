"""
optimizer.py — Route Optimization for Fleet Transit Planning
=============================================================
Core function: find_optimal_route()

Two modes
---------
'min_fuel'  — choose the lowest-fuel path, then check that it arrives within
               an optional time deadline.
'min_time'  — choose the fastest path (all legs at max speed), then check
               that total fuel does not exceed an optional budget.

Speed → Fuel model
------------------
We use the Admiralty power law for displacement hulls:

    fuel_rate(v) = base_rate × (v / cruise_v) ^ SPEED_EXP

where SPEED_EXP ≈ 2.8 (between square and cubic law).  This means doubling
speed roughly 7× the fuel consumption per nm.  Replace SPEED_EXP with a
ship-specific value derived from sea trials for production use.

Extension hooks
---------------
Constrained shortest-path (time deadline + fuel budget simultaneously) is
NP-hard in the general case.  The stub here uses single-objective Dijkstra and
a post-hoc feasibility check.  To upgrade:
  - Use scipy.optimize (e.g. minimize with constraints) for speed allocation.
  - Use a label-setting algorithm for resource-constrained shortest path.
  - Plug in Google OR-Tools or a custom MIP for multi-objective problems.
"""

from __future__ import annotations

import networkx as nx
import numpy as np

from data_model import PORTS, ROUTE_EDGES

# Admiralty power-law exponent for fuel consumption vs speed.
# Typical range: 2.5 (fine hull) to 3.2 (bluff hull).
SPEED_EXP: float = 2.8


# =============================================================================
# LOW-LEVEL PHYSICS HELPERS
# =============================================================================

def fuel_at_speed(
    base_rate: float,
    cruise_speed: float,
    speed: float,
    distance_nm: float,
) -> float:
    """
    Estimate total fuel burned (tons) over `distance_nm` at `speed` knots.

    Parameters
    ----------
    base_rate    : tons/nm at cruise_speed
    cruise_speed : reference speed for the base_rate (knots)
    speed        : actual transit speed (knots)
    distance_nm  : leg distance (nautical miles)
    """
    rate = base_rate * (speed / cruise_speed) ** SPEED_EXP
    return rate * distance_nm


def transit_time_hours(distance_nm: float, speed_kts: float) -> float:
    """Transit time in decimal hours."""
    return distance_nm / speed_kts


# =============================================================================
# GRAPH CONSTRUCTION
# =============================================================================

def build_graph() -> nx.Graph:
    """
    Build an undirected NetworkX graph from PORTS and ROUTE_EDGES.

    Each node carries all port attributes; each edge carries `distance_nm`.
    """
    G = nx.Graph()
    for code, attrs in PORTS.items():
        G.add_node(code, **attrs)
    for src, dst, dist in ROUTE_EDGES:
        G.add_edge(src, dst, distance_nm=dist)
    return G


# =============================================================================
# MAIN OPTIMIZATION FUNCTION
# =============================================================================

def find_optimal_route(
    origin: str,
    dest: str,
    ship_class: dict,
    mode: str = 'min_time',
    time_deadline_hrs: float | None = None,
    fuel_budget_tons: float | None = None,
) -> dict:
    """
    Find the optimal route between two ports for a given ship class.

    Parameters
    ----------
    origin : str
        3-letter departure port code (must be a key in data_model.PORTS).
    dest : str
        3-letter destination port code.
    ship_class : dict
        A row from data_model.SHIP_CLASSES converted to a plain dict.
        Required keys: name, max_speed_kts, cruise_speed_kts,
                       fuel_burn_rate, fuel_capacity_tons.
    mode : str
        'min_fuel'  — minimise fuel burned (cruise speed on all legs).
                      Optionally constrained by `time_deadline_hrs`.
        'min_time'  — minimise transit time (max speed on all legs).
                      Optionally constrained by `fuel_budget_tons`.
    time_deadline_hrs : float, optional
        Hard time limit (hours).  Used only with mode='min_fuel'.
        If omitted, no deadline is enforced.
    fuel_budget_tons : float, optional
        Hard fuel budget (tons).  Used only with mode='min_time'.
        Defaults to the ship's full fuel capacity.

    Returns
    -------
    dict with keys
        route            : list[str]  — ordered port codes
        eta_hours        : float      — total transit time
        total_fuel_tons  : float      — total fuel consumed
        total_distance_nm: float      — total route distance
        avg_speed_kts    : float      — speed used on all legs
        feasible         : bool       — True if constraint is satisfied
        mode             : str        — the mode used
        legs             : list[dict] — per-leg breakdown
    """
    ship = dict(ship_class)  # accept both dict and pd.Series

    max_spd   = float(ship['max_speed_kts'])
    cruise    = float(ship['cruise_speed_kts'])
    base_rate = float(ship['fuel_burn_rate'])
    capacity  = float(ship['fuel_capacity_tons'])

    fuel_budget_tons = fuel_budget_tons if fuel_budget_tons is not None else capacity

    # Validate port codes
    for code, label in [(origin, 'origin'), (dest, 'dest')]:
        if code not in PORTS:
            return _error_result(mode, f"Unknown port code '{code}' for {label}. "
                                       f"Valid codes: {list(PORTS.keys())}")

    G = build_graph()

    # ------------------------------------------------------------------
    # Assign edge weights according to the chosen objective
    # ------------------------------------------------------------------
    if mode == 'min_fuel':
        # Sail every leg at cruise speed — minimises fuel rate per nm.
        # Dijkstra will find the fewest-fuel-ton path.
        speed = cruise
        for u, v, data in G.edges(data=True):
            d = data['distance_nm']
            data['weight'] = fuel_at_speed(base_rate, cruise, cruise, d)

    elif mode == 'min_time':
        # Sail every leg at max speed — minimises transit time.
        speed = max_spd
        for u, v, data in G.edges(data=True):
            d = data['distance_nm']
            data['weight'] = transit_time_hours(d, max_spd)

    else:
        return _error_result('unknown', f"mode must be 'min_fuel' or 'min_time', got '{mode}'")

    # ------------------------------------------------------------------
    # Shortest-path search (Dijkstra's algorithm via NetworkX)
    # ------------------------------------------------------------------
    try:
        path = nx.dijkstra_path(G, origin, dest, weight='weight')
    except nx.NetworkXNoPath:
        return _error_result(mode, f"No path found between {origin} and {dest}")
    except nx.NodeNotFound as exc:
        return _error_result(mode, str(exc))

    # ------------------------------------------------------------------
    # Compute leg-by-leg metrics along the chosen path
    # ------------------------------------------------------------------
    total_nm   = 0.0
    total_fuel = 0.0
    total_time = 0.0
    legs: list[dict] = []

    for i in range(len(path) - 1):
        src_code = path[i]
        dst_code = path[i + 1]
        leg_nm   = G[src_code][dst_code]['distance_nm']

        leg_fuel = fuel_at_speed(base_rate, cruise, speed, leg_nm)
        leg_time = transit_time_hours(leg_nm, speed)

        total_nm   += leg_nm
        total_fuel += leg_fuel
        total_time += leg_time

        legs.append({
            'from':       src_code,
            'to':         dst_code,
            'distance_nm': leg_nm,
            'fuel_tons':  round(leg_fuel, 1),
            'time_hrs':   round(leg_time, 1),
        })

    # ------------------------------------------------------------------
    # Feasibility check against the relevant constraint
    # ------------------------------------------------------------------
    if mode == 'min_fuel' and time_deadline_hrs is not None:
        feasible = total_time <= time_deadline_hrs
    elif mode == 'min_time':
        feasible = total_fuel <= fuel_budget_tons
    else:
        feasible = True  # min_fuel with no deadline is always feasible

    return {
        'route':              path,
        'eta_hours':          round(total_time, 1),
        'total_fuel_tons':    round(total_fuel, 1),
        'total_distance_nm':  round(total_nm, 1),
        'avg_speed_kts':      speed,
        'feasible':           feasible,
        'mode':               mode,
        'legs':               legs,
    }


# =============================================================================
# ALTERNATE ROUTES EXPLORER
# (Enumerate top-N simple paths; useful for building the map's "alternate
#  routes" layer or doing a fuel/time Pareto sweep.)
# =============================================================================

def find_alternate_routes(
    origin: str,
    dest: str,
    ship_class: dict,
    top_n: int = 3,
) -> list[dict]:
    """
    Return up to `top_n` simple paths sorted by total fuel (at cruise speed).

    Each entry is the same dict structure as find_optimal_route() returns,
    so you can feed them directly into the chart builders.
    """
    G = build_graph()
    ship = dict(ship_class)
    base_rate = float(ship['fuel_burn_rate'])
    cruise    = float(ship['cruise_speed_kts'])

    results = []
    try:
        for path in nx.shortest_simple_paths(G, origin, dest, weight=None):
            total_nm   = sum(G[path[i]][path[i+1]]['distance_nm']
                             for i in range(len(path) - 1))
            total_fuel = fuel_at_speed(base_rate, cruise, cruise, total_nm)
            total_time = transit_time_hours(total_nm, cruise)
            results.append({
                'route':              path,
                'eta_hours':          round(total_time, 1),
                'total_fuel_tons':    round(total_fuel, 1),
                'total_distance_nm':  round(total_nm, 1),
                'avg_speed_kts':      cruise,
                'feasible':           True,
                'mode':               'enum',
                'legs':               [],
            })
            if len(results) >= top_n:
                break
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        pass

    return results


# =============================================================================
# INTERNAL HELPERS
# =============================================================================

def _error_result(mode: str, message: str) -> dict:
    return {
        'route': [], 'eta_hours': None, 'total_fuel_tons': None,
        'total_distance_nm': None, 'avg_speed_kts': None,
        'feasible': False, 'mode': mode, 'legs': [], 'error': message,
    }
