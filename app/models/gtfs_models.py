"""Data models for GTFS entities."""
from dataclasses import dataclass
from typing import Optional, List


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


@dataclass
class RouteComparison:
    """Comparison result for a single route."""
    route_id: str
    status: str  # 'added', 'removed', 'modified', 'unchanged'
    route_2024: Optional[Route] = None
    route_2025: Optional[Route] = None
    trips_2024: int = 0
    trips_2025: int = 0
    trip_change_pct: float = 0.0
    stops_added: List[str] = None
    stops_removed: List[str] = None
    name_changed: bool = False

    def __post_init__(self):
        if self.stops_added is None:
            self.stops_added = []
        if self.stops_removed is None:
            self.stops_removed = []


@dataclass
class StopComparison:
    """Comparison result for a single stop."""
    stop_id: str
    status: str  # 'added', 'removed', 'relocated', 'renamed', 'unchanged'
    stop_2024: Optional[Stop] = None
    stop_2025: Optional[Stop] = None
    distance_moved: float = 0.0  # meters
    routes: List[str] = None  # List of route_ids that use this stop

    def __post_init__(self):
        if self.routes is None:
            self.routes = []


@dataclass
class ComparisonSummary:
    """Overall comparison summary."""
    routes_added: int = 0
    routes_removed: int = 0
    routes_modified: int = 0
    routes_unchanged: int = 0
    stops_added: int = 0
    stops_removed: int = 0
    stops_relocated: int = 0
    stops_renamed: int = 0
    total_trips_2024: int = 0
    total_trips_2025: int = 0
