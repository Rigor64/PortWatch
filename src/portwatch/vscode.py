"""Riconoscimento di VS Code (e fork) e delle cartelle di progetto."""

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from .system import HOME, IS_WIN, OWNER, same_or_inside

MARKERS = (
    ".git", "package.json", "pyproject.toml", "requirements.txt", "Cargo.toml", "go.mod",
    "pom.xml", "build.gradle", "composer.json", "Gemfile", "deno.json", "docker-compose.yml",
    "compose.yaml", ".vscode",
)
APP_NAMES = {"code", "code-insiders", "code - insiders", "codium", "vscodium", "cursor", "windsurf"}
EXE_HINTS = (
    "visual studio code", "vscodium", "/usr/share/code", "/opt/visual-studio-code",
    "microsoft vs code", "cursor.app", "windsurf.app",
)
CMD_HINTS = (
    "/.vscode-server/", "/.vscode-remote", "/.cursor-server/", "/.vscode/extensions/",
    "\\.vscode\\extensions\\", "\\.vscode-server\\",
)
EDITORS = ("Code", "Code - Insiders", "VSCodium", "Cursor", "Windsurf")


def norm_name(info):
    return (info.get("name") or "").lower().removesuffix(".exe")


def is_app(info):
    n = norm_name(info)
    if n in APP_NAMES or n.startswith(("code helper", "cursor helper")):
        return True
    exe = (info.get("exe") or "").lower().replace("\\", "/")
    return any(h in exe for h in EXE_HINTS)


def is_internal(info):
    """Processo che appartiene all'editor stesso (o a una sua estensione)."""
    if is_app(info):
        return True
    cmd = " ".join(info.get("cmdline") or []).lower()
    return any(h in cmd for h in CMD_HINTS)


def uri_to_path(u):
    if not isinstance(u, str) or not u.startswith("file://"):
        return None
    p = unquote(urlparse(u).path)
    if IS_WIN and re.match(r"^/[A-Za-z]:", p):
        p = p[1:]
    return os.path.normpath(p)


def _config_base():
    if sys.platform == "darwin":
        return Path(HOME) / "Library" / "Application Support"
    if IS_WIN:
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    custom = None if OWNER else os.environ.get("XDG_CONFIG_HOME")  # con sudo può essere di root
    return Path(custom or Path(HOME) / ".config")


_storage_cache = {}


def open_folders():
    """Cartelle aperte secondo lo storage.json degli editor. È una stima."""
    found = set()
    for app in EDITORS:
        f = _config_base() / app / "User" / "globalStorage" / "storage.json"
        try:
            mtime = f.stat().st_mtime
        except OSError:
            continue
        cached = _storage_cache.get(f)
        if not cached or cached[0] != mtime:
            paths = set()
            try:
                ws = json.loads(f.read_text(encoding="utf-8")).get("windowsState", {})
                for w in [ws.get("lastActiveWindow"), *ws.get("openedWindows", [])]:
                    p = uri_to_path((w or {}).get("folder"))
                    if p:
                        paths.add(p)
            except (OSError, ValueError, AttributeError, TypeError):
                pass
            cached = _storage_cache[f] = (mtime, paths)
        found |= cached[1]
    return found


def has_marker(p):
    return any(os.path.exists(os.path.join(p, m)) for m in MARKERS)


def project_root(cwd, folders):
    """Risale da `cwd` fino alla cartella che identifica il progetto."""
    if not cwd or cwd == HOME or cwd == os.path.dirname(HOME) or os.path.dirname(cwd) == cwd:
        return None
    root, p = cwd, cwd
    while True:
        if has_marker(p):
            root = p
            break
        parent = os.path.dirname(p)
        if parent == p or parent == HOME:
            break
        p = parent
    # una cartella aperta nell'editor che contiene il progetto ed è essa stessa un progetto
    # (monorepo) ha la precedenza
    for f in sorted(folders, key=len):
        if same_or_inside(cwd, f) and (os.path.normcase(f) == os.path.normcase(root) or has_marker(f)):
            return f
    return root
