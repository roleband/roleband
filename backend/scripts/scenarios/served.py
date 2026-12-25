"""The app as the workspace runs it: the real one, without the settings in `backend/.env`.

Every program of the workspace takes the app from here, never from
`tracker.api.app`, so none of them can read those settings.
"""

from __future__ import annotations

from scripts.scenarios.environment import ignore_env_file

ignore_env_file()

from tracker.api.app import app  # noqa: E402 - the settings are read while the app loads

__all__ = ["app"]
