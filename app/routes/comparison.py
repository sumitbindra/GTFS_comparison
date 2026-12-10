"""Comparison view routes."""
from flask import Blueprint, render_template, abort, redirect, url_for

from ..services.comparison_engine import get_comparison, get_route_detail, stop_bounds
from ..services.comparison_manager import get_active_comparison, get_active_db_path
from ..models.database import get_feed_labels, get_comparison_name

comparison_bp = Blueprint('comparison', __name__)


def check_active_comparison():
    """Check if there's an active comparison, redirect to landing if not."""
    if not get_active_comparison():
        return redirect(url_for('upload.landing'))
    if not get_active_db_path():
        return redirect(url_for('upload.landing'))
    return None


@comparison_bp.route('/routes')
def routes_comparison():
    """Routes comparison table page."""
    redirect_response = check_active_comparison()
    if redirect_response:
        return redirect_response

    db_path = get_active_db_path()
    label1, label2 = get_feed_labels(db_path)
    comparison_name = get_comparison_name(db_path)

    comparison = get_comparison(db_path)
    return render_template('routes_comparison.html',
                           routes=comparison.routes,
                           day_types=comparison.day_types,
                           trip_basis=comparison.summary.trip_basis,
                           label1=label1,
                           label2=label2,
                           comparison_name=comparison_name)


@comparison_bp.route('/route/<route_id>')
def route_detail(route_id):
    """Single route detail page with map."""
    redirect_response = check_active_comparison()
    if redirect_response:
        return redirect_response

    db_path = get_active_db_path()
    label1, label2 = get_feed_labels(db_path)
    comparison_name = get_comparison_name(db_path)

    detail = get_route_detail(db_path, route_id)

    if not detail:
        abort(404)

    comparison = get_comparison(db_path)
    return render_template('route_detail.html',
                           route=detail,
                           day_types=comparison.day_types,
                           trip_basis=comparison.summary.trip_basis,
                           label1=label1,
                           label2=label2,
                           comparison_name=comparison_name)


@comparison_bp.route('/stops')
def stops_comparison():
    """Stops comparison page with map."""
    redirect_response = check_active_comparison()
    if redirect_response:
        return redirect_response

    db_path = get_active_db_path()
    label1, label2 = get_feed_labels(db_path)
    comparison_name = get_comparison_name(db_path)

    comparison = get_comparison(db_path)

    # Only changed stops go on the map and in the list
    changed_stops = [s for s in comparison.stops if s.status != 'unchanged']

    return render_template('map_view.html',
                           stops=changed_stops,
                           # The map zooms to the changed stops, or to the whole network if none changed
                           network_bounds=stop_bounds(comparison.stops),
                           summary=comparison.summary,
                           label1=label1,
                           label2=label2,
                           comparison_name=comparison_name)
