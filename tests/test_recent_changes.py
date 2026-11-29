import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from update_json import JST, get_history, parse_history, update_or_add_entry


NOW = datetime(2026, 11, 29, 17, tzinfo=JST)


def page(rows, title="RecentChanges - Wiki", css=' class="list1 list-indent1"'):
    return f"<title>{title}</title><main id='body'><ul{css}>{rows}</ul></main>"


class RecentChangesTest(unittest.TestCase):
    def test_recent_cards_deduplicated_and_non_cards_or_old_entries_ignored(self):
        row = '<li>2026-11-29 (日) 16:30:00 - <a href="?rook">SSR/ルーク【グレート・ルック】</a></li>'
        rows = row + row + '<li>2026-11-26 (木) 16:00:00 - <a href="?old">R/古い【制服】</a></li>'
        result, stats = parse_history(page(rows), NOW)
        self.assertEqual(result, [['SSR', 'https://twst.wikiru.jp/?SSR/ルーク【グレート・ルック】']])
        self.assertEqual(stats['dated_rows'], 3)

    def test_valid_history_without_cards_is_noop(self):
        result, stats = parse_history(page('<li>2026-11-29 (日) 16:30:00 - <a href="?help">Help</a></li>'), NOW)
        self.assertEqual(result, [])
        self.assertEqual(stats['dated_rows'], 1)

    def test_layout_fallback_needs_recognized_history_title(self):
        row = '<li><span>2026-11-29</span> （日） 16:30:00 - <a href="?card">SR/カード【制服】</a></li>'
        self.assertEqual(parse_history(page(row, css=''), NOW)[1]['dated_rows'], 1)
        self.assertEqual(parse_history(page(row, title='FrontPage', css=''), NOW)[1]['dated_rows'], 0)

    @patch('update_json.requests.get')
    def test_bad_html_is_reported_and_rejected(self, get):
        get.return_value = Mock(ok=True, status_code=200, url='https://twst.wikiru.jp/',
                                headers={'Content-Type': 'text/html'}, text='<title>FrontPage</title>')
        with patch('builtins.print') as log:
            with self.assertRaisesRegex(ValueError, 'catalog unchanged'):
                get_history()
        msg = log.call_args.args[0]
        for s in ('FrontPage', 'dated_rows', 'https://twst.wikiru.jp/', 'text/html'):
            self.assertIn(s, msg)

    def test_existing_ids_preserved(self):
        data = [{'id': '537', 'name': 'rook'}, {'id': '241', 'name': 'old'}]
        update_or_add_entry(data, {'name': 'rook', 'hp': '1'})
        update_or_add_entry(data, {'name': 'new'})
        self.assertEqual([x['id'] for x in data], ['537', '241', '538'])


if __name__ == '__main__':
    unittest.main()
