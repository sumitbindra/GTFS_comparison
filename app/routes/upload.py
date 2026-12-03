"""Upload routes for GTFS file handling."""
import json

from flask import Blueprint, render_template, request, redirect, url_for, jsonify, Response, session

from ..services import jobs
from ..services.upload_service import (
    generate_session_id, save_uploaded_file, validate_gtfs_zip,
    cleanup_session, cleanup_old_sessions
)
from ..services.comparison_manager import (
    list_comparisons, comparison_exists, delete_comparison,
    set_active_comparison, get_active_comparison, sanitize_name
)


upload_bp = Blueprint('upload', __name__)

# How often an idle progress stream sends a keepalive comment
KEEPALIVE_SECONDS = 15


@upload_bp.route('/')
def landing():
    """Landing page with create new OR select existing."""
    comparisons = list_comparisons()
    active = get_active_comparison()
    return render_template('landing.html', comparisons=comparisons, active_comparison=active,
                           running_jobs=jobs.running_jobs())


@upload_bp.route('/upload', methods=['POST'])
def upload_files():
    """Validate and save the uploaded feeds, then start building the comparison."""
    # Get form data
    comparison_name = request.form.get('comparison_name', '').strip()
    label1 = request.form.get('label1', '').strip() or 'Before'
    label2 = request.form.get('label2', '').strip() or 'After'
    file1 = request.files.get('file1')
    file2 = request.files.get('file2')

    # Validate comparison name
    if not comparison_name:
        return jsonify({'error': 'Comparison name is required'}), 400

    sanitized_name = sanitize_name(comparison_name)
    if not sanitized_name:
        return jsonify({'error': 'Invalid comparison name'}), 400

    if comparison_exists(sanitized_name) or jobs.is_name_in_use(sanitized_name):
        return jsonify({'error': f'A comparison named "{sanitized_name}" already exists'}), 400

    # Validate files
    if not file1 or not file2:
        return jsonify({'error': 'Both GTFS files are required'}), 400

    if not file1.filename.endswith('.zip') or not file2.filename.endswith('.zip'):
        return jsonify({'error': 'Files must be ZIP files'}), 400

    # Remove uploads abandoned by earlier runs (e.g. the server stopped mid-load)
    cleanup_old_sessions(skip={job.id for job in jobs.running_jobs()})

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

        job = jobs.start_comparison_job(session_id, sanitized_name, label1, label2,
                                        file1_path, file2_path)

    except jobs.NameInUseError as e:
        cleanup_session(session_id)
        return jsonify({'error': str(e)}), 400

    except Exception as e:
        cleanup_session(session_id)
        return jsonify({'error': str(e)}), 500

    return jsonify({
        'success': True,
        'session_id': job.id,
        'redirect': url_for('upload.process', job_id=job.id)
    })


@upload_bp.route('/process/<job_id>')
def process(job_id):
    """Processing page with progress UI."""
    job = jobs.get_job(job_id)
    if job is None:
        return redirect(url_for('upload.landing'))
    return render_template('processing.html', job=job)


@upload_bp.route('/process/<job_id>/stream')
def process_stream(job_id):
    """SSE endpoint for real-time progress. It only watches the job, never starts one."""
    job = jobs.get_job(job_id)
    complete_url = url_for('upload.complete', job_id=job_id)

    def event(data):
        return f"data: {json.dumps(data)}\n\n"

    def generate():
        if job is None:
            yield event({
                'type': 'error',
                'message': 'This upload is no longer being processed (the server may have '
                           'restarted). Please upload the feeds again.'
            })
            return

        seen_version = -1
        while True:
            state = job.wait_for_update(seen_version, timeout=KEEPALIVE_SECONDS)
            if state is None:
                yield ": keepalive\n\n"
                continue
            seen_version = state['version']

            if state['status'] == 'complete':
                yield event({'type': 'complete', 'redirect': complete_url})
                return
            if state['status'] == 'error':
                yield event({'type': 'error', 'message': state['error']})
                return
            yield event({
                'type': 'progress',
                'step': state['step'],
                'total_steps': state['total_steps'],
                'message': state['message']
            })

    return Response(
        generate(),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'X-Accel-Buffering': 'no'
        }
    )


@upload_bp.route('/complete/<job_id>')
def complete(job_id):
    """Completion handler - sets session and redirects to dashboard."""
    job = jobs.get_job(job_id)
    if job is not None and job.status == 'complete':
        set_active_comparison(job.comparison_name)
        return redirect(url_for('main.index'))
    return redirect(url_for('upload.landing'))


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
