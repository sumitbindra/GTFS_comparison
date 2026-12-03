"""Load a GTFS feed (zip file) into a comparison database.

Each feed goes into the database as FEED_A (the first feed) or FEED_B (the
second); every loader takes that value as `feed`.
"""
import csv
import json
import os
import zipfile
from collections import defaultdict
from io import TextIOWrapper
from typing import Callable, Iterator, Optional, Sequence, Tuple

from ..models.database import CALENDAR_DAYS, get_db


# The steps of loading one feed, in order, with the wording the progress page shows.
LOAD_STEPS = (
    ('routes', 'routes'),
    ('stops', 'stops'),
    ('trips', 'trips'),
    ('calendar', 'service calendar'),
    ('stop_times', 'stop times'),
    ('shapes', 'shapes'),
)


def load_feed_with_callback(
    feed: int,
    zip_path: str,
    db_path: str,
    callback: Optional[Callable[[str, Optional[str]], None]] = None
):
    """Load one GTFS feed into the database.

    Args:
        feed: The feed slot (FEED_A or FEED_B)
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
        'trips': load_trips,  # also records which shapes each route uses
        'calendar': load_calendar,
        'stop_times': load_stop_times,  # records which stops each route serves
        'shapes': load_shapes,
    }
    with zipfile.ZipFile(zip_path, 'r') as zf:
        for step, _text in LOAD_STEPS:
            if callback:
                callback(step)
            loaders[step](zf, feed, db_path)


def read_csv_from_zip(zf, filename) -> Iterator[dict]:
    """Yield each row of a CSV file in the zip as a dict; nothing if the file is missing."""
    try:
        f = zf.open(filename)
    except KeyError:
        print(f"  Warning: {filename} not found in archive")
        return
    with f:
        yield from csv.DictReader(TextIOWrapper(f, 'utf-8-sig'))


def read_columns_from_zip(zf, filename, columns: Sequence[str]) -> Iterator[Tuple[str, ...]]:
    """Yield the given columns of each row of a CSV file in the zip, '' where missing.

    Faster than read_csv_from_zip for big files such as stop_times.txt, because it
    doesn't build a dict for every row.
    """
    try:
        f = zf.open(filename)
    except KeyError:
        print(f"  Warning: {filename} not found in archive")
        return
    with f:
        reader = csv.reader(TextIOWrapper(f, 'utf-8-sig'))
        header = [name.strip() for name in next(reader, [])]
        positions = [header.index(name) if name in header else None for name in columns]
        for row in reader:
            yield tuple(row[i] if i is not None and i < len(row) else '' for i in positions)


def load_routes(zf, feed, db_path: str):
    """Load routes.txt."""
    rows = ((
        feed,
        row.get('route_id', ''),
        row.get('agency_id', ''),
        row.get('route_short_name', ''),
        row.get('route_long_name', ''),
        row.get('route_desc', ''),
        int(row.get('route_type', 0)) if row.get('route_type') else None,
        row.get('route_url', ''),
        row.get('route_color', ''),
        row.get('route_text_color', '')
    ) for row in read_csv_from_zip(zf, 'routes.txt'))

    with get_db(db_path) as conn:
        conn.executemany('''
            INSERT OR REPLACE INTO routes
            (feed_year, route_id, agency_id, route_short_name, route_long_name,
             route_desc, route_type, route_url, route_color, route_text_color)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', rows)
        conn.commit()


def load_stops(zf, feed, db_path: str):
    """Load stops.txt."""
    rows = ((
        feed,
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
    ) for row in read_csv_from_zip(zf, 'stops.txt'))

    with get_db(db_path) as conn:
        conn.executemany('''
            INSERT OR REPLACE INTO stops
            (feed_year, stop_id, stop_code, stop_name, stop_desc, stop_lat, stop_lon,
             zone_id, stop_url, location_type, parent_station, wheelchair_boarding)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', rows)
        conn.commit()


def load_trips(zf, feed, db_path: str):
    """Load trips.txt and record which shapes each route uses."""
    route_shapes = set()

    def rows():
        for row in read_csv_from_zip(zf, 'trips.txt'):
            route_id = row.get('route_id', '')
            shape_id = row.get('shape_id', '')
            if route_id and shape_id:
                route_shapes.add((route_id, shape_id))

            yield (
                feed,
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
            )

    with get_db(db_path) as conn:
        conn.executemany('''
            INSERT OR REPLACE INTO trips
            (feed_year, route_id, service_id, trip_id, trip_headsign, trip_short_name,
             direction_id, block_id, shape_id, wheelchair_accessible, bikes_allowed)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', rows())
        conn.executemany('''
            INSERT OR REPLACE INTO route_shapes (feed_year, route_id, shape_id)
            VALUES (?, ?, ?)
        ''', [(feed, route_id, shape_id) for route_id, shape_id in sorted(route_shapes)])
        conn.commit()


def load_calendar(zf, feed, db_path: str):
    """Load calendar.txt and calendar_dates.txt (a valid feed has at least one of them)."""
    calendar_rows = [
        (
            feed,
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
                feed,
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


def load_stop_times(zf, feed, db_path: str):
    """Record which stops each route serves, reading stop_times.txt one row at a time.

    stop_times.txt is by far the biggest file in a feed (millions of rows), so only
    the distinct route-stop pairs are kept in memory.
    """
    with get_db(db_path) as conn:
        trip_routes = {
            row['trip_id']: row['route_id']
            for row in conn.execute('SELECT trip_id, route_id FROM trips WHERE feed_year = ?', (feed,))
        }

        route_stops = set()
        for trip_id, stop_id in read_columns_from_zip(zf, 'stop_times.txt', ('trip_id', 'stop_id')):
            route_id = trip_routes.get(trip_id)
            if route_id and stop_id:
                route_stops.add((route_id, stop_id))

        conn.executemany('''
            INSERT OR REPLACE INTO route_stops (feed_year, route_id, stop_id)
            VALUES (?, ?, ?)
        ''', [(feed, route_id, stop_id) for route_id, stop_id in sorted(route_stops)])
        conn.commit()


def load_shapes(zf, feed, db_path: str):
    """Load shapes.txt, storing each shape as a GeoJSON LineString."""
    shape_points = defaultdict(list)

    for row in read_csv_from_zip(zf, 'shapes.txt'):
        shape_id = row.get('shape_id', '')
        lat = float(row.get('shape_pt_lat', 0)) if row.get('shape_pt_lat') else None
        lon = float(row.get('shape_pt_lon', 0)) if row.get('shape_pt_lon') else None
        seq = int(row.get('shape_pt_sequence', 0)) if row.get('shape_pt_sequence') else 0

        if shape_id and lat and lon:
            shape_points[shape_id].append((seq, lon, lat))

    def rows():
        for shape_id, points in shape_points.items():
            points.sort(key=lambda point: point[0])
            geojson = json.dumps({
                "type": "LineString",
                "coordinates": [[lon, lat] for _seq, lon, lat in points]
            })
            yield feed, shape_id, geojson

    with get_db(db_path) as conn:
        conn.executemany('''
            INSERT OR REPLACE INTO shapes (feed_year, shape_id, geojson)
            VALUES (?, ?, ?)
        ''', rows())
        conn.commit()
