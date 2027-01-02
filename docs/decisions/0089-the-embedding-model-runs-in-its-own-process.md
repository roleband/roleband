# 0089: The embedding model runs in its own process and closes when idle

## Context

The embedding model's weights take about half a gigabyte, and a long posting takes
several times that in working memory, because attention grows with the square of the
length. A model loaded inside a process stays for as long as the process: in the API
while the app runs, and in a scan to its end, though a scan encodes for seconds and then
reads job boards for the better part of an hour. Dropping the model inside a process does not give the
memory back: the runtime and the allocator keep much of it.

## Decision

- **The model runs in a child process** (`tracker.semantic.encoder_worker`), and only
  there. `embed.get_model()` is the one way to it and has the encoder's own shape, so a
  caller does not know.
- **It starts when a text needs a vector and closes when none has for a while:** five
  minutes in the API, where the next search would wait for a load, and ten seconds
  everywhere else. The API also loads it once at startup, which proves that it loads.
- **Each process has its own.** A scan and a search never wait for each other.
- **It ends with its owner.** It reads its standard input and exits when that closes,
  which the operating system does however the owner ended.
- **A crash costs one restart.** The text is asked again once. A second failure is an
  error: a search then ranks by words alone, and a scan's embedding pass fails as it does
  for any other error, keeping the chunks it committed.
- **Texts go one at a time**, as the encoder's own batch size of one requires.

## Consequences

- Between uses, the API and a scan hold none of the model's memory.
- The first search after a quiet spell waits for the model to load, about a second on a
  recent Mac.
- The peak on a long posting stays, for as long as the posting takes. The runtime returns
  a text's working memory after it (`encoder.py`), so the short texts that follow a long
  one do not hold it.
- On macOS the model's process runs without the allocator's cache of large freed blocks
  (`MallocLargeCache=0`). The Python the Mac app ships keeps every freed block in that
  cache, so without the setting the runtime's returned memory never leaves the process.
  Apple does not document the setting: memory use in the packaged app is what shows
  whether it still works, and a checkout's Python can behave differently.
- While a scan encodes and the API's model is loaded, the weights are in memory twice.
- The re-embed's memory figure is the model process's own peak, not the job's.
- `backend/tests/test_encoder_process.py` holds the life cycle with real processes, and
  that the vectors are exactly the encoder's.

## Alternatives considered

- **Only return the working memory after each text, in process.** It helps, and is done,
  but equal-length long texts in a row still left gigabytes behind, and the weights would
  stay loaded.
- **Unload the model inside the process.** Hundreds of megabytes stayed with the
  allocator after the session was dropped.
- **One shared model process for the API and the scans.** The weights would load once, but
  a search would wait behind a scan's long posting, and the two would need a local
  service with its own address, access check and life cycle.
- **Rewrite the engine in Rust.** The model's runtime is already native code and the
  database is its own program, so what a rewrite could save is a small part of the total.
