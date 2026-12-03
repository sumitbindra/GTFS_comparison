"""Comparison engine for GTFS feeds.

Every page reads from one Comparison, built once per database file and cached,
so the dashboard cards, routes table, stops map and route pages always agree on
what was added, removed or changed.

Trips are compared on a typical weekday, Saturday and Sunday of each feed, using
calendar.txt and calendar_dates.txt. Raw trips.txt rows are not comparable
between feeds: one feed may run a single weekday service while another repeats
every trip under separate Monday-Tuesday, Wednesday, ... services.
"""
import json
import math
import os
import threading
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from ..models.database import CALENDAR_DAYS, FEED_A, FEED_B, get_db
from ..models.gtfs_models import (
    ALL_TRIPS, DAY_TYPES, ComparisonSummary, Route, RouteComparison, ServiceDay, Stop,
    StopComparison, TripCount
)


# Distance threshold for considering a stop as "relocated" (in meters)
RELOCATION_THRESHOLD = 50

# A route is "modified" when its trips on any compared day change by more than this (%)
TRIP_CHANGE_THRESHOLD = 10

# Calendar days scanned per feed when picking typical days (about ten years)
MAX_CALENDAR_DAYS = 3660

# How many computed comparisons to keep in memory
CACHE_SIZE = 4

TRIP_REASONS = {
    'weekday': 'weekday trips',
    'saturday': 'Saturday trips',
    'sunday': 'Sunday trips',
    ALL_TRIPS: 'trips',
}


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


@dataclass
class Comparison:
    """Everything the pages show for one comparison database."""
    routes: List[RouteComparison]
    stops: List[StopComparison]
    summary: ComparisonSummary
    # Day types shown in trip columns: DAY_TYPES, or (ALL_TRIPS,) without calendar data
    day_types: Tuple[str, ...]
    _routes_by_id: Dict[str, RouteComparison] = field(init=False, repr=False)
    _stops_by_id: Dict[str, StopComparison] = field(init=False, repr=False)

    def __post_init__(self):
        self._routes_by_id = {r.route_id: r for r in self.routes}
        self._stops_by_id = {s.stop_id: s for s in self.stops}

    def route(self, route_id: str) -> Optional[RouteComparison]:
        return self._routes_by_id.get(route_id)

    def stop(self, stop_id: str) -> Optional[StopComparison]:
        return self._stops_by_id.get(stop_id)


_cache: Dict[str, Tuple[Tuple[int, int], Comparison]] = {}
_cache_lock = threading.Lock()


def get_comparison(db_path: str) -> Comparison:
    """Return the comparison for a database file, computed once per version of the file."""
    stat = os.stat(db_path)
    version = (stat.st_mtime_ns, stat.st_size)
    with _cache_lock:
        cached = _cache.get(db_path)
        if cached and cached[0] == version:
            return cached[1]

    comparison = _build_comparison(db_path)

    with _cache_lock:
        _cache.pop(db_path, None)
        _cache[db_path] = (version, comparison)
        while len(_cache) > CACHE_SIZE:
            del _cache[next(iter(_cache))]
    return comparison


def get_comparison_summary(db_path: str) -> ComparisonSummary:
    """Get overall comparison summary statistics."""
    return get_comparison(db_path).summary


def get_routes_comparison(db_path: str) -> List[RouteComparison]:
    """Get detailed comparison of all routes."""
    return get_comparison(db_path).routes


def get_stops_comparison(db_path: str) -> List[StopComparison]:
    """Get comparison of all stops."""
    return get_comparison(db_path).stops


def _build_comparison(db_path: str) -> Comparison:
    feeds = (FEED_A, FEED_B)
    routes = {feed: {} for feed in feeds}
    stops = {feed: {} for feed in feeds}
    stops_by_route = {feed: defaultdict(set) for feed in feeds}
    routes_by_stop = {feed: defaultdict(set) for feed in feeds}
    trips_by_route = {feed: defaultdict(Counter) for feed in feeds}  # route -> service -> trips
    trips_by_service = {feed: Counter() for feed in feeds}

    with get_db(db_path) as conn:
        for row in conn.execute('SELECT * FROM routes'):
            if row['feed_year'] in routes:
                routes[row['feed_year']][row['route_id']] = Route(
                    route_id=row['route_id'],
                    feed_year=row['feed_year'],
                    route_short_name=row['route_short_name'],
                    route_long_name=row['route_long_name'],
                    route_desc=row['route_desc'],
                    route_type=row['route_type'],
                    route_color=row['route_color'],
                    agency_id=row['agency_id']
                )

        for row in conn.execute('SELECT feed_year, stop_id, stop_name, stop_lat, stop_lon FROM stops'):
            if row['feed_year'] in stops:
                stops[row['feed_year']][row['stop_id']] = Stop(
                    stop_id=row['stop_id'],
                    feed_year=row['feed_year'],
                    stop_name=row['stop_name'],
                    stop_lat=row['stop_lat'],
                    stop_lon=row['stop_lon']
                )

        for row in conn.execute('SELECT feed_year, route_id, stop_id FROM route_stops'):
            if row['feed_year'] in stops_by_route:
                stops_by_route[row['feed_year']][row['route_id']].add(row['stop_id'])
                routes_by_stop[row['feed_year']][row['stop_id']].add(row['route_id'])

        for row in conn.execute('''
            SELECT feed_year, route_id, service_id, COUNT(*) AS trips
            FROM trips
            GROUP BY feed_year, route_id, service_id
        '''):
            if row['feed_year'] in trips_by_route:
                trips_by_route[row['feed_year']][row['route_id']][row['service_id']] += row['trips']
                trips_by_service[row['feed_year']][row['service_id']] += row['trips']

        service_days = {
            feed: _typical_service_days(conn, feed, trips_by_service[feed]) for feed in feeds
        }

    if service_days[FEED_A] and service_days[FEED_B]:
        day_types = DAY_TYPES
        day_services = {
            feed: {day: set(service_days[feed][day].service_ids) for day in DAY_TYPES}
            for feed in feeds
        }
    else:
        # Without calendars for both feeds, fall back to raw trips.txt counts.
        day_types = (ALL_TRIPS,)
        day_services = {feed: {} for feed in feeds}
    trip_keys = tuple(dict.fromkeys(day_types + (ALL_TRIPS,)))

    def count(feed, by_service, day):
        services = day_services[feed].get(day)
        if services is None:  # ALL_TRIPS: every service
            return sum(by_service.values())
        return sum(n for service_id, n in by_service.items() if service_id in services)

    route_results = []
    for route_id in sorted(routes[FEED_A].keys() | routes[FEED_B].keys()):
        route_a = routes[FEED_A].get(route_id)
        route_b = routes[FEED_B].get(route_id)
        trips = {
            day: TripCount(count(FEED_A, trips_by_route[FEED_A].get(route_id, {}), day),
                           count(FEED_B, trips_by_route[FEED_B].get(route_id, {}), day))
            for day in trip_keys
        }
        stops_a = stops_by_route[FEED_A].get(route_id, set())
        stops_b = stops_by_route[FEED_B].get(route_id, set())
        stops_added = sorted(stops_b - stops_a)
        stops_removed = sorted(stops_a - stops_b)
        name_changed = bool(route_a and route_b and (
            route_a.route_short_name != route_b.route_short_name or
            route_a.route_long_name != route_b.route_long_name
        ))

        reasons = []
        if route_a is None:
            status = 'added'
        elif route_b is None:
            status = 'removed'
        else:
            if name_changed:
                reasons.append('name')
            if stops_added or stops_removed:
                reasons.append('stops')
            reasons += [TRIP_REASONS[day] for day in day_types if _trips_changed(trips[day])]
            status = 'modified' if reasons else 'unchanged'

        route_results.append(RouteComparison(
            route_id=route_id,
            status=status,
            route_2024=route_a,
            route_2025=route_b,
            trips=trips,
            stops_added=stops_added,
            stops_removed=stops_removed,
            name_changed=name_changed,
            change_reasons=reasons
        ))

    stop_results = []
    for stop_id in sorted(stops[FEED_A].keys() | stops[FEED_B].keys()):
        stop_a = stops[FEED_A].get(stop_id)
        stop_b = stops[FEED_B].get(stop_id)
        status, distance, renamed = classify_stop(stop_a, stop_b)
        served_by = routes_by_stop[FEED_A].get(stop_id, set()) | routes_by_stop[FEED_B].get(stop_id, set())
        stop_results.append(StopComparison(
            stop_id=stop_id,
            status=status,
            stop_2024=stop_a,
            stop_2025=stop_b,
            distance_moved=distance,
            routes=sorted(served_by),
            renamed=renamed
        ))

    route_counts = Counter(r.status for r in route_results)
    stop_counts = Counter(s.status for s in stop_results)
    summary = ComparisonSummary(
        routes_added=route_counts['added'],
        routes_removed=route_counts['removed'],
        routes_modified=route_counts['modified'],
        routes_unchanged=route_counts['unchanged'],
        stops_added=stop_counts['added'],
        stops_removed=stop_counts['removed'],
        stops_relocated=stop_counts['relocated'],
        stops_renamed=stop_counts['renamed'],
        trip_basis='service_day' if day_types == DAY_TYPES else 'raw',
        trips={
            day: TripCount(count(FEED_A, trips_by_service[FEED_A], day),
                           count(FEED_B, trips_by_service[FEED_B], day))
            for day in trip_keys
        },
        service_days_a=service_days[FEED_A] or {},
        service_days_b=service_days[FEED_B] or {}
    )
    return Comparison(routes=route_results, stops=stop_results, summary=summary, day_types=day_types)


def _trips_changed(trips: TripCount) -> bool:
    if trips.a == 0:
        return trips.b > 0
    return abs(trips.change_pct) > TRIP_CHANGE_THRESHOLD


def classify_stop(stop_a: Optional[Stop], stop_b: Optional[Stop]) -> Tuple[str, float, bool]:
    """Return (status, meters moved, renamed) for a stop in the first and second feed.

    A stop that moved more than RELOCATION_THRESHOLD is 'relocated' even if it was
    also renamed (renamed is then True), so every stop has exactly one status.
    """
    if stop_a is None:
        return 'added', 0.0, False
    if stop_b is None:
        return 'removed', 0.0, False

    distance = 0.0
    if None not in (stop_a.stop_lat, stop_a.stop_lon, stop_b.stop_lat, stop_b.stop_lon):
        distance = haversine_distance(stop_a.stop_lat, stop_a.stop_lon,
                                      stop_b.stop_lat, stop_b.stop_lon)
    renamed = stop_a.stop_name != stop_b.stop_name

    if distance > RELOCATION_THRESHOLD:
        return 'relocated', distance, renamed
    if renamed:
        return 'renamed', distance, True
    return 'unchanged', distance, False


def _typical_service_days(conn, feed: int, trips_by_service: Counter) -> Optional[Dict[str, ServiceDay]]:
    """Pick a typical weekday, Saturday and Sunday for one feed.

    Every date the feed covers is grouped by the set of services running on it.
    For each day type, the set that runs on the most dates wins (ties: more
    trips, then the earlier date), so holidays and one-off event days are
    outvoted. Returns None when the database has no usable calendar data for
    the feed, e.g. comparisons created before calendars were loaded.
    """
    if not _has_table(conn, 'calendar'):
        return None

    weekly = [[] for _ in CALENDAR_DAYS]  # weekday -> [(start, end, service_id)]
    first = last = None
    for row in conn.execute('SELECT * FROM calendar WHERE feed_year = ?', (feed,)):
        start, end = _parse_date(row['start_date']), _parse_date(row['end_date'])
        if start is None or end is None or end < start:
            continue
        for weekday, column in enumerate(CALENDAR_DAYS):
            if row[column] == 1:
                weekly[weekday].append((start, end, row['service_id']))
        first = start if first is None else min(first, start)
        last = end if last is None else max(last, end)

    added, removed = defaultdict(set), defaultdict(set)
    for row in conn.execute(
            'SELECT service_id, date, exception_type FROM calendar_dates WHERE feed_year = ?', (feed,)):
        day = _parse_date(row['date'])
        if day is None:
            continue
        (added if row['exception_type'] == 1 else removed)[day].add(row['service_id'])
        first = day if first is None else min(first, day)
        last = day if last is None else max(last, day)

    if first is None:
        return None

    patterns = {day_type: Counter() for day_type in DAY_TYPES}  # services running -> dates
    first_seen = {}
    last = min(last, first + timedelta(days=MAX_CALENDAR_DAYS - 1))
    day = first
    while day <= last:
        services = {sid for start, end, sid in weekly[day.weekday()] if start <= day <= end}
        services |= added.get(day, set())
        services -= removed.get(day, set())
        running = frozenset(sid for sid in services if trips_by_service.get(sid))
        if running:
            day_type = _day_type(day)
            patterns[day_type][running] += 1
            first_seen.setdefault((day_type, running), day)
        day += timedelta(days=1)

    if not any(patterns.values()):
        return None

    result = {}
    for day_type, counts in patterns.items():
        if not counts:
            result[day_type] = ServiceDay(day_type, None, 0, 0, (), 0)
            continue

        def rank(item, day_type=day_type):
            services, n_dates = item
            trips = sum(trips_by_service[s] for s in services)
            return n_dates, trips, -first_seen[(day_type, services)].toordinal()

        services, n_dates = max(counts.items(), key=rank)
        result[day_type] = ServiceDay(
            day_type=day_type,
            date=first_seen[(day_type, services)],
            matching_dates=n_dates,
            total_dates=sum(counts.values()),
            service_ids=tuple(sorted(services)),
            trips=sum(trips_by_service[s] for s in services)
        )
    return result


def _has_table(conn, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone() is not None


def _parse_date(value) -> Optional[date]:
    """Parse a GTFS YYYYMMDD date, or return None."""
    try:
        text = str(value).strip()
        return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
    except (TypeError, ValueError):
        return None


def _day_type(day: date) -> str:
    if day.weekday() < 5:
        return 'weekday'
    return 'saturday' if day.weekday() == 5 else 'sunday'


def get_route_detail(db_path: str, route_id: str) -> Optional[Dict]:
    """Get detailed information for a single route, with the statuses the other pages use."""
    comparison = get_comparison(db_path)
    route = comparison.route(route_id)
    if route is None:
        return None

    result = {
        'route_id': route_id,
        'status': route.status,
        'change_reasons': list(route.change_reasons),
        'route_2024': asdict(route.route_2024) if route.route_2024 else None,
        'route_2025': asdict(route.route_2025) if route.route_2025 else None,
        'trips': {day: route.trips[day].to_dict() for day in comparison.day_types},
        # Raw trips.txt rows, kept for the JSON API
        'trips_2024': route.trips[ALL_TRIPS].a,
        'trips_2025': route.trips[ALL_TRIPS].b,
    }

    with get_db(db_path) as conn:
        for feed, suffix in ((FEED_A, '2024'), (FEED_B, '2025')):
            # Stops served by this route, with their info
            rows = conn.execute('''
                SELECT s.stop_id, s.stop_name, s.stop_lat, s.stop_lon
                FROM route_stops rs
                JOIN stops s ON rs.stop_id = s.stop_id AND rs.feed_year = s.feed_year
                WHERE rs.feed_year = ? AND rs.route_id = ?
                ORDER BY s.stop_id
            ''', (feed, route_id)).fetchall()
            result[f'stops_{suffix}'] = [dict(row) for row in rows]

            # Shapes for this route
            rows = conn.execute('''
                SELECT DISTINCT sh.shape_id, sh.geojson
                FROM route_shapes rs
                JOIN shapes sh ON rs.shape_id = sh.shape_id AND rs.feed_year = sh.feed_year
                WHERE rs.feed_year = ? AND rs.route_id = ?
            ''', (feed, route_id)).fetchall()
            result[f'shapes_{suffix}'] = [
                {'shape_id': row['shape_id'], 'geojson': json.loads(row['geojson'])} for row in rows
            ]

    stops_a = {s['stop_id']: s for s in result['stops_2024']}
    stops_b = {s['stop_id']: s for s in result['stops_2025']}
    result['stops_added'] = [s for stop_id, s in stops_b.items() if stop_id not in stops_a]
    result['stops_removed'] = [s for stop_id, s in stops_a.items() if stop_id not in stops_b]
    result['stops_relocated'] = []
    result['stops_renamed'] = []

    # Stops on the route in both feeds keep the status they have on the stops map
    for stop_id in sorted(stops_a.keys() & stops_b.keys()):
        stop = comparison.stop(stop_id)
        if stop is None:
            continue
        old, new = stops_a[stop_id], stops_b[stop_id]
        if stop.status == 'relocated':
            result['stops_relocated'].append({
                **new,
                'old_lat': old['stop_lat'],
                'old_lon': old['stop_lon'],
                'old_name': old['stop_name'],
                'renamed': stop.renamed,
                'distance_moved': stop.distance_moved
            })
        elif stop.status == 'renamed':
            result['stops_renamed'].append({**new, 'old_name': old['stop_name']})

    return result


def get_route_shapes_geojson(db_path: str, route_id: str) -> Dict:
    """Get GeoJSON feature collection for a route's shapes."""
    with get_db(db_path) as conn:
        cursor = conn.cursor()

        features = []

        for year, color in [(FEED_A, '#3388ff'), (FEED_B, '#33cc33')]:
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
