"""Data models for GTFS entities and comparison results.

A comparison holds two feeds. Fields named ..._2024 belong to the first feed and
..._2025 to the second, whatever dates the feeds actually cover (see FEED_A and
FEED_B in database.py). TripCount uses a (first feed) and b (second feed).
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Tuple


# Trip counts are compared per day type. ALL_TRIPS is the raw number of rows in
# trips.txt, used only when a comparison has no calendar data.
DAY_TYPES = ('weekday', 'saturday', 'sunday')
ALL_TRIPS = 'all'
DAY_TYPE_LABELS = {
    'weekday': 'Weekday',
    'saturday': 'Saturday',
    'sunday': 'Sunday',
    ALL_TRIPS: 'All trips',
}


@dataclass
class Route:
    route_id: str
    feed_year: int
    route_short_name: Optional[str] = None
    route_long_name: Optional[str] = None
    route_desc: Optional[str] = None
    route_type: Optional[int] = None
    route_color: Optional[str] = None
    agency_id: Optional[str] = None

    @property
    def display_name(self):
        if self.route_short_name and self.route_long_name:
            return f"{self.route_short_name} - {self.route_long_name}"
        return self.route_short_name or self.route_long_name or self.route_id


@dataclass
class Stop:
    stop_id: str
    feed_year: int
    stop_name: Optional[str] = None
    stop_lat: Optional[float] = None
    stop_lon: Optional[float] = None
    stop_code: Optional[str] = None
    location_type: Optional[int] = None
    parent_station: Optional[str] = None


@dataclass
class Trip:
    trip_id: str
    route_id: str
    service_id: str
    feed_year: int
    trip_headsign: Optional[str] = None
    direction_id: Optional[int] = None
    shape_id: Optional[str] = None


@dataclass(frozen=True)
class TripCount:
    """Number of trips in the first (a) and second (b) feed."""
    a: int = 0
    b: int = 0

    @property
    def change(self) -> int:
        return self.b - self.a

    @property
    def change_pct(self) -> Optional[float]:
        """Percentage change, or None when the first feed has no trips."""
        if self.a == 0:
            return None
        return (self.b - self.a) / self.a * 100

    def to_dict(self) -> dict:
        pct = self.change_pct
        return {
            'a': self.a,
            'b': self.b,
            'change': self.change,
            'change_pct': None if pct is None else round(pct, 1),
        }


@dataclass(frozen=True)
class ServiceDay:
    """The typical day of one type (weekday, Saturday or Sunday) in one feed."""
    day_type: str
    date: Optional[date]          # first date running the typical service pattern
    matching_dates: int           # dates of this type running exactly that pattern
    total_dates: int              # dates of this type running any service
    service_ids: Tuple[str, ...]  # services that run on the typical day
    trips: int

    @property
    def date_label(self) -> str:
        if self.date is None:
            return 'no service'
        return f'{self.date:%a} {self.date.day} {self.date:%b %Y}'


@dataclass
class RouteComparison:
    """Comparison result for a single route."""
    route_id: str
    status: str  # 'added', 'removed', 'modified', 'unchanged'
    route_2024: Optional[Route] = None
    route_2025: Optional[Route] = None
    trips: Dict[str, TripCount] = field(default_factory=dict)  # by day type
    stops_added: List[str] = field(default_factory=list)
    stops_removed: List[str] = field(default_factory=list)
    name_changed: bool = False
    change_reasons: List[str] = field(default_factory=list)  # why a route is 'modified'

    def trips_table(self, day_types) -> Dict[str, List[int]]:
        """Trips as {day type: [first feed, second feed]}, for the routes table."""
        return {day: [self.trips[day].a, self.trips[day].b] for day in day_types}


@dataclass
class StopComparison:
    """Comparison result for a single stop."""
    stop_id: str
    status: str  # 'added', 'removed', 'relocated', 'renamed', 'unchanged'
    stop_2024: Optional[Stop] = None
    stop_2025: Optional[Stop] = None
    distance_moved: float = 0.0  # meters
    routes: List[str] = field(default_factory=list)  # route_ids that use this stop
    renamed: bool = False  # name changed; also set on relocated stops


@dataclass
class ComparisonSummary:
    """Overall comparison summary, counted from the same route and stop lists the pages show."""
    routes_added: int = 0
    routes_removed: int = 0
    routes_modified: int = 0
    routes_unchanged: int = 0
    stops_added: int = 0
    stops_removed: int = 0
    stops_relocated: int = 0
    stops_renamed: int = 0
    # 'service_day': trips on a typical weekday/Saturday/Sunday of each feed.
    # 'raw': trips.txt row counts, for comparisons created before calendars were loaded.
    trip_basis: str = 'raw'
    trips: Dict[str, TripCount] = field(default_factory=dict)  # feed totals by day type
    service_days_a: Dict[str, ServiceDay] = field(default_factory=dict)
    service_days_b: Dict[str, ServiceDay] = field(default_factory=dict)

    @property
    def total_trips_2024(self) -> int:
        """Raw trips.txt rows in the first feed (kept for the JSON API)."""
        return self.trips[ALL_TRIPS].a if ALL_TRIPS in self.trips else 0

    @property
    def total_trips_2025(self) -> int:
        """Raw trips.txt rows in the second feed (kept for the JSON API)."""
        return self.trips[ALL_TRIPS].b if ALL_TRIPS in self.trips else 0
