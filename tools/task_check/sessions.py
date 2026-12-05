"""A task play's sessions (docs/task-probes.md 1.1, "Sessions"): the save fixtures a play's `continues`,
`first_on_start` and `saves` need on a scratch copy's user data folder (`user://`), and how a first session is read.

- The save folder is the copy's own user data folder (seeds.saves_company under %APPDATA%), the engine's own folders
  in it (ENGINE_FOLDERS: its log, its shader caches) left out of everything here.
- put: a save state ({path: bytes}) in place of the folder's (cleared first); take: the save state a play left, within
  SAVES_FILES and SAVES_BYTES; listed: the save files there.
- stage: "unreadable", each save file overwritten with UNREADABLE's line repeated to its length (64 bytes at least);
  "unwritable", the folder and its save files read-only for the play (Windows: a deny entry for everyone's writes on
  the folder and each save folder in it, and each save file read-only; elsewhere their write bits off), the engine's
  folders left writable; unlock puts them back."""

import os
import shutil
import stat
import subprocess
from pathlib import Path

from . import seeds

ENGINE_FOLDERS = ("logs", "shader_cache", "vulkan")  # the probe's own list: never a save
SESSIONS = 4  # the sessions a play's `continues` chain plays before it, at most
SAVE_STAGES = ("unreadable", "unwritable")
UNREADABLE = "an unreadable save"
SAVES_FILES = 200
SAVES_BYTES = 64 * 1024 * 1024
EVERYONE = "*S-1-1-0"  # the Everyone group's SID, as icacls names it on any Windows language


def user_dir(project):
    """The scratch copy `project`'s user data folder (where its `user://` is), or None where the engine keeps none
    this checker knows."""
    parent = seeds._saves_parent()
    return Path(parent) / seeds.saves_company(project) if parent else None


def _saves(folder):
    """[(path relative to `folder`, posix; its Path)] of every save file, the engine's folders left out, sorted."""
    if folder is None or not Path(folder).is_dir():
        return []
    found = []
    for path in Path(folder).rglob("*"):
        relative = path.relative_to(folder)
        if relative.parts[0] in ENGINE_FOLDERS or not path.is_file() or path.is_symlink():
            continue
        found.append((relative.as_posix(), path))
    return sorted(found)


def listed(folder):
    """The save files of `folder`, relative to it, sorted."""
    return [relative for relative, _ in _saves(folder)][:SAVES_FILES]


def take(folder):
    """{path: bytes} of the save state in `folder`; {} when it holds none, or more than SAVES_FILES files or
    SAVES_BYTES bytes."""
    found, total = {}, 0
    for relative, path in _saves(folder):
        total += path.stat().st_size
        if len(found) >= SAVES_FILES or total > SAVES_BYTES:
            return {}
        found[relative] = path.read_bytes()
    return found


def put(folder, saves):
    """The save state `saves` ({path relative to the folder: bytes}) in place of `folder`'s, which is cleared first
    (only a folder of the probe's own name: seeds.SAVES)."""
    if folder is None:
        raise ValueError("this machine keeps no user data folder the checker knows")
    if not seeds.SAVES.fullmatch(Path(folder).name):
        raise ValueError(f"won't clear {folder}: not a user data folder of the probe's")
    shutil.rmtree(folder, ignore_errors=True)
    for relative, data in saves.items():
        parts = relative.split("/")
        if relative.startswith("/") or any(p in ("", ".", "..") for p in parts) or ":" in relative:
            raise ValueError(f"{relative} is no file of the game's save folder")
        target = Path(folder).joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def stage(folder, how):
    """The save files as a play's `saves` leaves them at its launch: the paths it acted on, sorted."""
    if folder is None:
        raise ValueError("this machine keeps no user data folder the checker knows")
    acted = listed(folder)
    if how == "unreadable":
        for relative, path in _saves(folder):
            size = max(64, path.stat().st_size)
            line = (UNREADABLE + "\n").encode()
            path.write_bytes((line * (size // len(line) + 1))[:size])
        return acted
    if how != "unwritable":
        raise ValueError(f"no stage {how}")
    Path(folder).mkdir(parents=True, exist_ok=True)
    for name in ENGINE_FOLDERS:  # the engine's own stay writable: made now, outside what is locked
        (Path(folder) / name).mkdir(exist_ok=True)
    for _, path in _saves(folder):
        path.chmod(stat.S_IREAD)
    folders = [Path(folder), *(p for p in Path(folder).rglob("*") if p.is_dir() and not p.is_symlink()
                               and p.relative_to(folder).parts[0] not in ENGINE_FOLDERS)]
    for path in folders:
        if os.name == "nt":
            subprocess.run(["icacls", str(path), "/deny", f"{EVERYONE}:(WD,AD)"], capture_output=True, check=True)
        else:
            path.chmod(stat.S_IREAD | stat.S_IEXEC)
    return acted


def unlock(folder):
    """`folder` and its save files writable again after an unwritable play."""
    if folder is None or not Path(folder).is_dir():
        return
    folders = [Path(folder), *(p for p in Path(folder).rglob("*") if p.is_dir() and not p.is_symlink())]
    for path in folders:
        if os.name == "nt":
            subprocess.run(["icacls", str(path), "/remove:d", EVERYONE], capture_output=True, check=False)
        else:
            path.chmod(stat.S_IRWXU)
    for _, path in _saves(folder):
        path.chmod(stat.S_IREAD | stat.S_IWRITE)


def session_chain(plays, name):
    """The task plays task play `name` continues, the first session first: [] when it continues none (the validator
    holds a chain to SESSIONS and no cycle; one that breaks them anyway stops where it would)."""
    chain, seen, cur = [], {name}, plays[name]
    while cur.get("continues") and cur["continues"] in plays and cur["continues"] not in seen:
        cur = plays[cur["continues"]]
        seen.add(cur["name"])
        chain.insert(0, cur)
    return chain[-SESSIONS:]


def killed_at_end(played):
    """Whether the probe recorded a scheduled kill and the process exited."""
    return ((played.probe or {}).get("ended") == "killed" and not played.timed_out
            and played.exit_code in (0, -9, 137))


def clean(played):
    """Whether a first session (a godot.Played) ended cleanly: it ran its time out, or the game quit by its own
    action (the probe ended at the game's shutdown, exit 0, not timed out), so whatever the game saves when it is
    closed ran."""
    ended = (played.probe or {}).get("ended")
    if getattr(played, "ends", None) == "killed":
        return killed_at_end(played)
    return ended == "time" or (ended == "shutdown" and played.exit_code == 0 and not played.timed_out)


def ended_text(played):
    """How a first session that didn't end cleanly ended, in one line."""
    if played.timed_out:
        return "the game was still running at the play's time limit"
    if played.probe is None:
        return f"the play wrote no probe file (exit {played.exit_code})"
    return f"the play ended: {played.probe.get('ended')}, exit {played.exit_code}"
