"""
Unit and integration tests for the video Join UI and concatenation logic in GUI_sqlite_scrape.py.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

with patch('tkinter.Tk'):
    import GUI_sqlite_scrape


class TestJoinVideosHelpers(unittest.TestCase):
    def test_suggest_joined_filename(self):
        fn = GUI_sqlite_scrape.IMDBdataBase.suggest_joined_filename
        self.assertEqual(fn("/movies/Doctor Zhivago (1965) -cd1.mp4"), "Doctor Zhivago (1965).mp4")
        self.assertEqual(fn("/movies/Shackleton (2002) Part 1.m4v"), "Shackleton (2002).m4v")
        self.assertEqual(fn("/movies/Ben-Hur (1959) Disc 1.mkv"), "Ben-Hur (1959).mkv")
        self.assertEqual(fn("/movies/clip_a.mp4"), "")

    def test_resolve_join_output_path(self):
        fn = GUI_sqlite_scrape.IMDBdataBase.resolve_join_output_path
        self.assertEqual(
            fn("/movies/Movie Part 1.mp4", "Movie.mp4"),
            "/movies/Movie.mp4",
        )
        self.assertEqual(
            fn("/movies/Movie Part 1.m4v", "Movie"),
            "/movies/Movie.m4v",
        )
        self.assertEqual(
            fn("/movies/Movie Part 1.mp4", "/other/dir/Combined.mkv"),
            "/other/dir/Combined.mkv",
        )
        self.assertEqual(
            fn("/movies/Movie Part 1.mp4", "/other/dir/Combined"),
            "/other/dir/Combined.mp4",
        )
        self.assertEqual(fn("/movies/Movie Part 1.mp4", "   "), "")

    def test_escape_ffmpeg_concat_path(self):
        fn = GUI_sqlite_scrape.IMDBdataBase.escape_ffmpeg_concat_path
        self.assertEqual(
            fn("/movies/Schindler's List (1993).mp4"),
            "/movies/Schindler'\\''s List (1993).mp4",
        )

    def test_streams_match_for_copy(self):
        fn = GUI_sqlite_scrape.IMDBdataBase.streams_match_for_copy
        base = {
            "video": {"codec_name": "h264", "width": 1280, "height": 720, "pix_fmt": "yuv420p"},
            "audio": {"codec_name": "aac", "channels": 2, "sample_rate": "48000"},
        }
        same = {
            "video": {"codec_name": "h264", "width": 1280, "height": 720, "pix_fmt": "yuv420p"},
            "audio": {"codec_name": "aac", "channels": 2, "sample_rate": "48000"},
        }
        diff_res = {
            "video": {"codec_name": "h264", "width": 1920, "height": 1080, "pix_fmt": "yuv420p"},
            "audio": {"codec_name": "aac", "channels": 2, "sample_rate": "48000"},
        }
        no_audio = {
            "video": {"codec_name": "h264", "width": 1280, "height": 720, "pix_fmt": "yuv420p"},
            "audio": None,
        }
        self.assertTrue(fn(base, same))
        self.assertFalse(fn(base, diff_res))
        self.assertFalse(fn(base, no_audio))
        self.assertTrue(fn(no_audio, dict(no_audio)))
        self.assertIsNone(fn(None, base))


class TestJoinVideosUI(unittest.TestCase):
    def setUp(self):
        self.app = MagicMock()
        self.app.root = MagicMock()
        self.app.join_file1_entry = MagicMock()
        self.app.join_file2_entry = MagicMock()
        self.app.join_output_entry = MagicMock()
        self.app.join_btn = MagicMock()
        self.app.VIDEO_FILETYPES = GUI_sqlite_scrape.IMDBdataBase.VIDEO_FILETYPES
        self.app.suggest_joined_filename = GUI_sqlite_scrape.IMDBdataBase.suggest_joined_filename
        self.app.resolve_join_output_path = GUI_sqlite_scrape.IMDBdataBase.resolve_join_output_path
        self.app.escape_ffmpeg_concat_path = GUI_sqlite_scrape.IMDBdataBase.escape_ffmpeg_concat_path
        self.app.probe_video_streams = GUI_sqlite_scrape.IMDBdataBase.probe_video_streams
        self.app.streams_match_for_copy = GUI_sqlite_scrape.IMDBdataBase.streams_match_for_copy
        self.app.build_join_copy_cmd = GUI_sqlite_scrape.IMDBdataBase.build_join_copy_cmd
        self.app.build_join_reencode_cmd = GUI_sqlite_scrape.IMDBdataBase.build_join_reencode_cmd
        self.app._get_join_initial_dir.return_value = "/tmp"

    def test_browse_join_file1_sets_entry_and_suggests_output(self):
        self.app.join_output_entry.get.return_value = ""
        with patch('GUI_sqlite_scrape.filedialog.askopenfilename', return_value='/movies/Film (2000) Part 1.mp4'):
            GUI_sqlite_scrape.IMDBdataBase.browse_join_file1(self.app)

        self.app.join_file1_entry.delete.assert_called_once_with(0, 'end')
        self.app.join_file1_entry.insert.assert_called_once_with(0, '/movies/Film (2000) Part 1.mp4')
        self.app.join_output_entry.insert.assert_called_once_with(0, 'Film (2000).mp4')

    def test_browse_join_file2_sets_entry(self):
        with patch('GUI_sqlite_scrape.filedialog.askopenfilename', return_value='/movies/Film (2000) Part 2.mp4'):
            GUI_sqlite_scrape.IMDBdataBase.browse_join_file2(self.app)

        self.app.join_file2_entry.delete.assert_called_once_with(0, 'end')
        self.app.join_file2_entry.insert.assert_called_once_with(0, '/movies/Film (2000) Part 2.mp4')

    def test_join_videos_validates_missing_file1(self):
        self.app.join_file1_entry.get.return_value = "/nonexistent/file1.mp4"
        self.app.join_file2_entry.get.return_value = "/nonexistent/file2.mp4"
        self.app.join_output_entry.get.return_value = "out.mp4"

        with patch('GUI_sqlite_scrape.tk.messagebox.showerror') as mock_err:
            GUI_sqlite_scrape.IMDBdataBase.join_videos(self.app)
            mock_err.assert_called_once()
            self.assertIn("Video File 1", mock_err.call_args[1]["message"])

    def test_join_videos_rejects_same_output_as_input(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            f1 = os.path.join(tmpdir, "part1.mp4")
            f2 = os.path.join(tmpdir, "part2.mp4")
            open(f1, "w").close()
            open(f2, "w").close()

            self.app.join_file1_entry.get.return_value = f1
            self.app.join_file2_entry.get.return_value = f2
            self.app.join_output_entry.get.return_value = "part1.mp4"

            with patch('GUI_sqlite_scrape.tk.messagebox.showerror') as mock_err:
                GUI_sqlite_scrape.IMDBdataBase.join_videos(self.app)
                mock_err.assert_called_once()
                self.assertIn("must be different", mock_err.call_args[1]["message"])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg/ffprobe required")
class TestJoinVideosFFmpegIntegration(unittest.TestCase):
    @staticmethod
    def _make_clip(path, width=320, height=240, duration=1):
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", f"color=c=blue:s={width}x{height}:d={duration}:r=24",
            "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={duration}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ac", "2", "-ar", "48000",
            path,
        ]
        subprocess.check_call(cmd)

    @staticmethod
    def _get_duration(path):
        cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ]
        return float(subprocess.check_output(cmd).decode().strip())

    def test_end_to_end_lossless_copy_join(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            f1 = os.path.join(tmpdir, "clip's 1.mp4")
            f2 = os.path.join(tmpdir, "clip's 2.mp4")
            self._make_clip(f1, 320, 240, 1)
            self._make_clip(f2, 320, 240, 1)

            app = MagicMock()
            app.root = MagicMock()
            app.join_file1_entry.get.return_value = f1
            app.join_file2_entry.get.return_value = f2
            app.join_output_entry.get.return_value = "joined_copy"
            app.resolve_join_output_path = GUI_sqlite_scrape.IMDBdataBase.resolve_join_output_path
            app.escape_ffmpeg_concat_path = GUI_sqlite_scrape.IMDBdataBase.escape_ffmpeg_concat_path
            app.probe_video_streams = GUI_sqlite_scrape.IMDBdataBase.probe_video_streams
            app.streams_match_for_copy = GUI_sqlite_scrape.IMDBdataBase.streams_match_for_copy
            app.build_join_copy_cmd = GUI_sqlite_scrape.IMDBdataBase.build_join_copy_cmd
            app.build_join_reencode_cmd = GUI_sqlite_scrape.IMDBdataBase.build_join_reencode_cmd

            with patch('GUI_sqlite_scrape.tk.Toplevel'), \
                 patch('GUI_sqlite_scrape.tk.Frame'), \
                 patch('GUI_sqlite_scrape.tk.Label'), \
                 patch('GUI_sqlite_scrape.tk.Button'), \
                 patch('GUI_sqlite_scrape.scrolledtext.ScrolledText'), \
                 patch('threading.Thread', side_effect=lambda target, daemon: MagicMock(start=target)):
                GUI_sqlite_scrape.IMDBdataBase.join_videos(app)

            expected_out = os.path.join(tmpdir, "joined_copy.mp4")
            self.assertTrue(os.path.isfile(expected_out))
            dur = self._get_duration(expected_out)
            self.assertGreater(dur, 1.8)
            self.assertLess(dur, 2.3)

    def test_end_to_end_reencode_join_mismatched_resolutions(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            f1 = os.path.join(tmpdir, "part1.mp4")
            f2 = os.path.join(tmpdir, "part2.mp4")
            self._make_clip(f1, 320, 240, 1)
            self._make_clip(f2, 480, 270, 1)

            app = MagicMock()
            app.root = MagicMock()
            app.join_file1_entry.get.return_value = f1
            app.join_file2_entry.get.return_value = f2
            app.join_output_entry.get.return_value = "joined_reencode.mp4"
            app.resolve_join_output_path = GUI_sqlite_scrape.IMDBdataBase.resolve_join_output_path
            app.escape_ffmpeg_concat_path = GUI_sqlite_scrape.IMDBdataBase.escape_ffmpeg_concat_path
            app.probe_video_streams = GUI_sqlite_scrape.IMDBdataBase.probe_video_streams
            app.streams_match_for_copy = GUI_sqlite_scrape.IMDBdataBase.streams_match_for_copy
            app.build_join_copy_cmd = GUI_sqlite_scrape.IMDBdataBase.build_join_copy_cmd
            app.build_join_reencode_cmd = GUI_sqlite_scrape.IMDBdataBase.build_join_reencode_cmd

            with patch('GUI_sqlite_scrape.tk.Toplevel'), \
                 patch('GUI_sqlite_scrape.tk.Frame'), \
                 patch('GUI_sqlite_scrape.tk.Label'), \
                 patch('GUI_sqlite_scrape.tk.Button'), \
                 patch('GUI_sqlite_scrape.scrolledtext.ScrolledText'), \
                 patch('threading.Thread', side_effect=lambda target, daemon: MagicMock(start=target)):
                GUI_sqlite_scrape.IMDBdataBase.join_videos(app)

            expected_out = os.path.join(tmpdir, "joined_reencode.mp4")
            self.assertTrue(os.path.isfile(expected_out))
            dur = self._get_duration(expected_out)
            self.assertGreater(dur, 1.8)
            self.assertLess(dur, 2.3)
            out_info = GUI_sqlite_scrape.IMDBdataBase.probe_video_streams(expected_out)
            self.assertEqual(out_info["video"]["width"], 320)
            self.assertEqual(out_info["video"]["height"], 240)


if __name__ == '__main__':
    unittest.main()
