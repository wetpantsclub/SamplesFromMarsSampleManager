import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

import library


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "ZIPs"
        self.base = self.root / "Ableton"
        self.source.mkdir()
        self.base.mkdir()
        self.locations = (self.source,)
        self.events = []
        self.write_zip("101.zip", {
            "101 From Mars/WAV/Hit.wav": b"shared audio",
            "101 From Mars/MIDI/MPC4000/Swing.mid": b"shared MIDI",
            "101 From Mars/Presets/Ableton Live/Instrument.adg": b"Ableton preset",
            "101 From Mars/Presets/Ableton Live/Project Samples/Hit.wav": b"Ableton audio",
            "101 From Mars/Presets/Logic EXS/Instrument.exs": b"Logic preset",
            "101 From Mars/Docs/Logic EXS/Guide.pdf": b"Instructions",
            "101 From Mars/Docs/Installation/Installation Instructions - Ableton.rtfd/TXT.rtf": b"Instructions",
            "101 From Mars/Docs/Kontakt 5.6/Supporting Image.png": b"Image",
            "101 From Mars/Docs/Installation/Installation Instructions For Kontakt 5.6.rtf": b"Instructions",
            "101 From Mars/Docs/Installation/Installation Video - Logic.mp4": b"Video",
            "101 From Mars/Docs/Installation Instructions - All.rtf": b"Shared instructions",
            "__MACOSX/101 From Mars/._WAV": b"metadata",
        })
        self.catalog = library.scan(self.locations, self.events.append)
        self.pid, = self.catalog
        self.pack = self.base / library.MANAGED / "101 From Mars"

    def write_zip(self, name, files):
        path = self.source / name
        with ZipFile(path, "w") as archive:
            for filename, data in files.items():
                archive.writestr(filename, data)
        return path

    def preview(self, desired, formats):
        return library.plan(self.base, self.locations, self.catalog, desired, formats)

    def apply(self, desired, formats, preview=None):
        if preview is None:
            preview = self.preview(desired, formats)
        library.apply(self.base, self.locations, self.catalog, desired, formats,
                      preview, self.events.append, lambda *_: None)

    def test_preview_install_replace_remove_and_keep_legacy(self):
        legacy = self.base / "101 From Mars"
        legacy.mkdir()
        (legacy / "Keep.wav").write_bytes(b"legacy")
        preview = self.preview({self.pid}, {"Ableton Live"})
        self.assertEqual(preview[0].operation, "Install")
        self.assertFalse(self.pack.parent.exists())
        self.apply({self.pid}, {"Ableton Live"}, preview)
        self.assertEqual((self.pack / "WAV/Hit.wav").read_bytes(), b"shared audio")
        self.assertTrue((self.pack / "MIDI/MPC4000/Swing.mid").is_file())
        self.assertFalse((self.pack / "Docs/Logic EXS").exists())
        self.assertFalse((self.pack / "Docs/Kontakt 5.6").exists())
        self.assertFalse((self.pack / "Docs/Installation/Installation Instructions For Kontakt 5.6.rtf").exists())
        self.assertFalse((self.pack / "Docs/Installation/Installation Video - Logic.mp4").exists())
        self.assertTrue((self.pack / "Docs/Installation/Installation Instructions - Ableton.rtfd/TXT.rtf").is_file())
        self.assertTrue((self.pack / "Docs/Installation Instructions - All.rtf").is_file())
        self.assertTrue((self.pack / "Presets/Ableton Live/Project Samples/Hit.wav").is_file())
        self.assertFalse((self.pack / "Presets/Logic EXS").exists())
        self.assertEqual(self.preview({self.pid}, {"Ableton Live"}), ())
        shared = self.pack / "WAV/Hit.wav"
        identity = shared.stat()
        changes = self.preview({self.pid}, {"Logic / EXS"})
        self.assertEqual(changes[0].operation, "Update")
        self.assertIn("WAV/Hit.wav", changes[0].unchanged)
        self.assertTrue(all(entry.format == "Logic / EXS" for entry in changes[0].to_write))
        self.apply({self.pid}, {"Logic / EXS"})
        self.assertEqual((shared.stat().st_ino, shared.stat().st_mtime_ns),
                         (identity.st_ino, identity.st_mtime_ns))
        self.assertFalse((self.pack / "Presets/Ableton Live").exists())
        self.assertFalse((self.pack / "Docs/Installation/Installation Instructions - Ableton.rtfd").exists())
        self.assertTrue((self.pack / "Docs/Logic EXS/Guide.pdf").is_file())
        self.assertTrue((self.pack / "Docs/Installation/Installation Video - Logic.mp4").is_file())
        self.assertTrue((self.pack / "Presets/Logic EXS/Instrument.exs").is_file())
        self.catalog = {}
        self.assertEqual(self.preview({self.pid}, set()), ())
        self.apply(set(), set())
        self.assertFalse(self.pack.exists())
        self.assertEqual((legacy / "Keep.wav").read_bytes(), b"legacy")

    def test_extra_file_prevents_removal(self):
        self.apply({self.pid}, set())
        extra = self.pack / "mine.wav"
        extra.write_bytes(b"mine")
        with self.assertRaisesRegex(ValueError, "Unmanaged item"):
            self.apply(set(), set())
        self.assertEqual(extra.read_bytes(), b"mine")

    def test_preview_removes_old_unselected_format_documentation(self):
        classify = library.format_of
        with patch.object(library, "format_of", side_effect=lambda path:
                          None if path[0] == "Docs" else classify(path)):
            self.catalog = library.scan(self.locations, self.events.append)
        self.apply({self.pid}, {"Ableton Live"})
        self.assertTrue((self.pack / "Docs/Kontakt 5.6").is_dir())
        self.catalog = library.scan(self.locations, self.events.append)
        changes = self.preview({self.pid}, {"Ableton Live"})
        self.assertEqual(changes[0].operation, "Update")
        self.assertEqual(changes[0].to_write, ())
        self.assertEqual(changes[0].size, 0)
        with patch.object(library, "ZipFile", side_effect=AssertionError("Unexpected ZIP read")):
            self.apply({self.pid}, {"Ableton Live"}, changes)
        self.assertFalse((self.pack / "Docs/Kontakt 5.6").exists())

    def test_modified_file_prevents_replacement(self):
        self.apply({self.pid}, set())
        hit = self.pack / "WAV/Hit.wav"
        hit.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Modified file"):
            self.apply({self.pid}, {"Ableton Live"})
        self.assertEqual(hit.read_bytes(), b"changed")

    def test_removal_hashes_each_file_once_after_confirmation(self):
        with patch.object(library.windows_metadata, "supports_cache", return_value=False):
            self.apply({self.pid}, set())
        preview = self.preview(set(), set())
        old = preview[0].old
        with patch.object(library, "digest_stream", wraps=library.digest_stream) as digest:
            library.verify(self.pack, old, self.events.append, hash_files=False)
            self.assertEqual(digest.call_count, 0)
            self.apply(set(), set(), preview)
            self.assertEqual(digest.call_count, len(old.data["files"]))

    def test_removal_detects_same_size_edit_after_preview(self):
        self.apply({self.pid}, set())
        preview = self.preview(set(), set())
        hit = self.pack / "WAV/Hit.wav"
        original = hit.stat()
        hit.write_bytes(b"edited audio")
        os.utime(hit, ns=(original.st_atime_ns, original.st_mtime_ns))
        self.assertEqual(hit.stat().st_size, preview[0].old.data["files"]["WAV/Hit.wav"]["size"])
        with self.assertRaisesRegex(ValueError, "Modified file"):
            self.apply(set(), set(), preview)
        self.assertEqual(hit.read_bytes(), b"edited audio")

    def test_ntfs_manifest_skips_hash_for_unchanged_files(self):
        if not library.windows_metadata.supports_cache(self.base):
            self.skipTest("A fixed NTFS volume is needed for this test")
        self.apply({self.pid}, set())
        preview = self.preview(set(), set())
        self.assertTrue(all(row.get("ntfs_token") for row in preview[0].old.data["files"].values()))
        with patch.object(library, "digest_stream", wraps=library.digest_stream) as digest:
            self.apply(set(), set(), preview)
            self.assertEqual(digest.call_count, 0)

    def test_ntfs_replacement_with_same_size_and_time_is_hashed(self):
        if not library.windows_metadata.supports_cache(self.base):
            self.skipTest("A fixed NTFS volume is needed for this test")
        self.apply({self.pid}, set())
        preview = self.preview(set(), set())
        hit = self.pack / "WAV/Hit.wav"
        original = hit.stat()
        replacement = self.root / "replacement.wav"
        replacement.write_bytes(b"edited audio")
        os.utime(replacement, ns=(original.st_atime_ns, original.st_mtime_ns))
        replacement.replace(hit)
        with patch.object(library, "digest_stream", wraps=library.digest_stream) as digest:
            with self.assertRaisesRegex(ValueError, "Modified file"):
                self.apply(set(), set(), preview)
            self.assertEqual(digest.call_count, 1)

    def test_unowned_folder_prevents_install(self):
        self.pack.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "no ownership"):
            self.preview({self.pid}, set())

    def test_stale_preview_rejected(self):
        preview = self.preview({self.pid}, set())
        self.write_zip("101.zip", {"101 From Mars/WAV/new.wav": b"changed ZIP"})
        with self.assertRaisesRegex(ValueError, "Archive changed"):
            self.apply({self.pid}, set(), preview)
        self.assertFalse(self.pack.exists())

    def test_corrupt_extraction_preserves_existing_pack(self):
        self.apply({self.pid}, set())
        with patch.object(library, "stage", side_effect=OSError("Unable to extract")):
            with self.assertRaisesRegex(OSError, "Unable to extract"):
                self.apply({self.pid}, {"Ableton Live"})
        self.assertTrue((self.pack / "WAV/Hit.wav").is_file())
        self.assertFalse(list(self.pack.parent.glob(".sfm-txn-*")))

    def test_failed_publish_restores_previous_pack(self):
        self.apply({self.pid}, {"Ableton Live"})
        with patch.object(Path, "replace", side_effect=OSError("Unable to publish")):
            with self.assertRaisesRegex(OSError, "Unable to publish"):
                self.apply({self.pid}, {"Logic / EXS"})
        self.assertEqual(self.preview({self.pid}, {"Ableton Live"}), ())
        old = library.installed(self.base)[self.pid]
        library.verify(self.pack, old, self.events.append)
        self.assertFalse(list(self.pack.parent.glob(".sfm-txn-*")))

    def test_archive_update_writes_only_new_and_changed_members(self):
        self.apply({self.pid}, set())
        shared = self.pack / "MIDI/MPC4000/Swing.mid"
        identity = shared.stat()
        self.write_zip("101.zip", {
            "101 From Mars/WAV/Hit.wav": b"new hit",
            "101 From Mars/WAV/new.wav": b"added",
            "101 From Mars/MIDI/MPC4000/Swing.mid": b"shared MIDI",
        })
        self.catalog = library.scan(self.locations, self.events.append)
        changes = self.preview({self.pid}, set())
        self.assertEqual(changes[0].to_update, ("WAV/Hit.wav",))
        self.assertEqual(changes[0].size, len(b"new hitadded"))
        archive_open = ZipFile.open
        extracted = []

        def track(archive, name, *args, **kwargs):
            extracted.append(name)
            return archive_open(archive, name, *args, **kwargs)

        with patch.object(ZipFile, "open", track):
            self.apply({self.pid}, set(), changes)
        self.assertEqual(extracted, ["101 From Mars/WAV/Hit.wav", "101 From Mars/WAV/new.wav"])
        self.assertEqual(shared.stat().st_ino, identity.st_ino)
        self.assertEqual((self.pack / "WAV/Hit.wav").read_bytes(), b"new hit")
        self.assertFalse((self.pack / "Docs").exists())
        self.assertEqual(self.preview({self.pid}, set()), ())

    def test_unsafe_paths_and_collisions(self):
        link = ZipInfo("Pack/link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        cases = [
            {"../escaped.wav": b"x"},
            {"/root.wav": b"x"},
            {"C:/drive.wav": b"x"},
            {"Pack/WAV/hit.wav:stream": b"x"},
            {"Pack/WAV/COM1.wav": b"x"},
            {"Pack/Wav/one.wav": b"x", "Pack/WAV/two.wav": b"y"},
            {"Pack/WAV/One.wav": b"x", "Pack/WAV/one.wav": b"y"},
            {"Pack/WAV": b"x", "Pack/WAV/one.wav": b"y"},
            {link: b"../target"},
        ]
        for files in cases:
            with self.subTest(files=files):
                path = self.write_zip("invalid.zip", files)
                with self.assertRaises(ValueError):
                    library.inspect(path)

    def test_duplicate_pack_types_are_excluded(self):
        self.write_zip("duplicate.zip", {"101 From Mars/WAV/x.wav": b"x"})
        self.assertEqual(library.scan(self.locations, self.events.append), {})
        self.assertTrue(any("Duplicate pack excluded" in event for event in self.events))

    def test_interrupted_transaction_blocks_further_changes(self):
        self.pack.parent.mkdir()
        (self.pack.parent / ".sfm-txn-interrupted").mkdir()
        with self.assertRaisesRegex(ValueError, "needs recovery"):
            self.preview({self.pid}, set())


if __name__ == "__main__":
    unittest.main()
