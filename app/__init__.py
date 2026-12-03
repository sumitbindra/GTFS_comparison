"""Flask application factory."""
import os
import re
import secrets

from flask import Flask, jsonify, request
from markupsafe import Markup, escape
from werkzeug.exceptions import RequestEntityTooLarge

from .config import config
from .models.gtfs_models import DAY_TYPE_LABELS


def create_app(config_name=None):
    """Create and configure the Flask application."""
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')

    app = Flask(__name__)
    app.config.from_object(config.get(config_name, config['default']))

    base_dir = os.path.dirname(os.path.dirname(__file__))
    if not app.config.get('SECRET_KEY'):
        app.config['SECRET_KEY'] = _load_or_create_secret_key(
            os.path.join(base_dir, 'instance', 'secret_key'))

    # Ensure upload and data folders exist
    upload_folder = os.path.join(base_dir, 'uploads')
    data_folder = os.path.join(base_dir, 'data')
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

    @app.before_request
    def require_app_header_on_writes():
        """Refuse uploads, loads and deletes that don't come from the app's own pages.

        The app's scripts send X-Requested-With. Another website can't add that
        header to a request aimed at this app (the browser would first ask this
        app's permission, which it never grants), so a malicious page can't
        delete comparisons through your browser.
        """
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and \
                request.headers.get('X-Requested-With') != 'fetch':
            return jsonify({'error': 'Changes must be made from the app'}), 403
        return None

    @app.context_processor
    def inject_day_labels():
        return {'day_labels': DAY_TYPE_LABELS}

    @app.template_filter('breakable')
    def breakable(text):
        """Escape text and let it wrap after . _ - / so labels like "feed_2025.zip" fit narrow columns."""
        return Markup(re.sub(r'([._/-])', r'\1<wbr>', str(escape(text))))

    @app.errorhandler(RequestEntityTooLarge)
    def upload_too_large(error):
        limit_mb = app.config['MAX_CONTENT_LENGTH'] // (1024 * 1024)
        return jsonify({
            'error': f'These files are too large to upload: the limit is {limit_mb} MB '
                     f'for both feeds together.'
        }), 413

    return app


def _load_or_create_secret_key(path):
    """Return a random secret key stored in instance/ (git-ignored), creating it once.

    Keeping it in a file means sessions survive restarts; generating it means
    there is no well-known default key anyone could use to forge sessions.
    """
    try:
        with open(path) as f:
            key = f.read().strip()
        if key:
            return key
    except FileNotFoundError:
        pass

    os.makedirs(os.path.dirname(path), exist_ok=True)
    key = secrets.token_hex(32)
    with open(path, 'w') as f:
        f.write(key)
    return key
