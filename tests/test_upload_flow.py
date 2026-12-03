"""Tests for the upload -> background load -> progress page flow."""
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from jinja2 import StrictUndefined

import app as app_package
from app import create_app
from app.services import comparison_manager, jobs, upload_service
from tests.feeds import feed_a_tables, feed_b_tables, write_feed

APP_HEADERS = {'X-Requested-With': 'fetch'}


class UploadFlowTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data_dir = os.path.join(self.tmp, 'data')
        self.upload_dir = os.path.join(self.tmp, 'uploads')
        os.makedirs(self.data_dir)
        os.makedirs(self.upload_dir)

        # Keep everything inside the temp folder, away from the real data/ and uploads/
        for patcher in (
            mock.patch.object(comparison_manager, 'DATA_FOLDER', self.data_dir),
            mock.patch.object(upload_service, 'UPLOAD_FOLDER', self.upload_dir),
            mock.patch.object(app_package, '_load_or_create_secret_key', return_value='test-secret'),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.zip_a = write_feed(os.path.join(self.tmp, 'a.zip'), feed_a_tables())
        self.zip_b = write_feed(os.path.join(self.tmp, 'b.zip'), feed_b_tables())
        broken = feed_b_tables()
        broken['stops.txt'][0]['stop_lat'] = 'not-a-number'
        self.zip_broken = write_feed(os.path.join(self.tmp, 'broken.zip'), broken)

        self.app = create_app()
        # A template that uses a name the page doesn't provide (e.g. a field that was renamed) fails
        self.app.jinja_env.undefined = StrictUndefined
        self.client = self.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def upload(self, name, zip1, zip2, filenames=('a.zip', 'b.zip')):
        with open(zip1, 'rb') as f1, open(zip2, 'rb') as f2:
            response = self.client.post('/upload', headers=APP_HEADERS, content_type='multipart/form-data', data={
                'comparison_name': name, 'label1': 'Sep', 'label2': 'Oct',
                'file1': (f1, filenames[0]), 'file2': (f2, filenames[1]),
            })
        # The test client puts a large request body in a temporary file and leaves it open
        response.request.environ['wsgi.input'].close()
        return response

    def create_comparison(self, name='Test'):
        response = self.upload(name, self.zip_a, self.zip_b)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        job_id = response.get_json()['session_id']
        self.assertEqual(self.wait_for(job_id).status, 'complete')
        self.client.get(f'/complete/{job_id}')  # makes it the active comparison

    def wait_for(self, job_id):
        deadline = time.time() + 60
        while jobs.get_job(job_id).status == 'running':
            self.assertLess(time.time(), deadline, 'job did not finish')
            time.sleep(0.05)
        return jobs.get_job(job_id)

    def stream_events(self, job_id):
        body = self.client.get(f'/process/{job_id}/stream').get_data(as_text=True)
        return [json.loads(line[len('data: '):]) for line in body.splitlines() if line.startswith('data: ')]

    def test_upload_loads_once_however_often_progress_is_watched(self):
        with mock.patch.object(jobs, 'load_feed_with_callback', wraps=jobs.load_feed_with_callback) as loader:
            response = self.upload('Test', self.zip_a, self.zip_b)
            self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
            job_id = response.get_json()['session_id']

            # Watching progress twice (a refresh or a second tab) must not start another load
            for _ in range(2):
                self.assertEqual(self.stream_events(job_id)[-1]['type'], 'complete')
            self.assertEqual(self.wait_for(job_id).status, 'complete')
            self.assertEqual(loader.call_count, 2)  # one call per feed

        self.assertTrue(os.path.exists(os.path.join(self.data_dir, 'Test.db')))
        self.assertFalse(os.path.exists(os.path.join(self.data_dir, 'Test.db.partial')))
        self.assertFalse(os.path.exists(os.path.join(self.upload_dir, job_id)))

        # Completing makes it the active comparison, and every page renders
        response = self.client.get(f'/complete/{job_id}', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('Weekday', response.get_data(as_text=True))
        for url in ('/compare/routes', '/compare/stops', '/compare/route/R1', '/compare/route/R3',
                    '/api/summary', '/api/routes', '/api/routes/R4', '/api/stops', '/api/shapes/R1'):
            self.assertEqual(self.client.get(url).status_code, 200, url)

        summary = self.client.get('/api/summary').get_json()
        self.assertEqual(summary['trip_basis'], 'service_day')
        self.assertEqual(summary['trips']['weekday'], {'a': 31, 'b': 25, 'change': -6, 'change_pct': -19.4})

    def test_api_names_the_feeds_a_and_b(self):
        self.create_comparison()

        summary = self.client.get('/api/summary').get_json()
        self.assertEqual((summary['total_trips_a'], summary['total_trips_b']), (142, 43))
        self.assertEqual(summary['typical_days']['a']['weekday']['date'], '2025-09-01')
        self.assertEqual(summary['typical_days']['b']['weekday']['service_ids'], ['WK'])

        routes = {r['route_id']: r for r in self.client.get('/api/routes').get_json()}
        self.assertEqual(routes['R5']['route_a']['route_long_name'], 'Elm')
        self.assertEqual(routes['R5']['route_b']['route_long_name'], 'Elm Express')
        self.assertNotIn('route_a', routes['R3'])
        # An added route has no percentage change (it used to say 0.0)
        self.assertEqual((routes['R3']['trips_a'], routes['R3']['trip_change_pct']), (0, None))

        detail = self.client.get('/api/routes/R4').get_json()
        self.assertEqual([s['stop_id'] for s in detail['stops_a']], ['S1', 'S6'])
        self.assertEqual([s['stop_id'] for s in detail['stops_b']], ['S1', 'S5'])
        self.assertNotIn('feed_year', detail['route_a'])

        stops = {s['stop_id']: s for s in self.client.get('/api/stops').get_json()}
        self.assertEqual((stops['S2']['stop_a']['stop_name'], stops['S2']['stop_b']['stop_name']),
                         ('Oak St', 'Oak St Station'))

        shapes = self.client.get('/api/shapes/R1').get_json()
        self.assertEqual(sorted(f['properties']['feed'] for f in shapes['features']), ['a', 'b'])

    def test_zip_extension_in_capitals(self):
        response = self.upload('Test', self.zip_a, self.zip_b, filenames=('SEP.ZIP', 'Oct.Zip'))
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.wait_for(response.get_json()['session_id'])

        response = self.upload('Other', self.zip_a, self.zip_b, filenames=('sep.zip', 'oct.txt'))
        self.assertEqual(response.status_code, 400)

    def test_upload_over_the_limit_gets_a_clear_message(self):
        self.app.config['MAX_CONTENT_LENGTH'] = 3 * 1024 * 1024
        # The page tells its script the limit, so it can warn before uploading
        self.assertIn('data-max-upload-bytes="3145728"', self.client.get('/').get_data(as_text=True))

        big = os.path.join(self.tmp, 'big.zip')
        with open(big, 'wb') as f:
            f.write(os.urandom(4 * 1024 * 1024))
        response = self.upload('Test', big, self.zip_b)
        self.assertEqual(response.status_code, 413)
        self.assertIn('limit is 3 MB', response.get_json()['error'])
        self.assertEqual(os.listdir(self.upload_dir), [])

    def test_failed_load_leaves_nothing_behind(self):
        response = self.upload('Test', self.zip_a, self.zip_broken)
        job_id = response.get_json()['session_id']
        self.assertEqual(self.wait_for(job_id).status, 'error')

        events = self.stream_events(job_id)
        self.assertEqual(events[-1]['type'], 'error')
        self.assertIn('not-a-number', events[-1]['message'])
        self.assertEqual(os.listdir(self.data_dir), [])  # no .db, no .partial
        self.assertEqual(comparison_manager.list_comparisons(), [])

        # The name is free to use again
        response = self.upload('Test', self.zip_a, self.zip_b)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(self.wait_for(response.get_json()['session_id']).status, 'complete')

    def test_name_cannot_be_taken_twice(self):
        first = self.upload('Test', self.zip_a, self.zip_b)
        second = self.upload('Test', self.zip_a, self.zip_b)  # while loading, or after
        self.assertEqual(second.status_code, 400)
        self.assertIn('already exists', second.get_json()['error'])
        self.wait_for(first.get_json()['session_id'])

    def test_unknown_job(self):
        self.assertEqual(self.client.get('/process/nope').status_code, 302)
        self.assertEqual(self.stream_events('nope')[-1]['type'], 'error')

    def test_deleting_the_active_comparison(self):
        self.create_comparison()
        self.assertEqual(self.client.get('/dashboard/').status_code, 200)

        response = self.client.post('/api/comparisons/Test/delete', headers=APP_HEADERS)
        self.assertEqual(response.get_json(), {'success': True})
        self.assertEqual(comparison_manager.list_comparisons(), [])
        # Nothing is selected any more, so the dashboard sends you to the home page
        self.assertEqual(self.client.get('/dashboard/').status_code, 302)

    def test_changes_need_the_app_header(self):
        self.assertEqual(self.client.post('/select/x').status_code, 403)
        self.assertEqual(self.client.post('/api/comparisons/x/delete').status_code, 403)
        self.assertEqual(self.client.post('/select/x', headers=APP_HEADERS).status_code, 404)


if __name__ == '__main__':
    unittest.main()
