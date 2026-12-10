# GTFS Feed Comparison Tool

A small web app that compares two GTFS feeds, such as this year's schedule and
next year's, and shows what changed:

- routes added, removed or modified
- stops added, removed, moved or renamed
- trips on a typical weekday, Saturday and Sunday

You see the results on a dashboard, in a routes table, on a map for each route
and on a map of the changed stops.

## Requirements

- Python 3.13 (the version it's tested with).
- Two GTFS feeds as `.zip` files.
  - Each must contain `routes.txt`, `stops.txt`, `trips.txt` and `stop_times.txt`.
  - If present, `calendar.txt` and `calendar_dates.txt` are used for per-day trip counts, and `shapes.txt` to draw routes.
- Internet access in the browser, because the maps load Leaflet and OpenStreetMap tiles.

## Run it

```
git clone https://github.com/sumitbindra/GTFS_comparison.git
cd GTFS_comparison
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python run.py
```

On macOS or Linux, use `python3` and `.venv/bin/python` instead.
Then open http://localhost:5000.

All settings are optional. They are environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `HOST` | `127.0.0.1` | Address to listen on. `0.0.0.0` makes the app reachable from other computers. |
| `PORT` | `5000` | Port to listen on. |
| `FLASK_DEBUG` | `1` | Set to `0` to turn off the debugger and auto-reload. The debugger only runs while the app is local-only. |
| `SECRET_KEY` | random | Signs session cookies. When unset, a random key is created once and kept in `instance/secret_key`. |

The app has no login. Anyone who can reach it can view, create and delete
comparisons, so only change `HOST` on a network you trust.

### On a server

On Linux and macOS, `requirements.txt` also installs gunicorn. Comparisons are
built in a background thread of the app's process, so run one worker with
several threads:

```
FLASK_ENV=production gunicorn --workers 1 --threads 8 --bind 127.0.0.1:8000 run:app
```

## Using it

1. On the home page:
   - name the comparison
   - choose the two feeds
   - optionally, label each feed (the labels default to "Before" and "After")

   The two files together can be up to 200 MB (`MAX_CONTENT_LENGTH` in `app/config.py`).
2. A progress page follows the load. Two feeds of about 33 MB each take about 15 seconds.
3. When it's done, the dashboard opens.
   - **Routes** lists every route, with a page and map for each.
   - **Stops Map** shows every stop that changed.

Saved comparisons are listed on the home page (**Switch Comparison** in the
header), where you can open or delete them.

## How changes are decided

The first feed is called feed A and the second feed B.

**Routes** are matched by `route_id`.

- *Added*: only in feed B.
- *Removed*: only in feed A.
- *Modified*: in both feeds, and at least one of these changed:
  - the route's short or long name
  - the set of stops its trips serve
  - its trips on a typical weekday, Saturday or Sunday, by more than 10%
- *Unchanged*: none of the above.

**Stops** are matched by `stop_id`.

- *Added*: only in feed B.
- *Removed*: only in feed A.
- *Relocated*: moved more than 50 m, whether or not it was also renamed.
- *Renamed*: still within 50 m, with a different name.

**Trips** are compared on a typical weekday, Saturday and Sunday of each feed,
not as raw `trips.txt` counts, because feeds organize their services
differently. One feed may run a single weekday service; another may give each
day its own service. For each day type, the app:

1. groups the feed's dates by the services running on them
2. picks the group that covers the most dates, so holidays and one-off events don't count

The dashboard shows which dates were picked. If either feed has no calendar
data, the app compares raw `trips.txt` counts instead and says so.

The 50 m and 10% thresholds are constants at the top of
`app/services/comparison_engine.py`.

## Where data is kept

- `data/<name>.db`: each comparison is one SQLite file.
  - To back up or share a comparison, copy its file.
  - A comparison file copied into `data/` shows up on the home page.
- `uploads/`: uploaded feeds, kept only while a comparison is built. Leftovers
  from an interrupted load are removed at the next upload once they're a day old.
- `instance/secret_key`: the generated session key.

None of these are tracked by git.

Comparison files made by older versions of the app have two drawbacks:

- They have no calendar data, so they show raw trip counts.
- They hold a table that's no longer used.

To fix both, upload the two feeds again. The new file has per-day trip counts and is smaller.

## JSON API

The `GET` endpoints answer for the comparison selected in your session. That's
the one you last opened in the browser, or the one chosen with `POST /select/<name>`.

| Endpoint | Returns |
|---|---|
| `GET /api/comparisons` | Saved comparisons |
| `GET /api/summary` | Route and stop counts by status, trips per typical day and the dates picked |
| `GET /api/routes` | Every route with its status, change reasons and trip counts |
| `GET /api/routes/<route_id>` | One route: both versions, its stops in each feed and what changed |
| `GET /api/shapes/<route_id>` | The route's shapes in both feeds, as GeoJSON |
| `GET /api/stops` | Every stop with its status, both versions and the distance it moved |

Fields for the two feeds end in `_a` and `_b`, for example `trips_a`, `route_b`
and `stop_a`.

These requests change data:

- `POST /upload`
- `POST /select/<name>`
- `POST /api/comparisons/<name>/delete`

They must send the header `X-Requested-With: fetch`, which other websites can't add. For example:

```
curl -c cookies.txt -X POST -H "X-Requested-With: fetch" "http://localhost:5000/select/My%20comparison"
curl -b cookies.txt http://localhost:5000/api/summary
```

## Tests

```
.venv\Scripts\python -m unittest discover -s tests -t .
```

The tests build small synthetic feeds, so they need no data files.

## Project layout

```
run.py                      starts the development server
app/
  __init__.py               app setup, request checks, error handlers
  config.py                 settings, including the upload limit
  routes/                   pages (upload.py, main.py, comparison.py) and the JSON API (api.py)
  services/
    gtfs_loader.py          reads a GTFS zip into SQLite
    comparison_engine.py    decides what changed
    jobs.py                 builds a comparison in the background
    comparison_manager.py   finds, selects and deletes saved comparisons
    upload_service.py       saves and checks uploaded zips
  models/                   database schema and data classes
  templates/, static/       pages, styles and scripts
tests/                      unit tests
```
