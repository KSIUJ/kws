"""Wspólne narzędzia testów: budowanie ZIP-ów i tymczasowy katalog stron."""

import io
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path

from django.test import override_settings

INDEX = b"<!doctype html><title>t</title>"


def make_zip(files: dict[str, bytes], *, symlinks: dict[str, str] | None = None) -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            info = zipfile.ZipInfo()
            info.filename = name  # bez normalizacji ZipInfo(name), która na Windowsie zmienia "\\" na "/"
            zf.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
        for name, target in (symlinks or {}).items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, target)
    buf.seek(0)
    return buf


class TempSitesRootMixin:
    def setUp(self):
        super().setUp()
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        overrides = override_settings(KWS_SITES_ROOT=self.root)
        overrides.enable()
        self.addCleanup(overrides.disable)
