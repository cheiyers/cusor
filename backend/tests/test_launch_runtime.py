import importlib.util
from pathlib import Path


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


def test_report_runtime_marks_missing_node(monkeypatch):
    launch = load_launch()
    monkeypatch.setattr(launch, "which", lambda name: None)
    monkeypatch.setattr(launch, "node_ready", lambda: False)
    monkeypatch.setattr(launch, "pip_available", lambda exe=None: True)
    monkeypatch.setattr(launch, "command_version", lambda exe, args: "pip 24.0")
    missing = launch.report_runtime()
    assert "Node.js 18+" in missing
