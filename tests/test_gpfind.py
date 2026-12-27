"""외부 패키지, 브라우저, 계정 없이 실행하는 회귀 테스트."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def load_gpfind(source):
    module = ModuleType("gpfind")
    venv = ROOT / ".local/share/google-photos-sync/.venv"
    with (patch.object(Path, "home", return_value=ROOT),
          patch.object(Path, "exists", return_value=True),
          patch.object(sys, "prefix", str(venv)),
          patch.object(os, "execv", side_effect=AssertionError)):
        exec(compile(source, "gpfind", "exec"), vars(module))
    return module


gp = load_gpfind((ROOT / "gpfind").read_bytes())


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock(email="test", pause_s=0, base_path="/",
                           global_data=dict.fromkeys(("FdrFJe", "cfb2h", "SNlM0e", "Im6cmf"), ""))
        self.connect = self.enterContext(patch.object(gp, "client", return_value=self.client))
        self.enterContext(patch.dict(sys.modules, {
            "requests": SimpleNamespace(RequestException=ConnectionError),
            "gpsync.client": SimpleNamespace(SessionExpired=PermissionError, PhotosApiError=RuntimeError),
            "gpsync.parser": SimpleNamespace(Album=Mock()),
            "gpsync.util": SimpleNamespace(unix_seconds=lambda t: t),
        }))
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(redirect_stderr(io.StringIO()))

    def rpc(self, *rows):
        self.client.session.post.return_value = SimpleNamespace(
            status_code=200, url="/", text=")]}'\n12\n" + json.dumps(rows))
        return gp.call(self.client, "test", [], write=True)

    def test_matches_requested_rpc(self):
        self.assertEqual(self.rpc(["wrb.fr", "other", "0"], ["wrb.fr", "test", "[1]"]), [1])

    def test_malformed_rpc_fails_once(self):
        for fields in ([], [{}], ["{"], [None, None, None, ["invalid"]]):
            with self.subTest(fields=fields):
                self.client.session.post.reset_mock()
                with self.assertRaises(gp.Fail) as error:
                    self.rpc(["wrb.fr", "test", *fields])
                self.assertNotIsInstance(error.exception, gp.Rejected)
                self.client.session.post.assert_called_once()

    def test_null_and_rejected_rpc(self):
        self.assertIsNone(self.rpc(["wrb.fr", "test", None]))
        with self.assertRaises(gp.Rejected) as error:
            self.rpc(["wrb.fr", "test", None, None, None, [7]])
        self.assertEqual(error.exception.code, [7])

    def test_page_cycle_is_not_a_complete_listing(self):
        for listing in (gp.all_albums, gp.locked_items, gp.trash_keys):
            with self.subTest(listing=listing.__name__):
                pages = [[p, []] if listing == gp.locked_items else [[], p] for p in ("a", "b", "a")]
                with patch.object(gp, "call", side_effect=pages) as call:
                    with self.assertRaises(gp.Fail):
                        listing(self.client)
                    self.assertEqual(call.call_count, 3)

    def test_page_limit_is_not_a_complete_listing(self):
        for listing, limit in ((gp.locked_items, 500), (gp.trash_keys, 100)):
            with self.subTest(listing=listing.__name__):
                pages = [[str(i), []] if listing == gp.locked_items else [[], str(i)] for i in range(limit)]
                with patch.object(gp, "call", side_effect=pages), self.assertRaises(gp.Fail):
                    listing(self.client)

    def test_normal_pages(self):
        with patch.object(gp, "call", side_effect=[["a", [["x", None, 0, "d"]]], [None, [["y"]]]]):
            self.assertEqual(gp.locked_items(self.client), {"x": "d", "y": None})
        with patch.object(gp, "call", side_effect=[[[["x"]], "a"], [[["y"]]]]):
            self.assertEqual(gp.trash_keys(self.client), {"x", "y"})
        with patch.object(gp, "call", side_effect=[[None, "a"], []]):
            self.assertEqual(gp.all_albums(self.client), [])

    def test_failed_rewrite_preserves_files(self):
        with tempfile.TemporaryDirectory(dir=ROOT, suffix="__del-tmp") as folder:
            out = Path(folder)
            record = out / gp.LOCKED_DONE
            record.write_text("old\n")
            other = out / (gp.LOCKED_DONE + ".tmp")
            other.write_text("untouched")
            with patch.object(os, "replace", side_effect=OSError), self.assertRaises(OSError):
                gp.write_locked_done(out, {"key": (5, "한 글 #.jpg", "ok")})
            self.assertEqual(record.read_text(), "old\n")
            self.assertEqual(other.read_text(), "untouched")
            self.assertEqual(set(out.iterdir()), {other, record})

    def test_rewrite_then_append(self):
        with tempfile.TemporaryDirectory(dir=ROOT, suffix="__del-tmp") as folder:
            out = Path(folder)
            items = {"a": (1, "한 글 #.jpg", "ok")}
            gp.write_locked_done(out, items)
            items["b"] = (2, "한 글 #_2.jpg", "unverified")
            gp.write_locked_done(out, items, "b")
            self.assertEqual(gp.read_locked_done(out), items)
            self.assertEqual((out / gp.LOCKED_DONE).stat().st_mode & 0o777, 0o600)

    def test_bad_pause_stops_before_delete(self):
        with (patch.object(sys, "argv", ["gpfind", "album-delete", "--match", "x", "--pause", "-1", "--yes"]),
              patch.object(gp, "album_delete_match") as delete, self.assertRaises(SystemExit) as error):
            gp.main()
        self.assertEqual(error.exception.code, 2)
        delete.assert_not_called()
        self.connect.assert_not_called()

    def test_bad_dates_stop_before_lookup(self):
        for end in ("2025-03-01", "2025-02-29", "9999-12-31"):
            with (self.subTest(end=end),
                  patch.object(sys, "argv", ["gpfind", "search", "--from", "2025-03-02", "--to", end]),
                  patch.object(gp, "search") as search):
                with self.assertRaises(SystemExit) as error:
                    gp.main()
                self.assertEqual(error.exception.code, 2)
                search.assert_not_called()

    def test_search_prefix_order_and_duplicates(self):
        start = gp.dt.datetime(2025, 1, 1).timestamp()
        rows = [SimpleNamespace(timestamp=start + n, file_name=name, media_key=str(n), size=10)
                for n, name in enumerate(["한글.jpg", "dSc.jpg", None, "skip.png"])]
        self.client.get_library_page.return_value = SimpleNamespace(items=rows[::-1] + rows, next_page_id=None)
        self.client.get_batch_media_info.return_value = rows[::-1]
        with patch.object(sys, "argv", ["gpfind", "search", "--from", "2025-01-01", "--name", "DSC", "한"]):
            gp.main()
        self.client.get_batch_media_info.assert_called_once_with(["3", "2", "1", "0"])
        self.assertEqual(self.stdout.getvalue().splitlines()[1:], [
            "기간 안 항목 4개, 조건에 맞는 것 2개",
            "2025-01-01 00:00:00\t10\t한글.jpg", "2025-01-01 00:00:01\t10\tdSc.jpg"])

    def test_album_batches_and_prints_unknown_fields(self):
        album = SimpleNamespace(media_key="a", title="test", auth_key=None, link=None)
        rows = [SimpleNamespace(media_key=str(n), timestamp=None, size=None, file_name=f"{n}.jpg")
                for n in range(81)]
        self.client.iter_album_items.return_value = rows
        self.client.get_batch_media_info.side_effect = [rows[:80], rows[80:]]
        with patch.object(gp, "all_albums", return_value=[album]):
            gp.albums(SimpleNamespace(account=0, items="test"))
        self.assertEqual(self.client.get_batch_media_info.call_count, 2)
        self.client.get_batch_media_info.assert_called_with(["80"])
        self.assertEqual(self.stdout.getvalue().splitlines()[1:],
                         ["test\t81개\t-"] + [f"?\t?\t{n}.jpg" for n in range(81)])

    def test_locked_summary_omits_names(self):
        self.client.get_batch_media_info.return_value = [SimpleNamespace(size=20, file_name="private")]
        with patch.object(gp, "locked_items", return_value={"x": "d", "y": "e"}):
            gp.locked(SimpleNamespace(account=0, reauth=False, unlock=False, download=None))
        self.client.get_batch_media_info.assert_called_once_with(["x", "y"])
        self.assertEqual(self.stdout.getvalue().splitlines()[1:],
                         ["잠금 폴더 항목 2개, 정보를 받은 것 1개, 총 용량 20B"])
        self.assertIn("1개는 정보를 못 받아서", self.stderr.getvalue())

    def test_unfiltered_search_limit_and_inclusive_end(self):
        start = gp.dt.datetime(2025, 1, 1).timestamp()
        rows = [SimpleNamespace(timestamp=start + n, file_name=f"{n}.jpg", media_key=str(n), size=10)
                for n in (172800, 172799, 0)]
        self.client.get_library_page.return_value = SimpleNamespace(
            items=rows, next_page_id="more", last_item_timestamp=start)
        self.client.get_batch_media_info.return_value = rows[1:]
        with (patch.object(sys, "argv", ["gpfind", "search", "--from", "2025-01-01", "--to", "2025-01-02"]),
              self.assertRaises(SystemExit) as error):
            gp.main()
        self.assertEqual(error.exception.code, 1)
        self.assertIn("경고", self.stderr.getvalue())
        self.assertEqual(self.client.get_library_page.call_count, 201)
        self.client.get_batch_media_info.assert_called_once_with(["172799", "0"])
        self.assertEqual(self.stdout.getvalue().splitlines()[-2:], [
            "2025-01-01 00:00:00\t10\t0.jpg", "2025-01-02 23:59:59\t10\t172799.jpg"])
