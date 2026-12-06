"""Pause at an actual rename boundary so the parent can terminate this publisher."""

import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from tracker.platform import windows_fs
from tracker.platform.local_tls import Identity
from tracker.platform.windows_tls import Store

directory, host, ready, boundary, operation = sys.argv[1:]
original = windows_fs._replace


def pause(source, destination):
    import json

    identity = Identity.from_material(host, json.loads(windows_fs.read_private(source, 32768))["material"])
    if boundary == "after":
        original(source, destination)
    # The parent waits for this path to appear and then kills this process and
    # reads it, so the path must appear with its content: writing in place
    # creates an empty file first, and a kill inside that window leaves the
    # parent reading nothing.
    marker = Path(ready)
    pending = marker.with_name(marker.name + ".part")
    pending.write_text(identity.issuer_fingerprint, encoding="ascii")
    os.replace(pending, marker)
    while True:
        time.sleep(0.1)


windows_fs._replace = pause
getattr(Store(Path(directory), host), operation)(datetime.now(UTC))
