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
import ntpath
import os
import re
import shutil
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from itertools import repeat
from pathlib import Path
from typing import List

from looker_sdk import models40 as models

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


def get_space_ids_from_name(space_name, parent_id, sdk):
    if space_name == "Shared" and parent_id == "0":
        return ["1"]
    elif space_name == "Embed Groups" and parent_id == "0":
        return sdk.search_folders(name=space_name, parent_id=None)[0].id
    elif space_name == "Users" and parent_id == "0":
        return sdk.search_folders(name=space_name, parent_id=None)[0].id
    elif space_name == "Embed Users" and parent_id == "0":
        return sdk.search_folders(name=space_name, parent_id=None)[0].id
    logger.debug("space info", extra={"space_name": space_name, "parent_id": parent_id})
    space_list = sdk.search_folders(name=space_name, parent_id=parent_id)
    id_list = [i.id for i in space_list]

    return id_list


def create_or_return_space(space_name, parent_id, sdk):
    try:
        target_id = get_space_ids_from_name(space_name, parent_id, sdk)
        if len(target_id) == 0 and "/" in space_name:
            # If the folder name contains slashes then also check if it was previously imported with
            # the slashes replaced with division slashes (Unicode character 2215) prior to PR #153.
            target_id = get_space_ids_from_name(space_name.replace("/", "\u2215"), parent_id, sdk)
        logger.debug("Space ID from name", extra={"id": target_id})
        assert len(target_id) == 1
    except AssertionError as e:
        if len(target_id) > 1:
            logger.error("More than one Space found with that parent/name", extra={"space_ids": target_id})
            raise e
        elif parent_id == "2" and len(target_id) == 0:
            logger.warning(
                "Cannot create folder in Users.  Add the User first, then import their content",
                extra={"folder": space_name, "target_id": len(target_id)},
            )
            raise e
        else:
            logger.warning("No folders found. Creating folder now")
            new_space = models.CreateFolder(name=space_name, parent_id=parent_id)
            res = sdk.create_folder(new_space)
            return res.id

    logger.info("Found Space ID", extra={"id": target_id})
    return target_id[0]


def import_content(content_type, content_json, space_id, env, ini, debug=False):
    assert content_type in ["dashboard", "look"], "Unsupported Content Type"
    creds = get_cli_creds(ini, env)

    logger.info(
        "Deploying content",
        extra={
            "content_type": content_type,
            "source_file": content_json,
            "folder_id": space_id,
            "host": creds.host,
            "port": creds.port,
            "verify_ssl": creds.verify_ssl,
            "active_thread": threading.get_ident(),
        },
    )

    run_looker_cli(
        [content_type, "import", "--force"],
        creds=creds,
        positional_args=[str(content_json), str(space_id)],
        debug=debug,
    )


def build_spaces(spaces, sdk):
    # seeding initial value of parent id to Shared
    # We use a list to aid in debugging should values not drain properly
    id_tracker = ["0"]

    for space in spaces:
        # Legacy gazer exports replaced slashes in folder names with U+2215, so undo that.
        space = space.replace("\u2215", "/")

        logger.debug("parent_id to use", extra={"id_tracker": id_tracker})
        # Pull last value from id_tracker
        space_parent = id_tracker.pop()

        logger.debug("data for folder creation", extra={"folder": space, "folder_parent": space_parent})
        space_id = create_or_return_space(space, space_parent, sdk)

        # Add new id to id_tracker
        id_tracker.append(space_id)
        logger.debug("parent_id_tracker updated", extra={"parent_id_tracker": id_tracker})

    # We need the final value of the id_tracker so we know what id to deploy content to
    return id_tracker[0]


def _load_folder_meta(json_path: Path):
    if not json_path.is_file() or json_path.is_symlink():
        return None
    try:
        with open(str(json_path), "r", encoding="utf-8") as handle:
            meta = json.load(handle)
    except (OSError, ValueError):
        return None
    if isinstance(meta, dict) and meta.get("id") is not None and isinstance(meta.get("name"), str):
        return str(meta["id"]), meta["name"]
    return None


def _match_metadata_name(dir_path: Path, raw_basename: str, is_win: bool) -> str:
    norm_base = raw_basename.rstrip(" .") if is_win else raw_basename
    matched_names = set()

    try:
        entries = sorted(os.listdir(str(dir_path)))
    except OSError:
        return raw_basename

    for fname in entries:
        if not (fname.startswith("Folder_") and fname.endswith(".json")):
            continue
        parsed = _load_folder_meta(dir_path / fname)
        if parsed is None:
            continue
        meta_id, meta_name = parsed
        cli_id = looker_cli_sanitize_filename(meta_id)
        cli_name = looker_cli_sanitize_filename(meta_name)
        local_name = sanitize_local_segment(meta_name)
        candidates = {f"Folder_{cli_id}_{cli_name}", cli_name, local_name}
        if is_win:
            candidates = {c.rstrip(" .") for c in candidates}
        if norm_base in candidates:
            matched_names.add(meta_name)

    if len(matched_names) == 1:
        return next(iter(matched_names))
    return raw_basename


def _resolve_folder_segment_name(dir_path: Path, raw_basename: str) -> str:
    """Resolve Looker folder name from Folder_*.json metadata when basename matches safely."""
    if not dir_path.is_dir():
        return raw_basename
    return _match_metadata_name(dir_path, raw_basename, os.name == "nt")


def _extract_spaces_to_process(dir_path_str: str, target_base: str) -> List[str]:
    """Extract Looker folder hierarchy starting at target_base with metadata-aware resolution."""
    path_obj = Path(dir_path_str)
    parts = list(path_obj.parts)
    if not parts:
        raise ValueError(f"Empty directory path for target_base '{target_base}'.")

    resolved_segments: List[str] = []
    prefix: Path = Path(parts[0])
    start_idx = 0
    if path_obj.anchor:
        start_idx = 1

    start_match = None
    for idx in range(start_idx, len(parts)):
        part = parts[idx]
        prefix = Path(part) if idx == 0 else prefix / part
        resolved = _resolve_folder_segment_name(prefix, part)
        resolved_segments.append(resolved)
        if start_match is None and (resolved == target_base or part == target_base):
            start_match = len(resolved_segments) - 1

    if start_match is None:
        raise ValueError(f"Target base folder '{target_base}' not found in path '{dir_path_str}'.")
    return resolved_segments[start_match:]


def _split_target_folder(target_folder: str) -> List[str]:
    stripped = (target_folder or "").strip()
    if not stripped:
        raise ValueError("target_folder must not be empty.")
    if os.path.isabs(stripped) or ntpath.isabs(stripped) or ntpath.splitdrive(stripped)[0]:
        raise ValueError(f"target_folder must be a relative path: {target_folder!r}")
    segments = [seg for seg in re.split(r"[/\\]", stripped) if seg]
    if not segments:
        raise ValueError(f"target_folder contains no valid folder segments: {target_folder!r}")
    return segments


def _resolve_target_dir(temp_root: str, target_folder: str) -> Path:
    segments = _split_target_folder(target_folder)
    return safe_join_under(Path(temp_root), *segments)


def deploy_space(s, sdk, env, ini, recursive, target_base, debug=False):
    logger.debug("working folder", extra={"working_folder": s})

    # grab the relevant files for deployment
    entries = os.listdir(s)
    space_files = [f for f in entries if os.path.isfile(os.path.join(s, f))]
    space_children = [
        os.path.join(s, d) + os.sep
        for d in entries
        if not d.startswith(STAGING_DIR_PREFIX) and os.path.isdir(os.path.join(s, d))
    ]
    look_files = [os.path.join(s, i) for i in space_files if re.search("^Look", i)]
    dash_files = [os.path.join(s, i) for i in space_files if re.search("^Dashboard", i)]
    logger.debug("files to process", extra={"looks": look_files, "dashboards": dash_files})

    spaces_to_process = _extract_spaces_to_process(s, target_base)
    logger.debug("folders to process", extra={"folders": spaces_to_process})

    # The final value of id_tracker in build_spaces must be the targeted space id
    space_id = build_spaces(spaces_to_process, sdk)
    logger.debug("target folder id", extra={"folder_id": space_id})

    # deploy looks
    logger.debug("running looks", extra={"looks": look_files})
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(
            pool.map(
                import_content,
                repeat("look"),
                look_files,
                repeat(space_id),
                repeat(env),
                repeat(ini),
                repeat(debug),
            )
        )
    # deploy dashboards
    logger.debug("running dashboards", extra={"dashboards": dash_files})
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(
            pool.map(
                import_content,
                repeat("dashboard"),
                dash_files,
                repeat(space_id),
                repeat(env),
                repeat(ini),
                repeat(debug),
            )
        )

    # go for recursion
    if recursive and space_children:
        logger.info("Attemting Recursion of children folders", extra={"children_folders": space_children})
        for child in space_children:
            deploy_space(child, sdk, env, ini, recursive, target_base, debug)
    else:
        logger.info("No Recursion specified or empty child list", extra={"children_folders": space_children})


def deploy_content(content_type, content, sdk, env, ini, target_base, debug=False):
    parent_dir = str(Path(content).parent)
    spaces_to_process = _extract_spaces_to_process(parent_dir, target_base)
    space_id = build_spaces(spaces_to_process, sdk)
    import_content(content_type, content, space_id, env, ini, debug)


def _deploy_single_content_list(content_type, items, sdk, env, ini, target_folder, target_base, debug):
    for item in items:
        logger.debug(f"working {content_type}", extra={content_type: item})
        if target_folder:
            logger.info("target folder override found", extra={"target_folder": target_folder})
            with tempfile.TemporaryDirectory() as d:
                target_dir = _resolve_target_dir(d, target_folder)
                target_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy(item, str(target_dir))
                new_path = str(target_dir / Path(item).name)
                deploy_content(content_type, new_path, sdk, env, ini, target_base, debug)
        else:
            deploy_content(content_type, item, sdk, env, ini, target_base, debug)


def send_content(
    sdk,
    env,
    ini,
    target_folder=None,
    spaces=None,
    dashboards=None,
    looks=None,
    recursive=False,
    debug=False,
    target_base=None,
):
    if spaces:
        logger.debug("Deploying folders", extra={"folders": spaces})
        for s in spaces:
            logger.debug("working folder", extra={"working_folder": s})
            if target_folder:
                logger.info("target folder override found", extra={"target_folder": target_folder})
                with tempfile.TemporaryDirectory() as d:
                    updated_space = _resolve_target_dir(d, target_folder)
                    shutil.copytree(s, str(updated_space))
                    deploy_space(str(updated_space), sdk, env, ini, recursive, target_base, debug)
            else:
                deploy_space(s, sdk, env, ini, recursive, target_base, debug)
    if dashboards:
        logger.debug("Deploying dashboards", extra={"dashboards": dashboards})
        _deploy_single_content_list("dashboard", dashboards, sdk, env, ini, target_folder, target_base, debug)
    if looks:
        logger.debug("Deploying looks", extra={"looks": looks})
        _deploy_single_content_list("look", looks, sdk, env, ini, target_folder, target_base, debug)


def main(args):
    if args.debug:
        logger.setLevel(logging.DEBUG)

    logger.debug("ini file", extra={"ini": args.ini})

    if args.target_folder:
        segments = _split_target_folder(args.target_folder)
        args.target_base = segments[0]
        args.target_folder = os.sep.join(segments) + os.sep
    else:
        args.target_base = "Shared"

    sdk = get_client(args.ini, args.env)
    send_content(
        sdk,
        args.env,
        args.ini,
        args.target_folder,
        args.folders,
        args.dashboards,
        args.looks,
        args.recursive,
        args.debug,
        args.target_base,
    )
