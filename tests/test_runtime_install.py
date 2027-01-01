import zipfile

from setup import install_windows_runtime


def test_restore_missing_libraries_without_overwriting_shared_server(tmp_path):
    archive = tmp_path / "runtime.zip"
    with zipfile.ZipFile(archive, "w") as runtime:
        runtime.writestr("llama-server.exe", b"replacement")
        runtime.writestr("ggml.dll", b"library")
        runtime.writestr("../outside.dll", b"unexpected")
    directory = tmp_path / "runtime"
    directory.mkdir()
    shared = tmp_path / "original"
    shared.write_bytes(b"existing")
    server = directory / "llama-server.exe"
    server.hardlink_to(shared)
    install_windows_runtime(archive, directory)
    assert server.samefile(shared)
    assert shared.read_bytes() == b"existing"
    assert (directory / "ggml.dll").read_bytes() == b"library"
    assert not (tmp_path / "outside.dll").exists()
