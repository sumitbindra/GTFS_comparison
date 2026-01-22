"""Entry point for the GTFS Comparison Flask application."""
from app import create_app

app = create_app()

if __name__ == '__main__':
    print("Starting GTFS Comparison Flask Application...")
    print("Open http://localhost:5000 in your browser")
    print("Note: First startup will load GTFS data, which may take a moment.")
    app.run(host='0.0.0.0', port=5000, debug=True)
