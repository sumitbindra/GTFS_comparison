"""Small GTFS feeds for tests.

Feed A is organised like a scheduling-tool export: every trip is repeated under
separate Monday-Tuesday, Wednesday, Thursday, Friday, Saturday and Sunday
services. Feed B is organised like a public feed: one weekday service plus
Saturday and Sunday, with Thanksgiving Monday running Sunday service.

Between them, the feeds contain one route and one stop of every status:
  R1 unchanged         R2 removed         R3 added
  R4 modified (stops)  R5 modified (name) R6 modified (weekday trips 10 -> 5)
  S1 unchanged   S2 moved ~100 m and renamed   S3 renamed
  S4 removed     S5 added                      S6 moved ~10 m (unchanged)
"""
import csv
import io
import zipfile

ALL_DAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')

STOPS_A = [
    ('S1', 'Main St', 49.2800, -123.1200),
    ('S2', 'Oak St', 49.2810, -123.1210),
    ('S3', 'Elm St', 49.2820, -123.1220),
    ('S4', 'Pine St', 49.2840, -123.1240),
    ('S6', 'Fir St', 49.2830, -123.1230),
]
STOPS_B = [
    ('S1', 'Main St', 49.2800, -123.1200),
    ('S2', 'Oak St Station', 49.2819, -123.1210),  # ~100 m north
    ('S3', 'Elm Street', 49.2820, -123.1220),
    ('S5', 'Cedar St', 49.2850, -123.1250),
    ('S6', 'Fir St', 49.28309, -123.1230),  # ~10 m north
]

ROUTES_A = {'R1': 'Main', 'R2': 'Pine', 'R4': 'Fir', 'R5': 'Elm', 'R6': 'Fir Local'}
ROUTES_B = {'R1': 'Main', 'R3': 'Cedar', 'R4': 'Fir', 'R5': 'Elm Express', 'R6': 'Fir Local'}

PATTERNS_A = {'R1': ['S1', 'S2'], 'R2': ['S4', 'S1'], 'R4': ['S1', 'S6'], 'R5': ['S3', 'S1'], 'R6': ['S6', 'S1']}
PATTERNS_B = {'R1': ['S1', 'S2'], 'R3': ['S5', 'S1'], 'R4': ['S1', 'S5'], 'R5': ['S3', 'S1'], 'R6': ['S6', 'S1']}

# Trips on a typical (weekday, Saturday, Sunday)
DAILY_A = {'R1': (10, 6, 4), 'R2': (3, 0, 0), 'R4': (4, 2, 2), 'R5': (4, 0, 0), 'R6': (10, 2, 2)}
DAILY_B = {'R1': (10, 6, 4), 'R3': (2, 0, 0), 'R4': (4, 2, 2), 'R5': (4, 0, 0), 'R6': (5, 2, 2)}

# service_id -> (day type index into DAILY_*, days it runs)
SERVICES_A = {
    'MoTu': (0, ('monday', 'tuesday')),
    'We': (0, ('wednesday',)),
    'Th': (0, ('thursday',)),
    'Fr': (0, ('friday',)),
    'Sa': (1, ('saturday',)),
    'Su': (2, ('sunday',)),
}
SERVICES_B = {
    'WK': (0, ('monday', 'tuesday', 'wednesday', 'thursday', 'friday')),
    'SAT': (1, ('saturday',)),
    'SUN': (2, ('sunday',)),
}


def _tables(stops, routes, patterns, daily, services, start, end, calendar_dates=None):
    trips, stop_times = [], []
    for route_id, counts in daily.items():
        for service_id, (day_index, _days) in services.items():
            for i in range(counts[day_index]):
                trip_id = f'{route_id}-{service_id}-{i}'
                trips.append({'route_id': route_id, 'service_id': service_id, 'trip_id': trip_id,
                              'shape_id': 'SH1' if route_id == 'R1' else ''})
                for seq, stop_id in enumerate(patterns[route_id], start=1):
                    time = f'{6 + i:02d}:{seq:02d}:00'
                    stop_times.append({'trip_id': trip_id, 'arrival_time': time, 'departure_time': time,
                                       'stop_id': stop_id, 'stop_sequence': seq})

    tables = {
        'agency.txt': [{'agency_id': 'T', 'agency_name': 'Test Transit',
                        'agency_url': 'https://example.com', 'agency_timezone': 'America/Vancouver'}],
        'routes.txt': [{'route_id': rid, 'agency_id': 'T', 'route_short_name': rid[1:],
                        'route_long_name': name, 'route_type': 3} for rid, name in routes.items()],
        'stops.txt': [{'stop_id': sid, 'stop_name': name, 'stop_lat': lat, 'stop_lon': lon}
                      for sid, name, lat, lon in stops],
        'trips.txt': trips,
        'stop_times.txt': stop_times,
        'calendar.txt': [
            {'service_id': sid, **{day: int(day in days) for day in ALL_DAYS},
             'start_date': start, 'end_date': end}
            for sid, (_index, days) in services.items()
        ],
        'shapes.txt': [
            {'shape_id': 'SH1', 'shape_pt_lat': 49.2800, 'shape_pt_lon': -123.1200, 'shape_pt_sequence': 1},
            {'shape_id': 'SH1', 'shape_pt_lat': 49.2810, 'shape_pt_lon': -123.1210, 'shape_pt_sequence': 2},
        ],
    }
    if calendar_dates:
        tables['calendar_dates.txt'] = calendar_dates
    return tables


def feed_a_tables():
    # Monday 1 Sep to Sunday 28 Sep 2025: exactly four weeks
    return _tables(STOPS_A, ROUTES_A, PATTERNS_A, DAILY_A, SERVICES_A, '20250901', '20250928')


def feed_b_tables():
    # October 2025; Thanksgiving Monday (13 Oct) runs Sunday service instead of weekday service
    return _tables(STOPS_B, ROUTES_B, PATTERNS_B, DAILY_B, SERVICES_B, '20251001', '20251031',
                   calendar_dates=[
                       {'service_id': 'WK', 'date': '20251013', 'exception_type': 2},
                       {'service_id': 'SUN', 'date': '20251013', 'exception_type': 1},
                   ])


def write_feed(path, tables):
    """Write GTFS tables ({'routes.txt': [row, ...], ...}) to a zip file."""
    with zipfile.ZipFile(path, 'w') as zf:
        for name, rows in tables.items():
            buffer = io.StringIO()
            writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
            zf.writestr(name, buffer.getvalue())
    return path
