"""
data_model.py — Fleet Transit Planning: Ports, Route Network, Ship Classes
===========================================================================
Swap in real operational data by editing the PORTS dict, ROUTE_EDGES list,
and SHIP_CLASSES DataFrame below.  Everything else in the project reads from
these three objects.
"""

import pandas as pd

# =============================================================================
# PORTS
# Keys are 3-letter codes used as node IDs throughout the project.
# lat/lon are decimal degrees (negative = West/South).
# =============================================================================
PORTS: dict[str, dict] = {
    'SAN': {'name': 'San Diego',   'lat':  32.7157,  'lon': -117.1611, 'code': 'SAN'},
    'HNL': {'name': 'Pearl Harbor','lat':  21.3507,  'lon': -157.9507, 'code': 'HNL'},
    'YOK': {'name': 'Yokosuka',    'lat':  35.2833,  'lon':  139.6667, 'code': 'YOK'},
    'GUM': {'name': 'Guam',        'lat':  13.5844,  'lon':  144.9037, 'code': 'GUM'},
    'APH': {'name': 'Apra Harbor', 'lat':  13.4500,  'lon':  144.6500, 'code': 'APH'},
    'NFK': {'name': 'Norfolk',     'lat':  36.9460,  'lon':  -76.3244, 'code': 'NFK'},
    'ROT': {'name': 'Rota Spain',  'lat':  36.6167,  'lon':   -6.3500, 'code': 'ROT'},
}

# =============================================================================
# ROUTE NETWORK
# Each tuple: (origin_code, dest_code, nautical_miles).
# Edges are treated as undirected — the optimizer adds both directions.
# Distances are approximate great-circle nautical miles; refine with NIMA
# tables or a haversine calculation for production use.
# =============================================================================
ROUTE_EDGES: list[tuple[str, str, float]] = [
    ('SAN', 'HNL', 2228),   # San Diego → Pearl Harbor
    ('HNL', 'GUM', 3295),   # Pearl Harbor → Guam (via Wake Island corridor)
    ('HNL', 'YOK', 3340),   # Pearl Harbor → Yokosuka (direct trans-Pacific)
    ('GUM', 'YOK', 1335),   # Guam → Yokosuka
    ('GUM', 'APH',    5),   # Guam island transit to Apra Harbor naval station
    ('APH', 'YOK', 1350),   # Apra Harbor → Yokosuka
    ('SAN', 'NFK', 5400),   # San Diego → Norfolk (via Panama Canal)
    ('NFK', 'ROT', 3700),   # Norfolk → Rota, Spain (NAVSTA Rota)
    ('ROT', 'YOK', 11200),  # Rota → Yokosuka (via Suez Canal / Indian Ocean)
]

# =============================================================================
# SHIP CLASSES
# fuel_burn_rate: tons of fuel per nautical mile at cruise_speed_kts.
# Actual consumption is speed-dependent — see optimizer.py for the model.
#
# To add a new class, append a dict with the same keys and re-run main.py.
# =============================================================================
SHIP_CLASSES: pd.DataFrame = pd.DataFrame([
    {
        'name':                'DDG-51 Burke',
        'max_speed_kts':       30,
        'cruise_speed_kts':    15,
        'fuel_burn_rate':      0.17,   # tons / nm at cruise
        'fuel_capacity_tons':  750,
    },
    {
        'name':                'LHD-1 Wasp',
        'max_speed_kts':       22,
        'cruise_speed_kts':    15,
        'fuel_burn_rate':      0.35,
        'fuel_capacity_tons':  1800,
    },
    {
        'name':                'T-AO Oiler',
        'max_speed_kts':       20,
        'cruise_speed_kts':    15,
        'fuel_burn_rate':      0.28,
        'fuel_capacity_tons':  3000,
    },
    {
        'name':                'CG-47 Cruiser',
        'max_speed_kts':       32,
        'cruise_speed_kts':    15,
        'fuel_burn_rate':      0.22,
        'fuel_capacity_tons':  1300,
    },
    {
        'name':                'FFG-62 Frigate',
        'max_speed_kts':       28,
        'cruise_speed_kts':    15,
        'fuel_burn_rate':      0.15,
        'fuel_capacity_tons':  600,
    },
])


# =============================================================================
# CONVENIENCE HELPERS
# =============================================================================

def get_ship(name: str) -> dict:
    """Return the ship-class row for `name` as a plain dict."""
    row = SHIP_CLASSES[SHIP_CLASSES['name'] == name]
    if row.empty:
        raise KeyError(f"Ship class '{name}' not found. "
                       f"Available: {SHIP_CLASSES['name'].tolist()}")
    return row.iloc[0].to_dict()


def ports_dataframe() -> pd.DataFrame:
    """Return PORTS as a tidy DataFrame."""
    return pd.DataFrame(PORTS.values())
