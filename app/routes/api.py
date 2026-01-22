"""API routes for JSON data."""
from flask import Blueprint, jsonify

from ..services.comparison_engine import (
    get_comparison_summary,
    get_routes_comparison,
    get_route_detail,
    get_stops_comparison,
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


@api_bp.route('/summary')
def api_summary():
    """Get comparison summary as JSON."""
    error_response = check_active_comparison()
    if error_response:
        return error_response

    db_path = get_active_db_path()
    label1, label2 = get_feed_labels(db_path)

    summary = get_comparison_summary()
    return jsonify({
        'routes_added': summary.routes_added,
        'routes_removed': summary.routes_removed,
        'routes_modified': summary.routes_modified,
        'routes_unchanged': summary.routes_unchanged,
        'stops_added': summary.stops_added,
        'stops_removed': summary.stops_removed,
        'stops_relocated': summary.stops_relocated,
        'stops_renamed': summary.stops_renamed,
        'total_trips_2024': summary.total_trips_2024,
        'total_trips_2025': summary.total_trips_2025,
        'label1': label1,
        'label2': label2
    })


@api_bp.route('/routes')
def api_routes():
    """Get all route comparisons as JSON."""
    error_response = check_active_comparison()
    if error_response:
        return error_response

    routes = get_routes_comparison()
    result = []

    for r in routes:
        route_data = {
            'route_id': r.route_id,
            'status': r.status,
            'trips_2024': r.trips_2024,
            'trips_2025': r.trips_2025,
            'trip_change_pct': round(r.trip_change_pct, 1),
            'stops_added_count': len(r.stops_added),
            'stops_removed_count': len(r.stops_removed),
            'name_changed': r.name_changed
        }

        if r.route_2024:
            route_data['route_2024'] = {
                'route_short_name': r.route_2024.route_short_name,
                'route_long_name': r.route_2024.route_long_name,
                'display_name': r.route_2024.display_name
            }

        if r.route_2025:
            route_data['route_2025'] = {
                'route_short_name': r.route_2025.route_short_name,
                'route_long_name': r.route_2025.route_long_name,
                'display_name': r.route_2025.display_name
            }

        result.append(route_data)

    return jsonify(result)


@api_bp.route('/routes/<route_id>')
def api_route_detail(route_id):
    """Get detailed information for a single route."""
    error_response = check_active_comparison()
    if error_response:
        return error_response

    detail = get_route_detail(route_id)

    if not detail:
        return jsonify({'error': 'Route not found'}), 404

    return jsonify(detail)


@api_bp.route('/shapes/<route_id>')
def api_route_shapes(route_id):
    """Get GeoJSON for a route's shapes."""
    error_response = check_active_comparison()
    if error_response:
        return error_response

    geojson = get_route_shapes_geojson(route_id)
    return jsonify(geojson)


@api_bp.route('/stops')
def api_stops():
    """Get all stop comparisons as JSON."""
    error_response = check_active_comparison()
    if error_response:
        return error_response

    stops = get_stops_comparison()
    result = []

    for s in stops:
        stop_data = {
            'stop_id': s.stop_id,
            'status': s.status,
            'distance_moved': round(s.distance_moved, 1) if s.distance_moved else 0
        }

        if s.stop_2024:
            stop_data['stop_2024'] = {
                'stop_name': s.stop_2024.stop_name,
                'stop_lat': s.stop_2024.stop_lat,
                'stop_lon': s.stop_2024.stop_lon
            }

        if s.stop_2025:
            stop_data['stop_2025'] = {
                'stop_name': s.stop_2025.stop_name,
                'stop_lat': s.stop_2025.stop_lat,
                'stop_lon': s.stop_2025.stop_lon
            }

        result.append(stop_data)

    return jsonify(result)
