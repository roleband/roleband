"""What a copy of the datasets must keep, and how far one copy moved from another.

- `rules.publish_problems`: everything a published copy keeps. `scripts.check_datasets`,
  the data repository's CI and `scripts.data pin` hold data to it.
- `rules.read`: only what would break this version of the code, for data a later
  version may have published.
- `changes.compare`: what moved between two copies, table by table, and whether a
  table moved too far to take without a person looking.
"""
