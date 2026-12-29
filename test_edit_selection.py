import os
"""
Unit tests for 'Edit Selection' feature and database field synchronization in GUI_sqlite_scrape.py.
"""

import unittest
from unittest.mock import patch, MagicMock
import urllib.error
import sqlite3

# Mock Tkinter to allow importing GUI_sqlite_scrape without initializing GUI window
with patch('tkinter.Tk'):
    import GUI_sqlite_scrape


class TestEditSelection(unittest.TestCase):
    def setUp(self):
        self.app = MagicMock()
        self.app.root = MagicMock()
        self.app.tree = MagicMock()
        self.app.c = MagicMock()
        self.app.conn = MagicMock()
        self.app.DB_FIELDS = GUI_sqlite_scrape.IMDBdataBase.DB_FIELDS
        self.app.picked = None
        self.app.select_display = MagicMock()
        self.app.poster = MagicMock()
        self.app.fetch_image_from_url = GUI_sqlite_scrape.IMDBdataBase.fetch_image_from_url

    def test_db_fields_covers_all_columns(self):
        """Ensure all 15 columns from My_Films schema are covered in DB_FIELDS."""
        expected_cols = {
            'IMDB_ID', 'title', 'year', 'rating', 'my_rating',
            'director', 'actors', 'generes', 'summary', 'cover',
            'WATCHED', 'DVD', 'runtime', 'certification', 'ADDED'
        }
        actual_cols = {col for col, _, _ in GUI_sqlite_scrape.IMDBdataBase.DB_FIELDS}
        self.assertEqual(actual_cols, expected_cols)
        self.assertEqual(len(GUI_sqlite_scrape.IMDBdataBase.DB_FIELDS), 15)

    def test_edit_selection_no_item_selected_shows_blocking_box(self):
        """If no film is selected, a blocking box saying 'choose entry to edit' should be displayed."""
        self.app.tree.focus.return_value = ""
        self.app.tree.selection.return_value = ()
        self.app.picked = '<search and select something above>'

        with patch('GUI_sqlite_scrape.tk.messagebox.showinfo') as mock_showinfo:
            GUI_sqlite_scrape.IMDBdataBase.edit_selection(self.app)
            mock_showinfo.assert_called_once()
            call_kwargs = mock_showinfo.call_args[1]
            self.assertEqual(call_kwargs.get('message'), 'choose entry to edit')
            self.assertEqual(call_kwargs.get('parent'), self.app.root)

    def test_edit_selection_item_selected_opens_window(self):
        """If a film is selected, open_edit_entry_window is called with the item."""
        self.app.tree.focus.return_value = "I001"
        self.app.tree.selection.return_value = ("I001",)
        sample_item = {'values': [12345, 'Sample Movie', 2024, 7.5, 8.0]}
        self.app.tree.item.return_value = sample_item

        with patch.object(self.app, 'open_edit_entry_window') as mock_open_edit:
            GUI_sqlite_scrape.IMDBdataBase.edit_selection(self.app)
            mock_open_edit.assert_called_once_with(sample_item)

    def test_open_edit_entry_window_prepopulation_and_update(self):
        """Test that edit window pre-populates fields and the 'Update' button executes the update."""
        fake_db_row = (
            59113, 'Doctor Zhivago', 1965, 7.9, 9.0, 'David Lean',
            'Omar Sharif, Julie Christie', 'Drama, Romance, War',
            'The life of a Russian physician...', 'http://example.com/cover.jpg',
            '2026-09-14', '1', '197', 'PG-13', '2026-09-14'
        )
        self.app.c.fetchone.return_value = fake_db_row

        item = {'values': [59113, 'Doctor Zhivago', 1965]}

        mock_win = MagicMock()
        entry_instances = []

        def mock_entry_factory(*args, **kwargs):
            m = MagicMock()
            entry_instances.append(m)
            return m

        buttons_created = {}

        def mock_button_factory(*args, **kwargs):
            text = kwargs.get('text')
            cmd = kwargs.get('command')
            buttons_created[text] = cmd
            return MagicMock()

        with patch('GUI_sqlite_scrape.tk.Toplevel', return_value=mock_win), \
             patch('GUI_sqlite_scrape.tk.Label'), \
             patch('GUI_sqlite_scrape.tk.Entry', side_effect=mock_entry_factory), \
             patch('GUI_sqlite_scrape.tk.Frame'), \
             patch('GUI_sqlite_scrape.tk.Button', side_effect=mock_button_factory):

            GUI_sqlite_scrape.IMDBdataBase.open_edit_entry_window(self.app, item)

            # Verify that query was executed to fetch DB record
            query = self.app.c.execute.call_args[0][0]
            self.assertIn("SELECT", query)
            self.assertIn("WHERE IMDB_ID = ?", query)

            # Verify buttons
            self.assertIn("Update", buttons_created)
            self.assertIn("Cancel", buttons_created)

            # Set mock entry values for when save_entry is invoked
            cols = [c[0] for c in self.app.DB_FIELDS]
            for i, col in enumerate(cols):
                val = str(fake_db_row[i])
                if col == 'my_rating':
                    val = '9.5'  # simulate user changing My Rating
                entry_instances[i].get.return_value = val

            # Trigger "Update" button command
            update_command = buttons_created["Update"]
            update_command()

            # Verify UPDATE query was executed
            last_sql = self.app.c.execute.call_args[0][0]
            last_params = self.app.c.execute.call_args[0][1]
            self.assertIn("UPDATE My_Films SET", last_sql)
            self.assertIn("WHERE IMDB_ID=?", last_sql)
            self.assertEqual(last_params[4], 9.5)  # my_rating as float
            self.assertEqual(last_params[-1], 59113)  # original_imdb_id

            # Verify commit, treeview refresh, and window destroy
            self.app.conn.commit.assert_called()
            self.app.fill_tree_view.assert_called()
            self.app.highlight_film.assert_called_with(('doctor zhivago', 1965))
            mock_win.destroy.assert_called()

    def test_fetch_image_from_url_handles_http_error(self):
        """fetch_image_from_url should return None instead of raising HTTPError on 403 Forbidden."""
        with patch('urllib.request.urlopen', side_effect=urllib.error.HTTPError(
                'https://example.com/bad', 403, 'Forbidden', {}, None)):
            result = GUI_sqlite_scrape.IMDBdataBase.fetch_image_from_url('https://example.com/bad')
            self.assertIsNone(result)

    def test_raise_it_handles_http_error_gracefully(self):
        """raise_it should not crash when urlopen throws HTTPError 403, and should fall back to blank.png."""
        item = {
            'text': '', 'image': '',
            'values': [
                11564570, 'Knives Out:  Glass Onion', 2022, '7.1', '8.5',
                'Rian Johnson', 'Daniel Craig', 'Crime', 'Summary...',
                'https://www.imdb.com/title/tt11564570/mediaviewer/rm3894230529/?ref_=tt_ov_i'
            ]
        }

        with patch('urllib.request.urlopen', side_effect=urllib.error.HTTPError(
                'https://example.com', 403, 'Forbidden', {}, None)), \
             patch('GUI_sqlite_scrape.Image.open') as mock_img_open, \
             patch('GUI_sqlite_scrape.ImageTk.PhotoImage') as mock_photo:

            # Should execute cleanly without raising HTTPError
            GUI_sqlite_scrape.IMDBdataBase.raise_it(self.app, item)

            # Confirm fallback to blank.png was attempted
            mock_img_open.assert_called_with("blank.png")
            self.app.poster.configure.assert_called()




    def test_fill_tree_view_inserts_without_invalid_image(self):
        """fill_tree_view should populate items without passing invalid image arguments."""
        self.app.tree.get_children.return_value = ['item1']
        fake_db_rows = [
            (1, 'Movie A', 2020, 7.0, 8.0, 'Dir A', 'Act A', 'Gen A', 'Sum A', 'http://cover.jpg', '2020-01-01', 1, '120', 'PG-13', '2020-01-01')
        ]
        self.app.c.fetchall.return_value = fake_db_rows
        GUI_sqlite_scrape.IMDBdataBase.fill_tree_view(self.app)

        self.app.tree.delete.assert_called_with('item1')
        self.app.tree.insert.assert_called_once_with(
            '', 'end',
            values=(1, 'Movie A', 2020, '7.0', '8.0', 'Dir A', 'Act A', 'Gen A', 'Sum A', 'http://cover.jpg', '2020-01-01', 1, '120', 'PG-13', '2020-01-01')
        )

    def test_treeview_column_order_matches_db_fields(self):
        """Ensure treeview columns match DB_FIELDS in exact sequence."""
        expected_cols = [col.lower() for col, _, _ in GUI_sqlite_scrape.IMDBdataBase.DB_FIELDS]
        # IMDB_ID, title, year, rating, my_rating, director, actors, generes, summary, cover, watched, dvd, runtime, certification, added
        self.assertEqual(expected_cols, [
            'imdb_id', 'title', 'year', 'rating', 'my_rating',
            'director', 'actors', 'generes', 'summary', 'cover',
            'watched', 'dvd', 'runtime', 'certification', 'added'
        ])


    def test_enter_today_updates_watched_date(self):
        """enter_today should update the WATCHED column to today's date and commit."""
        self.app.tree.focus.return_value = 'I001'
        self.app.tree.selection.return_value = ('I001',)
        sample_item = {'values': [59113, 'Doctor Zhivago', 1965, 7.9, 9.0]}
        self.app.tree.item.return_value = sample_item

        with patch('GUI_sqlite_scrape.datetime') as mock_dt:
            mock_dt.today.return_value.strftime.return_value = '2026-10-07'
            GUI_sqlite_scrape.IMDBdataBase.enter_today(self.app)

            # Verify UPDATE query executed with today's date
            self.app.c.execute.assert_called_with(
                "UPDATE My_Films SET WATCHED = ? WHERE IMDB_ID = ?",
                ('2026-10-07', 59113)
            )
            self.app.conn.commit.assert_called()
            self.app.fill_tree_view.assert_called()
            self.app.highlight_film.assert_called_with(('doctor zhivago', 1965))

    def test_enter_today_no_selection_shows_error(self):
        """enter_today without a valid selection should show an error dialog."""
        self.app.tree.focus.return_value = ''
        self.app.tree.selection.return_value = ()
        self.app.picked = None

        with patch('GUI_sqlite_scrape.tk.messagebox.showerror') as mock_err:
            GUI_sqlite_scrape.IMDBdataBase.enter_today(self.app)
            mock_err.assert_called_once_with(title='Error', message='You should pick a film')

    def test_download_subtitles_no_selection_shows_info(self):
        """download_subtitles_for_selection without selection displays info dialog."""
        self.app.tree.focus.return_value = ''
        self.app.tree.selection.return_value = ()
        self.app.picked = '<search and select something above>'

        with patch('GUI_sqlite_scrape.tk.messagebox.showinfo') as mock_info:
            GUI_sqlite_scrape.IMDBdataBase.download_subtitles_for_selection(self.app)
            mock_info.assert_called_once()
            self.assertEqual(mock_info.call_args[1].get('title'), 'Download Subtitles')

    def test_download_subtitles_success_with_existing_video(self):
        """download_subtitles_for_selection downloads srt and writes it alongside video file."""
        import tempfile
        import threading
        self.app.tree.focus.return_value = 'I001'
        self.app.tree.selection.return_value = ('I001',)
        self.app.tree.item.return_value = {'values': [83946, 'Fitzcarraldo', 1982]}
        self.app.get_movies_dir.return_value = '/dummy/movies'

        with tempfile.TemporaryDirectory() as tmpdir:
            dummy_video = os.path.join(tmpdir, "Fitzcarraldo (1982).m4v")
            with open(dummy_video, "w") as f:
                f.write("video content")

            expected_srt = os.path.join(tmpdir, "Fitzcarraldo (1982).en.srt")
            mock_srt_text = "1\n00:00:01,000 --> 00:00:04,000\nHello world subtitle\n\n" * 5

            with patch('fetch_subtitles.find_movie_file_by_query', return_value=dummy_video) as mock_find, \
                 patch('fetch_subtitles.fetch_english_srt', return_value=mock_srt_text) as mock_fetch, \
                 patch('fetch_subtitles.update_cache_for_file') as mock_cache, \
                 patch('threading.Thread') as mock_thread:

                # Let the thread worker execute synchronously in test
                mock_thread.side_effect = lambda target, daemon: MagicMock(start=target)

                GUI_sqlite_scrape.IMDBdataBase.download_subtitles_for_selection(self.app)

                self.assertTrue(os.path.isfile(expected_srt))
                with open(expected_srt, "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), mock_srt_text)
                mock_cache.assert_called_once_with(dummy_video)

    def test_download_subtitles_already_exists_declined(self):
        """When .en.srt exists and user declines overwrite, do not overwrite or fetch."""
        import tempfile
        self.app.tree.focus.return_value = 'I001'
        self.app.tree.selection.return_value = ('I001',)
        self.app.tree.item.return_value = {'values': [83946, 'Fitzcarraldo', 1982]}
        self.app.get_movies_dir.return_value = '/dummy/movies'

        with tempfile.TemporaryDirectory() as tmpdir:
            dummy_video = os.path.join(tmpdir, "Fitzcarraldo (1982).m4v")
            existing_srt = os.path.join(tmpdir, "Fitzcarraldo (1982).en.srt")
            with open(dummy_video, "w") as f: f.write("video")
            with open(existing_srt, "w") as f: f.write("original subtitle")

            with patch('fetch_subtitles.find_movie_file_by_query', return_value=dummy_video), \
                 patch('GUI_sqlite_scrape.tk.messagebox.askyesno', return_value=False) as mock_ask, \
                 patch('fetch_subtitles.fetch_english_srt') as mock_fetch:

                GUI_sqlite_scrape.IMDBdataBase.download_subtitles_for_selection(self.app)
                mock_ask.assert_called_once()
                mock_fetch.assert_not_called()
                with open(existing_srt, "r") as f:
                    self.assertEqual(f.read(), "original subtitle")

    def test_download_subtitles_not_found_online_shows_warning(self):
        """When subtitles cannot be found online, show warning message."""
        import tempfile
        self.app.tree.focus.return_value = 'I001'
        self.app.tree.selection.return_value = ('I001',)
        self.app.tree.item.return_value = {'values': [83946, 'Unknown Movie', 1982]}
        self.app.get_movies_dir.return_value = '/dummy/movies'

        with tempfile.TemporaryDirectory() as tmpdir:
            dummy_video = os.path.join(tmpdir, "Unknown Movie (1982).m4v")
            with open(dummy_video, "w") as f: f.write("video")

            with patch('fetch_subtitles.find_movie_file_by_query', return_value=dummy_video), \
                 patch('fetch_subtitles.fetch_english_srt', return_value=None), \
                 patch('threading.Thread') as mock_thread:

                # Execute synchronously
                mock_thread.side_effect = lambda target, daemon: MagicMock(start=target)

                GUI_sqlite_scrape.IMDBdataBase.download_subtitles_for_selection(self.app)

                # app.root.after should be called with warning lambda
                self.app.root.after.assert_called()
                callback = self.app.root.after.call_args[0][1]
                with patch('GUI_sqlite_scrape.tk.messagebox.showwarning') as mock_warn:
                    callback()
                    mock_warn.assert_called_once()
                    self.assertIn("Could not find English subtitles", mock_warn.call_args[1].get('message', ''))

    def test_clear_search_restores_database_view_and_clears_entries(self):
        """clear_search resets search entries, calls fill_tree_view, and resets selection display."""
        import tkinter as tk
        self.app.search_title_entry = MagicMock()
        self.app.search_dirs_entry = MagicMock()
        self.app.search_acts_entry = MagicMock()
        self.app.tree.get_children.return_value = ['item1', 'item2', 'item3']
        self.app.poster = MagicMock()

        GUI_sqlite_scrape.IMDBdataBase.clear_search(self.app)

        self.app.search_title_entry.delete.assert_called_once_with(0, tk.END)
        self.app.search_dirs_entry.delete.assert_called_once_with(0, tk.END)
        self.app.search_acts_entry.delete.assert_called_once_with(0, tk.END)
        self.app.fill_tree_view.assert_called_once()
        self.app.root.title.assert_called_with("Features (3)")
        self.assertEqual(self.app.picked, '<search and select something above>')
        self.app.select_display.config.assert_called_with(text='<search and select something above>')

    def test_scroll_to_top_with_items(self):
        """scroll_to_top scrolls the treeview to the first item and top offset."""
        self.app.tree.get_children.return_value = ('item1', 'item2', 'item3')

        GUI_sqlite_scrape.IMDBdataBase.scroll_to_top(self.app)

        self.app.tree.see.assert_called_once_with('item1')
        self.app.tree.yview_moveto.assert_called_once_with(0)

    def test_scroll_to_top_empty_tree(self):
        """scroll_to_top handles an empty treeview gracefully without calling see()."""
        self.app.tree.get_children.return_value = ()

        GUI_sqlite_scrape.IMDBdataBase.scroll_to_top(self.app)

        self.app.tree.see.assert_not_called()
        self.app.tree.yview_moveto.assert_called_once_with(0)

if __name__ == '__main__':
    unittest.main()
