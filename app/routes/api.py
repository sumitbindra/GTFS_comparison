"""API routes for JSON data."""
from flask import Blueprint, jsonify

from ..models.gtfs_models import ALL_TRIPS
from ..services.comparison_engine import (
    get_comparison,
    get_route_detail,
    get_route_shapes_geojson
)
from ..services.comparison_manager import get_active_comparison, get_active_db_path
from ..models.database import get_feed_labels

api_bp = Blueprint('api', __name__)


def check_active_comparison():
    """Check if there's an active comparison."""
    if not get_active_comparison():
        return jsonify({'error': 'No active comparison'}), 400
    if not get_active_db_path():
        return jsonify({'error': 'Comparison database not found'}), 404
    return None


def _typical_days(service_days):
    return {
        day: {
            'date': sd.date.isoformat() if sd.date else None,
            'trips': sd.trips,
            'service_ids': list(sd.service_ids)
        }
        for day, sd in service_days.items()
    }


@api_bp.route('/summary')
def api_summary():
    """Get comparison summary as JSON."""
    error_response = check_active_comparison()
    if error_response:
        return error_response

    db_path = get_active_db_path()
    label1, label2 = get_feed_labels(db_path)

    comparison = get_comparison(db_path)
    summary = comparison.summary
    raw_trips = summary.trips[ALL_TRIPS]
    return jsonify({
        'routes_added': summary.routes_added,
        'routes_removed': summary.routes_removed,
        'routes_modified': summary.routes_modified,
        'routes_unchanged': summary.routes_unchanged,
        'stops_added': summary.stops_added,
        'stops_removed': summary.stops_removed,
        'stops_relocated': summary.stops_relocated,
        'stops_renamed': summary.stops_renamed,
        # Raw trips.txt rows in each feed
        'total_trips_a': raw_trips.a,
        'total_trips_b': raw_trips.b,
        'trip_basis': summary.trip_basis,
        'trips': {day: summary.trips[day].to_dict() for day in comparison.day_types},
        'typical_days': {
            'a': _typical_days(summary.service_days_a),
            'b': _typical_days(summary.service_days_b)
        },
        'label1': label1,
        'label2': label2
    })


@api_bp.route('/routes')
def api_routes():
    """Get all route comparisons as JSON."""
    error_response = check_active_comparison()
    if error_response:
        return error_response

    comparison = get_comparison(get_active_db_path())
    result = []

    for r in comparison.routes:
        raw = r.trips[ALL_TRIPS]
        route_data = {
            'route_id': r.route_id,
            'status': r.status,
            'change_reasons': r.change_reasons,
            'trips': {day: r.trips[day].to_dict() for day in comparison.day_types},
            # Raw trips.txt rows in each feed
            'trips_a': raw.a,
            'trips_b': raw.b,
            'trip_change_pct': round(raw.change_pct, 1) if raw.change_pct is not None else None,
            'stops_added_count': len(r.stops_added),
            'stops_removed_count': len(r.stops_removed),
            'name_changed': r.name_changed
        }

        for key, route in (('route_a', r.route_a), ('route_b', r.route_b)):
            if route:
                route_data[key] = {
                    'route_short_name': route.route_short_name,
                    'route_long_name': route.route_long_name,
                    'display_name': route.display_name
                }

        result.append(route_data)

    return jsonify(result)


@api_bp.route('/routes/<route_id>')
def api_route_detail(route_id):
    """Get detailed information for a single route."""
    error_response = check_active_comparison()
    if error_response:
        return error_response

    detail = get_route_detail(get_active_db_path(), route_id)

    if not detail:
        return jsonify({'error': 'Route not found'}), 404

    return jsonify(detail)


@api_bp.route('/shapes/<route_id>')
def api_route_shapes(route_id):
    """Get GeoJSON for a route's shapes."""
    error_response = check_active_comparison()
    if error_response:
        return error_response

    geojson = get_route_shapes_geojson(get_active_db_path(), route_id)
    return jsonify(geojson)


@api_bp.route('/stops')
def api_stops():
    """Get all stop comparisons as JSON."""
    error_response = check_active_comparison()
    if error_response:
        return error_response

    stops = get_comparison(get_active_db_path()).stops
    result = []

    for s in stops:
        stop_data = {
            'stop_id': s.stop_id,
            'status': s.status,
            'renamed': s.renamed,
            'distance_moved': round(s.distance_moved, 1) if s.distance_moved else 0
        }

        for key, stop in (('stop_a', s.stop_a), ('stop_b', s.stop_b)):
            if stop:
                stop_data[key] = {
                    'stop_name': stop.stop_name,
                    'stop_lat': stop.stop_lat,
                    'stop_lon': stop.stop_lon
                }

        result.append(stop_data)

    return jsonify(result)
