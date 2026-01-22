"""Flask application factory."""
import os
from flask import Flask, redirect, url_for, session

from .config import config


def create_app(config_name=None):
    """Create and configure the Flask application."""
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')

    app = Flask(__name__)
    app.config.from_object(config.get(config_name, config['default']))

    # Ensure upload and data folders exist
    upload_folder = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'uploads')
    data_folder = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data')
    os.makedirs(upload_folder, exist_ok=True)
    os.makedirs(data_folder, exist_ok=True)

    # Register blueprints
    from .routes.main import main_bp
    from .routes.api import api_bp
    from .routes.comparison import comparison_bp
    from .routes.upload import upload_bp

    # Upload blueprint handles landing page at root
    app.register_blueprint(upload_bp)
    app.register_blueprint(main_bp, url_prefix='/dashboard')
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(comparison_bp, url_prefix='/compare')

    # Redirect old root to landing page
    @app.route('/old-dashboard')
    def old_dashboard_redirect():
        return redirect(url_for('main.index'))

    return app
