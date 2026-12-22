"""Boundary checks for the Python size limits."""

from pathlib import Path

from check import size_errors


def test_file_limit(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = Path("sample.py")
    path.write_text("# line\n" * 400)
    assert not list(size_errors(path))
    path.write_text("# line\n" * 401)
    assert list(size_errors(path)) == ["sample.py:1: file has 401 lines (max 400)"]


def test_decorated_async_method_limit(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = Path("sample.py")
    start = "class Example:\n    @staticmethod\n    async def method():\n"
    path.write_text(start + "        pass\n" * 78)
    assert not list(size_errors(path))
    path.write_text(start + "        pass\n" * 79)
    assert list(size_errors(path)) == [
        "sample.py:2: Example.method has 81 lines (max 80)"
    ]
