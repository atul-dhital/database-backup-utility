# tests/test_compression.py
from backup.compression import compress_file, decompress_file


def test_compress_and_decompress_roundtrip(tmp_path):
    """Compressing then decompressing should return the exact original content."""

    original_file = tmp_path / "data.txt"
    original_content = b"Hello, this is test data for compression."
    original_file.write_bytes(original_content)

    compressed_path = compress_file(str(original_file), remove_original=False)
    assert compressed_path.endswith(".gz")

    decompressed_path = decompress_file(compressed_path, str(tmp_path / "restored.txt"))
    restored_content = open(decompressed_path, "rb").read()

    assert restored_content == original_content


def test_compress_removes_original_by_default(tmp_path):
    """By default, compress_file should delete the uncompressed source."""
    import os

    original_file = tmp_path / "data.txt"
    original_file.write_bytes(b"some data")

    compress_file(str(original_file))  # remove_original defaults to True

    assert not os.path.exists(original_file)


def test_zip_traversal_rejected(tmp_path):
    import zipfile
    import pytest
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("../escaped.txt", "no")
    with pytest.raises(ValueError):
        decompress_file(str(archive))
    assert not (tmp_path / "unsafe").exists()
    assert not (tmp_path.parent / "escaped.txt").exists()


def test_decompress_preserves_existing_destination(tmp_path):
    import pytest
    target = tmp_path / "backup.txt"
    target.write_text("keep")
    compressed = compress_file(str(target), remove_original=False)
    with pytest.raises(FileExistsError):
        decompress_file(compressed)
    assert target.read_text() == "keep"


def test_zip_roundtrip(tmp_path):
    source = tmp_path / "mongo"
    source.mkdir()
    (source / "data.bson").write_bytes(b"synthetic")
    compressed = compress_file(str(source), remove_original=True)
    restored = decompress_file(compressed)
    assert (source / "data.bson").read_bytes() == b"synthetic"
    assert restored == str(source)
