"""Main routes for the dashboard."""
from flask import Blueprint, render_template, redirect, url_for

from ..services.comparison_engine import get_comparison
from ..services.comparison_manager import get_active_comparison, get_active_db_path
from ..models.database import get_feed_labels, get_comparison_name

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    """Dashboard page with summary statistics."""
    # Check if there's an active comparison
    active_name = get_active_comparison()
    if not active_name:
        # Redirect to landing page if no comparison selected
        return redirect(url_for('upload.landing'))

    db_path = get_active_db_path()
    if not db_path:
        return redirect(url_for('upload.landing'))

    # Get feed labels and comparison name
    label1, label2 = get_feed_labels(db_path)
    comparison_name = get_comparison_name(db_path)

    comparison = get_comparison(db_path)

    # Get list of routes for the dropdown
    route_list = []
    for r in comparison.routes:
        route_info = r.route_2025 or r.route_2024
        if route_info:
            route_list.append({
                'route_id': r.route_id,
                'display_name': route_info.display_name,
                'status': r.status
            })

    return render_template('index.html',
                           summary=comparison.summary,
                           day_types=comparison.day_types,
                           routes=route_list,
                           label1=label1,
                           label2=label2,
                           comparison_name=comparison_name,
                           active_comparison=active_name)
