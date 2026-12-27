# backup/compression.py
# Handles compressing and decompressing backup files.
# Supports both single files (gzip) and folders (zip) —
# needed because MongoDB backups are directories, unlike SQLite/MySQL.

import gzip
import shutil
import os
import stat
import tempfile
import zipfile
from pathlib import PurePosixPath, PureWindowsPath

def compress_file(source_path: str, remove_original: bool = True) -> str:
    """Compress a file or folder. Files use gzip (.gz), folders use zip (.zip)."""
    if os.path.isdir(source_path):
        # shutil.make_archive adds the extension itself, so pass the base name without it
        archive_base = source_path.rstrip(os.sep)
        archive_path = shutil.make_archive(archive_base, 'zip', source_path)

        if remove_original:
            shutil.rmtree(source_path)

        return archive_path

    else:
        compressed_path = source_path + ".gz"
        with open(source_path, 'rb') as f_in:
            with gzip.open(compressed_path, 'wb') as f_out:
                shutil.copyfileobj(f_in, f_out)

        if remove_original:
            os.remove(source_path)

        return compressed_path


def decompress_file(compressed_path: str, output_path: str | None = None) -> str:
    """Restore an archive to a new path; never overwrite an existing backup."""
    if not compressed_path.endswith((".zip", ".gz")):
        raise ValueError("Unsupported archive format")
    if output_path is None:
        output_path = compressed_path[:-4] if compressed_path.endswith(".zip") else compressed_path[:-3]
    if os.path.lexists(output_path):
        raise FileExistsError(output_path)
    parent = os.path.dirname(os.path.abspath(output_path))
    if compressed_path.endswith(".zip"):
        with zipfile.ZipFile(compressed_path) as archive:
            for entry in archive.infolist():
                name = entry.filename
                posix = PurePosixPath(name)
                windows = PureWindowsPath(name)
                if (not name or posix.is_absolute() or windows.drive or "\\" in name
                        or ".." in posix.parts or stat.S_ISLNK(entry.external_attr >> 16)):
                    raise ValueError(f"Unsafe archive member: {name!r}")
            with tempfile.TemporaryDirectory(dir=parent) as scratch:
                restored = os.path.join(scratch, "restored")
                os.mkdir(restored)
                archive.extractall(restored)
                if os.path.lexists(output_path):
                    raise FileExistsError(output_path)
                os.rename(restored, output_path)
    else:
        with tempfile.TemporaryDirectory(dir=parent) as scratch:
            restored = os.path.join(scratch, "restored")
            with gzip.open(compressed_path, "rb") as f_in, open(restored, "xb") as f_out:
                shutil.copyfileobj(f_in, f_out)
            if os.path.lexists(output_path):
                raise FileExistsError(output_path)
            os.rename(restored, output_path)
    return output_path
