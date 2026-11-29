import importlib.util
from pathlib import Path

import pytest


@pytest.fixture
def smoke_script():
    path = Path(__file__).resolve().parents[1] / "pc-worker" / "smoke_test.py"
    spec = importlib.util.spec_from_file_location("pc_worker_smoke", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(("available", "broken", "expected"), [
    (("deno", "node"), (), "deno"),
    (("node",), (), "node"),
    (("deno", "node"), ("deno",), "node"),
    (("deno",), ("deno",), None),
    ((), (), None),
])
def test_js_runtime_only_checks_service_path_without_worker_key(smoke_script, monkeypatch, capsys, available, broken, expected):
    monkeypatch.setattr(smoke_script.sys, "argv", ["smoke_test.py", "--check-js-runtime-only"])
    monkeypatch.delenv("WORKER_KEY", raising=False)
    monkeypatch.delenv("WORKER_URL", raising=False)
    monkeypatch.delenv("WORKER_TEST_MEDIA_URL", raising=False)
    monkeypatch.setattr(smoke_script.shutil, "which", lambda name: name if name in available else None)
    monkeypatch.setattr(smoke_script, "smoke", lambda *args: pytest.fail("runtime preflight made HTTP requests"))
    invoked = []

    def run(command, *, check, timeout, stdout, stderr):
        runtime, version_flag = command
        assert version_flag == "--version" and check and timeout > 0
        assert stdout == stderr == smoke_script.subprocess.DEVNULL
        invoked.append(runtime)
        if runtime in broken:
            raise smoke_script.subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(smoke_script.subprocess, "run", run)
    assert smoke_script.main() == (0 if expected else 1)
    output = capsys.readouterr()
    if expected:
        assert output.out == f"PASS {expected} runs on PATH\n"
        assert invoked[-1] == expected
    else:
        assert "FAIL no working Deno or Node on PATH" in output.err
