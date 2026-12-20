"""Update check and self-update (ootrr.updates): version comparison, download checks, file swap. No network."""

import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ootrr import updates

NEW = b"new version" * 10_000
URL = updates.DOWNLOADS + "v99.0.0/OoTRR-App.exe"


def listed(**over) -> dict:
    """An asset as GitHub's API lists it."""
    return {"name": "OoTRR-App.exe", "state": "uploaded", "size": len(NEW), "browser_download_url": URL,
            "digest": "sha256:" + hashlib.sha256(NEW).hexdigest(), **over}


def asset(**over) -> updates.Asset:
    return updates.Asset(**{"name": "OoTRR-App.exe", "url": URL, "size": len(NEW),
                            "sha256": hashlib.sha256(NEW).hexdigest(), **over})


def answer(body: bytes):
    return mock.patch("urllib.request.urlopen", return_value=io.BytesIO(body))


class UpdatesTest(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(updates.parse_version("v0.3.0"), (0, 3, 0))
        self.assertEqual(updates.parse_version("0.10"), (0, 10))
        self.assertIsNone(updates.parse_version("v0.3.0-rc1"))
        self.assertIsNone(updates.parse_version("latest"))

    def test_is_newer(self):
        self.assertTrue(updates.is_newer("v0.4.0", "0.3.0"))
        self.assertTrue(updates.is_newer("v0.10.0", "0.9.9"))
        self.assertTrue(updates.is_newer("v0.3.1", "0.3"))
        self.assertFalse(updates.is_newer("v0.3.0", "0.3.0"))
        self.assertFalse(updates.is_newer("v0.3", "0.3.0"))
        self.assertFalse(updates.is_newer("v0.2.0", "0.3.0"))
        self.assertFalse(updates.is_newer("nightly", "0.3.0"))

    def test_check_offline(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertIsNone(updates.check())

    def test_check_newer(self):
        with answer(b'{"tag_name": "v99.0.0", "name": "OoTRR v99", "html_url": "https://evil.example/x"}'):
            rel = updates.check()
        self.assertEqual(rel["tag"], "v99.0.0")
        self.assertEqual(rel["url"], updates.RELEASES_PAGE)  # only pages of the repository are opened
        self.assertEqual(rel["assets"], {})
        with answer(b'{"tag_name": "v0.0.1"}'):
            self.assertIsNone(updates.check())

    def test_assets(self):
        def parsed(a):
            with answer(json.dumps({"tag_name": "v99.0.0", "assets": [a]}).encode()):
                return updates.check()["assets"]

        self.assertEqual(parsed(listed()), {"OoTRR-App.exe": asset()})
        for bad in (listed(digest=None), listed(digest="md5:00"), listed(state="starter"), listed(size=0),
                    listed(browser_download_url="https://evil.example/OoTRR-App.exe")):
            self.assertEqual(parsed(bad), {}, bad)


class WhatsNewTest(unittest.TestCase):
    def test_recent_releases(self):
        listed_releases = [{"tag_name": "v9", "draft": True}, {"tag_name": "v8", "prerelease": True}] + [
            {"tag_name": f"v{n}", "published_at": "2026-01-02T03:04:05Z", "body": "notes"} for n in range(7, 0, -1)]
        with answer(json.dumps(listed_releases).encode()):
            got = updates.recent_releases()
        self.assertEqual([r["tag"] for r in got], ["v7", "v6", "v5", "v4", "v3"])
        self.assertEqual(got[0], {"tag": "v7", "date": "2026-01-02", "notes": "notes"})
        with answer(b'{"message": "rate limited"}'):
            self.assertIsNone(updates.recent_releases())
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertIsNone(updates.recent_releases())

    def test_summary(self):
        notes = ("## Longshot\r\n\r\n- **Fixed** `HOS_CONTROL` ([guide](https://example.org)).\r\n\r\nPlain.\r\n"
                 "## Updating\r\n\r\nInstall again.\r\n## Other\r\n* last")
        self.assertEqual(updates.summary(notes), [("heading", "Longshot"), ("bullet", "Fixed HOS_CONTROL (guide)."),
                                                  ("text", "Plain."), ("heading", "Other"), ("bullet", "last")])


class SelfUpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.target = self.dir / "OoTRR-App (1).exe"  # a renamed download is replaced under its own name
        self.target.write_bytes(b"old version")

    def files(self):
        return sorted(p.name for p in self.dir.iterdir())

    def test_not_packaged_from_source(self):
        self.assertIsNone(updates.packaged_file())
        self.assertIsNone(updates.installable({"assets": {"OoTRR-App.exe": asset()}}))

    def test_installable(self):
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(sys, "executable", str(self.target)):
            self.assertEqual(updates.installable({"assets": {"OoTRR-App.exe": asset()}}), (asset(), self.target))
            self.assertIsNone(updates.installable({"assets": {}}))  # not uploaded yet

    def test_appimage(self):
        mount = self.dir / "mount"
        env = {"APPIMAGE": str(self.target), "APPDIR": str(mount)}
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "platform", "linux"), \
                mock.patch.dict(os.environ, env):
            with mock.patch.object(sys, "executable", str(mount / "usr" / "bin" / "OoTRR-App")):
                self.assertEqual(updates.packaged_file(), self.target)
            # variables inherited from another AppImage: never replace that one
            with mock.patch.object(sys, "executable", str(self.dir / "OoTRR-App")):
                self.assertIsNone(updates.packaged_file())

    def test_download_and_apply(self):
        seen = []
        with answer(NEW):
            new = updates.download(asset(), self.target, lambda done, size: seen.append((done, size)))
        self.assertEqual(seen[-1], (len(NEW), len(NEW)))
        self.assertEqual(self.target.read_bytes(), b"old version")
        updates.apply(new, self.target)
        self.assertEqual(self.target.read_bytes(), NEW)
        updates.cleanup(self.target)
        self.assertEqual(self.files(), [self.target.name])

    def test_download_refused(self):
        for body, wanted in ((NEW[:-1], asset()), (NEW + b"x", asset()), (NEW, asset(sha256="0" * 64))):
            with answer(body), self.assertRaises(updates.UpdateError):
                updates.download(wanted, self.target)
            self.assertEqual(self.files(), [self.target.name])
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")), \
                self.assertRaises(updates.UpdateError):
            updates.download(asset(), self.target)
        self.assertEqual(self.target.read_bytes(), b"old version")

    def test_apply_failure_keeps_current_version(self):
        new = self.dir / (self.target.name + ".new")
        new.write_bytes(NEW)
        replace = os.replace

        def locked(src, dst):  # the new file cannot be moved into place (antivirus, rights)
            if Path(src) == new:
                raise PermissionError("locked")
            replace(src, dst)

        with mock.patch("os.replace", side_effect=locked), self.assertRaises(updates.UpdateError):
            updates.apply(new, self.target)
        self.assertEqual(self.target.read_bytes(), b"old version")
        self.assertEqual(self.files(), [self.target.name])

    def test_restart_env(self):
        env = updates.restart_env({"PATH": "p", "LD_LIBRARY_PATH": "bundle", "LD_LIBRARY_PATH_ORIG": "mine"})
        self.assertEqual(env["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertEqual(env["PATH"], "p")
        if sys.platform == "linux":
            self.assertEqual(env["LD_LIBRARY_PATH"], "mine")


if __name__ == "__main__":
    unittest.main()
