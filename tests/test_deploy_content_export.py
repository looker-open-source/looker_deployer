# Copyright 2021-2026 Google LLC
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
from pathlib import Path

import pytest
from looker_sdk import methods40 as methods

from looker_deployer.commands import deploy_content, deploy_content_export
from looker_deployer.utils import looker_cli


class mockSpace:
    id = "1"
    name = "foo"
    parent_id = None


class mockSettings:
    base_url = "taco"


class mockAuth:
    settings = mockSettings()


sdk = methods.Looker40SDK(mockAuth(), "bar", "baz", "bosh", "bizz")

SAMPLE_CREDS = looker_cli.LookerCLICreds(
    host="foobar.com",
    port="1234",
    client_id="abc",
    client_secret="xyz",
    ssl=True,
    verify_ssl=True,
)


@pytest.fixture(autouse=True)
def clean_looker_env_and_cache(monkeypatch):
    for key in list(os.environ):
        if key.startswith("LOOKERSDK_") or key == "LOOKER_CLI_PATH":
            monkeypatch.delenv(key, raising=False)
    looker_cli._VERSION_CACHE.clear()
    yield
    looker_cli._VERSION_CACHE.clear()


def _extract_dir_flag(argv):
    for arg in argv:
        if arg.startswith("--dir="):
            return Path(arg.split("=", 1)[1])
    raise AssertionError(f"No --dir flag in argv: {argv}")


def test_export_space(tmp_path, mocker):
    mocker.patch("looker_deployer.commands.deploy_content_export.get_cli_creds", return_value=SAMPLE_CREDS)
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value="/usr/local/bin/looker-cli")

    def fake_run(argv, **kwargs):
        staging = _extract_dir_flag(argv)
        exported = staging / "Folder_1_Shared"
        exported.mkdir()
        (exported / "Folder_1_Shared.json").write_text(json.dumps({"id": "1", "name": "Shared"}), encoding="utf-8")
        (exported / "Dashboard_10_Sales.json").write_text('{"title": "Sales"}', encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    mock_run = mocker.patch("looker_deployer.utils.looker_cli.subprocess.run", side_effect=fake_run)
    deploy_content_export.export_spaces("1", "env", "ini", str(tmp_path), False)

    argv, kwargs = mock_run.call_args[0][0], mock_run.call_args[1]
    assert argv[:3] == ["/usr/local/bin/looker-cli", "folder", "export"]
    assert argv[3].startswith("--dir=")
    assert argv[4:] == ["--host=foobar.com", "--port=1234", "--", "1"]
    assert kwargs["shell"] is False
    assert (tmp_path / "Shared" / "Dashboard_10_Sales.json").is_file()
    assert (tmp_path / "Shared" / "Folder_1_Shared.json").is_file()


def test_export_space_debug_and_no_verify_ssl(tmp_path, mocker):
    creds = SAMPLE_CREDS._replace(verify_ssl=False)
    mocker.patch("looker_deployer.commands.deploy_content_export.get_cli_creds", return_value=creds)
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value="/usr/local/bin/looker-cli")
    mock_run = mocker.patch(
        "looker_deployer.utils.looker_cli.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    )

    deploy_content_export.export_spaces("1", "env", "ini", str(tmp_path), True)
    argv = mock_run.call_args[0][0]
    assert "--verify-ssl=false" in argv
    assert "--no-verify-ssl" not in argv
    assert "--debug" in argv


def test_export_space_win_no_cmd_exe_with_metacharacters(tmp_path, mocker):
    mocker.patch("looker_deployer.commands.deploy_content_export.get_cli_creds", return_value=SAMPLE_CREDS)
    mocker.patch("os.name", "nt")
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value=r"C:\Tools\looker-cli.exe")
    mock_run = mocker.patch(
        "looker_deployer.utils.looker_cli.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    )

    tricky_parent = tmp_path / "Shared" / "rpt&echo_probe&z"
    deploy_content_export.export_spaces("42", "env", "ini", str(tricky_parent), False)
    argv, kwargs = mock_run.call_args[0][0], mock_run.call_args[1]
    assert argv[0] == r"C:\Tools\looker-cli.exe"
    assert not any(part.lower() == "cmd.exe" for part in argv)
    assert kwargs["shell"] is False
    assert argv[-2:] == ["--", "42"]


def test_export_spaces_merges_without_deleting_unrelated_files(tmp_path, mocker):
    mocker.patch("looker_deployer.commands.deploy_content_export.get_cli_creds", return_value=SAMPLE_CREDS)
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value="/usr/local/bin/looker-cli")

    existing_dir = tmp_path / "Sales"
    existing_dir.mkdir()
    keep_file = existing_dir / "README.md"
    keep_file.write_text("keep me", encoding="utf-8")
    (existing_dir / "Folder_7_Sales.json").write_text(json.dumps({"id": "7", "name": "Sales"}), encoding="utf-8")

    # Recreated folder in Looker: same name "Sales", new ID "99"
    def fake_run(argv, **kwargs):
        staging = _extract_dir_flag(argv)
        exported = staging / "Folder_99_Sales"
        exported.mkdir()
        (exported / "Folder_99_Sales.json").write_text(json.dumps({"id": "99", "name": "Sales"}), encoding="utf-8")
        (exported / "Dashboard_1_Fresh.json").write_text('{"fresh": true}', encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    mocker.patch("looker_deployer.utils.looker_cli.subprocess.run", side_effect=fake_run)
    deploy_content_export.export_spaces("99", "env", "ini", str(tmp_path), False)

    assert keep_file.read_text(encoding="utf-8") == "keep me"
    assert (existing_dir / "Dashboard_1_Fresh.json").is_file()
    assert (existing_dir / "Folder_99_Sales.json").is_file()
    assert not (existing_dir / "Folder_7_Sales.json").exists()


def test_export_spaces_cross_export_name_collision_uses_prefixed_fallback(tmp_path, mocker):
    mocker.patch("looker_deployer.commands.deploy_content_export.get_cli_creds", return_value=SAMPLE_CREDS)
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value="/usr/local/bin/looker-cli")

    existing = tmp_path / "A_B"
    existing.mkdir()
    (existing / "Folder_7_A_B.json").write_text(json.dumps({"id": "7", "name": "A/B"}), encoding="utf-8")
    (existing / "Dashboard_70.json").write_text('{"from": 7}', encoding="utf-8")

    def fake_run(argv, **kwargs):
        staging = _extract_dir_flag(argv)
        exported = staging / "Folder_8_A_B"
        exported.mkdir()
        (exported / "Folder_8_A_B.json").write_text(json.dumps({"id": "8", "name": "A:B"}), encoding="utf-8")
        (exported / "Dashboard_80.json").write_text('{"from": 8}', encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    mocker.patch("looker_deployer.utils.looker_cli.subprocess.run", side_effect=fake_run)
    deploy_content_export.export_spaces("8", "env", "ini", str(tmp_path), False)

    assert (existing / "Dashboard_70.json").is_file()
    assert (tmp_path / "Folder_8_A_B" / "Dashboard_80.json").is_file()


def test_export_spaces_partial_failure_is_all_or_nothing(tmp_path, mocker):
    mocker.patch("looker_deployer.commands.deploy_content_export.get_cli_creds", return_value=SAMPLE_CREDS)
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value="/usr/local/bin/looker-cli")

    existing = tmp_path / "Shared"
    existing.mkdir()
    old_dash = existing / "Dashboard_1_Old.json"
    old_dash.write_text('{"version": 1}', encoding="utf-8")

    def fake_partial_fail(argv, **kwargs):
        staging = _extract_dir_flag(argv)
        partial = staging / "Folder_1_Shared"
        partial.mkdir()
        (partial / "Folder_1_Shared.json").write_text(json.dumps({"id": "1", "name": "Shared"}), encoding="utf-8")
        (partial / "Dashboard_1_Old.json").write_text('{"version": 2}', encoding="utf-8")
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="failed to export look 9")

    mocker.patch("looker_deployer.utils.looker_cli.subprocess.run", side_effect=fake_partial_fail)
    with pytest.raises(looker_cli.LookerCLIError):
        deploy_content_export.export_spaces("1", "env", "ini", str(tmp_path), False)

    assert old_dash.read_text(encoding="utf-8") == '{"version": 1}'
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".ldeploy-export-")]


def test_recurse_folders_and_cycle_guard(mocker):
    mocker.patch.object(sdk, "folder", return_value=mockSpace())
    folder = deploy_content_export.recurse_folders("1", [], sdk, False)
    assert folder == [("1", "foo")]

    class cyclicSpace:
        def __init__(self, fid, parent_id):
            self.id = fid
            self.name = f"f{fid}"
            self.parent_id = parent_id

    mocker.patch.object(
        sdk,
        "folder",
        side_effect=lambda fid: cyclicSpace("1", "2") if fid == "1" else cyclicSpace("2", "1"),
    )
    with pytest.raises(ValueError, match="cyclic"):
        deploy_content_export.recurse_folders("1", [], sdk, False)


def test_send_export_ancestor_slash_roundtrip_and_path_traversal_containment(tmp_path, mocker):
    # Child folder under ancestor "Sales / EMEA"
    mocker.patch(
        "looker_deployer.commands.deploy_content_export.recurse_folders",
        return_value=[("55", "Folder_2024_Q1"), ("42", "Sales / EMEA"), ("1", "Shared")],
    )
    mocker.patch("looker_deployer.commands.deploy_content_export.get_cli_creds", return_value=SAMPLE_CREDS)
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value="/usr/local/bin/looker-cli")

    def fake_run(argv, **kwargs):
        staging = _extract_dir_flag(argv)
        leaf = staging / "Folder_55_Folder_2024_Q1"
        leaf.mkdir()
        (leaf / "Folder_55_Folder_2024_Q1.json").write_text(
            json.dumps({"id": "55", "name": "Folder_2024_Q1"}), encoding="utf-8"
        )
        (leaf / "Dashboard_7_KPI.json").write_text('{"title": "KPI"}', encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    mocker.patch("looker_deployer.utils.looker_cli.subprocess.run", side_effect=fake_run)
    local_target = tmp_path / "export_root"
    deploy_content_export.send_export("sdk", "env", "ini", str(local_target), folders=["55"], debug=False)

    leaf_dir = local_target / "Shared" / "Sales _ EMEA" / "Folder_2024_Q1"
    assert (leaf_dir / "Dashboard_7_KPI.json").is_file()
    assert (local_target / "Shared" / "Sales _ EMEA" / "Folder_42_Sales _ EMEA.json").is_file()

    # Round-trip back through deploy_content path extraction recovers exact slash + Folder_2024_Q1 names
    assert deploy_content._extract_spaces_to_process(str(leaf_dir), "Shared") == [
        "Shared",
        "Sales / EMEA",
        "Folder_2024_Q1",
    ]


def test_send_export_contains_traversal_folder_names(tmp_path, mocker):
    mocker.patch(
        "looker_deployer.commands.deploy_content_export.recurse_folders",
        return_value=[("9", "Leaf"), ("8", "../../escape"), ("1", "Shared")],
    )
    spy_export = mocker.patch("looker_deployer.commands.deploy_content_export.export_spaces")
    local_target = tmp_path / "contained"

    deploy_content_export.send_export("sdk", "env", "ini", str(local_target), folders=["9"], debug=False)
    called_parent = Path(spy_export.call_args[0][3]).resolve()
    called_parent.relative_to(local_target.resolve())
    assert called_parent == (local_target / "Shared" / ".._.._escape").resolve()


def test_export_dashboard_and_look_atomic_and_rejects_traversal_id(tmp_path, mocker):
    mocker.patch("looker_deployer.commands.deploy_content_export.get_cli_creds", return_value=SAMPLE_CREDS)
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value="/usr/local/bin/looker-cli")

    def fake_cat(argv, **kwargs):
        kwargs["stdout"].write('{"id": "1"}\n')
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    mock_run = mocker.patch("looker_deployer.utils.looker_cli.subprocess.run", side_effect=fake_cat)
    deploy_content_export.export_content("dashboard", "1", "env", "ini", str(tmp_path), False)
    assert json.loads((tmp_path / "dashboard_1.json").read_text(encoding="utf-8")) == {"id": "1"}
    assert mock_run.call_args[0][0] == [
        "/usr/local/bin/looker-cli",
        "dashboard",
        "cat",
        "--host=foobar.com",
        "--port=1234",
        "--",
        "1",
    ]

    deploy_content_export.export_content("look", "2", "env", "ini", str(tmp_path), False)
    assert json.loads((tmp_path / "look_2.json").read_text(encoding="utf-8")) == {"id": "1"}

    # Failed cat must not leave behind a partial/empty target file
    mocker.patch(
        "looker_deployer.utils.looker_cli.subprocess.run",
        return_value=subprocess.CompletedProcess([], 1, stdout="", stderr="not found"),
    )
    with pytest.raises(looker_cli.LookerCLIError):
        deploy_content_export.export_content("look", "3", "env", "ini", str(tmp_path), False)
    assert not (tmp_path / "look_3.json").exists()
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]

    # Traversal ID rejected
    for bad_id in ("../escape", "a/b", r"a\b", ".."):
        with pytest.raises(ValueError):
            deploy_content_export.export_content("dashboard", bad_id, "env", "ini", str(tmp_path), False)
