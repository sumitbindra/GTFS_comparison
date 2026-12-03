"""GTFS feed parsing and database loading service."""
import csv
import json
import zipfile
import os
from collections import defaultdict
from io import TextIOWrapper
from typing import Callable, Optional

from ..models.database import CALENDAR_DAYS, get_db, is_loaded, mark_loaded, init_db


BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
FEED_FILES = {
    2024: os.path.join(BASE_DIR, '2024.zip'),
    2025: os.path.join(BASE_DIR, '2025.zip')
}

CHUNK_SIZE = 10000

# The steps of loading one feed, in order, with the wording the progress page shows.
LOAD_STEPS = (
    ('routes', 'routes'),
    ('stops', 'stops'),
    ('trips', 'trips'),
    ('calendar', 'service calendar'),
    ('stop_times', 'stop times'),
    ('shapes', 'shapes'),
)


def load_all_feeds():
    """Load all GTFS feeds if not already loaded."""
    init_db()

    for year, zip_path in FEED_FILES.items():
        if not is_loaded(year):
            print(f"Loading {year} GTFS feed...")
            load_feed(year, zip_path)
            print(f"Completed loading {year} feed.")
        else:
            print(f"{year} feed already loaded.")


def load_feed(feed_year, zip_path, db_path: Optional[str] = None):
    """Load a single GTFS feed into the database, printing progress."""
    load_feed_with_callback(feed_year, zip_path, db_path,
                            callback=lambda step, detail=None: print(f"  Loading {step}..."))


def load_feed_with_callback(
    feed_year: int,
    zip_path: str,
    db_path: str,
    callback: Optional[Callable[[str, Optional[str]], None]] = None
):
    """Load a single GTFS feed with progress callbacks.

    Args:
        feed_year: The feed slot (FEED_A or FEED_B)
        zip_path: Path to the GTFS zip file
        db_path: Path to the SQLite database
        callback: Optional callback function(step_name, detail), called before
            each step in LOAD_STEPS
    """
    if not os.path.exists(zip_path):
        raise FileNotFoundError(f"GTFS file not found: {zip_path}")

    loaders = {
        'routes': load_routes,
        'stops': load_stops,
        'trips': load_trips,  # also builds the route-shape mapping
        'calendar': load_calendar,
        'stop_times': load_stop_times,  # aggregated per trip; builds route-stop mapping
        'shapes': load_shapes,
    }
    with zipfile.ZipFile(zip_path, 'r') as zf:
        for step, _label in LOAD_STEPS:
            if callback:
                callback(step)
            loaders[step](zf, feed_year, db_path)

    mark_loaded(feed_year, db_path)


def read_csv_from_zip(zf, filename):
    """Read a CSV file from a zip archive."""
    try:
        with zf.open(filename) as f:
            reader = csv.DictReader(TextIOWrapper(f, 'utf-8-sig'))
            for row in reader:
                yield row
    except KeyError:
        print(f"  Warning: {filename} not found in archive")
        return


def load_routes(zf, feed_year, db_path: Optional[str] = None):
    """Load routes.txt into database."""
    with get_db(db_path) as conn:
        cursor = conn.cursor()
        batch = []

        for row in read_csv_from_zip(zf, 'routes.txt'):
            batch.append((
                feed_year,
                row.get('route_id', ''),
                row.get('agency_id', ''),
                row.get('route_short_name', ''),
                row.get('route_long_name', ''),
                row.get('route_desc', ''),
                int(row.get('route_type', 0)) if row.get('route_type') else None,
                row.get('route_url', ''),
                row.get('route_color', ''),
                row.get('route_text_color', '')
            ))

            if len(batch) >= CHUNK_SIZE:
                cursor.executemany('''
                    INSERT OR REPLACE INTO routes
                    (feed_year, route_id, agency_id, route_short_name, route_long_name,
                     route_desc, route_type, route_url, route_color, route_text_color)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', batch)
                batch = []

        if batch:
            cursor.executemany('''
                INSERT OR REPLACE INTO routes
                (feed_year, route_id, agency_id, route_short_name, route_long_name,
                 route_desc, route_type, route_url, route_color, route_text_color)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', batch)

        conn.commit()


def load_stops(zf, feed_year, db_path: Optional[str] = None):
    """Load stops.txt into database."""
    with get_db(db_path) as conn:
        cursor = conn.cursor()
        batch = []

        for row in read_csv_from_zip(zf, 'stops.txt'):
            batch.append((
                feed_year,
                row.get('stop_id', ''),
                row.get('stop_code', ''),
                row.get('stop_name', ''),
                row.get('stop_desc', ''),
                float(row.get('stop_lat', 0)) if row.get('stop_lat') else None,
                float(row.get('stop_lon', 0)) if row.get('stop_lon') else None,
                row.get('zone_id', ''),
                row.get('stop_url', ''),
                int(row.get('location_type', 0)) if row.get('location_type') else None,
                row.get('parent_station', ''),
                int(row.get('wheelchair_boarding', 0)) if row.get('wheelchair_boarding') else None
            ))

            if len(batch) >= CHUNK_SIZE:
                cursor.executemany('''
                    INSERT OR REPLACE INTO stops
                    (feed_year, stop_id, stop_code, stop_name, stop_desc, stop_lat, stop_lon,
                     zone_id, stop_url, location_type, parent_station, wheelchair_boarding)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', batch)
                batch = []

        if batch:
            cursor.executemany('''
                INSERT OR REPLACE INTO stops
                (feed_year, stop_id, stop_code, stop_name, stop_desc, stop_lat, stop_lon,
                 zone_id, stop_url, location_type, parent_station, wheelchair_boarding)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', batch)

        conn.commit()


def load_trips(zf, feed_year, db_path: Optional[str] = None):
    """Load trips.txt into database and build route-shape mapping."""
    route_shapes = set()

    with get_db(db_path) as conn:
        cursor = conn.cursor()
        batch = []

        for row in read_csv_from_zip(zf, 'trips.txt'):
            route_id = row.get('route_id', '')
            shape_id = row.get('shape_id', '')

            if route_id and shape_id:
                route_shapes.add((feed_year, route_id, shape_id))

            batch.append((
                feed_year,
                route_id,
                row.get('service_id', ''),
                row.get('trip_id', ''),
                row.get('trip_headsign', ''),
                row.get('trip_short_name', ''),
                int(row.get('direction_id', 0)) if row.get('direction_id') else None,
                row.get('block_id', ''),
                shape_id,
                int(row.get('wheelchair_accessible', 0)) if row.get('wheelchair_accessible') else None,
                int(row.get('bikes_allowed', 0)) if row.get('bikes_allowed') else None
            ))

            if len(batch) >= CHUNK_SIZE:
                cursor.executemany('''
                    INSERT OR REPLACE INTO trips
                    (feed_year, route_id, service_id, trip_id, trip_headsign, trip_short_name,
                     direction_id, block_id, shape_id, wheelchair_accessible, bikes_allowed)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', batch)
                batch = []

        if batch:
            cursor.executemany('''
                INSERT OR REPLACE INTO trips
                (feed_year, route_id, service_id, trip_id, trip_headsign, trip_short_name,
                 direction_id, block_id, shape_id, wheelchair_accessible, bikes_allowed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', batch)

        # Insert route-shape mappings
        cursor.executemany('''
            INSERT OR REPLACE INTO route_shapes (feed_year, route_id, shape_id)
            VALUES (?, ?, ?)
        ''', list(route_shapes))

        conn.commit()


def load_calendar(zf, feed_year, db_path: Optional[str] = None):
    """Load calendar.txt and calendar_dates.txt (a valid feed has at least one of them)."""
    calendar_rows = [
        (
            feed_year,
            row.get('service_id', ''),
            *(_int_or_none(row.get(day)) for day in CALENDAR_DAYS),
            (row.get('start_date') or '').strip(),
            (row.get('end_date') or '').strip(),
        )
        for row in read_csv_from_zip(zf, 'calendar.txt')
    ]

    date_rows = []
    for row in read_csv_from_zip(zf, 'calendar_dates.txt'):
        exception_type = _int_or_none(row.get('exception_type'))
        if exception_type in (1, 2):
            date_rows.append((
                feed_year,
                row.get('service_id', ''),
                (row.get('date') or '').strip(),
                exception_type
            ))

    with get_db(db_path) as conn:
        conn.executemany('''
            INSERT OR REPLACE INTO calendar
            (feed_year, service_id, monday, tuesday, wednesday, thursday, friday,
             saturday, sunday, start_date, end_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', calendar_rows)
        conn.executemany('''
            INSERT OR REPLACE INTO calendar_dates (feed_year, service_id, date, exception_type)
            VALUES (?, ?, ?, ?)
        ''', date_rows)
        conn.commit()


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def load_stop_times(zf, feed_year, db_path: Optional[str] = None):
    """Load and aggregate stop_times.txt by trip_id."""
    trip_data = defaultdict(lambda: {'stops': [], 'first_departure': None, 'last_arrival': None})

    # First pass: collect all stop times
    for row in read_csv_from_zip(zf, 'stop_times.txt'):
        trip_id = row.get('trip_id', '')
        stop_id = row.get('stop_id', '')
        stop_sequence = int(row.get('stop_sequence', 0)) if row.get('stop_sequence') else 0
        arrival = row.get('arrival_time', '')
        departure = row.get('departure_time', '')

        trip_data[trip_id]['stops'].append((stop_sequence, stop_id))

        if departure and (trip_data[trip_id]['first_departure'] is None or
                         departure < trip_data[trip_id]['first_departure']):
            trip_data[trip_id]['first_departure'] = departure

        if arrival and (trip_data[trip_id]['last_arrival'] is None or
                       arrival > trip_data[trip_id]['last_arrival']):
            trip_data[trip_id]['last_arrival'] = arrival

    # Build route-stop mapping
    route_stops = set()

    with get_db(db_path) as conn:
        cursor = conn.cursor()

        # Get route_id for each trip
        cursor.execute('SELECT trip_id, route_id FROM trips WHERE feed_year = ?', (feed_year,))
        trip_routes = {row['trip_id']: row['route_id'] for row in cursor.fetchall()}

        batch = []
        for trip_id, data in trip_data.items():
            # Sort stops by sequence
            data['stops'].sort(key=lambda x: x[0])
            stop_ids = [s[1] for s in data['stops']]

            # Add to route-stop mapping
            route_id = trip_routes.get(trip_id)
            if route_id:
                for stop_id in stop_ids:
                    route_stops.add((feed_year, route_id, stop_id))

            batch.append((
                feed_year,
                trip_id,
                json.dumps(stop_ids),
                data['first_departure'],
                data['last_arrival']
            ))

            if len(batch) >= CHUNK_SIZE:
                cursor.executemany('''
                    INSERT OR REPLACE INTO trip_stops
                    (feed_year, trip_id, stop_sequence, first_departure, last_arrival)
                    VALUES (?, ?, ?, ?, ?)
                ''', batch)
                batch = []

        if batch:
            cursor.executemany('''
                INSERT OR REPLACE INTO trip_stops
                (feed_year, trip_id, stop_sequence, first_departure, last_arrival)
                VALUES (?, ?, ?, ?, ?)
            ''', batch)

        # Insert route-stop mappings
        cursor.executemany('''
            INSERT OR REPLACE INTO route_stops (feed_year, route_id, stop_id)
            VALUES (?, ?, ?)
        ''', list(route_stops))

        conn.commit()


def load_shapes(zf, feed_year, db_path: Optional[str] = None):
    """Load shapes.txt and convert to GeoJSON per shape_id."""
    shape_points = defaultdict(list)

    for row in read_csv_from_zip(zf, 'shapes.txt'):
        shape_id = row.get('shape_id', '')
        lat = float(row.get('shape_pt_lat', 0)) if row.get('shape_pt_lat') else None
        lon = float(row.get('shape_pt_lon', 0)) if row.get('shape_pt_lon') else None
        seq = int(row.get('shape_pt_sequence', 0)) if row.get('shape_pt_sequence') else 0

        if shape_id and lat and lon:
            shape_points[shape_id].append((seq, lon, lat))

    with get_db(db_path) as conn:
        cursor = conn.cursor()
        batch = []

        for shape_id, points in shape_points.items():
            # Sort by sequence
            points.sort(key=lambda x: x[0])
            coordinates = [[p[1], p[2]] for p in points]

            geojson = json.dumps({
                "type": "LineString",
                "coordinates": coordinates
            })

            batch.append((feed_year, shape_id, geojson))

            if len(batch) >= CHUNK_SIZE:
                cursor.executemany('''
                    INSERT OR REPLACE INTO shapes (feed_year, shape_id, geojson)
                    VALUES (?, ?, ?)
                ''', batch)
                batch = []

        if batch:
            cursor.executemany('''
                INSERT OR REPLACE INTO shapes (feed_year, shape_id, geojson)
                VALUES (?, ?, ?)
            ''', batch)

        conn.commit()
