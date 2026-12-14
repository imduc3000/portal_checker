import os
import unittest
from datetime import date
from unittest.mock import Mock, patch
from delivery import deliver, preview
from personality import deadline, notice


class Notices(unittest.TestCase):
    def setUp(self):
        self.item = dict(id='123', title='Đăng ký môn học', date='17/12/2026',
                         summary='Hạn cuối: 17h00 ngày 20/12/2026', link='https://example.org')
        self.state = {'deliveries': {'zalo': {'sent_ids': [], 'partial': {}}}}
        self.send = Mock(return_value=True)

    def check(self, day, missing=False):
        return deliver([] if missing else [self.item], self.state, {'zalo': ()},
                       self.send, lambda _: None, date(2026, 12, day))

    def test_one_reminder(self):
        for day in (17, 18, 19, 19, 20):
            self.check(day)
        self.assertEqual(self.send.call_count, 2)
        self.assertIn('HẠN NGÀY MAI', self.send.call_args.args[-1])

    def test_new_day_before(self):
        self.check(19)
        self.check(19)
        self.assertEqual(self.send.call_count, 1)
        self.assertIn('Hạn ngày mai', self.send.call_args.args[-1])

    def test_fallback(self):
        self.check(17)
        self.check(19, True)
        self.assertIn('/Detail/123', self.send.call_args.args[-1])

    def test_retry(self):
        self.send.side_effect = [True, False, True]
        self.check(17)
        self.assertEqual(self.check(19), ['zalo'])
        self.check(19)
        self.check(19)
        self.assertEqual(self.send.call_count, 3)

    def test_changed(self):
        self.check(17)
        self.item['summary'] = 'Chậm nhất ngày 21/12/2026'
        self.check(19)
        self.assertEqual(self.send.call_count, 1)
        self.check(20)
        self.assertEqual(self.send.call_count, 2)

    def test_ambiguous(self):
        for text in ('Thi ngày 20/12/2026', 'Hạn cuối: 31/02/2026',
                     'Hạn cuối 20/12/2026. Hạn cuối 21/12/2026', 'Hủy hạn cuối 20/12/2026'):
            self.assertIsNone(deadline(dict(self.item, summary=text)))

    def test_serious(self):
        self.assertNotIn('🤖', notice(dict(self.item, title='Cảnh báo lừa đảo'), date.today()))

    @patch.dict(os.environ, ZALO_BOT_TOKEN='example', ZALO_CHAT_ID='group')
    def test_preview(self):
        preview(lambda: [dict(self.item, id='999', date='16/12/2026', title='old'), self.item], self.send)
        self.send.assert_called_once()
        name, _, text = self.send.call_args.args
        self.assertEqual(name, 'zalo')
        self.assertIn('[TEST]', text)
        self.assertIn(self.item['title'], text)
