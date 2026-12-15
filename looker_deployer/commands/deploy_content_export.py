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
import logging
import os
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

from looker_deployer.utils import deploy_logging
from looker_deployer.utils.get_client import get_client
from looker_deployer.utils.looker_cli import (
    get_cli_creds,
    looker_cli_sanitize_filename,
    run_looker_cli,
    safe_join_under,
    sanitize_local_segment,
)

logger = deploy_logging.get_logger(__name__)

STAGING_DIR_PREFIX = ".ldeploy-export-"


def _validate_id(value, label: str) -> str:
    text = str(value).strip()
    if not text or text in (".", ".."):
        raise ValueError(f"Invalid {label}: {value!r}")
    if any(ch in text for ch in ("/", "\\", "\x00")) or any(
        ord(ch) < 32 or ord(ch) == 127 for ch in text
    ):
        raise ValueError(f"Invalid {label}: {value!r}")
    return text


def _read_folder_metadata(directory: Path) -> List[Tuple[Path, str, str]]:
    """Return [(json_path, id, name)] for valid Folder_*.json metadata files directly in directory."""
    entries: List[Tuple[Path, str, str]] = []
    if not directory.is_dir():
        return entries
    for fname in sorted(os.listdir(str(directory))):
        if not (fname.startswith("Folder_") and fname.endswith(".json")):
            continue
        json_path = directory / fname
        if not json_path.is_file() or json_path.is_symlink():
            continue
        try:
            with open(str(json_path), "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("id") is not None and isinstance(data.get("name"), str):
            entries.append((json_path, str(data["id"]), data["name"]))
    return entries


def _find_single_staged_metadata(directory: Path) -> Optional[Tuple[str, str]]:
    entries = _read_folder_metadata(directory)
    if not entries:
        return None
    unique_pairs = {(folder_id, folder_name) for _, folder_id, folder_name in entries}
    if len(unique_pairs) != 1:
        return None
    return next(iter(unique_pairs))


def _normalize_staged_tree(staging_root: Path) -> None:
    """Rename exported Folder_<id>_<name> directories bottom-up using exact metadata IDs."""
    for dirpath, dirnames, _ in os.walk(str(staging_root), topdown=False):
        parent = Path(dirpath)
        for dir_name in sorted(dirnames):
            src_dir = parent / dir_name
            meta = _find_single_staged_metadata(src_dir)
            if meta is None:
                continue
            folder_id, folder_name = meta
            expected_prefix = f"Folder_{looker_cli_sanitize_filename(folder_id)}_"
            if not dir_name.startswith(expected_prefix):
                continue
            target_name = sanitize_local_segment(folder_name)
            if target_name == dir_name:
                continue
            dest_dir = safe_join_under(parent, target_name)
            if dest_dir.exists():
                logger.warning(
                    "Preserving prefixed folder directory due to sibling name collision",
                    extra={"source": dir_name, "target": target_name},
                )
                continue
            src_dir.rename(dest_dir)


def _resolve_merge_dest_dir(dest_parent: Path, staged_dir: Path, staged_name: str) -> Path:
    candidate = safe_join_under(dest_parent, staged_name)
    meta = _find_single_staged_metadata(staged_dir)
    if meta is None or not candidate.exists():
        return candidate
    if not candidate.is_dir():
        raise FileExistsError(f"Expected directory at '{candidate}', found non-directory.")

    new_id, new_name = meta
    existing_entries = _read_folder_metadata(candidate)
    if any(existing_name != new_name for _, _, existing_name in existing_entries):
        fallback_name = (
            f"Folder_{looker_cli_sanitize_filename(new_id)}_"
            f"{looker_cli_sanitize_filename(new_name)}"
        )
        logger.warning(
            "Cross-export folder collision detected; exporting under prefixed directory",
            extra={"existing_dir": str(candidate), "fallback_dir": fallback_name},
        )
        return safe_join_under(dest_parent, fallback_name)

    for old_json, old_id, _ in existing_entries:
        if old_id != new_id:
            old_json.unlink()
    return candidate


def _merge_staged_dir(staged_dir: Path, dest_parent: Path) -> None:
    dest_dir = _resolve_merge_dest_dir(dest_parent, staged_dir, staged_dir.name)
    dest_dir.mkdir(parents=True, exist_ok=True)
    for entry_name in sorted(os.listdir(str(staged_dir))):
        entry = staged_dir / entry_name
        if entry.is_symlink():
            raise ValueError(f"Refusing to merge symlink from staging directory: '{entry}'")
        if entry.is_dir():
            _merge_staged_dir(entry, dest_dir)
        elif entry.is_file():
            dest_file = safe_join_under(dest_dir, entry_name)
            os.replace(str(entry), str(dest_file))


def export_spaces(folder_id, env, ini, path, debug=False):
    fid = _validate_id(folder_id, "folder_id")
    creds = get_cli_creds(ini, env)
    target_parent = Path(path)
    target_parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=STAGING_DIR_PREFIX, dir=str(target_parent)) as staging_dir:
        run_looker_cli(
            ["folder", "export", f"--dir={staging_dir}"],
            creds=creds,
            positional_args=[fid],
            debug=debug,
        )
        staging_root = Path(staging_dir)
        _normalize_staged_tree(staging_root)
        for child_name in sorted(os.listdir(staging_dir)):
            child = staging_root / child_name
            if child.is_dir():
                _merge_staged_dir(child, target_parent)


def export_content(content_type, content_id, env, ini, path, debug=False):
    assert content_type in ("dashboard", "look"), "Unsupported Content Type"
    cid = _validate_id(content_id, f"{content_type}_id")
    creds = get_cli_creds(ini, env)
    target_dir = Path(path)
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = safe_join_under(target_dir, f"{content_type}_{cid}.json")

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            prefix=f".ldeploy-{content_type}-",
            suffix=".tmp",
            dir=str(target_dir),
            delete=False,
            encoding="utf-8",
        ) as outfile:
            tmp_path = outfile.name
            run_looker_cli(
                [content_type, "cat"],
                creds=creds,
                positional_args=[cid],
                debug=debug,
                stdout=outfile,
            )
        os.replace(tmp_path, str(filename))
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def recurse_folders(folder_id, folder_list, sdk, debug=False, visited=None):
    seen = set() if visited is None else visited
    fid = str(folder_id)
    if fid in seen:
        raise ValueError(f"Detected cyclic folder reference at folder {fid}")
    seen.add(fid)

    space = sdk.folder(fid)
    resolved_id = str(getattr(space, "id", None) or fid)
    folder_list.append((resolved_id, space.name))
    logger.debug(
        "recursive folder crawl status",
        extra={"current_id": fid, "folder_name": space.name, "current_list": folder_list},
    )
    if space.parent_id:
        logger.debug("going for recursion", extra={"parent_id": space.parent_id})
        recurse_folders(space.parent_id, folder_list, sdk, debug, seen)

    return folder_list


def _ensure_ancestor_dir(current_dir: Path, anc_id: str, anc_name: str) -> Path:
    cli_id = looker_cli_sanitize_filename(anc_id)
    cli_name = looker_cli_sanitize_filename(anc_name)
    segment = sanitize_local_segment(anc_name)
    candidate = safe_join_under(current_dir, segment)

    if candidate.exists() and candidate.is_dir():
        existing_entries = _read_folder_metadata(candidate)
        if any(existing_name != anc_name for _, _, existing_name in existing_entries):
            candidate = safe_join_under(current_dir, f"Folder_{cli_id}_{cli_name}")
        else:
            for old_json, old_id, _ in existing_entries:
                if old_id != anc_id:
                    old_json.unlink()

    candidate.mkdir(parents=True, exist_ok=True)
    current_entries = _read_folder_metadata(candidate)
    if not any(existing_id == anc_id for _, existing_id, _ in current_entries):
        meta_file = safe_join_under(candidate, f"Folder_{cli_id}_{cli_name}.json")
        with open(str(meta_file), "w", encoding="utf-8") as handle:
            json.dump({"id": anc_id, "name": anc_name}, handle, indent=2)

    return candidate


def send_export(
    sdk, env, ini, local_target, folders=None, dashboards=None, looks=None, debug=False
):
    base_target = Path(local_target)

    for fid in folders or []:
        folder_list = recurse_folders(fid, [], sdk, debug)
        folder_list.reverse()
        logger.debug("folder_list", extra={"folder_id": fid, "list": folder_list})

        base_target.mkdir(parents=True, exist_ok=True)
        parent_path = base_target
        for anc_id, anc_name in folder_list[:-1]:
            parent_path = _ensure_ancestor_dir(parent_path, str(anc_id), anc_name)

        export_spaces(fid, env, ini, str(parent_path), debug)

    for did in dashboards or []:
        logger.debug("dashboard_list", extra={"dashboards": dashboards})
        base_target.mkdir(parents=True, exist_ok=True)
        export_content("dashboard", did, env, ini, str(base_target), debug)

    for lid in looks or []:
        logger.debug("look_list", extra={"looks": looks})
        base_target.mkdir(parents=True, exist_ok=True)
        export_content("look", lid, env, ini, str(base_target), debug)


def main(args):
    if args.debug:
        logger.setLevel(logging.DEBUG)

    logger.debug("ini file", extra={"ini": args.ini})

    logger.info(
        "Exporting content",
        extra={
            "env": args.env,
            "folders": args.folders,
            "dashboards": args.dashboards,
            "looks": args.looks,
            "local_target": args.local_target,
        },
    )
    sdk = get_client(args.ini, args.env)
    send_export(
        sdk,
        args.env,
        args.ini,
        args.local_target,
        args.folders,
        args.dashboards,
        args.looks,
        args.debug,
    )
