"""Say when ARM's image brings a HandBrake the preset wasn't reviewed against.

ARM's image bundles HandBrakeCLI, and Flux moves the image by itself, so a new
HandBrake can arrive with nothing to show for it: the preset keeps encoding,
upgraded on import, while HandBrake's own defaults and SVT-AV1's may have
moved beneath it. The preset carries the HandBrake version it was last
reviewed against; at container start, a HandBrakeCLI reporting another
sends one Pushover notification, through ARM's own keys, and logs it to
arm.log. The review is docs/handbrake-preset.md's *When ARM's image brings a
new HandBrake*.

A restart notifies again until the preset is reviewed, which is the point:
it is a reminder that stays until acted on. Run by arm_user_files_setup.sh,
and never fatal to the container.
"""

import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

import apprise
import yaml

CONFIG = Path("/etc/arm/config")
ARM_YAML = CONFIG / "arm.yaml"
PRESET = CONFIG / "vulcanus-handbrake-preset.json"
ARM_LOG = Path("/home/arm/logs/arm.log")
# The key under PresetList[0] that records the review. HandBrake ignores keys
# it doesn't know, and a re-export drops them, so the review writes it back.
REVIEWED = "ReviewedWithHandBrake"


def log(message: str) -> None:
    """Append a line to arm.log, stamped as ARM stamps its own."""
    now = datetime.datetime.now(datetime.timezone.utc)
    with ARM_LOG.open("a") as f:
        f.write(f"{now:%a %b %d %H:%M:%S UTC %Y} [ARM] handbrake-version: {message}\n")


def running() -> str | None:
    """Return the version HandBrakeCLI reports, as `1.11.2`, or None."""
    try:
        out = subprocess.run(
            ["HandBrakeCLI", "--version"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"^HandBrake (\S+)", out, re.MULTILINE)
    return found.group(1) if found else None


def reviewed() -> str | None:
    """Return the version the preset was last reviewed against, or None."""
    try:
        presets = json.loads(PRESET.read_text())["PresetList"]
        return presets[0].get(REVIEWED)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None


def notify(title: str, body: str) -> bool:
    """Send through ARM's Pushover keys, as ARM's own notifications are."""
    config = yaml.safe_load(ARM_YAML.read_text())
    user, app = config.get("PO_USER_KEY") or "", config.get("PO_APP_KEY") or ""
    if not user or not app:
        return False
    sender = apprise.Apprise()
    sender.add(f"pover://{user}@{app}")
    return bool(
        sender.notify(body, title=f"[{config.get('ARM_NAME') or 'ARM'}] - {title}")
    )


def main() -> int:
    """Compare the versions; notify and log when they differ."""
    now, then = running(), reviewed()
    if now is None:
        log("HandBrakeCLI reported no version; nothing compared")
        return 1
    if then is None:
        log(f"the preset records no {REVIEWED}; HandBrake is {now}")
        return 1
    if now == then:
        return 0
    message = (
        f"ARM's image now runs HandBrake {now}; the preset was reviewed against "
        f"{then}. Transcodes carry on, but HandBrake's and SVT-AV1's defaults may "
        "have moved: review the preset as docs/handbrake-preset.md says."
    )
    log(message)
    try:
        if not notify("HandBrake changed", message):
            log("no Pushover keys in arm.yaml; notification not sent")
    except Exception as error:  # noqa: BLE001 - a reminder must not stop ARM
        log(f"notification failed: {error!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
