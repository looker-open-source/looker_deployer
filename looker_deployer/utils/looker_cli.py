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

import ntpath
import os
import posixpath
import re
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import looker_sdk

from looker_deployer.utils import deploy_logging

logger = deploy_logging.get_logger(__name__)

LOOKER_CLI_RELEASES_URL = "https://github.com/looker-open-source/looker-cli/releases"
MIN_LOOKER_CLI_VERSION = (1, 4, 0)
_VERSION_RE = re.compile(
    r"^looker-cli\s+v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\s|\(|$)"
)
_VERSION_CACHE: Dict[str, Tuple[int, int, int]] = {}

_INVALID_FILENAME_CHARS = ("\\", "/", ":", "*", "?", '"', "<", ">", "|")
_WINDOWS_RESERVED_NAMES = frozenset(
    (
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    )
)


class LookerCLICreds(NamedTuple):
    host: str
    port: str
    client_id: str
    client_secret: str
    ssl: bool = True
    verify_ssl: bool = True


class LookerCLIError(RuntimeError):
    """Raised when looker-cli cannot be validated or exits with an error."""

    def __init__(self, message, command=None, returncode=None, stdout="", stderr=""):
        self.command = command
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        super().__init__(message)


def parse_looker_cli_version(output: str) -> Tuple[Tuple[int, int, int], Optional[str]]:
    """Parse `looker-cli version` output into ((major, minor, patch), prerelease)."""
    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _VERSION_RE.match(line)
        if match:
            version = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
            return version, match.group(4)
        break
    raise LookerCLIError(
        f"Unable to parse looker-cli version from output: {output!r}. "
        f"Please install looker-cli >= 1.4.0 from {LOOKER_CLI_RELEASES_URL}."
    )


def is_supported_version(version: Tuple[int, int, int], prerelease: Optional[str] = None) -> bool:
    """Return True if version meets MIN_LOOKER_CLI_VERSION (semver prerelease-aware)."""
    if version > MIN_LOOKER_CLI_VERSION:
        return True
    if version == MIN_LOOKER_CLI_VERSION:
        return prerelease is None
    return False


def verify_looker_cli_version(binary_path: str, runner=None) -> Tuple[int, int, int]:
    """Verify binary_path is looker-cli >= MIN_LOOKER_CLI_VERSION; cached per process."""
    use_cache = runner is None
    if use_cache and binary_path in _VERSION_CACHE:
        return _VERSION_CACHE[binary_path]

    run_fn = subprocess.run if runner is None else runner
    cmd = [binary_path, "version"]
    try:
        result = run_fn(
            cmd,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise LookerCLIError(
            f"Failed to verify looker-cli version at '{binary_path}': {exc}. "
            f"Please install looker-cli >= 1.4.0 from {LOOKER_CLI_RELEASES_URL}.",
            command=cmd,
        ) from exc

    if result.returncode != 0:
        raise LookerCLIError(
            f"looker-cli version check failed (exit {result.returncode}): {(result.stderr or '').strip()}. "
            f"Please install looker-cli >= 1.4.0 from {LOOKER_CLI_RELEASES_URL}.",
            command=cmd,
            returncode=result.returncode,
            stdout=result.stdout or "",
            stderr=result.stderr or "",
        )

    version, prerelease = parse_looker_cli_version(result.stdout or "")
    if not is_supported_version(version, prerelease):
        found = ".".join(str(x) for x in version) + (f"-{prerelease}" if prerelease else "")
        required = ".".join(str(x) for x in MIN_LOOKER_CLI_VERSION)
        raise LookerCLIError(
            f"looker-cli {found} is unsupported; version >= {required} is required. "
            f"Please upgrade from {LOOKER_CLI_RELEASES_URL}.",
            command=cmd,
        )

    if use_cache:
        _VERSION_CACHE[binary_path] = version
    return version


def _normalize_explicit_path(raw_path: str, path_mod) -> str:
    cleaned = raw_path.strip().strip('"')
    if path_mod.isabs(cleaned):
        return path_mod.normpath(cleaned)
    return path_mod.abspath(cleaned)


def _resolve_explicit_cli_path(raw_path: str, win: bool, path_mod, isfile_fn, exec_check) -> str:
    candidate = _normalize_explicit_path(raw_path, path_mod)
    if win:
        if not candidate.lower().endswith(".exe"):
            raise LookerCLIError(
                f"LOOKER_CLI_PATH '{candidate}' must point to a native .exe binary "
                f"(.bat/.cmd wrappers are disallowed for security). "
                f"Download looker-cli from {LOOKER_CLI_RELEASES_URL}."
            )
        if not isfile_fn(candidate):
            raise FileNotFoundError(
                f"LOOKER_CLI_PATH '{candidate}' does not exist. "
                f"Download looker-cli from {LOOKER_CLI_RELEASES_URL}."
            )
        return candidate

    if not (isfile_fn(candidate) and exec_check(candidate)):
        raise FileNotFoundError(
            f"LOOKER_CLI_PATH '{candidate}' does not exist or is not executable. "
            f"Download looker-cli from {LOOKER_CLI_RELEASES_URL}."
        )
    return candidate


def _resolve_windows_from_dirs(abs_dirs: List[str], path_mod, isfile_fn) -> str:
    for directory in abs_dirs:
        candidate = path_mod.join(directory, "looker-cli.exe")
        if isfile_fn(candidate):
            return candidate
    for directory in abs_dirs:
        for ext in (".bat", ".cmd"):
            shim = path_mod.join(directory, f"looker-cli{ext}")
            if isfile_fn(shim):
                raise LookerCLIError(
                    f"Refusing to execute batch wrapper '{shim}' on Windows. "
                    f"Install the native looker-cli.exe binary (>= 1.4.0) from {LOOKER_CLI_RELEASES_URL}."
                )
    raise FileNotFoundError(
        f"Native looker-cli.exe not found on PATH. "
        f"Install looker-cli >= 1.4.0 from {LOOKER_CLI_RELEASES_URL}."
    )


def _resolve_from_path(raw_path_env: str, win: bool, path_mod, path_sep: str, isfile_fn, exec_check) -> str:
    abs_dirs = []
    for entry in raw_path_env.split(path_sep):
        cleaned = entry.strip().strip('"')
        if cleaned and path_mod.isabs(cleaned):
            abs_dirs.append(cleaned)

    if win:
        return _resolve_windows_from_dirs(abs_dirs, path_mod, isfile_fn)

    for directory in abs_dirs:
        candidate = path_mod.join(directory, "looker-cli")
        if isfile_fn(candidate) and exec_check(candidate):
            return candidate
    raise FileNotFoundError(
        f"looker-cli executable not found on PATH. "
        f"Install looker-cli >= 1.4.0 from {LOOKER_CLI_RELEASES_URL}."
    )


def resolve_looker_cli(
    env: Optional[Dict[str, str]] = None,
    is_win: Optional[bool] = None,
    isfile_fn=None,
    is_exec_fn=None,
    verify_version: bool = True,
    version_runner=None,
) -> str:
    """Resolve the native looker-cli executable without CWD lookup or .bat/.cmd shims."""
    env_map = os.environ if env is None else env
    win = (os.name == "nt") if is_win is None else is_win
    path_mod = ntpath if win else posixpath
    path_sep = ";" if win else ":"
    file_check = os.path.isfile if isfile_fn is None else isfile_fn
    exec_check = is_exec_fn if is_exec_fn is not None else (lambda p: os.access(p, os.X_OK))

    explicit = env_map.get("LOOKER_CLI_PATH", "").strip()
    if explicit:
        resolved = _resolve_explicit_cli_path(explicit, win, path_mod, file_check, exec_check)
    else:
        resolved = _resolve_from_path(
            env_map.get("PATH", ""), win, path_mod, path_sep, file_check, exec_check
        )

    if verify_version:
        verify_looker_cli_version(resolved, runner=version_runner)
    return resolved


def _extract_validated_port(parsed: urllib.parse.ParseResult, base_url: str, use_ssl: bool) -> str:
    try:
        port_num = parsed.port
    except ValueError as exc:
        raise ValueError(f"Invalid port in base_url '{base_url}'.") from exc

    if port_num is None:
        port_num = 443 if use_ssl else 80
    if not (1 <= port_num <= 65535):
        raise ValueError(f"Port {port_num} out of valid range 1..65535.")
    return str(port_num)


def parse_base_url(base_url: str) -> Tuple[str, str, bool]:
    """Parse and validate base_url into (host, port, use_ssl) compatible with looker-cli."""
    raw = (base_url or "").strip()
    if not raw:
        raise ValueError("Missing base_url in Looker configuration.")
    if "://" not in raw:
        raw = f"https://{raw}"

    parsed = urllib.parse.urlparse(raw)
    scheme = parsed.scheme.lower()
    if scheme not in ("https", "http"):
        raise ValueError(f"Unsupported URL scheme '{parsed.scheme}' in base_url.")
    if parsed.username or parsed.password:
        raise ValueError("Embedded credentials in base_url are not supported.")
    if parsed.path not in ("", "/") or parsed.params or parsed.query or parsed.fragment:
        raise ValueError(
            f"Unsupported path/query/fragment in base_url '{base_url}'; "
            "looker-cli connects using scheme://host:port only."
        )

    host = parsed.hostname or ""
    if not host or host.startswith("-") or any(ord(ch) <= 32 or ord(ch) == 127 for ch in host):
        raise ValueError(f"Invalid hostname '{host}' in base_url.")

    use_ssl = scheme == "https"
    port = _extract_validated_port(parsed, base_url, use_ssl)
    return host, port, use_ssl


def get_cli_creds(ini: str, env: str) -> LookerCLICreds:
    """Resolve Looker CLI credentials using looker-sdk's exact INI + LOOKERSDK_* precedence."""
    settings = looker_sdk._settings(ini, env)
    config = settings.read_config()

    base_url = settings.base_url or config.get("base_url", "")
    host, port, use_ssl = parse_base_url(base_url)

    client_id = (config.get("client_id") or "").strip()
    client_secret = (config.get("client_secret") or "").strip()
    if not client_id or not client_secret:
        raise ValueError(
            f"Missing client_id or client_secret for environment '{env}' "
            "(check looker.ini or LOOKERSDK_CLIENT_ID/LOOKERSDK_CLIENT_SECRET)."
        )

    return LookerCLICreds(
        host=host,
        port=port,
        client_id=client_id,
        client_secret=client_secret,
        ssl=use_ssl,
        verify_ssl=bool(settings.verify_ssl),
    )


def _preserve_backup_cache(child_env: Dict[str, str], orig_home: Optional[str], temp_home: str, plat: str) -> None:
    if not orig_home:
        return
    if plat.startswith("linux"):
        if not child_env.get("XDG_CACHE_HOME"):
            cache_dir = os.path.join(orig_home, ".cache")
            try:
                os.makedirs(cache_dir, exist_ok=True)
            except OSError:
                return
            child_env["XDG_CACHE_HOME"] = cache_dir
    elif plat == "darwin":
        orig_caches = os.path.join(orig_home, "Library", "Caches")
        try:
            os.makedirs(orig_caches, exist_ok=True)
            temp_lib = os.path.join(temp_home, "Library")
            os.makedirs(temp_lib, exist_ok=True)
            os.symlink(orig_caches, os.path.join(temp_lib, "Caches"))
        except OSError:
            return


def build_cli_env(
    creds: LookerCLICreds,
    temp_home: str,
    base_env: Optional[Dict[str, str]] = None,
    platform_name: Optional[str] = None,
) -> Dict[str, str]:
    """Build an isolated subprocess env passing credentials without CLI argv exposure."""
    child_env = dict(os.environ if base_env is None else base_env)
    orig_home = child_env.get("HOME")
    plat = sys.platform if platform_name is None else platform_name

    child_env.pop("LOOKERSDK_BASE_URL", None)
    child_env.pop("LOOKERSDK_VERIFY_SSL", None)

    _preserve_backup_cache(child_env, orig_home, temp_home, plat)

    child_env["HOME"] = temp_home
    child_env["USERPROFILE"] = temp_home
    child_env["LOOKERSDK_CLIENT_ID"] = creds.client_id
    child_env["LOOKERSDK_CLIENT_SECRET"] = creds.client_secret
    return child_env


def build_cli_argv(
    binary_path: str,
    subcommand_args: Sequence[str],
    creds: LookerCLICreds,
    positional_args: Optional[Sequence[str]] = None,
    debug: bool = False,
) -> List[str]:
    """Assemble shell-free looker-cli argv with `--` flag termination."""
    argv = [
        binary_path,
        *[str(arg) for arg in subcommand_args],
        f"--host={creds.host}",
        f"--port={creds.port}",
    ]
    if not creds.ssl:
        argv.append("--ssl=false")
    if not creds.verify_ssl:
        argv.append("--verify-ssl=false")
    if debug:
        argv.append("--debug")
    if positional_args:
        argv.append("--")
        argv.extend(str(arg) for arg in positional_args)
    return argv


def run_looker_cli(
    subcommand_args: Sequence[str],
    creds: LookerCLICreds,
    positional_args: Optional[Sequence[str]] = None,
    debug: bool = False,
    stdout=None,
    timeout: Optional[float] = None,
    binary_path: Optional[str] = None,
) -> subprocess.CompletedProcess:
    """Execute looker-cli directly without a shell and with env-isolated credentials."""
    resolved = binary_path or resolve_looker_cli()
    argv = build_cli_argv(
        resolved,
        subcommand_args=subcommand_args,
        creds=creds,
        positional_args=positional_args,
        debug=debug,
    )

    with tempfile.TemporaryDirectory(prefix="ldeploy-cli-home-") as temp_home:
        child_env = build_cli_env(creds, temp_home)
        result = subprocess.run(
            argv,
            env=child_env,
            shell=False,
            stdout=stdout if stdout is not None else subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=timeout,
        )

    if result.returncode != 0:
        stderr_text = (result.stderr or "").strip()
        logger.error(
            "looker-cli command failed",
            extra={"command": argv, "returncode": result.returncode, "stderr": stderr_text},
        )
        raise LookerCLIError(
            f"looker-cli exited with status {result.returncode}: {stderr_text}",
            command=argv,
            returncode=result.returncode,
            stdout=result.stdout or "" if stdout is None else "",
            stderr=stderr_text,
        )

    return result


def looker_cli_sanitize_filename(name: str) -> str:
    """Exact mirror of looker-cli's sanitizeFilename (internal/cmd/output_path.go)."""
    clean = str(name)
    for char in _INVALID_FILENAME_CHARS:
        clean = clean.replace(char, "_")
    out = "".join(ch if ord(ch) >= 32 and ord(ch) != 127 else "_" for ch in clean)
    if out in (".", ".."):
        return out.replace(".", "_")
    return out


def sanitize_local_segment(name: str, is_win: Optional[bool] = None) -> str:
    """Sanitize a single path segment for directories/files created by looker_deployer."""
    win = (os.name == "nt") if is_win is None else is_win
    clean = looker_cli_sanitize_filename(name)
    if win:
        clean = clean.rstrip(" .")
    if not clean.strip(" ."):
        return "_"
    parts = clean.split(".", 1)
    if parts[0].rstrip(" ").upper() in _WINDOWS_RESERVED_NAMES:
        parts[0] = f"{parts[0]}_"
        return ".".join(parts)
    return clean


def _validate_segment(segment: str) -> None:
    if not segment or segment in (".", ".."):
        raise ValueError(f"Invalid path segment: {segment!r}")
    if any(ch in segment for ch in ("/", "\\", "\x00")):
        raise ValueError(f"Path segment contains forbidden separator or null byte: {segment!r}")
    if os.path.isabs(segment) or ntpath.isabs(segment) or ntpath.splitdrive(segment)[0]:
        raise ValueError(f"Path segment must be relative: {segment!r}")


def safe_join_under(base_dir: Path, *segments: str) -> Path:
    """Join relative segments under base_dir and verify strict containment."""
    base = Path(base_dir)
    resolved_base = base.resolve()
    current = base
    for segment in segments:
        _validate_segment(segment)
        current = current / segment
        if current.is_symlink():
            raise ValueError(f"Refusing to traverse symlink inside target directory: '{current}'")
        resolved_current = current.resolve()
        try:
            resolved_current.relative_to(resolved_base)
        except ValueError as exc:
            raise ValueError(
                f"Resolved path '{resolved_current}' escapes base directory '{resolved_base}'."
            ) from exc
        if resolved_current == resolved_base:
            raise ValueError(f"Path segment '{segment}' does not descend inside '{resolved_base}'.")
    return current
