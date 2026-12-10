"""Tests for trip counting by service day and for consistent route/stop statuses."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from collections import Counter
from datetime import date

from app.models.database import FEED_A, FEED_B, init_db
from app.services.comparison_engine import get_comparison, get_route_detail
from app.services.gtfs_loader import load_feed_with_callback
from tests.feeds import feed_a_tables, feed_b_tables, write_feed


class ComparisonEngineTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        zip_a = write_feed(os.path.join(cls.tmp, 'a.zip'), feed_a_tables())
        zip_b = write_feed(os.path.join(cls.tmp, 'b.zip'), feed_b_tables())
        cls.db_path = os.path.join(cls.tmp, 'test.db')
        init_db(cls.db_path)
        load_feed_with_callback(FEED_A, zip_a, cls.db_path)
        load_feed_with_callback(FEED_B, zip_b, cls.db_path)
        cls.comparison = get_comparison(cls.db_path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_trips_are_compared_per_typical_day(self):
        summary = self.comparison.summary
        self.assertEqual(summary.trip_basis, 'service_day')
        self.assertEqual(self.comparison.day_types, ('weekday', 'saturday', 'sunday'))
        self.assertEqual((summary.trips['weekday'].a, summary.trips['weekday'].b), (31, 25))
        self.assertEqual((summary.trips['saturday'].a, summary.trips['saturday'].b), (10, 10))
        self.assertEqual((summary.trips['sunday'].a, summary.trips['sunday'].b), (8, 8))
        # Raw trips.txt rows differ wildly only because feed A repeats every weekday trip 4 times
        self.assertEqual((summary.trips['all'].a, summary.trips['all'].b), (142, 43))

    def test_typical_days_outvote_holidays_and_single_day_services(self):
        a, b = self.comparison.summary.service_days_a, self.comparison.summary.service_days_b
        # Feed A: Monday-Tuesday service runs on 8 of 20 weekdays, more than We/Th/Fr (4 each)
        self.assertEqual(a['weekday'].service_ids, ('MoTu',))
        self.assertEqual(a['weekday'].date, date(2025, 9, 1))
        self.assertEqual((a['weekday'].matching_dates, a['weekday'].total_dates), (8, 20))
        # Feed B: Thanksgiving Monday runs Sunday service and is outvoted 22 to 1
        self.assertEqual(b['weekday'].service_ids, ('WK',))
        self.assertEqual((b['weekday'].matching_dates, b['weekday'].total_dates), (22, 23))
        self.assertEqual(b['saturday'].date, date(2025, 10, 4))
        self.assertEqual(b['sunday'].service_ids, ('SUN',))

    def test_route_statuses_and_reasons(self):
        routes = {r.route_id: r for r in self.comparison.routes}
        self.assertEqual(routes['R1'].status, 'unchanged')
        self.assertEqual(routes['R2'].status, 'removed')
        self.assertEqual(routes['R3'].status, 'added')
        self.assertEqual((routes['R4'].status, routes['R4'].change_reasons), ('modified', ['stops']))
        self.assertEqual((routes['R5'].status, routes['R5'].change_reasons), ('modified', ['name']))
        self.assertEqual((routes['R6'].status, routes['R6'].change_reasons), ('modified', ['weekday trips']))
        self.assertEqual((routes['R6'].trips['weekday'].a, routes['R6'].trips['weekday'].b), (10, 5))

    def test_stop_statuses(self):
        stops = {s.stop_id: s for s in self.comparison.stops}
        self.assertEqual({sid: s.status for sid, s in stops.items()}, {
            'S1': 'unchanged', 'S2': 'relocated', 'S3': 'renamed',
            'S4': 'removed', 'S5': 'added', 'S6': 'unchanged',
        })
        self.assertTrue(stops['S2'].renamed)  # moved and renamed: one status, rename kept
        self.assertAlmostEqual(stops['S2'].distance_moved, 100, delta=2)

    def test_summary_counts_match_the_lists(self):
        summary = self.comparison.summary
        routes = Counter(r.status for r in self.comparison.routes)
        stops = Counter(s.status for s in self.comparison.stops)
        self.assertEqual(
            (summary.routes_added, summary.routes_removed, summary.routes_modified, summary.routes_unchanged),
            (routes['added'], routes['removed'], routes['modified'], routes['unchanged']))
        self.assertEqual(
            (summary.stops_added, summary.stops_removed, summary.stops_relocated, summary.stops_renamed),
            (stops['added'], stops['removed'], stops['relocated'], stops['renamed']))
        self.assertEqual((summary.routes_modified, summary.routes_unchanged), (3, 1))

    def test_route_detail_uses_the_same_statuses(self):
        r1 = get_route_detail(self.db_path, 'R1')
        self.assertEqual([s['stop_id'] for s in r1['stops_relocated']], ['S2'])
        self.assertEqual(r1['stops_relocated'][0]['old_name'], 'Oak St')
        self.assertTrue(r1['stops_relocated'][0]['renamed'])
        self.assertEqual(r1['trips']['weekday'], {'a': 10, 'b': 10, 'change': 0, 'change_pct': 0.0})

        r4 = get_route_detail(self.db_path, 'R4')
        self.assertEqual([s['stop_id'] for s in r4['stops_added']], ['S5'])
        self.assertEqual([s['stop_id'] for s in r4['stops_removed']], ['S6'])

        r5 = get_route_detail(self.db_path, 'R5')
        self.assertEqual([(s['stop_id'], s['old_name']) for s in r5['stops_renamed']], [('S3', 'Elm St')])

        self.assertIsNone(get_route_detail(self.db_path, 'nope'))

    def test_old_databases_fall_back_to_raw_counts(self):
        # Comparisons created before this change have no calendar tables
        old_db = os.path.join(self.tmp, 'old.db')
        shutil.copy(self.db_path, old_db)
        with sqlite3.connect(old_db) as conn:
            conn.execute('DROP TABLE calendar')
            conn.execute('DROP TABLE calendar_dates')
        conn.close()

        comparison = get_comparison(old_db)
        self.assertEqual(comparison.summary.trip_basis, 'raw')
        self.assertEqual(comparison.day_types, ('all',))
        self.assertEqual((comparison.summary.trips['all'].a, comparison.summary.trips['all'].b), (142, 43))
        statuses = Counter(r.status for r in comparison.routes)
        self.assertEqual(comparison.summary.routes_modified, statuses['modified'])


if __name__ == '__main__':
    unittest.main()
