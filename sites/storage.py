"""Pliki stron na dysku: bezpieczne rozpakowanie ZIP-a i przełączanie aktywnej wersji.

Układ w KWS_SITES_ROOT (nginx serwuje <slug>/current/):

    <slug>/deployments/<id>/              rozpakowana wersja
    <slug>/current -> deployments/<id>    względny symlink, podmieniany atomowo

Symlink jest względny, bo aplikacja i nginx montują ten katalog pod różnymi ścieżkami.
"""

import os
import shutil
import stat
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from django.conf import settings

# Tylko pliki statyczne, które nginx poda z poprawnym Content-Type (po rozszerzeniu,
# z nosniff). Brak .exe, .php, .sh itp., a także plików bez rozszerzenia.
ALLOWED_EXTENSIONS = frozenset(
    {
        ".html", ".htm", ".css", ".js", ".json", ".map", ".txt", ".xml",
        ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico",
        ".woff", ".woff2", ".ttf", ".otf", ".pdf",
    }
)  # fmt: skip

# Śmieci dodawane przez systemy przy pakowaniu: pomijane, a nie odrzucane.
JUNK_DIRS = frozenset({"__MACOSX"})
JUNK_FILES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})

MAX_PATH_LENGTH = 255
MAX_DEPTH = 20
_CHUNK = 64 * 1024
_ZIP_ENCRYPTED_FLAG = 0x1


class BadArchive(Exception):
    """Archiwum odrzucone. Komunikat jest pokazywany użytkownikowi."""


@dataclass(frozen=True)
class ExtractResult:
    file_count: int
    size_bytes: int


def site_dir(slug: str) -> Path:
    return Path(settings.KWS_SITES_ROOT) / slug


def deployment_dir(slug: str, deployment_id: int) -> Path:
    return site_dir(slug) / "deployments" / str(deployment_id)


def extract_archive(fileobj, dest: Path) -> ExtractResult:
    """Rozpakowuje ZIP do nowego katalogu `dest`.

    Najpierw sprawdza wszystkie wpisy, potem zapisuje pliki do katalogu tymczasowego
    i na końcu zmienia jego nazwę na `dest`. Przy błędzie nie zostawia nic na dysku.
    """
    if dest.exists():
        raise FileExistsError(dest)
    partial = dest.with_name(f".{dest.name}.partial")
    partial.mkdir(parents=True)
    try:
        try:
            with zipfile.ZipFile(fileobj) as zf:
                files = _plan(zf)
                size = _write(zf, files, partial)
        except zipfile.BadZipFile as exc:
            raise BadArchive("To nie jest poprawny plik ZIP.") from exc
        except NotImplementedError as exc:  # np. kompresja deflate64
            raise BadArchive("Nieobsługiwana metoda kompresji. Spakuj zwykłym ZIP-em.") from exc
        partial.rename(dest)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    return ExtractResult(file_count=len(files), size_bytes=size)


def _plan(zf: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, PurePosixPath]]:
    """Sprawdza wszystkie wpisy, zanim cokolwiek trafi na dysk. Zwraca pliki do zapisania."""
    files = []
    for info in zf.infolist():
        name = info.filename
        if "\\" in name or ":" in name or "\0" in name:
            raise BadArchive(f"Niedozwolone znaki w ścieżce: {name!r}")
        path = PurePosixPath(name)
        if name.startswith("/") or ".." in path.parts:
            raise BadArchive(f"Ścieżka wychodzi poza katalog strony: {name!r}")
        if stat.S_ISLNK(info.external_attr >> 16):
            raise BadArchive(f"Dowiązania symboliczne są niedozwolone: {name!r}")
        if info.flag_bits & _ZIP_ENCRYPTED_FLAG:
            raise BadArchive(f"Zaszyfrowane pliki są niedozwolone: {name!r}")
        if not path.parts or JUNK_DIRS & set(path.parts) or path.name in JUNK_FILES or info.is_dir():
            continue
        files.append((info, path))

    if not files:
        raise BadArchive("Archiwum jest puste.")
    if len(files) > settings.KWS_MAX_FILES:
        raise BadArchive(f"Za dużo plików: {len(files)} (limit {settings.KWS_MAX_FILES}).")

    # Spakowany katalog (np. dist/) zamiast jego zawartości: zdejmujemy wspólny katalog.
    if len({p.parts[0] for _, p in files}) == 1 and all(len(p.parts) > 1 for _, p in files):
        files = [(info, PurePosixPath(*p.parts[1:])) for info, p in files]

    seen = set()
    for _, path in files:
        if len(str(path)) > MAX_PATH_LENGTH or len(path.parts) > MAX_DEPTH:
            raise BadArchive(f"Za długa ścieżka: {str(path)[:80]!r}…")
        if path.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise BadArchive(
                f"Niedozwolony typ pliku: {str(path)!r}. Dozwolone: {', '.join(sorted(ALLOWED_EXTENSIONS))}."
            )
        key = str(path).lower()
        if key in seen:
            raise BadArchive(f"Powtórzony plik (wielkość liter się nie liczy): {str(path)!r}")
        seen.add(key)
    if "index.html" not in seen:
        raise BadArchive("Brak index.html w głównym katalogu strony.")

    # Szybkie odrzucenie po nagłówkach. Nagłówki mogą kłamać, więc _write i tak liczy bajty.
    if sum(info.file_size for info, _ in files) > settings.KWS_MAX_SITE_BYTES:
        raise BadArchive(_too_big_message())
    return files


def _write(zf: zipfile.ZipFile, files: list[tuple[zipfile.ZipInfo, PurePosixPath]], root: Path) -> int:
    root = root.resolve()
    limit = settings.KWS_MAX_SITE_BYTES
    total = 0
    for info, path in files:
        target = (root / path).resolve()
        if not target.is_relative_to(root):  # druga linia obrony, po _plan
            raise BadArchive(f"Ścieżka wychodzi poza katalog strony: {str(path)!r}")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("xb") as out:
                while chunk := src.read(_CHUNK):
                    # Prawdziwe bajty po rozpakowaniu, nie rozmiar z nagłówka: chroni przed zip bombą.
                    total += len(chunk)
                    if total > limit:
                        raise BadArchive(_too_big_message())
                    out.write(chunk)
        except (FileExistsError, NotADirectoryError) as exc:
            raise BadArchive(f"Konflikt ścieżek (plik i katalog o tej samej nazwie): {str(path)!r}") from exc
    return total


def _too_big_message() -> str:
    return f"Strona po rozpakowaniu przekracza limit {settings.KWS_MAX_SITE_BYTES // (1024 * 1024)} MB."


def activate(slug: str, deployment_id: int) -> None:
    """Przełącza <slug>/current na podaną wersję jedną atomową operacją."""
    sdir = site_dir(slug)
    target = os.path.join("deployments", str(deployment_id))
    if not (sdir / target).is_dir():
        raise FileNotFoundError(sdir / target)
    link = sdir / "current"
    tmp = sdir / f".current-{uuid.uuid4().hex}"
    os.symlink(target, tmp, target_is_directory=True)
    try:
        os.replace(tmp, link)  # rename(2): atomowe na Linuksie
    except PermissionError:
        # Windows (tylko lokalne testy) nie podmienia istniejącego dowiązania do katalogu.
        if os.name != "nt":
            tmp.unlink()
            raise
        link.unlink()
        os.replace(tmp, link)


def active_deployment_id(slug: str) -> int | None:
    """Wersja, na którą wskazuje <slug>/current (to, co faktycznie serwuje nginx)."""
    try:
        return int(Path(os.readlink(site_dir(slug) / "current")).name)
    except FileNotFoundError:
        return None


def remove_deployment(slug: str, deployment_id: int) -> None:
    shutil.rmtree(deployment_dir(slug, deployment_id), ignore_errors=True)
