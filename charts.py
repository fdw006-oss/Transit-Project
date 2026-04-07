"""
charts.py — Altair Chart Builders for Fleet Transit Planning
=============================================================
Three views are provided:

  1. build_route_map()         — world map with port points and route edges
  2. build_fuel_speed_curve()  — fuel burned vs transit speed for a fixed distance
  3. build_sensitivity_chart() — fuel sensitivity to burn-rate assumption

All chart functions return standalone alt.Chart / alt.LayerChart objects so
they can be used individually or composed via build_dashboard().

Geographic note
---------------
Pacific routes that cross the antimeridian (180° longitude) are rendered as
straight projected lines here.  For great-circle rendering, replace the
longitude/latitude channel approach with mark_geoshape() + GeoJSON
LineString features.  The code comments indicate where to make that swap.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import altair as alt
from vega_datasets import data as vega_data

from data_model import PORTS, ROUTE_EDGES
from optimizer import fuel_at_speed, transit_time_hours, SPEED_EXP

# Embed data inline so the output HTML is fully self-contained.
alt.data_transformers.enable('default')

# ---------------------------------------------------------------------------
# Shared colour constants — edit here to restyle the whole dashboard
# ---------------------------------------------------------------------------
COLOR_OPTIMAL   = '#FFB700'   # gold   — optimal route
COLOR_ALTERNATE = '#4477AA'   # blue   — non-optimal edges
COLOR_LAND      = '#dce9f5'   # light blue-grey land fill
COLOR_OCEAN     = '#eef4fb'   # pale blue ocean / chart background
COLOR_PORT      = '#1a1a2e'   # dark navy port dots & labels
COLOR_CURVE     = '#2166ac'   # blue fuel-speed curve
COLOR_CRUISE    = '#5aae61'   # green cruise-speed marker
COLOR_BUDGET    = '#d6604d'   # red budget constraint line


# =============================================================================
# SHARED DATA HELPERS
# =============================================================================

def _ports_df() -> pd.DataFrame:
    """Flat DataFrame of all port attributes."""
    return pd.DataFrame(PORTS.values())


def _route_lines_df(optimal_route_codes: list[str] | None = None) -> pd.DataFrame:
    """
    Build the DataFrame used to draw route-edge lines on the map.

    Each ROUTE_EDGES entry becomes two rows (one per endpoint) sharing the
    same `route_id` string.  Altair's mark_line groups by `detail='route_id'`
    and draws a segment connecting those two points.

    The `is_optimal` boolean flag is set True for every edge that lies on
    `optimal_route_codes`, enabling conditional colour / dash styling.

    Parameters
    ----------
    optimal_route_codes : list of port codes in path order, e.g. ['SAN','HNL','YOK']
    """
    # Build a set of optimal-route edges (both directions) for O(1) lookup
    optimal_edges: set[tuple[str, str]] = set()
    if optimal_route_codes:
        for i in range(len(optimal_route_codes) - 1):
            a, b = optimal_route_codes[i], optimal_route_codes[i + 1]
            optimal_edges.add((a, b))
            optimal_edges.add((b, a))

    rows: list[dict] = []
    for src, dst, dist in ROUTE_EDGES:
        is_opt = (src, dst) in optimal_edges
        label  = f'{src}–{dst}'
        for code, order in [(src, 0), (dst, 1)]:
            rows.append({
                'route_id':    label,
                'lon':         PORTS[code]['lon'],
                'lat':         PORTS[code]['lat'],
                'order':       order,
                'is_optimal':  is_opt,
                'distance_nm': dist,
            })
    return pd.DataFrame(rows)


# =============================================================================
# CHART 1 — Route Map
# =============================================================================

def build_route_map(
    optimal_route_codes: list[str] | None = None,
    width: int = 720,
    height: int = 400,
) -> alt.LayerChart:
    """
    Render a world map with port locations overlaid on the route network.

    Optimal route edges are drawn as solid gold lines; all other edges are
    dashed blue.  Port dots and 3-letter code labels are always shown.

    Parameters
    ----------
    optimal_route_codes : list of str, optional
        Port codes in order, e.g. ['SAN', 'HNL', 'GUM', 'YOK'].
        If None, all edges are rendered as alternate (dashed blue).
    width, height : int
        Chart pixel dimensions.

    Returns
    -------
    alt.LayerChart  (world + lines + points + labels)
    """
    projection = {'type': 'naturalEarth1'}

    # ------------------------------------------------------------------
    # Layer 0: World basemap from vega-datasets (Natural Earth 110m)
    # The .url attribute returns a CDN URL; swap in a local path for
    # air-gapped environments.
    # ------------------------------------------------------------------
    world_topo = vega_data.world_110m.url
    world = (
        alt.Chart(alt.topo_feature(world_topo, 'countries'))
        .mark_geoshape(fill=COLOR_LAND, stroke='white', strokeWidth=0.4)
        .project(**projection)
        .properties(width=width, height=height)
    )

    # ------------------------------------------------------------------
    # Layer 1: Route-edge lines
    # To draw great-circle arcs instead of projected straight lines,
    # replace this layer with mark_geoshape() using GeoJSON LineStrings.
    # ------------------------------------------------------------------
    lines_df = _route_lines_df(optimal_route_codes)

    route_lines = (
        alt.Chart(lines_df)
        .mark_line(strokeWidth=2.2, opacity=0.9)
        .encode(
            longitude='lon:Q',
            latitude='lat:Q',
            # Group by route_id so each edge is an independent line segment
            detail='route_id:N',
            color=alt.condition(
                'datum.is_optimal',
                alt.value(COLOR_OPTIMAL),    # solid gold — optimal path
                alt.value(COLOR_ALTERNATE),  # dashed blue — alternate network
            ),
            strokeDash=alt.condition(
                'datum.is_optimal',
                alt.value([1, 0]),   # solid
                alt.value([6, 4]),   # dashed
            ),
            tooltip=[
                alt.Tooltip('route_id:N',    title='Leg'),
                alt.Tooltip('distance_nm:Q', title='Distance (nm)', format=','),
            ],
        )
        .project(**projection)
        .properties(width=width, height=height)
    )

    # ------------------------------------------------------------------
    # Layer 2: Port dots
    # ------------------------------------------------------------------
    ports_df = _ports_df()
    port_points = (
        alt.Chart(ports_df)
        .mark_circle(size=100, color=COLOR_PORT, opacity=0.95)
        .encode(
            longitude='lon:Q',
            latitude='lat:Q',
            tooltip=[
                alt.Tooltip('name:N', title='Port'),
                alt.Tooltip('code:N', title='Code'),
            ],
        )
        .project(**projection)
        .properties(width=width, height=height)
    )

    # ------------------------------------------------------------------
    # Layer 3: Port code labels (offset above dot)
    # ------------------------------------------------------------------
    port_labels = (
        alt.Chart(ports_df)
        .mark_text(dy=-12, fontSize=10, fontWeight='bold', color=COLOR_PORT)
        .encode(
            longitude='lon:Q',
            latitude='lat:Q',
            text='code:N',
        )
        .project(**projection)
        .properties(width=width, height=height)
    )

    subtitle = (
        'Gold solid = selected optimal route   ·   Blue dashed = alternate network edges'
    )
    return (
        alt.layer(world, route_lines, port_points, port_labels)
        .properties(
            title=alt.TitleParams(
                'Fleet Transit Route Network',
                subtitle=subtitle,
                fontSize=16,
                subtitleFontSize=11,
                subtitleColor='#666',
            )
        )
    )


# =============================================================================
# CHART 2 — Fuel vs Speed Tradeoff Curve
# =============================================================================

def build_fuel_speed_curve(
    ship_class: dict,
    distance_nm: float,
    fuel_budget_tons: float | None = None,
    n_points: int = 120,
) -> alt.LayerChart:
    """
    Plot total fuel burned vs transit speed for a fixed route distance.

    Uses the Admiralty power law:  burn_rate(v) = base_rate × (v/cruise)^2.8

    The chart shows:
    - Fuel-vs-speed curve (blue)
    - Vertical dashed line at cruise speed (green) — the design operating point
    - Horizontal dashed line at the fuel budget (red) — the binding constraint

    Where the curve intersects the red budget line is the *maximum speed
    consistent with the fuel budget*.  Points to the right of that intersection
    are infeasible.

    Parameters
    ----------
    ship_class : dict       — row from SHIP_CLASSES
    distance_nm : float     — total route distance to evaluate
    fuel_budget_tons : float, optional — overrides ship fuel capacity
    n_points : int          — number of speed samples for the curve

    Returns
    -------
    alt.LayerChart
    """
    ship     = dict(ship_class)
    v_min    = max(5.0, ship['max_speed_kts'] * 0.20)  # floor at 20 % of max
    v_max    = ship['max_speed_kts']
    cruise   = ship['cruise_speed_kts']
    base     = ship['fuel_burn_rate']
    capacity = ship['fuel_capacity_tons']
    budget   = fuel_budget_tons if fuel_budget_tons is not None else capacity

    # Build the curve data
    speeds = np.linspace(v_min, v_max, n_points)
    fuels  = [fuel_at_speed(base, cruise, v, distance_nm) for v in speeds]
    times  = [transit_time_hours(distance_nm, v) for v in speeds]

    curve_df = pd.DataFrame({
        'speed_kts':   speeds,
        'fuel_tons':   fuels,
        'transit_hrs': times,
    })

    # --- Main curve ---
    main_curve = (
        alt.Chart(curve_df)
        .mark_line(color=COLOR_CURVE, strokeWidth=2.5)
        .encode(
            x=alt.X('speed_kts:Q',
                     scale=alt.Scale(domain=[v_min, v_max]),
                     title='Speed (knots)'),
            y=alt.Y('fuel_tons:Q',
                     title='Total Fuel Burned (tons)'),
            tooltip=[
                alt.Tooltip('speed_kts:Q',   title='Speed (kts)',    format='.1f'),
                alt.Tooltip('fuel_tons:Q',   title='Fuel (tons)',    format='.1f'),
                alt.Tooltip('transit_hrs:Q', title='Transit (hrs)',  format='.1f'),
            ],
        )
    )

    # Shaded "feasible" region — fill the area under the budget line
    feasible_area = (
        alt.Chart(curve_df[curve_df['fuel_tons'] <= budget])
        .mark_area(color=COLOR_CURVE, opacity=0.08)
        .encode(
            x='speed_kts:Q',
            y='fuel_tons:Q',
        )
    )

    # --- Cruise speed vertical rule ---
    cruise_df = pd.DataFrame({'cruise': [cruise], 'label': ['Cruise speed']})
    cruise_rule = (
        alt.Chart(cruise_df)
        .mark_rule(color=COLOR_CRUISE, strokeDash=[5, 3], strokeWidth=1.8)
        .encode(x=alt.X('cruise:Q'))
    )
    cruise_label = (
        alt.Chart(cruise_df)
        .mark_text(angle=270, dy=-52, dx=4, color=COLOR_CRUISE,
                   fontSize=10, fontWeight='bold')
        .encode(x='cruise:Q', text='label:N')
    )

    # --- Fuel budget horizontal rule ---
    budget_df = pd.DataFrame({'budget': [budget],
                              'label':  [f'Fuel budget  {budget:,.0f} t']})
    budget_rule = (
        alt.Chart(budget_df)
        .mark_rule(color=COLOR_BUDGET, strokeDash=[8, 4], strokeWidth=2)
        .encode(y=alt.Y('budget:Q'))
    )
    budget_label = (
        alt.Chart(budget_df)
        .mark_text(align='left', dx=6, dy=-7, color=COLOR_BUDGET,
                   fontSize=10, fontWeight='bold')
        .encode(y='budget:Q', text='label:N')
    )

    return (
        alt.layer(
            feasible_area, main_curve,
            cruise_rule, cruise_label,
            budget_rule, budget_label,
        )
        .properties(
            width=380, height=280,
            title=alt.TitleParams(
                f'Fuel vs Speed — {ship["name"]}',
                subtitle=(
                    f'Fixed distance: {distance_nm:,.0f} nm   |   '
                    f'Fuel capacity: {capacity:,.0f} t   |   '
                    f'Blue shaded = feasible region'
                ),
                fontSize=14,
                subtitleFontSize=10,
                subtitleColor='#666',
            ),
        )
    )


# =============================================================================
# CHART 3 — Burn-Rate Sensitivity Analysis
# =============================================================================

def build_sensitivity_chart(
    base_result: dict,
    ship_class: dict,
    variation_pct: float = 0.20,
    n_steps: int = 5,
) -> alt.LayerChart:
    """
    Bar chart: how does total fuel change as the burn-rate assumption varies?

    Answers: "If our burn-rate estimate is off by ±20 %, how wrong are our
    fuel forecasts?"  The baseline bar (0 % change) is centred; bars to the
    right of 0 % represent higher-than-expected burn rates.

    NOTE: Transit time is NOT sensitive to burn-rate (time = distance / speed),
    so only fuel is plotted here.  To see time sensitivity, vary cruise speed
    instead — the `find_optimal_route` function accepts that directly.

    Parameters
    ----------
    base_result : dict
        Output of find_optimal_route() — needs 'avg_speed_kts',
        'total_distance_nm', 'total_fuel_tons', 'route', 'eta_hours'.
    ship_class : dict
        The ship class used to produce base_result.
    variation_pct : float
        Fractional range, e.g. 0.20 → sweep −20 % to +20 %.
    n_steps : int
        Number of increments on each side of 0 (total bars = 2n+1).

    Returns
    -------
    alt.LayerChart  (bars + baseline rule + annotation)
    """
    ship       = dict(ship_class)
    cruise     = ship['cruise_speed_kts']
    speed      = base_result['avg_speed_kts']
    total_nm   = base_result['total_distance_nm']
    base_fuel  = base_result['total_fuel_tons']
    capacity   = ship['fuel_capacity_tons']

    # Build the sweep: n_steps increments on each side, plus the base (delta=0)
    deltas = np.linspace(-variation_pct, variation_pct, 2 * n_steps + 1)
    rows: list[dict] = []
    for delta in deltas:
        adj_rate    = ship['fuel_burn_rate'] * (1 + delta)
        fuel        = fuel_at_speed(adj_rate, cruise, speed, total_nm)
        pct_change  = (fuel - base_fuel) / base_fuel * 100 if base_fuel else 0
        rows.append({
            'burn_rate_delta_pct': round(delta * 100, 1),
            'scenario':            f'{delta*100:+.0f}%',
            'total_fuel_tons':     round(fuel, 1),
            'fuel_pct_of_cap':     round(fuel / capacity * 100, 1),
            'pct_fuel_change':     round(pct_change, 1),
        })
    sens_df = pd.DataFrame(rows)

    # --- Bars coloured by direction of change (blue=lower, red=higher) ---
    bars = (
        alt.Chart(sens_df)
        .mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2)
        .encode(
            x=alt.X(
                'scenario:N',
                sort=alt.EncodingSortField(
                    field='burn_rate_delta_pct', order='ascending'
                ),
                title='Burn-Rate Assumption Change',
                axis=alt.Axis(labelAngle=0),
            ),
            y=alt.Y(
                'total_fuel_tons:Q',
                title='Total Fuel Consumed (tons)',
                scale=alt.Scale(zero=False),
            ),
            color=alt.Color(
                'burn_rate_delta_pct:Q',
                scale=alt.Scale(
                    domain=[-variation_pct * 100, 0, variation_pct * 100],
                    range=[COLOR_ALTERNATE, '#aaaaaa', COLOR_BUDGET],
                ),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip('scenario:N',          title='Scenario'),
                alt.Tooltip('total_fuel_tons:Q',   title='Fuel (tons)',      format='.1f'),
                alt.Tooltip('fuel_pct_of_cap:Q',   title='% of capacity',   format='.1f'),
                alt.Tooltip('pct_fuel_change:Q',   title='Δ vs base (%)',   format='.1f'),
            ],
        )
    )

    # --- Horizontal rule at the baseline fuel value ---
    baseline_rule = (
        alt.Chart(pd.DataFrame({'base': [base_fuel]}))
        .mark_rule(color='black', strokeDash=[4, 3], strokeWidth=1.5, opacity=0.6)
        .encode(y='base:Q')
    )

    # --- Fuel capacity ceiling rule ---
    capacity_rule = (
        alt.Chart(pd.DataFrame({'cap': [capacity]}))
        .mark_rule(color=COLOR_BUDGET, strokeDash=[2, 2], strokeWidth=1.2, opacity=0.5)
        .encode(y='cap:Q')
    )
    capacity_label = (
        alt.Chart(pd.DataFrame({'cap': [capacity], 'label': ['Fuel capacity']}))
        .mark_text(align='right', dx=-4, dy=-6, color=COLOR_BUDGET,
                   fontSize=9, opacity=0.8)
        .encode(
            y='cap:Q',
            x=alt.value(380),   # pin to right edge
            text='label:N',
        )
    )

    route_str = ' → '.join(base_result.get('route', []))
    return (
        alt.layer(bars, baseline_rule, capacity_rule, capacity_label)
        .properties(
            width=380, height=280,
            title=alt.TitleParams(
                f'Burn-Rate Sensitivity — {ship["name"]}',
                subtitle=(
                    f'Route: {route_str}   |   '
                    f'Base fuel: {base_fuel:,.0f} t   |   '
                    f'Transit: {base_result["eta_hours"]:.0f} hrs   |   '
                    f'Dashed = baseline / capacity'
                ),
                fontSize=14,
                subtitleFontSize=10,
                subtitleColor='#666',
            ),
        )
    )


# =============================================================================
# COMBINED DASHBOARD
# =============================================================================

def build_dashboard(
    optimal_route_codes: list[str],
    ship_class: dict,
    base_result: dict,
    route_distance_nm: float,
    fuel_budget_tons: float | None = None,
) -> alt.VConcatChart:
    """
    Compose all three chart views into a single vertically-stacked dashboard.

    Layout
    ------
    Row 1: Route map (full width)
    Row 2: Fuel-Speed curve (left) | Sensitivity bar chart (right)

    Parameters
    ----------
    optimal_route_codes : list[str]   e.g. ['SAN', 'HNL', 'GUM', 'YOK']
    ship_class : dict                 row from SHIP_CLASSES
    base_result : dict                output of find_optimal_route()
    route_distance_nm : float         total nm of the optimal route
    fuel_budget_tons : float, optional overrides ship fuel capacity in curve

    Returns
    -------
    alt.VConcatChart — ready for .save('output.html')
    """
    ship = dict(ship_class)

    map_chart   = build_route_map(optimal_route_codes)
    speed_chart = build_fuel_speed_curve(
        ship_class=ship,
        distance_nm=route_distance_nm,
        fuel_budget_tons=fuel_budget_tons or ship['fuel_capacity_tons'],
    )
    sens_chart = build_sensitivity_chart(
        base_result=base_result,
        ship_class=ship,
    )

    bottom_row = (
        alt.hconcat(speed_chart, sens_chart)
        .resolve_scale(color='independent', y='independent')
    )

    dashboard = (
        alt.vconcat(map_chart, bottom_row)
        .resolve_scale(color='independent')
        .properties(
            background='#f8fafc',
            title=alt.TitleParams(
                'Fleet Transit Planning Dashboard',
                subtitle=(
                    f'Ship: {ship["name"]}   |   '
                    f'Mode: {base_result["mode"]}   |   '
                    f'Route: {" → ".join(optimal_route_codes)}   |   '
                    f'ETA: {base_result["eta_hours"]:.0f} hrs  '
                    f'({base_result["eta_hours"]/24:.1f} days)'
                ),
                fontSize=20,
                subtitleFontSize=12,
                anchor='middle',
                subtitleColor='#444',
            )
        )
        .configure_view(strokeWidth=0)
        .configure_axis(
            labelFont='sans-serif',
            titleFont='sans-serif',
            gridColor='#e0e0e0',
        )
        .configure_title(font='sans-serif')
    )
    return dashboard
