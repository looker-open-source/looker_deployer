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
from types import SimpleNamespace

import pytest
from looker_sdk import methods40 as methods, models40 as models

from looker_deployer.commands import deploy_content
from looker_deployer.utils import looker_cli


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


def test_get_space_ids_from_name_shared(mocker):
    mocker.patch.object(sdk, "search_folders")
    id_list = deploy_content.get_space_ids_from_name("Shared", "0", sdk)
    assert id_list == ["1"]


def test_get_space_ids_from_name_not_shared(mocker):
    mocker.patch.object(sdk, "search_folders")
    sdk.search_folders.return_value = [models.Folder(name="Foo", parent_id="1", id="42")]
    id_list = deploy_content.get_space_ids_from_name("foo", "0", sdk)
    assert id_list == ["42"]


def test_create_or_return_space_one_found(mocker):
    mocker.patch("looker_deployer.commands.deploy_content.get_space_ids_from_name")
    deploy_content.get_space_ids_from_name.return_value = ["42"]
    target_id = deploy_content.create_or_return_space("foo", "bar", "baz")
    assert target_id == "42"


def test_create_or_return_space_multi_found(mocker):
    mocker.patch("looker_deployer.commands.deploy_content.get_space_ids_from_name")
    deploy_content.get_space_ids_from_name.return_value = ["42", "13"]
    with pytest.raises(AssertionError):
        deploy_content.create_or_return_space("foo", "bar", "baz")


def test_create_or_return_space_none_found(mocker):
    mocker.patch.object(sdk, "create_folder")
    mocker.patch("looker_deployer.commands.deploy_content.get_space_ids_from_name")
    sdk.create_folder.return_value = models.Folder(name="Foo", parent_id="1", id="42")
    deploy_content.get_space_ids_from_name.return_value = []

    target_id = deploy_content.create_or_return_space("foo", "5", sdk)
    assert target_id == "42"


def test_import_content(mocker):
    mocker.patch("looker_deployer.commands.deploy_content.get_cli_creds", return_value=SAMPLE_CREDS)
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value="/usr/local/bin/looker-cli")
    mock_run = mocker.patch(
        "looker_deployer.utils.looker_cli.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    )

    deploy_content.import_content("dashboard", "tacocat.json", "42", "env", "ini", False)
    argv, kwargs = mock_run.call_args[0][0], mock_run.call_args[1]
    assert argv == [
        "/usr/local/bin/looker-cli",
        "dashboard",
        "import",
        "--force",
        "--host=foobar.com",
        "--port=1234",
        "--",
        "tacocat.json",
        "42",
    ]
    assert kwargs["shell"] is False
    assert kwargs["env"]["LOOKERSDK_CLIENT_ID"] == "abc"
    assert kwargs["env"]["LOOKERSDK_CLIENT_SECRET"] == "xyz"


def test_import_content_debug(mocker):
    mocker.patch("looker_deployer.commands.deploy_content.get_cli_creds", return_value=SAMPLE_CREDS)
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value="/usr/local/bin/looker-cli")
    mock_run = mocker.patch(
        "looker_deployer.utils.looker_cli.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    )

    deploy_content.import_content("dashboard", "tacocat.json", "42", "env", "ini", True)
    argv = mock_run.call_args[0][0]
    assert "--debug" in argv
    assert argv.index("--debug") < argv.index("--")


def test_import_content_no_verify_ssl(mocker):
    creds = SAMPLE_CREDS._replace(verify_ssl=False)
    mocker.patch("looker_deployer.commands.deploy_content.get_cli_creds", return_value=creds)
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value="/usr/local/bin/looker-cli")
    mock_run = mocker.patch(
        "looker_deployer.utils.looker_cli.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    )

    deploy_content.import_content("dashboard", "tacocat.json", "42", "env", "ini", False)
    argv = mock_run.call_args[0][0]
    assert "--verify-ssl=false" in argv
    assert "--no-verify-ssl" not in argv


def test_import_content_win_no_cmd_exe_with_metacharacters(mocker):
    mocker.patch("looker_deployer.commands.deploy_content.get_cli_creds", return_value=SAMPLE_CREDS)
    mocker.patch("os.name", "nt")
    mocker.patch("looker_deployer.utils.looker_cli.resolve_looker_cli", return_value=r"C:\Tools\looker-cli.exe")
    mock_run = mocker.patch(
        "looker_deployer.utils.looker_cli.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    )

    payload_file = "Dashboard_7_a&b|c^d%TEMP%.json"
    deploy_content.import_content("dashboard", payload_file, "42", "env", "ini", False)
    argv, kwargs = mock_run.call_args[0][0], mock_run.call_args[1]
    assert argv[0] == r"C:\Tools\looker-cli.exe"
    assert not any(part.lower() == "cmd.exe" for part in argv)
    assert kwargs["shell"] is False
    assert argv[-3:] == ["--", payload_file, "42"]


def test_build_spaces(mocker):
    mocker.patch("looker_deployer.commands.deploy_content.create_or_return_space")
    deploy_content.create_or_return_space.return_value = "42"
    space_id = deploy_content.build_spaces(["taco"], sdk)
    assert space_id == "42"


def test_deploy_space_build_call(mocker):
    mocker.patch("os.listdir", return_value=["Dashboard", "Look"])
    mocker.patch("os.path.isfile", return_value=True)
    mocker.patch("os.path.isdir", return_value=True)
    mocker.patch("looker_deployer.commands.deploy_content.build_spaces")
    mocker.patch("looker_deployer.commands.deploy_content.import_content")

    deploy_content.deploy_space("Foo/Shared/Bar/", "sdk", "env", "ini", False, "Shared", False)
    deploy_content.build_spaces.assert_called_with(["Shared", "Bar"], "sdk")


def test_deploy_space_look_call(mocker):
    mocker.patch("os.listdir", return_value=["Look_test"])
    mocker.patch("os.path.isfile", return_value=True)
    mocker.patch("os.path.isdir", return_value=True)
    mocker.patch("looker_deployer.commands.deploy_content.build_spaces", return_value="42")
    mocker.patch("looker_deployer.commands.deploy_content.import_content")

    deploy_content.deploy_space("Foo/Shared/Bar", "sdk", "env", "ini", False, "Shared", False)
    expected = os.path.join("Foo/Shared/Bar", "Look_test")
    deploy_content.import_content.assert_called_once_with("look", expected, "42", "env", "ini", False)


def test_deploy_space_dashboard_call(mocker):
    mocker.patch("os.listdir", return_value=["Dashboard_test"])
    mocker.patch("os.path.isfile", return_value=True)
    mocker.patch("os.path.isdir", return_value=True)
    mocker.patch("looker_deployer.commands.deploy_content.build_spaces", return_value="42")
    mocker.patch("looker_deployer.commands.deploy_content.import_content")

    deploy_content.deploy_space("Foo/Shared/Bar", "sdk", "env", "ini", False, "Shared", False)
    expected = os.path.join("Foo/Shared/Bar", "Dashboard_test")
    deploy_content.import_content.assert_called_once_with("dashboard", expected, "42", "env", "ini", False)


def test_deploy_space_propagates_worker_errors(tmp_path, mocker):
    folder = tmp_path / "Shared" / "Sub"
    folder.mkdir(parents=True)
    (folder / "Dashboard_1_Test.json").write_text("{}", encoding="utf-8")

    mocker.patch("looker_deployer.commands.deploy_content.build_spaces", return_value="42")
    mocker.patch(
        "looker_deployer.commands.deploy_content.import_content",
        side_effect=looker_cli.LookerCLIError("import failed", returncode=1),
    )

    with pytest.raises(looker_cli.LookerCLIError, match="import failed"):
        deploy_content.deploy_space(str(folder), "sdk", "env", "ini", False, "Shared", False)


def test_deploy_space_skips_hidden_staging_dirs(tmp_path, mocker):
    root = tmp_path / "Shared"
    root.mkdir()
    staging = root / ".ldeploy-export-leftover"
    staging.mkdir()
    child = root / "Child"
    child.mkdir()

    seen_spaces = []
    mocker.patch(
        "looker_deployer.commands.deploy_content.build_spaces",
        side_effect=lambda spaces, _: seen_spaces.append(spaces) or "42",
    )
    mocker.patch("looker_deployer.commands.deploy_content.import_content")

    deploy_content.deploy_space(str(root), "sdk", "env", "ini", True, "Shared", False)
    assert seen_spaces == [["Shared"], ["Shared", "Child"]]


def test_deploy_content_build_call(mocker):
    mocker.patch("looker_deployer.commands.deploy_content.build_spaces")
    mocker.patch("looker_deployer.commands.deploy_content.import_content")

    deploy_content.deploy_content("look", "Foo/Shared/Bar/Baz/Dashboard_test.json", "sdk", "env", "ini", "Shared")
    deploy_content.build_spaces.assert_called_with(["Shared", "Bar", "Baz"], "sdk")


def test_deploy_content_import_content_call(mocker):
    mocker.patch("looker_deployer.commands.deploy_content.build_spaces", return_value="42")
    mocker.patch("looker_deployer.commands.deploy_content.import_content")

    deploy_content.deploy_content("look", "Foo/Shared/Bar/Look_test.json", "sdk", "env", "ini", "Shared")
    deploy_content.import_content.assert_called_with("look", "Foo/Shared/Bar/Look_test.json", "42", "env", "ini", False)


def test_folder_2024_q1_preserved_across_all_three_layouts(tmp_path):
    # 1. Normalized looker-cli export with metadata
    norm_dir = tmp_path / "norm" / "Shared" / "Folder_2024_Q1"
    norm_dir.mkdir(parents=True)
    (norm_dir / "Folder_55_Folder_2024_Q1.json").write_text(
        json.dumps({"id": "55", "name": "Folder_2024_Q1"}), encoding="utf-8"
    )
    assert deploy_content._extract_spaces_to_process(str(norm_dir), "Shared") == ["Shared", "Folder_2024_Q1"]

    # 2. Raw looker-cli folder export tree
    raw_root = tmp_path / "raw" / "Folder_1_Shared"
    raw_child = raw_root / "Folder_55_Folder_2024_Q1"
    raw_child.mkdir(parents=True)
    (raw_root / "Folder_1_Shared.json").write_text(json.dumps({"id": "1", "name": "Shared"}), encoding="utf-8")
    (raw_child / "Folder_55_Folder_2024_Q1.json").write_text(
        json.dumps({"id": "55", "name": "Folder_2024_Q1"}), encoding="utf-8"
    )
    assert deploy_content._extract_spaces_to_process(str(raw_child), "Shared") == ["Shared", "Folder_2024_Q1"]

    # 3. Legacy gzr export (no Folder_*.json)
    legacy_dir = tmp_path / "legacy" / "Shared" / "Folder_2024_Q1"
    legacy_dir.mkdir(parents=True)
    assert deploy_content._extract_spaces_to_process(str(legacy_dir), "Shared") == ["Shared", "Folder_2024_Q1"]


def test_metadata_multiple_entries_disambiguation(tmp_path):
    # Multiple matching files agreeing on the same name -> unambiguous
    same_dir = tmp_path / "Shared" / "Sales _ EMEA"
    same_dir.mkdir(parents=True)
    (same_dir / "Folder_7_Sales _ EMEA.json").write_text(
        json.dumps({"id": "7", "name": "Sales / EMEA"}), encoding="utf-8"
    )
    (same_dir / "Folder_99_Sales _ EMEA.json").write_text(
        json.dumps({"id": "99", "name": "Sales / EMEA"}), encoding="utf-8"
    )
    assert deploy_content._extract_spaces_to_process(str(same_dir), "Shared") == ["Shared", "Sales / EMEA"]

    # Conflicting names -> fall back to verbatim basename
    conflict_dir = tmp_path / "Shared" / "A_B"
    conflict_dir.mkdir(parents=True)
    (conflict_dir / "Folder_7_A_B.json").write_text(json.dumps({"id": "7", "name": "A/B"}), encoding="utf-8")
    (conflict_dir / "Folder_8_A_B.json").write_text(json.dumps({"id": "8", "name": "A:B"}), encoding="utf-8")
    assert deploy_content._extract_spaces_to_process(str(conflict_dir), "Shared") == ["Shared", "A_B"]


def test_extract_spaces_tolerates_unreadable_ancestor_dir(tmp_path, mocker):
    leaf = tmp_path / "restricted" / "Shared" / "Sub"
    leaf.mkdir(parents=True)
    restricted = str(tmp_path / "restricted")
    real_listdir = os.listdir

    def guarded_listdir(path):
        if os.path.normpath(str(path)) == os.path.normpath(restricted):
            raise PermissionError("not listable")
        return real_listdir(path)

    mocker.patch("looker_deployer.commands.deploy_content.os.listdir", side_effect=guarded_listdir)
    assert deploy_content._extract_spaces_to_process(str(leaf), "Shared") == ["Shared", "Sub"]


def test_target_folder_override_ignores_source_metadata_and_blocks_traversal(tmp_path, mocker):
    src = tmp_path / "Shared" / "OldName"
    src.mkdir(parents=True)
    (src / "Folder_55_OldName.json").write_text(json.dumps({"id": "55", "name": "OldName"}), encoding="utf-8")
    (src / "Dashboard_1_A.json").write_text("{}", encoding="utf-8")

    captured = []
    mocker.patch(
        "looker_deployer.commands.deploy_content.build_spaces",
        side_effect=lambda spaces, _: captured.append(spaces) or "99",
    )
    mocker.patch("looker_deployer.commands.deploy_content.import_content")

    # Supports Windows backslash target-folder override cleanly
    args = SimpleNamespace(
        debug=False,
        ini="looker.ini",
        env="dev",
        target_folder=r"Shared\FromDev\CustomName",
        folders=[str(src)],
        dashboards=None,
        looks=None,
        recursive=False,
    )
    mocker.patch("looker_deployer.commands.deploy_content.get_client", return_value="sdk")
    deploy_content.main(args)
    assert captured == [["Shared", "FromDev", "CustomName"]]

    # Traversal target_folder rejected
    for bad_target in ("../../escape", "/etc/escape", r"C:\escape"):
        with pytest.raises(ValueError):
            deploy_content.send_content(
                "sdk", "env", "ini", target_folder=bad_target, spaces=[str(src)], target_base="Shared"
            )
