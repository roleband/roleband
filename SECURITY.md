# Security

## Reporting a vulnerability

Report it privately through GitHub's **Report a vulnerability** button on this
repository's Security tab, or by email to security@roleband.com. Please do not open
a public issue. Include what you found, how to reproduce it, and what an attacker
could do with it. We acknowledge reports within a few days and tell you when a fix
ships.

## The security model

RoleBand is a single-user application that runs on your own computer.

- The API and the dashboard listen on the loopback interface only
  (`127.0.0.1:8010` when installed with `deploy/install.sh`). Mac and ordinary
  source mode have no authentication: anyone who can reach that port can use the
  app. The Windows engine under development requires account-private discovery,
  signed requests and a single-use browser handoff in packaged mode; source mode
  can exercise it with `ROLEBAND_LOCAL_AUTH=1`
  ([local HTTP boundary](docs/decisions/0003-windows-local-http.md)). No mode
  serves a network: the API starts only on a loopback address, and refuses a
  connection from any other machine even when bound to every interface by hand.
- Data lives in an embedded Postgres under your user's home directory. Keys you
  enter (a cloud or local model key, a price-data key) are stored in that database
  encrypted, with the key that opens them in a file that database backups leave out
  ([saved keys](docs/architecture.md#data-model-and-persistence)). A copy of your
  whole home folder, such as a Time Machine backup, holds both, so keep such copies
  encrypted (Time Machine's Encrypt Backups option) and the disk encrypted
  (FileVault on a Mac). Anyone who can read your files can read both, so this
  protects copies of the database, not a compromised account.
  `deploy/backup_db.sh` also makes backup files readable only by the account that
  made them.
- The dashboard is served with a Content-Security-Policy
  (`backend/tracker/api/csp.py`): it loads scripts only from the app itself.
- An agent you run yourself reaches RoleBand through the `roleband` command
  (`docs/cli.md`), which calls the agent operations under `/api/agent/v1/`. Their
  read and write access are separate switches, both off until you turn them on.
  Each data category (postings, market statistics, pursuits and notes, the offer,
  the candidate profile) can be kept from assistants: an operation that reads a
  kept-back category is refused, or answers without that part, with none of it
  in the answer. `doctor` redacts secrets, credentials in URLs and paths outside
  the data folder before it answers
  ([agent operations](docs/architecture.md#api-contract)).
- Each connected assistant app (Claude Code, Codex) calls with a credential of
  its own, kept in that app's settings folder and readable by your account
  only; the engine keeps only its SHA-256 hash. Revoke on the app's card in
  Settings › AI stops it at once, and a new credential after the first waits
  until you allow it there. The credential decides which app's access a call
  gets, not a header the caller sets. Any program running as your account can
  read an app's folder and use its credential, as it can reach the engine
  itself, so it tells your apps apart; it does not wall one off from another
  program of yours
  ([decision 0048](docs/decisions/0048-each-assistant-app-holds-a-credential.md)).
- Top picks keeps what your assistant learns about you in that database: its
  reading of your background, your brief and its verdicts. When you give your
  assistant your CV as a file, it can store a copy as the file came, in the
  `documents` folder of RoleBand's data folder (`~/.roleband/documents` in the
  Mac app, `data/documents` in a source checkout), created readable by your
  account only. RoleBand never reads its words. An assistant you connect can read
  the file back, to make a CV from it without asking you for it again, only while
  you share your background with assistants
  ([decision 0085](docs/decisions/0085-an-assistant-reads-the-cv-you-stored.md)). The
  backups RoleBand makes hold the reading, the brief and a copy of the file
  ([decision 0030](docs/decisions/0030-an-operation-may-read-a-file-the-person-names.md)).
  RoleBand sends none of this anywhere: your assistant reads the file, the reading
  and the brief through the `roleband` command, like any data it reads, and sends
  them to its own model provider under your sign-in, unless you keep the
  candidate profile from assistants. Removing Top picks
  (`DELETE /api/picks/setup`) deletes every file in that folder, every reading
  and the brief, and clears what past picks say about you, and what you told your
  assistant too when you tick it; a backup made before keeps its copy of the rows
  and of the file
  ([Top picks](docs/architecture.md#top-picks)).
- What you tell an assistant about yourself is kept in the database, in your words,
  and handed to every assistant you connect, so none asks twice. The same assistants
  can search your notes on roles, comments, interview notes, dismissal reasons and
  brief, which may name other people. Both need your pipeline and your background
  shared. An assistant you ask to forget something hides it from all of them; you
  delete it for good in Settings › AI. A database backup made before keeps its copy,
  and the assistant app keeps its own history of the chat
  ([decision 0088](docs/decisions/0088-what-you-tell-an-assistant-is-kept-for-every-role.md)).
- A CV or cover letter you keep with a role in the pipeline, and each copy
  sent with an application, is stored as the file came, in the
  `role-documents` folder of RoleBand's data folder, created readable by your
  account only. Only your own dashboard keeps one as yours, sends it or
  discards it. An assistant you connect can put a CV it made on a role, where it
  waits until you choose it and is never sent before, only while you let
  assistants change your pipeline
  ([decision 0074](docs/decisions/0074-an-assistants-cv-waits-for-the-person.md)).
  RoleBand reads the words of a CV an assistant put there to check what the
  assistant quotes from it, and keeps none of them; it never reads a file of your
  own. The assistant's notes on that CV are in the database and so in its backups
  ([decision 0076](docs/decisions/0076-an-assistant-leaves-notes-on-a-cv.md)).
  An assistant can read these files, and which reading of your
  background each was made from. Both need your pipeline and your background
  shared with assistants
  ([decision 0053](docs/decisions/0053-an-assistant-reads-what-a-role-sent.md)).
  Discard deletes a draft's file from the role; a copy that
  went with an application stays until you take that send back and discard it
  ([decision 0034](docs/decisions/0034-a-role-keeps-the-cv-sent-with-it.md),
  [decision 0047](docs/decisions/0047-a-role-keeps-every-cv-and-letter-it-sent.md)).
- Each backup also copies the files of both folders into `backups/files` in the
  data folder, readable by your account only and not encrypted. RoleBand never
  deletes those copies: a CV or letter you discard or replace, and the CV Remove
  deletes, stay there. To erase one for good, delete it there too. The backups are
  on the same disk as your data, so they do not help if the disk is lost
  ([decision 0086](docs/decisions/0086-backups-carry-the-files-and-keep-them.md)).
- The Mac app installs an update only when its release files are signed with one
  of the app's two release keys and the new app meets the signing rule the installed
  app carries. A candidate that fails is discarded. The app sends the person to a
  release page to install by hand only when the candidate carries a valid Apple
  Developer ID signature, so a stolen release key used with a self-made certificate
  never leads anyone to install by hand. A failed update restores the previous app
  and database ([Mac app updates](docs/architecture.md#mac-app-updates)). A
  "Before you update" notice is shown only from a release's signed metadata;
  the same heading in the unsigned release notes shows as ordinary notes
  ([release signing](docs/architecture.md#release-signing-and-keys)).

## Checking a Mac release

The Mac app is signed with RoleBand's own code-signing certificate, and its release
files with a release key. Their public halves:

| | Value |
|---|---|
| Signing certificate, SHA-256 | `b5a722badd7dbbc933f981dd5c23b0a6611f667096d09240c63d7d7f52d3049d` |
| Release key (Ed25519) | `yE/8O/lAN2omr3Ko8yAZbsiOrhk3oQpNd+T9dRyaOAk=` |
| Spare release key (Ed25519) | `/hHA2GHjlXsuoPpMkQBy5zRI/qDLjmuWk5HCKPD/BaI=` |

The app checks every update against these keys itself. To check a copy you got
another way, run these in Terminal with its path (for a disk image, open it and use
the app inside):

```bash
codesign --verify --deep --strict /Applications/RoleBand.app
codesign -d --extract-certificates=/tmp/roleband-cert /Applications/RoleBand.app
shasum -a 256 /tmp/roleband-cert0
plutil -extract RoleBandUpdatePublicKey raw /Applications/RoleBand.app/Contents/Info.plist
plutil -extract RoleBandUpdateSpareKey raw /Applications/RoleBand.app/Contents/Info.plist
```

The first prints nothing when the signature holds. The digest and the two keys must
equal the table; any other value means the app is not RoleBand's.

## Checking a Windows release

The Windows app, its package and Setup are signed with RoleBand's own code-signing
certificate, and its release files with a Windows release key
([decision 0012](docs/decisions/0012-windows-distribution-and-signing.md)).
Their public halves, also in `launcher/windows/RoleBand.cer` and
`launcher/windows/release-identity.json` at each release's tag:

| | Value |
|---|---|
| Signing certificate, SHA-256 | `1c35c320526519f88dec21419c0c7574e5ffa4fde6e76fbd946d0279f7805abe` |
| Publisher | `CN=RoleBand, O=RoleBand, DC=roleband, DC=com` |
| Release key (Ed25519) | `8zQEuuQsOl9wQpOH6y6mvusPS52M6q/iVQ71+7Q2NI4=` |
| Spare release key (Ed25519) | `LSNzZBYG1gp9VPSIZN9oKi3RyzRxGHhXOraCAUg0mnU=` |

Setup trusts only the certificate it was built with, and the app checks every update
against these keys itself. Before trusting `RoleBand.cer` by hand (download it from
`launcher/windows` at the release's tag), or to check a package or Setup you got another
way, run these in PowerShell in the folder that holds them,
with `$file` set to the name of the file you downloaded, such as
`RoleBand-Setup-<version>.exe` or the `.msix`:

```powershell
(Get-FileHash RoleBand.cer -Algorithm SHA256).Hash
$file = '.\RoleBand-Setup-0.1.4.exe'
$signature = Get-AuthenticodeSignature $file
$signature.Status
(Get-FileHash -InputStream ([IO.MemoryStream]::new($signature.SignerCertificate.RawData)) -Algorithm SHA256).Hash
```

Both digests must equal the certificate's in the table, ignoring case. The status must
be `Valid` once `RoleBand.cer` is trusted; before that, Windows reports `UnknownError`
because it does not trust the certificate yet. Any other status, such as `HashMismatch`,
means the file was changed after it was signed, whatever certificate it names. Anyone can
make a certificate with RoleBand's name, so the publisher alone proves nothing.

## What leaves your computer

| What | When | Controlled in |
|---|---|---|
| Requests to job boards and company career sites | When a company you follow is synced; when you open one of its postings whose text or application form RoleBand has not read yet: a read of that posting alone; and, every six hours, a check of the postings you have starred or are pursuing and of the other postings in their repost lineage, to see whether their employers still have them up, up to a set number of postings a run (sixty by default, `posting_checks_per_run`), the rest waiting for the next run. A check carries the posting's own public id and nothing about you where its source answers for one posting; where a source has no route for one posting, one request for the company's whole board stands in, and that names the board, not any posting. A check covers postings at companies you have stopped following (nothing else would ever check those), and sends no request for a source you have not agreed to where its row is walled. Each source's listing route, the User-Agent sent and how the request is made are listed in `docs/sources.md`; a request for one posting goes to the route its source's row names as `detail_surface` in `backend/tracker/source_review.py`, a board request to the same row's `listing_surface`, both with the same User-Agent and fetch tier. A site whose `robots.txt` disallows that route is read only for a company you agreed to in a dialog, and only then with a browser's headers or TLS fingerprint where its row says so. | `backend/tracker/source_policy.py` |
| A careers URL you paste | When you add a company by URL, and on every later scan of the board that page named; public addresses only, and only on that board's own host. | `backend/tracker/platform/safe_fetch.py` |
| Embedding model weights | Once, during setup or the Mac app's first open; pinned and checked against a sha256 per file. | `backend/tracker/semantic/provision.py` |
| A check of a cloud model service you configure | Only when you press its Test button, after you turn on AI egress (`ai_egress_enabled`, off by default) and add your own key: one minimal request, no job text. No RoleBand task sends job text to a cloud model. Local OpenAI-compatible servers on your own machine stay local. | `backend/tracker/api/routers/intelligence.py` |
| A search query sent for parsing | Only after you turn on AI egress, and only with `search_llm_enabled` and an API key; off by default. | `backend/tracker/search/llm.py` |
| Requests for daily stock prices | Only if you add a price-data key. | `backend/tracker/prices/provider.py` |
| Plugin requests | Only from plugins you approved, only to the hosts their manifest declares. | `backend/tracker/plugins/host.py` |
| Pages an AI agent asks for | Only with agent access on, when an agent calls the operations `sources.inspect` (`GET /api/agent/v1/sources/inspect`) or `recipes.validate` (`POST /api/agent/v1/recipes/validate`); public addresses only. | `docs/cli.md`; `backend/tracker/agents/operations/recipes.py` |
| Anonymous usage events | Only if you opt in; exactly what is sent is listed in `docs/usage-data.md`. | `backend/tracker/usage_stats/` |
| A Mac app's update check: the release listing at `api.github.com/repos/roleband/roleband/releases/latest`, then the newest release's checksum, metadata and signature (no disk image), and its 64-byte important mark when the listing names one, from that release on `github.com` and GitHub's asset host `release-assets.githubusercontent.com` | Once a day unless the user turns automatic checks off, and when the user selects Check now. GitHub receives the network address and a generic launcher User-Agent; no RoleBand postings, settings, credentials or personal data are sent. A release is offered only when its metadata verifies with one of the installed app's two release keys, the current one or its spare; a check installs nothing. Release notes show as text, and opening a release page in the browser is a separate explicit action. | Launcher preferences; `launcher/macos/Sources/LauncherCore/Updates.swift` |
| A Mac app's recovery catalog check: the release listing at `api.github.com/repos/roleband/roleband-data/releases`, then one signed manifest and its bounded recovery catalog asset | At most daily under the automatic update preference. Only the known release hosts receive the network address. No postings, settings, credentials or other local data are sent. A verified catalog can select bounded listing recipes through the existing collection policies. | `backend/tracker/workflows/recovery_catalog.py` |
| A Windows app's update check: the twenty most recent releases at `api.github.com/repos/roleband/roleband/releases?per_page=20`, then the checksum, metadata and signature of the newest published stable release among them that carries Windows files, and the offered release's 64-byte important mark when the listing names one, from `github.com` and `release-assets.githubusercontent.com` | Once a day unless the user turns automatic checks off, and when the user selects Check for updates. Requests carry the User-Agent `RoleBand-Launcher` and no credentials, cookies, postings, settings or personal data; only HTTPS release URLs on those two hosts are followed. A release is offered only when its metadata verifies with the build's release key; a check installs nothing. | Windows Settings; `backend/tracker/platform/windows_updates.py` |
| A Windows app update's package | Only after the user chooses to update, from the same two hosts: first the running version's own release package, kept as the way back, then the offered one. An interrupted download resumes with a `Range` header from where it stopped. Each package's signed size and SHA256 must match before it is kept or installed. | `backend/tracker/platform/windows_packages.py` |
| Windows Setup's download: the metadata and package of the release Setup was built for, from `github.com/roleband/roleband/releases/download/v<version>/` and `release-assets.githubusercontent.com` | When the person chooses Install, first the release's metadata, before the administrator prompt, so a PC without a connection hears so before anyone is asked; then the package, only after an administrator approves. Try again repeats them. GitHub receives the network address; requests carry the User-Agent `RoleBand-Setup`, no cookies and nothing else; only HTTPS on those two hosts is followed. The package is installed only when its size, SHA-256 and manifest are that release's and Windows verifies its signature by the certificate Setup carries. | `launcher/windows/RoleBand.EngineHost/FirstInstall.cs` |
| A Mac app update's disk image | Only after the user selects Update, from the same two hosts. Requests carry no credentials or cookies, and only HTTPS URLs for the selected release are accepted. The image's signed size and SHA256 must match before it is installed, under the update rule above. | `launcher/macos/Sources/LauncherCore/UpdateDownload.swift` |
| Pages the Mac app opens in your browser from its About tab: the project at `github.com/roleband/roleband` and its issue form picker at `github.com/roleband/roleband/issues/new/choose` | Only when the user selects Star on GitHub or Share feedback. The default browser loads the page as it would any link; the app sends nothing itself and adds nothing to the address. | `launcher/macos/Sources/RoleBandLauncher/GitHubMark.swift` (`ProjectLinks`) |

Anything not in this table is a defect: please report it as above.
