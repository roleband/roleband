"""Signed dataset editions: what the app downloads between its own releases.

- `manifest`: an edition's id, its signed manifest, and the keys that may sign one.
- `store`: the editions kept on this computer, which one is in use, and what each start
  falls back to.
- `client`: the daily check, the download, and taking or holding what it brought.
- `examine`: the data contract and the change limit, in a process of their own.

An engine without data keys (`manifest.Trust`) sends no request and uses no edition, whatever
its store holds: it reads the copy the app ships.
([Decision 0050](../../../docs/decisions/0050-datasets-ship-in-signed-editions-under-local-changes.md))
"""
