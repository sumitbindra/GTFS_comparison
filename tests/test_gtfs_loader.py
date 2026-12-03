"""Tests for loading GTFS feeds into a comparison database."""
import io
import os
import shutil
import sqlite3
import tempfile
import unittest
import zipfile

from app.models.database import FEED_A, FEED_B, init_db
from app.services.gtfs_loader import load_feed_with_callback, read_columns_from_zip
from tests.feeds import PATTERNS_A, PATTERNS_B, feed_a_tables, feed_b_tables, write_feed


class LoaderTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_route_stops_come_from_stop_times(self):
        db = os.path.join(self.tmp, 'test.db')
        init_db(db)
        load_feed_with_callback(FEED_A, write_feed(os.path.join(self.tmp, 'a.zip'), feed_a_tables()), db)
        load_feed_with_callback(FEED_B, write_feed(os.path.join(self.tmp, 'b.zip'), feed_b_tables()), db)

        conn = sqlite3.connect(db)
        try:
            tables = {name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            pairs = {feed: set(conn.execute('SELECT route_id, stop_id FROM route_stops WHERE feed_year = ?',
                                            (feed,)))
                     for feed in (FEED_A, FEED_B)}
        finally:
            conn.close()

        # The per-trip stop lists were never read, so they are no longer stored
        self.assertNotIn('trip_stops', tables)
        self.assertEqual(pairs[FEED_A], {(r, s) for r, stops in PATTERNS_A.items() for s in stops})
        self.assertEqual(pairs[FEED_B], {(r, s) for r, stops in PATTERNS_B.items() for s in stops})

    def test_read_columns_by_name(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as zf:
            # Byte order mark, columns in an unusual order, a padded header and a short row
            zf.writestr('stop_times.txt', '﻿stop_id, arrival_time,trip_id\nS1,06:00:00,T1\nS2\n')
        with zipfile.ZipFile(buffer) as zf:
            rows = list(read_columns_from_zip(zf, 'stop_times.txt', ('trip_id', 'stop_id', 'no_such_column')))
            missing = list(read_columns_from_zip(zf, 'shapes.txt', ('shape_id',)))
        self.assertEqual(rows, [('T1', 'S1', ''), ('', 'S2', '')])
        self.assertEqual(missing, [])


if __name__ == '__main__':
    unittest.main()
