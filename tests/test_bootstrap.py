import hashlib
from pathlib import Path
import subprocess

import bootstrap


def test_dependency_setup_skips_pip_when_marker_and_imports_match(tmp_path, monkeypatch):
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("flask>=3.0\n", encoding="utf-8")
    marker = tmp_path / ".findtrack-requirements.sha256"
    marker.write_text(
        hashlib.sha256(requirements.read_bytes()).hexdigest(),
        encoding="ascii",
    )
    monkeypatch.setattr(bootstrap, "_probe_runtime", lambda python: (bool(python), ""))

    def unexpected_pip(*args, **kwargs):
        assert not args and not kwargs
        raise AssertionError("pip should not run when setup is current")

    monkeypatch.setattr(bootstrap.subprocess, "run", unexpected_pip)
    bootstrap._ensure_dependencies(Path("python"), requirements, marker, False)


def test_dependency_setup_repairs_broken_torch_with_cpu_build(tmp_path, monkeypatch):
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("flask>=3.0\n", encoding="utf-8")
    marker = tmp_path / ".findtrack-requirements.sha256"
    probe_results = iter([
        (True, "OPTIONAL_IMPORT_ERROR:torch:OSError:DLL load failed"),
        (True, ""),
    ])

    def probe(python):
        assert python == Path("python")
        return next(probe_results)

    monkeypatch.setattr(bootstrap, "_probe_runtime", probe)
    pip_commands = []

    def record_pip(command, **kwargs):
        assert kwargs["check"] is True
        pip_commands.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(bootstrap.subprocess, "run", record_pip)
    bootstrap._ensure_dependencies(Path("python"), requirements, marker, False)

    assert "--force-reinstall" in pip_commands[0]
    assert bootstrap.CPU_TORCH_INDEX in pip_commands[0]
    assert pip_commands[1][pip_commands[1].index("-r") + 1] == str(requirements)
    assert marker.read_text(encoding="ascii").strip() == hashlib.sha256(
        requirements.read_bytes()
    ).hexdigest()


def test_dependency_setup_keeps_web_app_available_if_ai_runtime_stays_broken(
    tmp_path, monkeypatch, capsys
):
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("flask>=3.0\n", encoding="utf-8")
    marker = tmp_path / ".findtrack-requirements.sha256"
    torch_error = "OPTIONAL_IMPORT_ERROR:torch:ImportError:DLL load failed"
    monkeypatch.setattr(
        bootstrap,
        "_probe_runtime",
        lambda python: (bool(python), torch_error),
    )
    def record_pip(command, **kwargs):
        assert kwargs["check"] is True
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(bootstrap.subprocess, "run", record_pip)

    bootstrap._ensure_dependencies(Path("python"), requirements, marker, False)

    assert marker.is_file()
    assert "The app will start" in capsys.readouterr().out
