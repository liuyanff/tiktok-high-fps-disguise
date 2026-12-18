import unittest

from job_query import query_jobs


class JobQueryTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            dict(id='a', created=3, status='done', name='旅行.MP4', options=dict(engine='ai')),
            dict(id='b', created=3, status='done', name='旅行.mp4', options=dict(engine='standard')),
            dict(id='c', created=4, status='done', name='旅行.mp4', options=dict(engine='interpolate')),
            dict(id='d', created=5, status='failed', name='公园.mp4', options=dict(engine='ai')),
            dict(id='e', created=6, status='canceled', name='旅行.mp4', options=dict(engine='ai')),
            dict(id='f', created=7, status='running', name='River.mp4', options=dict(engine='ai')),
            dict(id='g', created=8, status='queued', name='River.mp4', options=dict(engine='standard')),
            dict(id='h', created=9, status='canceling', name='River.mp4', options=dict(engine='interpolate')),
        ]

    def test_filter_before_paging_and_stable_ties(self):
        for offset, expected in enumerate(['b', 'a']):
            page, total, counts = query_jobs(self.records, status='done', query='  旅行.Mp4  ',
                                             kind='enhance', offset=offset, limit=1)
            self.assertEqual([record['id'] for record in page], [expected])
            self.assertEqual(total, 2)
            self.assertEqual(counts, dict(all=8, active=3, done=3, failed=2))

    def test_grouped_status_and_search(self):
        page, total, _ = query_jobs(self.records, status='active', query='riV')
        self.assertEqual(total, 3)
        self.assertEqual([record['id'] for record in page], ['h', 'g', 'f'])
        page, total, _ = query_jobs(self.records, status='failed')
        self.assertEqual([record['id'] for record in page], ['e', 'd'])
        self.assertEqual(total, 2)
        page, total, _ = query_jobs(self.records, kind='interpolate', offset=10)
        self.assertEqual(page, [])
        self.assertEqual(total, 2)

    def test_browser_only_filter_still_counts_server_jobs(self):
        page, total, counts = query_jobs(self.records, kind='frames')
        self.assertEqual((page, total), ([], 0))
        self.assertEqual(counts['all'], 8)

    def test_invalid_filters_and_bounds(self):
        for values in [dict(status='bogus'), dict(kind='bogus'), dict(limit=201),
                       dict(limit=0), dict(offset=-1)]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                query_jobs(self.records, **values)
