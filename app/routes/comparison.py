"""Comparison view routes."""
from flask import Blueprint, render_template, abort, redirect, url_for

from ..services.comparison_engine import (
    get_routes_comparison,
    get_route_detail,
    get_stops_comparison
)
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

    routes = get_routes_comparison()
    return render_template('routes_comparison.html',
                           routes=routes,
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

    detail = get_route_detail(route_id)

    if not detail:
        abort(404)

    return render_template('route_detail.html',
                           route=detail,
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

    stops = get_stops_comparison()

    # Filter to only show changed stops for the initial view
    changed_stops = [s for s in stops if s.status != 'unchanged']

    return render_template('map_view.html',
                           stops=changed_stops,
                           all_stops=stops,
                           label1=label1,
                           label2=label2,
                           comparison_name=comparison_name)
