import importlib.util
from pathlib import Path

import pytest


def load_launch():
    path = Path(__file__).resolve().parents[2] / "scripts" / "launch.py"
    spec = importlib.util.spec_from_file_location("launch", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_portable_node_bin_is_under_deploy_runtime():
    launch = load_launch()
    node_bin = launch.portable_node_bin()
    assert node_bin.parts[-3:] == (".deploy", "runtime", "node") or node_bin.parts[-4:] == (
        ".deploy",
        "runtime",
        "node",
        "bin",
    )


def test_node_download_spec_points_to_nodejs_dist():
    launch = load_launch()
    url, filename = launch.node_download_spec()
    assert url.startswith(f"https://nodejs.org/dist/v{launch.NODE_VERSION}/")
    assert filename.startswith(f"node-v{launch.NODE_VERSION}-")
    assert filename.endswith(".zip") or filename.endswith(".tar.xz")
    urls, same_name = launch.node_download_urls()
    assert same_name == filename
    assert any("npmmirror.com" in item for item in urls)
    assert any("nodejs.org" in item for item in urls)


def test_vendor_wheels_unpack_for_current_python(tmp_path, monkeypatch):
    launch = load_launch()
    wheels = launch.selected_wheels()
    assert wheels, "项目目录中应包含当前平台可用的离线依赖包"
    dest = tmp_path / "packages"
    dest.mkdir()
    for wheel in wheels:
        launch.extract_wheel(wheel, dest)
    monkeypatch.syspath_prepend(str(dest))
    import fastapi  # noqa: F401
    import uvicorn  # noqa: F401
    import sqlalchemy  # noqa: F401


def test_windows_cmd_wraps_batch_files(monkeypatch):
    launch = load_launch()
    monkeypatch.setattr(launch.os, "name", "nt")
    wrapped = launch.windows_cmd([r"C:\Program Files\nodejs\npm.cmd", "install"])
    assert wrapped[:3] == ["cmd.exe", "/d", "/c"]
    assert "npm.cmd" in wrapped[3]
    assert launch.windows_cmd(["python", "-V"]) == ["python", "-V"]


def test_report_runtime_marks_missing_node(monkeypatch):
    launch = load_launch()
    monkeypatch.setattr(launch, "which", lambda name: None)
    monkeypatch.setattr(launch, "node_ready", lambda: False)
    monkeypatch.setattr(launch, "pip_available", lambda exe=None: True)
    monkeypatch.setattr(launch, "command_version", lambda exe, args: "pip 24.0")
    monkeypatch.setattr(launch, "frontend_bundled", lambda: False)
    missing = launch.report_runtime()
    assert "Node.js 18+" in missing


def test_bundled_frontend_does_not_require_node(monkeypatch):
    launch = load_launch()
    monkeypatch.setattr(launch, "which", lambda name: None)
    monkeypatch.setattr(launch, "node_ready", lambda: False)
    monkeypatch.setattr(launch, "pip_available", lambda exe=None: True)
    monkeypatch.setattr(launch, "command_version", lambda exe, args: "pip 24.0")
    monkeypatch.setattr(launch, "frontend_bundled", lambda: True)
    assert launch.report_runtime() == []


def test_batch_files_have_no_bom_and_use_crlf():
    root = Path(__file__).resolve().parents[2]
    for name in ("start.bat", "check-env.bat"):
        data = (root / name).read_bytes()
        assert data.startswith(b"@echo off\r\n"), name
        assert data.count(b"\n") == data.count(b"\r\n"), name


def test_committed_frontend_matches_source():
    assert load_launch().dist_matches_source()


def test_instance_id_matches_backend():
    from app.config import settings
    from app.main import INSTANCE_ID

    launch = load_launch()
    assert launch.instance_id() == INSTANCE_ID
    assert launch.APP_NAME == settings.app_name


def test_choose_port(monkeypatch):
    launch = load_launch()
    monkeypatch.setattr(launch, "port_free", lambda host, port: port >= 8002)

    monkeypatch.setattr(launch, "running_app", lambda port: None)
    assert launch.choose_port("0.0.0.0", 8000, False) == (8002, False)
    with pytest.raises(SystemExit):
        launch.choose_port("0.0.0.0", 8000, True)

    monkeypatch.setattr(launch, "running_app", lambda port: {"app": launch.APP_NAME})
    assert launch.choose_port("0.0.0.0", 8000, False) == (8002, False)

    mine = {"app": launch.APP_NAME, "instance": launch.instance_id()}
    monkeypatch.setattr(launch, "running_app", lambda port: mine if port == 8001 else None)
    assert launch.choose_port("0.0.0.0", 8000, False) == (8001, True)
