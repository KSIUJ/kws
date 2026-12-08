"""Rozpakowywanie ZIP-ów: złośliwe archiwa, limity, dozwolone pliki."""

import io
import zipfile

from django.test import SimpleTestCase, override_settings

from sites import storage
from tests.helpers import INDEX, TempSitesRootMixin, make_zip


class ExtractTests(TempSitesRootMixin, SimpleTestCase):
    def extract(self, files, **kwargs):
        dest = self.root / "site" / "deployments" / "1"
        return dest, storage.extract_archive(make_zip(files, **kwargs), dest)

    def assertRejected(self, files, message, **kwargs):
        with self.assertRaisesMessage(storage.BadArchive, message):
            self.extract(files, **kwargs)
        # Odrzucone archiwum nie zostawia nic na dysku, także plików częściowych.
        leftovers = [p for p in self.root.rglob("*") if p.is_file()]
        self.assertEqual(leftovers, [])

    def test_ok(self):
        dest, result = self.extract({"index.html": INDEX, "css/a.css": b"body{}"})
        self.assertEqual((dest / "index.html").read_bytes(), INDEX)
        self.assertTrue((dest / "css" / "a.css").is_file())
        self.assertEqual(result, storage.ExtractResult(file_count=2, size_bytes=len(INDEX) + 6))

    def test_strips_single_top_level_dir(self):
        dest, _ = self.extract({"dist/index.html": INDEX, "dist/js/app.js": b""})
        self.assertTrue((dest / "index.html").is_file())
        self.assertTrue((dest / "js" / "app.js").is_file())

    def test_skips_os_junk(self):
        dest, result = self.extract(
            {"index.html": INDEX, "__MACOSX/._index.html": b"x", ".DS_Store": b"x", "img/Thumbs.db": b"x"}
        )
        self.assertEqual(result.file_count, 1)
        self.assertFalse((dest / ".DS_Store").exists())

    def test_zip_slip(self):
        self.assertRejected({"index.html": INDEX, "../../evil.html": b"x"}, "poza katalog")
        self.assertFalse((self.root / "evil.html").exists())

    def test_absolute_path(self):
        self.assertRejected({"index.html": INDEX, "/etc/evil.html": b"x"}, "poza katalog")

    def test_backslash_and_drive(self):
        # Na Linuksie "\" jest odrzucany wprost. Na Windowsie zipfile już przy odczycie zamienia
        # go na "/", więc to samo archiwum odpada jako wyjście poza katalog.
        self.assertRejected({"index.html": INDEX, "..\\evil.html": b"x"}, "")
        self.assertRejected({"index.html": INDEX, "C:/evil.html": b"x"}, "Niedozwolone znaki")

    def test_symlink(self):
        self.assertRejected({"index.html": INDEX}, "Dowiązania", symlinks={"secret.html": "/app/.env"})

    @override_settings(KWS_MAX_SITE_BYTES=10_000)
    def test_zip_bomb(self):
        # 1 MB zer kompresuje się do ~1 kB: mały upload, duży po rozpakowaniu.
        self.assertRejected({"index.html": INDEX, "bomb.txt": b"\0" * 1_000_000}, "przekracza limit")

    @override_settings(KWS_MAX_SITE_BYTES=10_000)
    def test_zip_bomb_with_lying_header(self):
        # Nagłówek deklaruje 10 B, więc wstępne sprawdzenie w _plan przepuszcza archiwum.
        # zipfile i tak nie oddaje więcej, niż deklaruje nagłówek (kończy się błędem CRC),
        # a _write liczy prawdziwe bajty. Na dysk nie może trafić więcej niż limit.
        buf = make_zip({"bomb.txt": b"\0" * 1_000_000})
        with zipfile.ZipFile(buf) as zf:
            (info,) = zf.infolist()
            info.file_size = 10
            with self.assertRaises((storage.BadArchive, zipfile.BadZipFile)):
                storage._write(zf, [(info, storage.PurePosixPath("bomb.txt"))], self.root)
        self.assertLessEqual((self.root / "bomb.txt").stat().st_size, 10_000)

    @override_settings(KWS_MAX_FILES=3)
    def test_too_many_files(self):
        self.assertRejected({"index.html": INDEX, **{f"{i}.txt": b"" for i in range(3)}}, "Za dużo plików")

    def test_disallowed_extensions(self):
        for name in ["x.php", "x.exe", "x.sh", "LICENSE", ".htaccess", "x.html.php"]:
            with self.subTest(name=name):
                self.assertRejected({"index.html": INDEX, name: b"x"}, "Niedozwolony typ pliku")

    def test_duplicate_case_insensitive(self):
        self.assertRejected({"index.html": INDEX, "a.html": b"1", "A.html": b"2"}, "Powtórzony plik")

    def test_file_and_dir_conflict(self):
        self.assertRejected({"index.html": INDEX, "a.html": b"1", "a.html/b.html": b"2"}, "Konflikt")

    def test_requires_index(self):
        self.assertRejected({"about.html": INDEX}, "Brak index.html")

    def test_empty(self):
        self.assertRejected({}, "puste")

    def test_not_a_zip(self):
        with self.assertRaisesMessage(storage.BadArchive, "poprawny plik ZIP"):
            storage.extract_archive(io.BytesIO(b"not a zip"), self.root / "x")
