"""Comparison engine for GTFS feeds."""
import json
import math
from typing import Dict, List, Tuple, Optional

from ..models.database import get_db
from ..models.gtfs_models import (
    Route, Stop, RouteComparison, StopComparison, ComparisonSummary
)


# Distance threshold for considering a stop as "relocated" (in meters)
RELOCATION_THRESHOLD = 50


def haversine_distance(lat1, lon1, lat2, lon2):
    """Calculate the distance between two points in meters using the Haversine formula."""
    R = 6371000  # Earth's radius in meters

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = math.sin(delta_phi / 2) ** 2 + \
        math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return R * c


def get_comparison_summary() -> ComparisonSummary:
    """Get overall comparison summary statistics."""
    summary = ComparisonSummary()

    with get_db() as conn:
        cursor = conn.cursor()

        # Get route counts
        cursor.execute('SELECT route_id FROM routes WHERE feed_year = 2024')
        routes_2024 = set(row['route_id'] for row in cursor.fetchall())

        cursor.execute('SELECT route_id FROM routes WHERE feed_year = 2025')
        routes_2025 = set(row['route_id'] for row in cursor.fetchall())

        summary.routes_added = len(routes_2025 - routes_2024)
        summary.routes_removed = len(routes_2024 - routes_2025)

        # Get stop counts
        cursor.execute('SELECT stop_id FROM stops WHERE feed_year = 2024')
        stops_2024 = set(row['stop_id'] for row in cursor.fetchall())

        cursor.execute('SELECT stop_id FROM stops WHERE feed_year = 2025')
        stops_2025 = set(row['stop_id'] for row in cursor.fetchall())

        summary.stops_added = len(stops_2025 - stops_2024)
        summary.stops_removed = len(stops_2024 - stops_2025)

        # Count relocated/renamed stops
        common_stops = stops_2024 & stops_2025
        for stop_id in common_stops:
            cursor.execute('''
                SELECT stop_name, stop_lat, stop_lon FROM stops
                WHERE feed_year = 2024 AND stop_id = ?
            ''', (stop_id,))
            s2024 = cursor.fetchone()

            cursor.execute('''
                SELECT stop_name, stop_lat, stop_lon FROM stops
                WHERE feed_year = 2025 AND stop_id = ?
            ''', (stop_id,))
            s2025 = cursor.fetchone()

            if s2024 and s2025:
                if s2024['stop_lat'] and s2024['stop_lon'] and s2025['stop_lat'] and s2025['stop_lon']:
                    dist = haversine_distance(
                        s2024['stop_lat'], s2024['stop_lon'],
                        s2025['stop_lat'], s2025['stop_lon']
                    )
                    if dist > RELOCATION_THRESHOLD:
                        summary.stops_relocated += 1

                if s2024['stop_name'] != s2025['stop_name']:
                    summary.stops_renamed += 1

        # Get trip counts
        cursor.execute('SELECT COUNT(*) as count FROM trips WHERE feed_year = 2024')
        summary.total_trips_2024 = cursor.fetchone()['count']

        cursor.execute('SELECT COUNT(*) as count FROM trips WHERE feed_year = 2025')
        summary.total_trips_2025 = cursor.fetchone()['count']

        # Count modified routes (name changes or significant trip count changes)
        common_routes = routes_2024 & routes_2025
        for route_id in common_routes:
            cursor.execute('''
                SELECT route_short_name, route_long_name FROM routes
                WHERE feed_year = 2024 AND route_id = ?
            ''', (route_id,))
            r2024 = cursor.fetchone()

            cursor.execute('''
                SELECT route_short_name, route_long_name FROM routes
                WHERE feed_year = 2025 AND route_id = ?
            ''', (route_id,))
            r2025 = cursor.fetchone()

            # Check for name changes
            if r2024 and r2025:
                if (r2024['route_short_name'] != r2025['route_short_name'] or
                    r2024['route_long_name'] != r2025['route_long_name']):
                    summary.routes_modified += 1
                    continue

            # Check for trip count changes > 10%
            cursor.execute('''
                SELECT COUNT(*) as count FROM trips WHERE feed_year = 2024 AND route_id = ?
            ''', (route_id,))
            trips_2024 = cursor.fetchone()['count']

            cursor.execute('''
                SELECT COUNT(*) as count FROM trips WHERE feed_year = 2025 AND route_id = ?
            ''', (route_id,))
            trips_2025 = cursor.fetchone()['count']

            if trips_2024 > 0:
                change_pct = abs(trips_2025 - trips_2024) / trips_2024 * 100
                if change_pct > 10:
                    summary.routes_modified += 1

        summary.routes_unchanged = len(common_routes) - summary.routes_modified

    return summary


def get_routes_comparison() -> List[RouteComparison]:
    """Get detailed comparison of all routes."""
    comparisons = []

    with get_db() as conn:
        cursor = conn.cursor()

        # Get all route IDs
        cursor.execute('SELECT DISTINCT route_id FROM routes WHERE feed_year = 2024')
        routes_2024 = {row['route_id'] for row in cursor.fetchall()}

        cursor.execute('SELECT DISTINCT route_id FROM routes WHERE feed_year = 2025')
        routes_2025 = {row['route_id'] for row in cursor.fetchall()}

        all_routes = routes_2024 | routes_2025

        for route_id in sorted(all_routes):
            comparison = _compare_route(cursor, route_id, routes_2024, routes_2025)
            comparisons.append(comparison)

    return comparisons


def _compare_route(cursor, route_id, routes_2024, routes_2025) -> RouteComparison:
    """Compare a single route between feeds."""
    route_2024 = None
    route_2025 = None
    trips_2024 = 0
    trips_2025 = 0

    if route_id in routes_2024:
        cursor.execute('''
            SELECT * FROM routes WHERE feed_year = 2024 AND route_id = ?
        ''', (route_id,))
        row = cursor.fetchone()
        if row:
            route_2024 = Route(
                route_id=row['route_id'],
                feed_year=2024,
                route_short_name=row['route_short_name'],
                route_long_name=row['route_long_name'],
                route_desc=row['route_desc'],
                route_type=row['route_type'],
                route_color=row['route_color']
            )

        cursor.execute('''
            SELECT COUNT(*) as count FROM trips WHERE feed_year = 2024 AND route_id = ?
        ''', (route_id,))
        trips_2024 = cursor.fetchone()['count']

    if route_id in routes_2025:
        cursor.execute('''
            SELECT * FROM routes WHERE feed_year = 2025 AND route_id = ?
        ''', (route_id,))
        row = cursor.fetchone()
        if row:
            route_2025 = Route(
                route_id=row['route_id'],
                feed_year=2025,
                route_short_name=row['route_short_name'],
                route_long_name=row['route_long_name'],
                route_desc=row['route_desc'],
                route_type=row['route_type'],
                route_color=row['route_color']
            )

        cursor.execute('''
            SELECT COUNT(*) as count FROM trips WHERE feed_year = 2025 AND route_id = ?
        ''', (route_id,))
        trips_2025 = cursor.fetchone()['count']

    # Determine status
    if route_id not in routes_2024:
        status = 'added'
    elif route_id not in routes_2025:
        status = 'removed'
    else:
        status = 'unchanged'
        # Check for modifications
        name_changed = (route_2024.route_short_name != route_2025.route_short_name or
                       route_2024.route_long_name != route_2025.route_long_name)
        if name_changed:
            status = 'modified'

    # Calculate trip change percentage
    trip_change_pct = 0.0
    if trips_2024 > 0:
        trip_change_pct = ((trips_2025 - trips_2024) / trips_2024) * 100

    # Get stop changes for the route
    stops_added = []
    stops_removed = []

    cursor.execute('''
        SELECT stop_id FROM route_stops WHERE feed_year = 2024 AND route_id = ?
    ''', (route_id,))
    stops_2024 = set(row['stop_id'] for row in cursor.fetchall())

    cursor.execute('''
        SELECT stop_id FROM route_stops WHERE feed_year = 2025 AND route_id = ?
    ''', (route_id,))
    stops_2025 = set(row['stop_id'] for row in cursor.fetchall())

    stops_added = list(stops_2025 - stops_2024)
    stops_removed = list(stops_2024 - stops_2025)

    if (stops_added or stops_removed) and status == 'unchanged':
        status = 'modified'

    return RouteComparison(
        route_id=route_id,
        status=status,
        route_2024=route_2024,
        route_2025=route_2025,
        trips_2024=trips_2024,
        trips_2025=trips_2025,
        trip_change_pct=trip_change_pct,
        stops_added=stops_added,
        stops_removed=stops_removed,
        name_changed=route_2024 and route_2025 and (
            route_2024.route_short_name != route_2025.route_short_name or
            route_2024.route_long_name != route_2025.route_long_name
        )
    )


def get_route_detail(route_id: str) -> Optional[Dict]:
    """Get detailed information for a single route."""
    with get_db() as conn:
        cursor = conn.cursor()

        # Check if route exists in either feed
        cursor.execute('SELECT route_id FROM routes WHERE route_id = ?', (route_id,))
        if not cursor.fetchone():
            return None

        result = {
            'route_id': route_id,
            'route_2024': None,
            'route_2025': None,
            'trips_2024': 0,
            'trips_2025': 0,
            'stops_2024': [],
            'stops_2025': [],
            'stops_added': [],
            'stops_removed': [],
            'shapes_2024': [],
            'shapes_2025': []
        }

        # Get route info for both years
        for year in [2024, 2025]:
            cursor.execute('''
                SELECT * FROM routes WHERE feed_year = ? AND route_id = ?
            ''', (year, route_id))
            row = cursor.fetchone()
            if row:
                result[f'route_{year}'] = {
                    'route_id': row['route_id'],
                    'route_short_name': row['route_short_name'],
                    'route_long_name': row['route_long_name'],
                    'route_type': row['route_type'],
                    'route_color': row['route_color']
                }

            # Get trip count
            cursor.execute('''
                SELECT COUNT(*) as count FROM trips WHERE feed_year = ? AND route_id = ?
            ''', (year, route_id))
            result[f'trips_{year}'] = cursor.fetchone()['count']

            # Get stops served by this route with their info
            cursor.execute('''
                SELECT s.stop_id, s.stop_name, s.stop_lat, s.stop_lon
                FROM route_stops rs
                JOIN stops s ON rs.stop_id = s.stop_id AND rs.feed_year = s.feed_year
                WHERE rs.feed_year = ? AND rs.route_id = ?
            ''', (year, route_id))
            stops = [dict(row) for row in cursor.fetchall()]
            result[f'stops_{year}'] = stops

            # Get shapes for this route
            cursor.execute('''
                SELECT DISTINCT sh.shape_id, sh.geojson
                FROM route_shapes rs
                JOIN shapes sh ON rs.shape_id = sh.shape_id AND rs.feed_year = sh.feed_year
                WHERE rs.feed_year = ? AND rs.route_id = ?
            ''', (year, route_id))
            shapes = []
            for row in cursor.fetchall():
                shapes.append({
                    'shape_id': row['shape_id'],
                    'geojson': json.loads(row['geojson'])
                })
            result[f'shapes_{year}'] = shapes

        # Calculate stop changes
        stops_2024_ids = set(s['stop_id'] for s in result['stops_2024'])
        stops_2025_ids = set(s['stop_id'] for s in result['stops_2025'])
        stops_2024_map = {s['stop_id']: s for s in result['stops_2024']}
        stops_2025_map = {s['stop_id']: s for s in result['stops_2025']}

        result['stops_added'] = [s for s in result['stops_2025'] if s['stop_id'] not in stops_2024_ids]
        result['stops_removed'] = [s for s in result['stops_2024'] if s['stop_id'] not in stops_2025_ids]

        # Calculate relocated and renamed stops (stops that exist in both years)
        common_stop_ids = stops_2024_ids & stops_2025_ids
        result['stops_relocated'] = []
        result['stops_renamed'] = []

        for stop_id in common_stop_ids:
            s2024 = stops_2024_map[stop_id]
            s2025 = stops_2025_map[stop_id]

            # Check for relocation
            if (s2024['stop_lat'] and s2024['stop_lon'] and
                s2025['stop_lat'] and s2025['stop_lon']):
                distance = haversine_distance(
                    s2024['stop_lat'], s2024['stop_lon'],
                    s2025['stop_lat'], s2025['stop_lon']
                )
                if distance > RELOCATION_THRESHOLD:
                    result['stops_relocated'].append({
                        **s2025,
                        'old_lat': s2024['stop_lat'],
                        'old_lon': s2024['stop_lon'],
                        'distance_moved': distance
                    })
                    continue  # Don't double-count as renamed

            # Check for rename
            if s2024['stop_name'] != s2025['stop_name']:
                result['stops_renamed'].append({
                    **s2025,
                    'old_name': s2024['stop_name']
                })

        return result


def get_stops_comparison() -> List[StopComparison]:
    """Get comparison of all stops."""
    comparisons = []

    with get_db() as conn:
        cursor = conn.cursor()

        # Get all stops
        cursor.execute('SELECT stop_id, stop_name, stop_lat, stop_lon FROM stops WHERE feed_year = 2024')
        stops_2024 = {row['stop_id']: dict(row) for row in cursor.fetchall()}

        cursor.execute('SELECT stop_id, stop_name, stop_lat, stop_lon FROM stops WHERE feed_year = 2025')
        stops_2025 = {row['stop_id']: dict(row) for row in cursor.fetchall()}

        # Get routes for each stop (from both feeds)
        cursor.execute('''
            SELECT DISTINCT stop_id, route_id FROM route_stops WHERE feed_year = 2024
        ''')
        routes_by_stop_2024 = {}
        for row in cursor.fetchall():
            routes_by_stop_2024.setdefault(row['stop_id'], set()).add(row['route_id'])

        cursor.execute('''
            SELECT DISTINCT stop_id, route_id FROM route_stops WHERE feed_year = 2025
        ''')
        routes_by_stop_2025 = {}
        for row in cursor.fetchall():
            routes_by_stop_2025.setdefault(row['stop_id'], set()).add(row['route_id'])

        all_stop_ids = set(stops_2024.keys()) | set(stops_2025.keys())

        for stop_id in sorted(all_stop_ids):
            s2024 = stops_2024.get(stop_id)
            s2025 = stops_2025.get(stop_id)

            stop_2024 = None
            stop_2025 = None
            status = 'unchanged'
            distance_moved = 0.0

            if s2024:
                stop_2024 = Stop(
                    stop_id=s2024['stop_id'],
                    feed_year=2024,
                    stop_name=s2024['stop_name'],
                    stop_lat=s2024['stop_lat'],
                    stop_lon=s2024['stop_lon']
                )

            if s2025:
                stop_2025 = Stop(
                    stop_id=s2025['stop_id'],
                    feed_year=2025,
                    stop_name=s2025['stop_name'],
                    stop_lat=s2025['stop_lat'],
                    stop_lon=s2025['stop_lon']
                )

            if stop_id not in stops_2024:
                status = 'added'
            elif stop_id not in stops_2025:
                status = 'removed'
            else:
                # Check for relocation
                if (s2024['stop_lat'] and s2024['stop_lon'] and
                    s2025['stop_lat'] and s2025['stop_lon']):
                    distance_moved = haversine_distance(
                        s2024['stop_lat'], s2024['stop_lon'],
                        s2025['stop_lat'], s2025['stop_lon']
                    )
                    if distance_moved > RELOCATION_THRESHOLD:
                        status = 'relocated'

                # Check for rename
                if s2024['stop_name'] != s2025['stop_name']:
                    status = 'renamed' if status == 'unchanged' else status

            # Get routes that serve this stop (union of both feeds)
            routes_2024 = routes_by_stop_2024.get(stop_id, set())
            routes_2025 = routes_by_stop_2025.get(stop_id, set())
            routes = sorted(routes_2024 | routes_2025)

            comparisons.append(StopComparison(
                stop_id=stop_id,
                status=status,
                stop_2024=stop_2024,
                stop_2025=stop_2025,
                distance_moved=distance_moved,
                routes=routes
            ))

    return comparisons


def get_route_shapes_geojson(route_id: str) -> Dict:
    """Get GeoJSON feature collection for a route's shapes."""
    with get_db() as conn:
        cursor = conn.cursor()

        features = []

        for year, color in [(2024, '#3388ff'), (2025, '#33cc33')]:
            cursor.execute('''
                SELECT DISTINCT sh.shape_id, sh.geojson
                FROM route_shapes rs
                JOIN shapes sh ON rs.shape_id = sh.shape_id AND rs.feed_year = sh.feed_year
                WHERE rs.feed_year = ? AND rs.route_id = ?
            ''', (year, route_id))

            for row in cursor.fetchall():
                geojson = json.loads(row['geojson'])
                features.append({
                    'type': 'Feature',
                    'properties': {
                        'shape_id': row['shape_id'],
                        'year': year,
                        'color': color
                    },
                    'geometry': geojson
                })

        return {
            'type': 'FeatureCollection',
            'features': features
        }
