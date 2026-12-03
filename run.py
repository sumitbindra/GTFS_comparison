"""Entry point for the GTFS Comparison Flask application."""
import os

from app import create_app

app = create_app()

if __name__ == '__main__':
    # Only this computer can reach the app unless HOST says otherwise (e.g. HOST=0.0.0.0
    # to share it on your network). The debugger can run code, so it only runs locally;
    # set FLASK_DEBUG=0 to turn it off.
    host = os.environ.get('HOST', '127.0.0.1')
    port = int(os.environ.get('PORT', '5000'))
    local_only = host in ('127.0.0.1', 'localhost', '::1')
    debug = local_only and os.environ.get('FLASK_DEBUG', '1') != '0'

    print("Starting GTFS Comparison Flask Application...")
    print(f"Open http://localhost:{port} in your browser")
    app.run(host=host, port=port, debug=debug)
