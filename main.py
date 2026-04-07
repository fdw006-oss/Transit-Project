"""
main.py — Fleet Transit Planning: Entry Point
==============================================
Run this script to:
  1. Select a scenario (origin, destination, ship class, mode)
  2. Solve the route-optimization problem
  3. Render all Altair charts and export fleet_transit_template.html

Swap the SCENARIO variables below to change the analysis without touching
any other file.  All data lives in data_model.py; all chart logic in charts.py.
"""

from data_model import PORTS, ROUTE_EDGES, SHIP_CLASSES, get_ship
from optimizer  import find_optimal_route, find_alternate_routes
from charts     import build_dashboard

# =============================================================================
# SCENARIO CONFIGURATION
# Edit these five variables to change the analysis.
# =============================================================================
ORIGIN          = 'SAN'           # departure port code (see data_model.PORTS)
DEST            = 'YOK'           # destination port code
SHIP_NAME       = 'DDG-51 Burke'  # must match a row in SHIP_CLASSES['name']
MODE            = 'min_fuel'      # 'min_time'  or  'min_fuel'
FUEL_BUDGET_PCT = 0.85            # fraction of full capacity to use as budget (min_time only)
OUTPUT_FILE     = 'fleet_transit_template.html'

# =============================================================================
# 1. LOOK UP SHIP CLASS
# =============================================================================
ship = get_ship(SHIP_NAME)
fuel_budget = ship['fuel_capacity_tons'] * FUEL_BUDGET_PCT

print(f"\n{'='*60}")
print(f"  Fleet Transit Planning — Scenario Setup")
print(f"{'='*60}")
print(f"  Ship    : {ship['name']}")
print(f"  Origin  : {PORTS[ORIGIN]['name']} ({ORIGIN})")
print(f"  Dest    : {PORTS[DEST]['name']} ({DEST})")
print(f"  Mode    : {MODE}")
if MODE == 'min_time':
    print(f"  Budget  : {fuel_budget:.0f} t  ({FUEL_BUDGET_PCT*100:.0f}% of capacity)")
print(f"{'='*60}\n")

# =============================================================================
# 2. SOLVE PRIMARY OPTIMIZATION
# =============================================================================
result = find_optimal_route(
    origin=ORIGIN,
    dest=DEST,
    ship_class=ship,
    mode=MODE,
    fuel_budget_tons=fuel_budget,
)

if 'error' in result:
    print(f"[ERROR] {result['error']}")
    raise SystemExit(1)

# Print leg-by-leg breakdown
print("  Optimal route:")
for leg in result['legs']:
    print(f"    {leg['from']} → {leg['to']:>3}   "
          f"{leg['distance_nm']:>6,.0f} nm   "
          f"{leg['fuel_tons']:>7.1f} t   "
          f"{leg['time_hrs']:>6.1f} hrs")
print(f"{'─'*58}")
print(f"  {'Total':>12}          "
      f"{result['total_distance_nm']:>6,.0f} nm   "
      f"{result['total_fuel_tons']:>7.1f} t   "
      f"{result['eta_hours']:>6.1f} hrs")
print(f"\n  ETA         : {result['eta_hours']:.1f} hrs  "
      f"({result['eta_hours']/24:.1f} days)")
print(f"  Avg speed   : {result['avg_speed_kts']} kts")
print(f"  Feasible    : {result['feasible']}")
if not result['feasible']:
    print("  *** WARNING: route does not satisfy the constraint! ***")
print(f"{'='*60}\n")

# =============================================================================
# 3. FIND AND DISPLAY ALTERNATE ROUTES (informational)
# =============================================================================
alternates = find_alternate_routes(ORIGIN, DEST, ship, top_n=3)
if alternates:
    print("  Top alternate routes (cruise speed):")
    for i, alt_r in enumerate(alternates):
        tag = ' ← optimal' if alt_r['route'] == result['route'] else ''
        print(f"  [{i+1}] {' → '.join(alt_r['route']):<35} "
              f"{alt_r['total_distance_nm']:>6,.0f} nm   "
              f"{alt_r['total_fuel_tons']:>7.1f} t{tag}")
    print()

# =============================================================================
# 4. BUILD AND EXPORT DASHBOARD
# =============================================================================
print(f"  Building dashboard → {OUTPUT_FILE} ...")

dashboard = build_dashboard(
    optimal_route_codes=result['route'],
    ship_class=ship,
    base_result=result,
    route_distance_nm=result['total_distance_nm'],
    fuel_budget_tons=fuel_budget,
)

dashboard.save(OUTPUT_FILE)
print(f"  Done.  Open {OUTPUT_FILE} in a browser to view the dashboard.\n")

# =============================================================================
# 5. QUICK DATA SUMMARY (for team review / CI sanity check)
# =============================================================================
print("  Ship classes available:")
print(SHIP_CLASSES[['name', 'max_speed_kts', 'fuel_burn_rate', 'fuel_capacity_tons']]
      .to_string(index=False))
print()
print("  Port network:")
print(f"  {'Code':<5} {'Name':<15} {'Lat':>8} {'Lon':>10}")
for code, p in PORTS.items():
    print(f"  {code:<5} {p['name']:<15} {p['lat']:>8.4f} {p['lon']:>10.4f}")
print()
