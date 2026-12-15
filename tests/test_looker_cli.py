# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import json
import os
import subprocess
import sys

import pytest

from looker_deployer.utils import looker_cli


@pytest.fixture(autouse=True)
def clean_looker_env_and_cache(monkeypatch):
    for key in list(os.environ):
        if key.startswith("LOOKERSDK_") or key == "LOOKER_CLI_PATH":
            monkeypatch.delenv(key, raising=False)
    looker_cli._VERSION_CACHE.clear()
    yield
    looker_cli._VERSION_CACHE.clear()


def _fake_version_runner(stdout="looker-cli 1.4.0 (commit: abc1234, built: 2026-12-03)\n", returncode=0, stderr=""):
    calls = []

    def _runner(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr=stderr)

    _runner.calls = calls
    return _runner


def test_parse_looker_cli_version_variants():
    assert looker_cli.parse_looker_cli_version("looker-cli 1.4.0") == ((1, 4, 0), None)
    assert looker_cli.parse_looker_cli_version(
        "looker-cli 1.4.0 (commit: c55a2ec, built: 2026-12-03T19:10:14Z)\n"
    ) == ((1, 4, 0), None)
    assert looker_cli.parse_looker_cli_version("looker-cli v2.1.3-rc1\n") == ((2, 1, 3), "rc1")

    assert looker_cli.is_supported_version((1, 4, 0), None) is True
    assert looker_cli.is_supported_version((1, 5, 0), None) is True
    assert looker_cli.is_supported_version((2, 0, 0), "alpha.1") is True
    assert looker_cli.is_supported_version((1, 4, 0), "rc1") is False
    assert looker_cli.is_supported_version((1, 3, 9), None) is False


@pytest.mark.parametrize("bad_output", ["", "   \n", "gzr 0.2.0", "unknown version output"])
def test_parse_looker_cli_version_rejects_garbled(bad_output):
    with pytest.raises(looker_cli.LookerCLIError):
        looker_cli.parse_looker_cli_version(bad_output)


@pytest.mark.parametrize(
    "stdout,returncode",
    [
        ("looker-cli 1.3.0\n", 0),
        ("looker-cli 1.2.1 (commit: deadbee)\n", 0),
        ("looker-cli 1.4.0-rc1\n", 0),
        ("not-a-version\n", 0),
        ("", 1),
    ],
)
def test_verify_looker_cli_version_fails_closed(stdout, returncode):
    runner = _fake_version_runner(stdout=stdout, returncode=returncode, stderr="error")
    with pytest.raises(looker_cli.LookerCLIError):
        looker_cli.verify_looker_cli_version("/usr/local/bin/looker-cli", runner=runner)


def test_verify_looker_cli_version_caches_default_runner(mocker):
    mock_run = mocker.patch(
        "looker_deployer.utils.looker_cli.subprocess.run",
        return_value=subprocess.CompletedProcess(
            ["/usr/local/bin/looker-cli", "version"],
            0,
            stdout="looker-cli 1.4.0\n",
            stderr="",
        ),
    )
    assert looker_cli.verify_looker_cli_version("/usr/local/bin/looker-cli") == (1, 4, 0)
    assert looker_cli.verify_looker_cli_version("/usr/local/bin/looker-cli") == (1, 4, 0)
    assert mock_run.call_count == 1
    assert mock_run.call_args[1]["shell"] is False


def test_resolve_looker_cli_windows_finds_exe_and_skips_relative_and_cwd():
    existing = {
        r"looker-cli.exe",
        r".\looker-cli.exe",
        r"relative\bin\looker-cli.exe",
        r"C:\Tools\looker-cli.exe",
    }
    env = {"PATH": r";.;relative\bin;C:\Tools"}
    runner = _fake_version_runner()
    resolved = looker_cli.resolve_looker_cli(
        env=env,
        is_win=True,
        isfile_fn=lambda p: p in existing,
        version_runner=runner,
    )
    assert resolved == r"C:\Tools\looker-cli.exe"
    assert runner.calls[0][0] == [r"C:\Tools\looker-cli.exe", "version"]


def test_resolve_looker_cli_windows_rejects_bat_and_cmd_shims():
    for ext in (".bat", ".cmd"):
        existing = {rf"C:\Tools\looker-cli{ext}"}
        env = {"PATH": r"C:\Tools"}
        with pytest.raises(looker_cli.LookerCLIError, match="batch wrapper"):
            looker_cli.resolve_looker_cli(
                env=env,
                is_win=True,
                isfile_fn=lambda p: p in existing,
                verify_version=False,
            )


def test_resolve_looker_cli_windows_explicit_override_requires_exe_and_normalizes():
    existing = {r"C:\Program Files\Looker\looker-cli.exe"}
    env = {"LOOKER_CLI_PATH": r' "C:\Program Files\Looker\..\Looker\looker-cli.exe" '}
    resolved = looker_cli.resolve_looker_cli(
        env=env,
        is_win=True,
        isfile_fn=lambda p: p in existing,
        verify_version=False,
    )
    assert resolved == r"C:\Program Files\Looker\looker-cli.exe"

    for bad_path in (r"C:\Tools\looker-cli.bat", r"C:\Tools\looker-cli.cmd", r"C:\Tools\looker-cli"):
        with pytest.raises(looker_cli.LookerCLIError, match=r"\.exe"):
            looker_cli.resolve_looker_cli(
                env={"LOOKER_CLI_PATH": bad_path},
                is_win=True,
                isfile_fn=lambda _: True,
                verify_version=False,
            )


def test_resolve_looker_cli_posix_finds_executable_and_skips_relative():
    existing = {"/usr/local/bin/looker-cli", "./looker-cli"}
    env = {"PATH": ":.:./bin:/usr/local/bin"}
    resolved = looker_cli.resolve_looker_cli(
        env=env,
        is_win=False,
        isfile_fn=lambda p: p in existing,
        is_exec_fn=lambda p: p in existing,
        verify_version=False,
    )
    assert resolved == "/usr/local/bin/looker-cli"


def test_resolve_looker_cli_missing_raises_file_not_found():
    with pytest.raises(FileNotFoundError):
        looker_cli.resolve_looker_cli(
            env={"PATH": "/usr/local/bin"},
            is_win=False,
            isfile_fn=lambda _: False,
            verify_version=False,
        )


def test_parse_base_url_variants():
    assert looker_cli.parse_base_url("https://example.looker.com:19999") == ("example.looker.com", "19999", True)
    assert looker_cli.parse_base_url("https://example.looker.com:19999/") == ("example.looker.com", "19999", True)
    assert looker_cli.parse_base_url("https://core.cloud.looker.com") == ("core.cloud.looker.com", "443", True)
    assert looker_cli.parse_base_url("http://internal.looker.local") == ("internal.looker.local", "80", False)
    assert looker_cli.parse_base_url("http://internal.looker.local:9999") == ("internal.looker.local", "9999", False)
    assert looker_cli.parse_base_url("example.looker.com:19999") == ("example.looker.com", "19999", True)


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "ftp://example.looker.com:19999",
        "https://user:pass@example.looker.com:19999",
        "https://example.looker.com/looker",
        "https://example.looker.com:19999?foo=1",
        "https://-evil.looker.com:19999",
        "https://bad host.com:19999",
        "https://example.looker.com:99999",
    ],
)
def test_parse_base_url_rejects_invalid(bad_url):
    with pytest.raises(ValueError):
        looker_cli.parse_base_url(bad_url)


def test_get_cli_creds_matches_looker_sdk_env_over_ini_precedence(tmp_path, monkeypatch):
    ini_file = tmp_path / "looker.ini"
    ini_file.write_text(
        "[dev]\n"
        'base_url="https://ini.looker.com:19999"\n'
        'client_id="ini_id"\n'
        'client_secret="ini_secret"\n'
        "verify_ssl=True\n",
        encoding="utf-8",
    )

    # Pure INI read (quote-stripped by looker-sdk)
    creds = looker_cli.get_cli_creds(str(ini_file), "dev")
    assert creds == looker_cli.LookerCLICreds(
        host="ini.looker.com",
        port="19999",
        client_id="ini_id",
        client_secret="ini_secret",
        ssl=True,
        verify_ssl=True,
    )

    # Env vars override INI, matching looker_sdk._settings()
    monkeypatch.setenv("LOOKERSDK_BASE_URL", "https://env.cloud.looker.com")
    monkeypatch.setenv("LOOKERSDK_CLIENT_ID", "env_id")
    monkeypatch.setenv("LOOKERSDK_CLIENT_SECRET", "env_secret")
    monkeypatch.setenv("LOOKERSDK_VERIFY_SSL", "false")

    env_creds = looker_cli.get_cli_creds(str(ini_file), "dev")
    assert env_creds == looker_cli.LookerCLICreds(
        host="env.cloud.looker.com",
        port="443",
        client_id="env_id",
        client_secret="env_secret",
        ssl=True,
        verify_ssl=False,
    )


def test_get_cli_creds_missing_verify_ssl_defaults_true(tmp_path):
    ini_file = tmp_path / "looker.ini"
    ini_file.write_text(
        "[dev]\n"
        "base_url=https://core.cloud.looker.com\n"
        "client_id=cid\n"
        "client_secret=csec\n",
        encoding="utf-8",
    )
    creds = looker_cli.get_cli_creds(str(ini_file), "dev")
    assert creds.port == "443"
    assert creds.verify_ssl is True


def test_run_looker_cli_never_uses_cmd_exe_or_argv_secrets(mocker, tmp_path):
    creds = looker_cli.LookerCLICreds(
        host="foobar.com",
        port="1234",
        client_id="super_id",
        client_secret="super_secret_value",
        ssl=False,
        verify_ssl=False,
    )
    mock_run = mocker.patch(
        "looker_deployer.utils.looker_cli.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout="ok", stderr=""),
    )
    mocker.patch("os.name", "nt")

    looker_cli.run_looker_cli(
        ["dashboard", "import", "--force"],
        creds=creds,
        positional_args=["-weird&probe|name^%TEMP%.json", "42"],
        debug=True,
        binary_path=r"C:\Tools\looker-cli.exe",
    )

    args, kwargs = mock_run.call_args
    argv = args[0]
    assert argv == [
        r"C:\Tools\looker-cli.exe",
        "dashboard",
        "import",
        "--force",
        "--host=foobar.com",
        "--port=1234",
        "--ssl=false",
        "--verify-ssl=false",
        "--debug",
        "--",
        "-weird&probe|name^%TEMP%.json",
        "42",
    ]
    assert "cmd.exe" not in argv[0].lower()
    assert kwargs["shell"] is False
    assert "super_secret_value" not in " ".join(argv)
    assert "super_id" not in " ".join(argv)
    assert kwargs["env"]["LOOKERSDK_CLIENT_ID"] == "super_id"
    assert kwargs["env"]["LOOKERSDK_CLIENT_SECRET"] == "super_secret_value"
    assert "LOOKERSDK_BASE_URL" not in kwargs["env"]
    assert "LOOKERSDK_VERIFY_SSL" not in kwargs["env"]
    assert kwargs["env"]["HOME"] == kwargs["env"]["USERPROFILE"]


def test_run_looker_cli_nonzero_raises_without_leaking_secret(mocker):
    creds = looker_cli.LookerCLICreds("foobar.com", "19999", "cid", "top_secret_xyz", True, True)
    mocker.patch(
        "looker_deployer.utils.looker_cli.subprocess.run",
        return_value=subprocess.CompletedProcess([], 1, stdout="", stderr="boom"),
    )
    with pytest.raises(looker_cli.LookerCLIError) as exc_info:
        looker_cli.run_looker_cli(
            ["folder", "export", "--dir=/tmp/out"],
            creds=creds,
            positional_args=["42"],
            binary_path="/usr/local/bin/looker-cli",
        )
    assert "top_secret_xyz" not in str(exc_info.value)
    assert exc_info.value.returncode == 1
    assert exc_info.value.stderr == "boom"


def test_build_cli_env_preserves_linux_cache_dir(tmp_path):
    orig_home = tmp_path / "real_home"
    orig_home.mkdir()
    temp_home = tmp_path / "temp_home"
    temp_home.mkdir()
    creds = looker_cli.LookerCLICreds("h", "443", "cid", "csec", True, True)

    env = looker_cli.build_cli_env(
        creds,
        str(temp_home),
        base_env={"HOME": str(orig_home), "LOOKERSDK_BASE_URL": "https://stale.example"},
        platform_name="linux",
    )
    assert env["HOME"] == str(temp_home)
    assert env["XDG_CACHE_HOME"] == str(orig_home / ".cache")
    assert (orig_home / ".cache").is_dir()
    assert "LOOKERSDK_BASE_URL" not in env


def test_sanitize_and_safe_join_under(tmp_path):
    assert looker_cli.looker_cli_sanitize_filename("Sales / EMEA: Q1") == "Sales _ EMEA_ Q1"
    assert looker_cli.looker_cli_sanitize_filename("..") == "__"
    assert looker_cli.looker_cli_sanitize_filename("CON") == "CON"

    assert looker_cli.sanitize_local_segment("CON") == "CON_"
    assert looker_cli.sanitize_local_segment("CON.txt") == "CON_.txt"
    assert looker_cli.sanitize_local_segment("Aux.Q1") == "Aux_.Q1"
    assert looker_cli.sanitize_local_segment("report. ", is_win=True) == "report"
    assert looker_cli.sanitize_local_segment("   ") == "_"
    assert looker_cli.sanitize_local_segment("Sales / EMEA") == "Sales _ EMEA"

    joined = looker_cli.safe_join_under(tmp_path, "Shared", "Public")
    assert joined == tmp_path / "Shared" / "Public"

    for bad in ("..", ".", "a/b", r"a\b", "a\x00b", "/etc", r"C:\Windows"):
        with pytest.raises(ValueError):
            looker_cli.safe_join_under(tmp_path, bad)


@pytest.mark.skipif(os.name != "nt", reason="Windows-only real execution tests")
def test_windows_real_bat_rejection_and_exe_metacharacter_roundtrip(tmp_path, monkeypatch):
    # 1. Real .bat file on PATH is rejected by resolve_looker_cli()
    bat_dir = tmp_path / "bat_bin"
    bat_dir.mkdir()
    (bat_dir / "looker-cli.bat").write_text("@echo off\r\necho hijacked\r\n", encoding="utf-8")
    with pytest.raises(looker_cli.LookerCLIError, match="batch wrapper"):
        looker_cli.resolve_looker_cli(env={"PATH": str(bat_dir)}, verify_version=False)

    # 2. Real native .exe receives metacharacter arguments verbatim with zero shell execution
    marker = tmp_path / "probe_should_not_exist.txt"
    payloads = [
        f"rpt&echo_probe>{marker}&z",
        "Dashboard_7_a&b|c^d%TEMP%.json",
        '"quoted"&probe',
        "-leading-dash",
    ]
    probe_code = "import json, sys; print(json.dumps(sys.argv[1:]))"
    creds = looker_cli.LookerCLICreds("example.com", "443", "cid", "csec", True, True)
    monkeypatch.setenv("LOOKER_CLI_PATH", sys.executable)
    resolved_exe = looker_cli.resolve_looker_cli(verify_version=False)
    assert resolved_exe.lower().endswith(".exe")

    result = looker_cli.run_looker_cli(
        ["-c", probe_code],
        creds=creds,
        positional_args=payloads,
        binary_path=resolved_exe,
    )
    assert not marker.exists()
    received = json.loads(result.stdout)
    sep_idx = received.index("--")
    assert received[sep_idx + 1:] == payloads
