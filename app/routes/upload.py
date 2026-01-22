"""Upload routes for GTFS file handling."""
import json
import queue
import threading
from flask import Blueprint, render_template, request, redirect, url_for, jsonify, Response, session, current_app

from ..services.upload_service import (
    generate_session_id, save_uploaded_file, validate_gtfs_zip,
    cleanup_session, get_file_path
)
from ..services.comparison_manager import (
    list_comparisons, comparison_exists, delete_comparison,
    set_active_comparison, get_active_comparison, get_comparison_path,
    sanitize_name
)
from ..models.database import (
    init_db, set_feed_labels, set_comparison_name, clear_all_data
)


upload_bp = Blueprint('upload', __name__)

# Store progress queues for SSE
progress_queues = {}
# Store completion data for setting session after redirect
completion_data = {}


@upload_bp.route('/')
def landing():
    """Landing page with create new OR select existing."""
    comparisons = list_comparisons()
    active = get_active_comparison()
    return render_template('landing.html', comparisons=comparisons, active_comparison=active)


@upload_bp.route('/upload', methods=['POST'])
def upload_files():
    """Handle file uploads, validate, and save to temp storage."""
    # Get form data
    comparison_name = request.form.get('comparison_name', '').strip()
    label1 = request.form.get('label1', 'Before').strip()
    label2 = request.form.get('label2', 'After').strip()
    file1 = request.files.get('file1')
    file2 = request.files.get('file2')

    # Validate comparison name
    if not comparison_name:
        return jsonify({'error': 'Comparison name is required'}), 400

    sanitized_name = sanitize_name(comparison_name)
    if not sanitized_name:
        return jsonify({'error': 'Invalid comparison name'}), 400

    if comparison_exists(sanitized_name):
        return jsonify({'error': f'A comparison named "{sanitized_name}" already exists'}), 400

    # Validate files
    if not file1 or not file2:
        return jsonify({'error': 'Both GTFS files are required'}), 400

    if not file1.filename.endswith('.zip') or not file2.filename.endswith('.zip'):
        return jsonify({'error': 'Files must be ZIP files'}), 400

    # Generate session and save files
    session_id = generate_session_id()

    try:
        # Save files
        file1_path = save_uploaded_file(file1, session_id, 'feed1.zip')
        file2_path = save_uploaded_file(file2, session_id, 'feed2.zip')

        # Validate GTFS content
        valid1, missing1, found1 = validate_gtfs_zip(file1_path)
        if not valid1:
            cleanup_session(session_id)
            return jsonify({
                'error': f'First file is not a valid GTFS feed. Missing: {", ".join(missing1)}'
            }), 400

        valid2, missing2, found2 = validate_gtfs_zip(file2_path)
        if not valid2:
            cleanup_session(session_id)
            return jsonify({
                'error': f'Second file is not a valid GTFS feed. Missing: {", ".join(missing2)}'
            }), 400

        # Store session data
        session['upload_session_id'] = session_id
        session['comparison_name'] = sanitized_name
        session['label1'] = label1 or 'Before'
        session['label2'] = label2 or 'After'

        return jsonify({
            'success': True,
            'session_id': session_id,
            'redirect': url_for('upload.process', session_id=session_id)
        })

    except Exception as e:
        cleanup_session(session_id)
        return jsonify({'error': str(e)}), 500


@upload_bp.route('/process/<session_id>')
def process(session_id):
    """Processing page with progress UI."""
    comparison_name = session.get('comparison_name', 'Comparison')
    label1 = session.get('label1', 'Before')
    label2 = session.get('label2', 'After')

    return render_template('processing.html',
                           session_id=session_id,
                           comparison_name=comparison_name,
                           label1=label1,
                           label2=label2)


@upload_bp.route('/process/<session_id>/stream')
def process_stream(session_id):
    """SSE endpoint for real-time progress."""
    comparison_name = session.get('comparison_name', 'Comparison')
    label1 = session.get('label1', 'Before')
    label2 = session.get('label2', 'After')

    # Create a queue for this session
    q = queue.Queue()
    progress_queues[session_id] = q

    # Get the redirect URL while we have request context
    redirect_url = url_for('upload.complete', session_id=session_id)

    def generate():
        try:
            # Start processing in background thread
            thread = threading.Thread(
                target=process_gtfs_files,
                args=(session_id, comparison_name, label1, label2, q, redirect_url)
            )
            thread.start()

            # Stream progress updates
            while True:
                try:
                    message = q.get(timeout=60)
                    if message.get('type') == 'complete':
                        yield f"data: {json.dumps(message)}\n\n"
                        break
                    elif message.get('type') == 'error':
                        yield f"data: {json.dumps(message)}\n\n"
                        break
                    else:
                        yield f"data: {json.dumps(message)}\n\n"
                except queue.Empty:
                    # Send keepalive
                    yield f"data: {json.dumps({'type': 'keepalive'})}\n\n"

            thread.join()
        finally:
            # Cleanup
            progress_queues.pop(session_id, None)

    return Response(
        generate(),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'X-Accel-Buffering': 'no'
        }
    )


@upload_bp.route('/complete/<session_id>')
def complete(session_id):
    """Completion handler - sets session and redirects to dashboard."""
    # Check if this session completed successfully
    if session_id in completion_data:
        comparison_name = completion_data.pop(session_id)
        set_active_comparison(comparison_name)

    return redirect(url_for('main.index'))


def process_gtfs_files(session_id, comparison_name, label1, label2, progress_queue, redirect_url):
    """Process GTFS files and send progress updates."""
    from ..services.gtfs_loader import load_feed_with_callback

    file1_path = get_file_path(session_id, 'feed1.zip')
    file2_path = get_file_path(session_id, 'feed2.zip')

    if not file1_path or not file2_path:
        progress_queue.put({
            'type': 'error',
            'message': 'Upload files not found'
        })
        return

    # Get database path for this comparison
    db_path = get_comparison_path(comparison_name)

    try:
        # Step 1: Initialize database
        progress_queue.put({
            'type': 'progress',
            'step': 1,
            'total_steps': 13,
            'message': 'Validating files...'
        })

        init_db(db_path)

        # Step 2: Clear existing data
        progress_queue.put({
            'type': 'progress',
            'step': 2,
            'total_steps': 13,
            'message': 'Clearing existing data...'
        })

        clear_all_data(db_path)

        # Store metadata
        set_comparison_name(comparison_name, db_path)
        set_feed_labels(label1, label2, db_path)

        # Define callback for progress updates
        def make_callback(feed_num, label):
            base_step = 3 if feed_num == 1 else 8

            def callback(step_name, detail=None):
                step_map = {
                    'routes': 0,
                    'stops': 1,
                    'trips': 2,
                    'stop_times': 3,
                    'shapes': 4
                }
                step_offset = step_map.get(step_name, 0)
                message = f'Loading {label} {step_name}...'
                if detail:
                    message += f' ({detail})'

                progress_queue.put({
                    'type': 'progress',
                    'step': base_step + step_offset,
                    'total_steps': 13,
                    'message': message
                })

            return callback

        # Load first feed (feed_year=2024 for compatibility)
        load_feed_with_callback(
            2024, file1_path, db_path,
            callback=make_callback(1, label1)
        )

        # Load second feed (feed_year=2025 for compatibility)
        load_feed_with_callback(
            2025, file2_path, db_path,
            callback=make_callback(2, label2)
        )

        # Step 13: Complete
        progress_queue.put({
            'type': 'progress',
            'step': 13,
            'total_steps': 13,
            'message': 'Complete! Redirecting...'
        })

        # Store completion data so the redirect handler can set the session
        completion_data[session_id] = comparison_name

        # Cleanup temp files
        cleanup_session(session_id)

        # Signal completion with redirect URL
        progress_queue.put({
            'type': 'complete',
            'redirect': redirect_url
        })

    except Exception as e:
        progress_queue.put({
            'type': 'error',
            'message': str(e)
        })
        # Try to cleanup on error
        try:
            cleanup_session(session_id)
        except Exception:
            pass


@upload_bp.route('/select/<comparison_name>', methods=['POST'])
def select_comparison(comparison_name):
    """Set active comparison and redirect to dashboard."""
    if not comparison_exists(comparison_name):
        return jsonify({'error': 'Comparison not found'}), 404

    set_active_comparison(comparison_name)
    return jsonify({
        'success': True,
        'redirect': url_for('main.index')
    })


@upload_bp.route('/api/comparisons')
def api_list_comparisons():
    """List saved comparisons (JSON)."""
    comparisons = list_comparisons()
    return jsonify(comparisons)


@upload_bp.route('/api/comparisons/<name>/delete', methods=['POST'])
def api_delete_comparison(name):
    """Delete a saved comparison."""
    if not comparison_exists(name):
        return jsonify({'error': 'Comparison not found'}), 404

    # If deleting the active comparison, clear it
    if get_active_comparison() == name:
        session.pop('active_comparison', None)

    success = delete_comparison(name)
    if success:
        return jsonify({'success': True})
    else:
        return jsonify({'error': 'Failed to delete comparison'}), 500
