"""Tier 64: where this PC's user accepted the cloned voice model's licence.

XTTS-v2 comes under Coqui's non-commercial licence (CPML), accepted once per
PC: coqui-tts remembers it as a tos_agreed.txt in its data folder
(%LOCALAPPDATA%\\tts\\<model> on Windows) and otherwise asks with input() -
which nothing can answer in the voice-clone process, so its start ends in
"EOFError: EOF when reading a line" and Wave speaks with an edge-tts voice.

The owner's agreement was written from inside the Claude desktop app, which
is an MSIX package: Windows quietly put the file in that package's private
copy of AppData (%LOCALAPPDATA%\\Packages\\<package>\\LocalCache\\Local\\tts)
and shows it at the usual path only to processes inside that package. Wave,
started by its owner, never saw it - every cloned-voice start from
2026-11-25 asked again and failed (Tier 59 had blamed coqui's folder lookup).

So Wave keeps its own copy of an agreement in its data folder, which no
app's file virtualisation redirects, and starts the voice-clone process with
COQUI_TOS_AGREED=1 - coqui's documented switch - when there is one. An
agreement found where coqui keeps it, or in an app package's private copy of
AppData, is copied there the first time it is found.
"""
import glob
import logging
import os
import shutil
from typing import List, Mapping, Optional

logger = logging.getLogger("TTS")

AGREEMENT = "tos_agreed.txt"
RECORD_DIR = "voice_licences"


def coqui_dir_name(model_name: str) -> str:
    """"tts_models/multilingual/multi-dataset/xtts_v2" -> its folder name in coqui's data folder."""
    return "--".join(part for part in (model_name or "").split("/") if part)


def registry_local_appdata() -> Optional[str]:
    """Windows' own "Local AppData" folder - where coqui looks, rather than the
    LOCALAPPDATA environment variable."""
    try:
        import winreg  # noqa: PLC0415
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as key:
            return str(winreg.QueryValueEx(key, "Local AppData")[0])
    except Exception:
        return None


def agreement_folders(dir_name: str, env: Optional[Mapping[str, str]] = None,
                      registry_local: Optional[str] = None, home: Optional[str] = None) -> List[str]:
    """Every folder that may hold this PC's agreement for `dir_name`: coqui's
    own data folder (TTS_HOME, XDG_DATA_HOME, Local AppData - in coqui's
    order), then the private copies of Local AppData that packaged apps get."""
    env = os.environ if env is None else env
    if registry_local is None:
        registry_local = registry_local_appdata()
    if home is None:
        home = os.path.expanduser("~")
    local = [env.get("LOCALAPPDATA"), registry_local, os.path.join(home, "AppData", "Local") if home else None]
    roots = [env.get("TTS_HOME"), env.get("XDG_DATA_HOME")] + local
    folders = [os.path.join(os.path.expanduser(root), "tts", dir_name) for root in roots if root]
    for base in local:
        if base:
            pattern = os.path.join(glob.escape(base), "Packages", "*", "LocalCache", "Local", "tts",
                                   glob.escape(dir_name))
            folders += sorted(glob.glob(pattern))
    seen, unique = set(), []
    for folder in folders:
        key = os.path.normcase(os.path.abspath(folder))
        if key not in seen:
            seen.add(key)
            unique.append(folder)
    return unique


def own_record(dir_name: str, data_dir: str) -> str:
    """Wave's own copy of the agreement, in its data folder."""
    return os.path.join(data_dir, RECORD_DIR, dir_name, AGREEMENT)


def accepted(model_name: str, data_dir: str, env: Optional[Mapping[str, str]] = None,
             registry_local: Optional[str] = None, home: Optional[str] = None) -> Optional[str]:
    """The agreement file showing this PC's user accepted `model_name`'s
    licence - Wave's own copy, made from the first one found elsewhere - or
    None when it hasn't been accepted on this PC."""
    dir_name = coqui_dir_name(model_name)
    if not dir_name:
        return None
    own = own_record(dir_name, data_dir)
    if os.path.isfile(own):
        return own
    for folder in agreement_folders(dir_name, env, registry_local, home):
        found = os.path.join(folder, AGREEMENT)
        if not os.path.isfile(found):
            continue
        try:
            os.makedirs(os.path.dirname(own), exist_ok=True)
            shutil.copyfile(found, own)
        except OSError as e:
            logger.warning(f"Couldn't keep a copy of the cloned voice's licence agreement in {own}: {e}")
            return found
        logger.info(f"The cloned voice's licence agreement (found in {folder}) is now also kept in "
                    f"{os.path.dirname(own)}.")
        return own
    return None
