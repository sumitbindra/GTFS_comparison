"""SQLite schema and access for comparison databases (one file per comparison)."""
import sqlite3
import os
from contextlib import contextmanager
from typing import Tuple


# Every table holds both feeds of a comparison, told apart by the feed_year column:
# FEED_A is the first ("Before") feed and FEED_B the second. The column name and
# the values 2024 and 2025 are only storage, kept so existing comparison files
# still open; they say nothing about the dates a feed covers.
FEED_A = 2024
FEED_B = 2025

# Weekday columns of calendar.txt, in date.weekday() order.
CALENDAR_DAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')


@contextmanager
def get_db(db_path: str):
    """Open a comparison database; rows can be read by column name."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: str):
    """Create the tables of a comparison database."""
    os.makedirs(os.path.dirname(db_path) or '.', exist_ok=True)

    with get_db(db_path) as conn:
        cursor = conn.cursor()

        # Routes table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS routes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feed_year INTEGER NOT NULL,
                route_id TEXT NOT NULL,
                agency_id TEXT,
                route_short_name TEXT,
                route_long_name TEXT,
                route_desc TEXT,
                route_type INTEGER,
                route_url TEXT,
                route_color TEXT,
                route_text_color TEXT,
                UNIQUE(feed_year, route_id)
            )
        ''')

        # Stops table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS stops (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feed_year INTEGER NOT NULL,
                stop_id TEXT NOT NULL,
                stop_code TEXT,
                stop_name TEXT,
                stop_desc TEXT,
                stop_lat REAL,
                stop_lon REAL,
                zone_id TEXT,
                stop_url TEXT,
                location_type INTEGER,
                parent_station TEXT,
                wheelchair_boarding INTEGER,
                UNIQUE(feed_year, stop_id)
            )
        ''')

        # Trips table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS trips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feed_year INTEGER NOT NULL,
                route_id TEXT NOT NULL,
                service_id TEXT NOT NULL,
                trip_id TEXT NOT NULL,
                trip_headsign TEXT,
                trip_short_name TEXT,
                direction_id INTEGER,
                block_id TEXT,
                shape_id TEXT,
                wheelchair_accessible INTEGER,
                bikes_allowed INTEGER,
                UNIQUE(feed_year, trip_id)
            )
        ''')

        # Shapes table (stored as GeoJSON)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shapes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feed_year INTEGER NOT NULL,
                shape_id TEXT NOT NULL,
                geojson TEXT NOT NULL,
                UNIQUE(feed_year, shape_id)
            )
        ''')

        # Route shapes mapping (one route can have multiple shapes)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS route_shapes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feed_year INTEGER NOT NULL,
                route_id TEXT NOT NULL,
                shape_id TEXT NOT NULL,
                UNIQUE(feed_year, route_id, shape_id)
            )
        ''')

        # Route stops mapping (unique stops served by each route)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS route_stops (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feed_year INTEGER NOT NULL,
                route_id TEXT NOT NULL,
                stop_id TEXT NOT NULL,
                UNIQUE(feed_year, route_id, stop_id)
            )
        ''')

        # Service calendars: which days each service_id runs. Used to count trips on a
        # typical weekday, Saturday and Sunday instead of raw trips.txt rows.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS calendar (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feed_year INTEGER NOT NULL,
                service_id TEXT NOT NULL,
                monday INTEGER,
                tuesday INTEGER,
                wednesday INTEGER,
                thursday INTEGER,
                friday INTEGER,
                saturday INTEGER,
                sunday INTEGER,
                start_date TEXT,
                end_date TEXT,
                UNIQUE(feed_year, service_id)
            )
        ''')

        # Service added (exception_type 1) or removed (2) on specific dates
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS calendar_dates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feed_year INTEGER NOT NULL,
                service_id TEXT NOT NULL,
                date TEXT NOT NULL,
                exception_type INTEGER NOT NULL,
                UNIQUE(feed_year, service_id, date)
            )
        ''')

        # Metadata table (comparison name and feed labels)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        ''')

        # Create indexes for faster queries
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_routes_year ON routes(feed_year)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_routes_route_id ON routes(route_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_stops_year ON stops(feed_year)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_stops_stop_id ON stops(stop_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_trips_year ON trips(feed_year)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_trips_route_id ON trips(route_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_shapes_year ON shapes(feed_year)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_shapes_shape_id ON shapes(shape_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_route_shapes_route ON route_shapes(route_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_route_stops_route ON route_stops(route_id)')

        conn.commit()


def set_feed_labels(label1: str, label2: str, db_path: str):
    """Store custom labels for feeds in metadata."""
    with get_db(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute('INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)',
                      ('label_1', label1))
        cursor.execute('INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)',
                      ('label_2', label2))
        conn.commit()


def get_feed_labels(db_path: str) -> Tuple[str, str]:
    """Get custom labels for feeds from metadata."""
    with get_db(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT value FROM metadata WHERE key = ?', ('label_1',))
        result1 = cursor.fetchone()
        label1 = result1['value'] if result1 else 'Before'

        cursor.execute('SELECT value FROM metadata WHERE key = ?', ('label_2',))
        result2 = cursor.fetchone()
        label2 = result2['value'] if result2 else 'After'

    return label1, label2


def set_comparison_name(name: str, db_path: str):
    """Store comparison name in metadata."""
    with get_db(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute('INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)',
                      ('comparison_name', name))
        conn.commit()


def get_comparison_name(db_path: str) -> str:
    """Get comparison name from metadata."""
    with get_db(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT value FROM metadata WHERE key = ?', ('comparison_name',))
        result = cursor.fetchone()
        return result['value'] if result else 'Unnamed Comparison'
