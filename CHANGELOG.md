# Changelog

Notable changes to RoleBand, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

- **Connecting an assistant works on every Mac.** On a Mac whose terminal did not already
  look in the folder the `roleband` command lives in, the command to connect Claude Code
  or Codex answered "command not found". The app now shows it in a form that runs in any
  terminal, and connecting adds that folder to your shell profile, so `roleband` is enough
  from then on. It shows you the lines it added and keeps a backup of the file. Add
  `--no-shell-profile` to leave the file alone.

## [0.5.6]

RoleBand gives memory back when it is not using it, and scans write far less to your disk.

- **Much less memory held.** The model that matches postings to you now opens when it is
  needed and closes afterwards. A scan gives back up to about 3 GB once its new postings
  are read, and the app holds about half a gigabyte less between searches. On a Mac,
  reading long postings takes less too. The first search after a quiet spell can take
  about a second longer.
- **Scans write far less to your disk.** In a test over 5,500 companies, the first scan of
  the day wrote about a third of what it did before, and a second one less than a tenth.
  In the record of everything a company lists, a posting read again within 12 hours is no
  longer written when nothing changed. A role's search entry is rebuilt only when its text
  changes, and the database keeps a smaller log. In the app's panel, the counts of a
  running scan move in steps of about ten seconds.
- **The database stops swelling during a scan.** Space a scan frees can be used again while
  it runs. The update also removes an index nothing used, which frees some space. The rest
  is reused, not given back.

## [0.5.5]

What you tell your assistant is kept for the next CV, and what you sent is kept with
the posting it answered. Atlassian, NVIDIA and Shopify are read again.

- **Your assistant remembers what you told it.** What you say about yourself while you
  make one CV is ready for the next one, in any assistant you connect, with the day you
  said it. Settings › AI lists all of it: read it, correct it, pin what matters for
  every role, or delete it. Ask an assistant to forget something and no assistant sees
  it again; only you delete it for good.
- **Assistants can find what you wrote.** An assistant you connect can now search your
  notes on roles, your comments, your interview notes, your reasons for dismissing a
  role and your Top picks brief. These may name other people. It can only while you
  share both Progress and notes and your profile, in Settings › AI.
- **Your assistant no longer asks for a CV you already gave it.** When it makes a
  first CV for a role, it can read back the CV you stored for Top picks. This works
  only while you share your profile with assistants, in Settings › AI.
- **An application keeps the posting as it read then.** Employers edit postings and
  take them down. When you record a CV or letter as sent, RoleBand now keeps the
  posting with it. Open what you sent and press Posting. Your assistant can read it
  too, to prepare you for an interview. Applications recorded before this update have
  no copy.
- **Backups include your CVs, letters and background documents.** They held only the
  database before, so a lost file could not be brought back. Each backup now copies the
  files beside it and checks that every one is whole. A file you discard or replace keeps
  its copy in the backups folder.
- **Remote, hybrid or on-site is read from the posting itself.** Many careers sites
  leave that field empty, and some contradict the posting. What the posting says now
  comes first, so far more roles have an answer. One that contradicts itself reads
  Unclear, which the Radar can filter by. English postings only.
- **Atlassian's roles are read again.** Its old list of jobs went empty, so every scan
  failed. RoleBand now reads its careers page, with each role's full text and pay. A
  role opens on Atlassian's own page.
- **NVIDIA's roles are read again.** Its Workday board refuses automated reading, so
  most scans failed. RoleBand now reads the careers site NVIDIA links to, which lists
  the same roles. Roles you saved stay as they are, and a role opens on that site.
- **Shopify's roles are read again.** Its careers page was rebuilt, so every scan
  failed. RoleBand now reads the new page, with each role's full text and date.
- **Workday scans wait when a careers site limits requests.** RoleBand pauses
  scans and posting reads to that site. Other sites continue updating, and
  jobs already on your Board stay available.
- **Levels from pay carry into the new year.** A posting whose title names no level can
  take one from its pay range. That stopped working for postings dated 2027, because
  every range was measured in 2026. A measured range now stands until it is measured
  again. Ranges that place a level are refreshed too, for over 100 more companies.
- **Pay figures hold steadier.** The first posting of a new year no longer replaces a
  whole year of earlier ones. Where a posting gives a range for each of several
  levels, a figure takes only the range of its own level. A range that already
  includes a bonus or commission is total pay, and "base pay ranges" are read as base.
- **After the update.** With a long list of jobs, the first scan can take about fifteen
  minutes longer: once, it reads every stored posting for where the job is done, files
  them again and re-estimates pay. A few roles can join your list or leave it.

## [0.5.4]

A CV made for one role, with your assistant, and shown against what the posting
asks for. Titles and pay are read more closely.

- **A CV for one role.** Tailor your CV, at the end of a posting, offers a request
  to open in Claude Code or Codex, or to copy. Taking it there starts the CV: a
  role you have not saved, or still in Considering, moves to Researching. Your
  assistant puts its draft on the role. Read it there and press Use this CV, or
  ask for changes. A draft is never recorded as sent until you choose it, and it
  waits beside any CV you chose before.
- **See how a CV fits the role.** A CV your assistant made has a tab of its own on
  the role. It shows a score beside what your usual CV scored, the questions only
  you can answer, and what the posting asks for: strong, thin or missing. Press
  one to see its lines marked on the CV's pages. RoleBand checks that every quote
  is really in the posting and in the CV, and tells you when it could not read the
  CV to check. Your assistant finds its notes again in
  a new conversation, so you can stop and go on another day.
- **On-target pay is no longer shown as base salary.** Many sales postings put base
  plus commission in the job board's salary field. RoleBand now reads the
  employer's label there and shows such a range as total pay. A posting
  corrects itself the next time its company is scanned.
- **Stated pay is read right in more spellings.** A 401(k) written straight after an
  hourly rate no longer hides the rate, and a yearly salary "with monthly pay" stays
  yearly. Amounts written "60 000" or "60.000" are told apart from an on-target
  figure beside them, as "60,000" already was, and so is a range called "the 2026
  OTE range".
- **Scans no longer stall on similar jobs.** With a long list of jobs, a scan could
  spend hours updating which ones are similar, and started again if it was cut
  off. The update now takes minutes, saves as it goes and shows its progress in
  the log.
- **Fewer roles missed when a careers page answers in part.** A scan now looks for
  the rest another way, where it knows one. On a Mac, the app looks on GitHub at
  most once a day for a signed list of such ways. It sends nothing about you, and
  it does not look if you turned automatic update checks off.
- **Scans finish sooner when little has changed.** Every scan compared all your
  postings again to find the ones that are the same role in several places. It now
  looks only at the companies where something changed.
- **A title is read for the job it names.** The job now decides where a role is
  filed, ahead of the team or product beside it: a Director of Product Marketing
  is in marketing, a recruiter for a machine learning team is in recruiting, and
  an engineer who designs hardware is in hardware. Roles you already have are
  filed again after the update, so a Board can gain or lose a few. Pay figures
  follow: a product marketing range no longer sets a company's product pay, and
  plant and site engineers no longer count towards software pay. A level that
  rested only on another job's pay shows no figure from our data. A title such as
  "VP, Data Science" now counts as management. Search reads your words the same
  way.
- **Base pay follows the company's own ranges.** Where a company posts a pay range
  for a level, the figure for that level now comes from the range, unless at least
  five government filings from the latest year say otherwise. One person's offer
  no longer stands for a whole level. Where three postings or more, no older than
  the filings, state a range that the filed figure lies outside, the range decides
  however many filings there are. A manager's filing no longer counts as entry-level
  pay.
- **More companies come with facts and pay.** Over 5,000 more companies now show
  basic facts where the company states them: its website, headquarters, founding
  year or headcount. Pay figures now draw on the posted ranges of over 1,400 more
  companies.
- **SpaceXAI is now SpaceX.** SpaceXAI's own careers page is gone, and its roles are
  on SpaceX's. If you followed SpaceXAI, you now follow SpaceX and see all of its
  roles that fit your search. The postings and applications you have at SpaceXAI
  stay. If you had unfollowed or hidden SpaceX, nothing changes.
- **Fewer notices about scans.** A careers page that is down, refuses to be read or
  loads only in part no longer sends you a notice. Settings › Companies says so
  beside the company. You still get a notice when a careers page is gone from its
  address, or when no scan has reached it for days.
- **No more notifications about data being out of date.** RoleBand still queues the
  scan that refreshes it, without telling you each time. If part of your radar
  has not updated for days because something keeps failing, one notice in the app
  says so, and goes away once it works again.
- **"Reposted" now means the role was listed again.** When a posting you saved
  closed, a second posting that had been there beside it all along could be
  announced as a repost. You are now told the role is still listed, and the
  notification opens the posting in the place you saved before one in another
  city.
- **Smaller things.** In Safari, saving a role from far down its posting keeps
  your place. On Windows, a company or levels page that opens in a new tab loads
  again, instead of saying "Couldn't reconnect". So does any page you open in a new
  tab yourself, with Ctrl or Shift held or with the middle mouse button. Undo after
  a move takes back all of it, with the CV and cover letter it marked as sent. The
  first notes you write on a saved role stay when you switch tabs. The Pipeline's
  day words follow midnight while it stays open. The browser tab shows the light
  in colour.
- **After the update.** The first scan takes up to ten minutes longer: once, it
  files every stored posting again and re-estimates pay for every role. A few
  roles can join your list or leave it.

## [0.5.3]

The light with the lantern comes to Windows, and in the dashboard it shows the
work as it happens.

- **The Mac menu bar.** The light is now one solid shape, as tall as the bar
  allows and without its lantern, so you can find it among the other icons. Short
  rays show a scan, a Z shows that scans are paused or waiting, and an exclamation
  mark shows that something needs you. An offered update shows an arrow beside it.
- **On Windows.** Start, the taskbar and the title bars show the light. By the
  clock it is the same solid shape as in the Mac menu bar, with the same signs:
  rays, a Z or an exclamation mark. A cross shows that scanning has stopped, and
  an arrow that the light is calm and an update is offered.
- **In the top bar.** Now and then the light leaves its corner, walks and plays
  in the free part of the top bar, and goes home. News of a scan comes first.
  Right-click it to have it stand still or go back to being the icon; Settings
  › Preferences has the same choice. With reduced motion on, it stays an icon.
- **Empty pages and the first scan.** The light stands on every empty page and
  lifts its lantern when you point at the way out. During the first scan it
  walks on as more companies are read, and sleeps while the scan is held.
- **Setup with your assistant.** On the first setup and Top picks screens, the
  light moves through the field of dots as your answers land and roles are
  read. When a role becomes a top pick, a sealed letter flies to the card.
- **Large employers on Workday.** Workday shows at most 2,000 results for a
  search. When a place has more, the scan now looks further through the site's
  own filters, so more of those roles reach you.
- **Smaller things.** Top picks counts its queue quickly on a long list of
  roles. A page opened by its link no longer loads twice now and then, which
  could lose your place in it. A new role reaches the daily digest even when the
  scan that found it was stopped or cut short, or a change to your search let it
  in. On a role's page, the message with Undo lines up with Apply instead of the
  window's edge.
- **After the update.** The first scan takes a few minutes longer: once, it
  files every stored posting again and re-estimates pay for every role. A few
  roles that should already have been on your list may appear.

## [0.5.2]

A small light with a lantern is the new icon, and on the Mac it shows what the
app is doing.

- **The Mac menu bar.** The icon's shape says the state: calm when ready,
  lantern lit while the app starts, scans or updates, asleep while scans are
  paused or waiting, and an exclamation mark beside it when something needs
  you. A change plays once, then the icon rests. An offered update keeps its
  download arrow.
- **The Mac panel and setup.** The top of the menu bar panel shows the same
  state in colour. During setup the light sleeps, looks about as the parts
  arrive, and is glad once when everything is there. With Reduce Motion on, it
  stays still.
- **In the browser.** The menu and the narrow top bar show the light in its own
  colours on light and dark pages. The browser tab has it in one ink, and an
  app installed from the browser or on a home screen has it on night blue.
- **On Windows** the app keeps its present icon for now; the pages it opens in
  the browser show the new one.

## [0.5.1]

The Pipeline says whose move it is, postings read the way the employer wrote
them, and pay compares across currencies.

- **Whose move it is.** Gone quiet now means the company's silence: in Applied
  or Interviewing, counted from your last contact, so raising a priority no
  longer hides a silent application and a booked interview is never silence.
  A role you left in Researching or at Offer reads as Stalled instead. A card
  on the Board ends in one row of signals: the interview, the next step, the
  posting's state and the priority.
- **Postings read as written.** Headings, lists and paragraphs are drawn as the
  employer set them, whichever site the posting came from.
- **Pay.** Base from and Base up to compare pay as US dollars a year, at rough
  rates, so pay by the hour or in most other currencies is no longer dropped
  without a word. A limit says how many roles have no base it can compare, and
  can keep them. Stated pay is exact to the cent and is read the way each
  country writes it.
- **A role that moves or comes back.** A tracked role whose company changed
  careers pages reads as moved, with a link to the new posting. A role
  recognised as listed again continues its history, and when that is known as
  the old posting closes, the notice says reposted instead of closed. A tracked
  Google role is checked on its own page, once you have agreed to read Google.
- **Notifications on the Mac.** The app shows them under its own name, and a
  click opens the role they are about. macOS asks for permission once; the
  switch is in the menu bar panel's Settings.
- **Your words wait for you.** A comment, a next step or an offer's notes stay
  while you move around the app, until you save or cancel them; closing or
  reloading the browser tab still drops them. Two changes made to the Board at
  the same moment are both kept.
- **Scans.** A notice about a scan names the companies it could not read and
  says why in plain words. A problem at one company no longer stops the rest,
  and a page that cannot be read never closes a live role.
- **Smaller things.** This week draws only the sections with something in them;
  links beside unfinished work open a new tab; closing a picker or a dialog
  gives the keyboard back to what opened it; the browser tab's icon shows on a
  light tab strip; an install with no roles yet can update.

## [0.5.0]

Pipeline follows an application from the first send to the offer, and your
assistant can work in it with you.

- **Offers.** An application at Offer or Accepted holds its offer: base,
  bonus, equity, sign-on, start date and the day to decide by, with your
  negotiation notes beside the figures. Each offer is read against the pay the
  posting states and the pay estimated for the role, an OTE band reads as base
  and bonus, and a second offer can sit beside it. Your assistant can read an
  offer and draft its notes. An offer you kept on the Stock tab moves to the
  application it was started from: the only one at that company and title, or,
  among several, the one at Offer or Accepted. When none fits, it stays on the
  Stock tab.
- **Interviews.** A role's rounds are a sequence, each with its own
  preparation, and a round can wait for its date. The next round leads, later
  ones are a line, and rounds that are over fold away. When your assistant
  reads a recruiter's mail it can propose a new round or a new date, and you
  accept or dismiss it on the role's page.
- **CV and cover letter.** A role keeps a cover letter beside its CV, and every
  send keeps the exact CV and letter that went. Document history lists each
  send, newest first, and your assistant can read what a role sent.
- **Moving through Pipeline.** Quick capture adds a next step, a comment or a
  saved role from the command palette or a card's menu. This week says what
  moved, what is waiting and what is due, and its counts filter the board.
  Stage opens its menu in place on a role's page, Remove from pipeline works at
  every stage with Undo, and Insights gains a Pipeline tab: how far your
  applications got and how long each stage took.
- **Your assistant.** Each connected app calls with a credential of its own,
  so Activity names the app behind every change and Revoke access stops one app
  alone. Your assistant can tune the Board's filters for you, and the
  `roleband` command comes with a guide.
- **Radar and Top picks.** A filter change keeps the list and glides into the
  new one, a role you hide is hidden rather than "not for me", More filters
  rests closed, and Location chooses from one list with every match in reach.
  Top picks collects its own postings, and where its checks look changes from
  Settings > AI.
- **Pay.** Designers and recruiters read their own family's figure, and posted
  ranges cover the companies in the directory too.
- **Smaller things.** When a careers site holds scans back, Schedule says so
  once per site; the Mac menu bar panel closes on a click elsewhere; histories
  read in runs of one day; a draft you are typing survives a click outside.

## [0.4.1]

The Pipeline board shows the roles you are considering, and two fixes to
0.4.0.

- **The board shows Considering.** The roles you are considering have their
  own column on the Pipeline board, so you can drag one onward from the
  start. This holds if you had changed the board's columns before; Columns
  still hides it if you prefer.
- **Setting up with your assistant is quicker.** It moves to the next question
  without looking up what you just said, and no longer reads your answers back
  to you: they come back once, in the radar it shows before you approve. Name
  companies as you would say them; a name that could be several is asked about.
- **No stuck "Scanning" box on the desktop.** On a Mac with a crowded menu bar,
  a box saying a scan was running could stay on the desktop, where it could not
  be moved or closed. Neither the Mac nor the Windows icon draws that box now;
  the icon's badge and its panel still show what the app is doing.

## [0.4.0]

First setup is a conversation with your own assistant, and the app follows it
on screen.

- **Set up with your assistant.** Tell Claude Code or Codex what you do and
  what your next job should be, in your own words. It asks only what is still
  open, saves each answer as it goes, and starts your radar once you approve.
  The app fills in each answer as it lands, top picks is offered with what it
  brings you, and Finish setting up carries on a conversation left part way.
  Setting up by hand works as before.
- **A closed role says so.** A role you track is checked with the site it was
  posted on, from Apple, Microsoft and Amazon to Lever, Jibe and the Eightfold
  boards, while its company still lists there; a company that moved to another
  site is read there instead. At every stage of your pipeline, the role's page
  says it has closed and when that was noticed.
- **Windows.** Your assistant reaches the app through the `roleband` command,
  the app keeps one browser address across updates, and the port can move from
  Settings while the app runs.
- **Top picks** weighs the rules you checked when a posting leaves them open,
  and following a company says when its reading really starts.
- **Fixes.** A tab the app reopens loads again, and one it can no longer reach
  says to reopen it; a read that began during a save no longer paints over what
  you saved.

## [0.3.2]

Top picks: the few open roles worth your attention, chosen against what you
asked for by your own assistant.

- **Top picks.** Tell your assistant what you are after and it reads your radar
  for you, handing back the few roles worth opening. The screen lists them with
  what each one was picked for, Passed over says what was not picked and why,
  and Not for me asks your reason and keeps it. A daily capacity bounds how
  much is read, and a budget you set as a rate bounds what the reading costs.
  A pick that arrives while you are away rings once, and opens its posting.
- **A side bar you fill and order.** The new Features page holds every screen
  the app can show, with a switch each and an order you set. A new install
  starts on the daily work, with Insights and Companies waiting there.
- **Tailor your CV.** A step of its own under Pipeline, with the CV each role
  keeps and every change to it in Activity.
- **A role listed again keeps its history.** A posting that moves to another
  board, comes back after a pause, or appears on a new board under the same
  words is recognised as the role you were already watching, and a company that
  moved its careers page is followed there without asking. Lever and
  SmartRecruiters are searched by the company's name.
- **Your assistant follows companies for you.** `roleband companies` finds a
  company, follows it, and stops following it, and relays what you agreed to
  word for word.
- **The Bay Area** is named the way people who live there name it.
- **Pipeline motion.** A card you move travels to where it lands, a ticked step
  folds away and the steps under it close up, and done steps and runs of
  updates fold open and closed.
- **Smaller things.** Page numbers in place of Previous and Next; a link that
  sends you somewhere lands on the control it meant; a chosen Radar page opens
  at its first row; short labels in Compare show their full words; a selection
  dragged out of a note reaches the text's nearest edge; Activity reads one
  line per month.
- **Fixes.** Pipeline notes survive an autosave that failed, a reminder that
  was ticked twice stays gone, a failed list refresh says so and offers Try
  again, and Settings › AI gives each assistant app its own access under what
  all apps get.

## [0.3.1]

The Pipeline is rebuilt around the roles you pursue, with notes and next steps
kept for you.

- **A new Pipeline.** Its views live in the rail, and each role opens a
  Workspace with rich notes and a list of next steps, each with an optional due
  date. A role's next action becomes its first step, and its reminder moves
  with it. What you write or arrange is kept in your database, not in one
  browser.
- **Due reminders arrive.** A reminder could be missed when it was scheduled
  while the feed was being read; it now arrives once it is due.
- **A calmer light theme.** A softer blue, chosen names in ink, and a rail that
  reads sharp.
- **Your assistant works through duplicate postings.** `roleband duplicates
  queue` lists the pairs worth a verdict and `roleband duplicates decide`
  records them, each with a reason. Your own verdict always stands, and
  Activity shows what the assistant decided.
- **Settings › AI says what is true.** Each assistant app's tile shows whether
  it is connected and when it last called, Allow AI providers is the one
  switch for outside models, and choices you made in Customize are kept.
- **A posting that opened with no text reads it from the employer's site**, for
  Lever and Greenhouse.
- **A company whose site failed is read again the same day**, at widening gaps,
  instead of waiting for the next full scan.
- **The Mac app.** A power cut during an update no longer stops the app from
  opening, and VoiceOver reads its controls, setup steps and errors.

## [0.3.0]

Your assistant works from your radar through one command, and you see
everything it did.

- **Assistant apps connect through the `roleband` command.** One switch in
  Settings › AI lets apps such as Claude Code and Codex reach your radar, and
  Customize holds back any kind of data or change. Run the command the card
  shows, once, in a terminal; on a Mac it finds the app's engine by itself. An
  assistant can then search postings, read pay, Insights, companies, your saved
  roles and notes, your offer and what changed since it last asked, and save
  roles and notes for you.
- **See what your assistant did.** Activity, under Settings › AI, lists every
  read, change and refusal, newest first.
- **The MCP server is gone.** An assistant set up for it stops reaching your
  radar at this update. Remove the `roleband` server from that app's MCP
  settings, then run `roleband connect claude-code --apply` or
  `roleband connect codex --apply`. A chat app that cannot run commands can no
  longer connect.
- **Your offer is shared like the rest.** Once the switch is on, assistants read
  your offer too, and Customize keeps it back. The offer screen says where
  entered figures go before you enter any.
- **Updates open a window.** On Mac and Windows a new version opens its own
  window instead of a notification, and the menu-bar or tray icon is marked
  while one waits. Checks run once a day unless you turn them off, and an
  important release's window comes back a day after Later.
- **The pay card leads with the employer's figure.** Every amount reads in the
  period it can really be, so a rate reads as a yearly base, and lines that say
  nothing new are gone. Pay bands come from a newer measurement and keep the
  ranges they can no longer measure.
- **An application's whole history.** The Pipeline reads every entry, month by
  month, with a jump to any moment.
- **The Mac app.** Opening it again brings its window forward with its content,
  and the About tab links to the project: star it on GitHub, or report a problem
  and suggest an idea.

## [0.2.1]

Pay opens on what employers post, a newer database runs underneath, and the
posting reads as one page.

- **Pay opens on posted base salary.** The Pay tab leads with the typical posted
  base salary for one level in one country, then lists every company hiring at
  that level with its posted range first. More postings show the pay they state:
  a range with a repeated currency code, a zone number or a period in words, an
  unmarked US or Canadian range (read as base), and a single stated figure. A
  stated base shows even when the posting names no level. Estimated stock follows
  each level's share and each company's stated rule, so early-career roles no
  longer read more stock than senior ones.
- **The posting reads as one page.** A wider window gives it more room, and the
  pay card says what it knows. How a company builds an offer is on its company
  profile, which says who stated each fact.
- **A newer database.** The built-in database moves to Postgres 16.15 and
  pgvector 0.8.7, with their fixes. Your data stays where it is, and the update
  keeps a backup it returns to if anything fails.
- **Insights stays quick as your history grows.** Overview, Pace and Hiring read
  only the postings their period can reach.
- **Places read right.** "Remote in Germany" and "Berlin or Remote" no longer
  read as US states, and NYC, SF, EU and DE resolve. A company searched one place
  at a time no longer closes postings in a place you stopped tracking.
- **Companies waiting for consent are one question.** Settings asks once for all
  of them, with a step to pick which to unfollow.
- **The Mac app finds its way past a busy port.** It names the program using its
  port and offers a free one. When another program holds its database, it starts
  by itself once that program lets go. The tray's scan card fits its words in
  every language.
- **Windows behaves like a Windows app.** Engine alerts arrive as Windows
  notifications, the app quits when Windows asks, open tabs keep working through
  an engine restart, and the tray icon, sign-out and Setup end cleanly.
- **Safer by default.** The engine answers only this computer.

## [0.2.0]

Windows joins the Mac, Insights counts every role once, and the top bar follows
the wider market's first scan.

- **Now on Windows 11.** Download `RoleBand-Setup-0.2.0.exe` from this release.
  Setup asks an administrator once to trust the app's own certificate, then
  installs the app for you; updates after that install through the app. Smart
  App Control blocks it while it is on.
- **Insights counts every role once.** A role listed in several places counts
  once on every tab, in skills and in the daily history, and opened and came
  down count the same roles. The period switch offers only periods the
  history covers, so a week of scans no longer says "last 30 days". Overview's
  tile for a period's openings reads Opened; New stays the last two days. Pay
  over time is hidden until there is enough history to compare.
- **The top bar follows the wider market's first scan.** While the first pass
  over the directory runs, the scan badge reads "Wider market" and how far it
  has come, with the counts in its tooltip. Companies waiting for a full scan
  are the amber dot.
- **The posting's side column reads as one ledger.** Every row is a label and
  plain words on one line. The Pipeline section shows Stage, In this stage,
  Interview, Next step and Due, and a step past its date reads as overdue.
- **Follow dialogs say less.** The consent is said once, and Keep scanning is a
  plain switch row.
- **Safer by default.** A saved model key is sent only to the server it was
  saved for. Every dashboard file carries the app's content policy, and the API
  documentation pages are gone. The bundled Python moves to 3.12.16, with its
  security fixes.

## [0.1.3]

Your offer on the Stock tab, Workday companies scanned in one press, a
plainer Insights, and clearer words everywhere.

- **Your offer, year by year.** On the Stock tab, enter a job offer one
  question at a time and see what each of its four years pays, at today's
  price and after a move. A question the company already answers is skipped.
  The offer stays on this computer.
- **The Stock tab reads each role the way its page does.** Base is the posted
  range where a posting states one, bonus follows the posting or the company's
  own rule, and stock is a measured grant or a marked estimate. Public and
  private companies, and companies where each person picks their own cash and
  stock mix, sit in separate tables, with one search under the chart.
- **Insights keeps only what answers a question.** Trends, the Cluster map and
  Overlap are gone, with the longest-open, reposted and updated lists and the
  tiles that repeated a figure shown elsewhere. A company on Hiring opens its
  roles on the Board.
- **Following a Workday company scans it.** The follow dialog asks whether to
  keep scanning it on the schedule, and one press follows and scans.
- **A posting shows where your application stands**, in a Pipeline section with
  its stage, the days in that stage, a booked interview and the next step. On
  the board, the star becomes the stage button.
- **Picking a time** on the schedule opens a list of half hours, each saying
  when the scan starts.
- **A retirement benefit reads as the plan the employer names**: a 401(k), an
  RRSP, or a retirement plan.
- **A full scan reads every company to the end of its list**, however large.
- **Clearer words on every screen**, in English, Spanish and Chinese: one
  vocabulary throughout, errors that end with a next step, and health
  notifications that say what happened and what happens next.

## [0.1.2]

A pipeline for the roles you pursue, and fixes.

- **Roles you pursue get a Pipeline.** Saved becomes Pipeline, with three
  views: Considering lists the roles you starred but have not started, the
  Board shows every role you pursue in the column of its stage, and Up next
  shows what is due, by day. Each application has its own page with its stage,
  a next step, notes, comments and interview rounds. An application can now end
  as accepted, declined or role closed, and the Pipeline keeps its own
  comparison, apart from the Radar's.
- **A level we cannot place gets no pay estimate.** When a posting's title names
  no level on the company's ladder, its pay shows the range the posting states,
  marked "level not mapped" or "level not stated", and no estimate for a
  guessed level. Every role is estimated again once, after the update.
- **First-run setup is easier to go back through.** Back from its first step
  asks the sharing question again, on the answer you gave. Adjust on the
  Summary brings Continue back to the Summary. The minimum base field reads the
  amount back as you type it. Setup is drawn larger on a large window, and the
  World step's lists drop their pick count.
- **Fields are clearer.** A focused field shows one ring on its own edge, and
  any field holding a value it cannot take shows a red edge.
- **Pay splits explain themselves to a keyboard and a tap**, on a role's pay
  card and in the Insights stock table. The split bar's estimate stripes are
  quieter in both themes, and the bar still shows in high-contrast modes.
- **The Fit ranking chart** keeps roles that score below zero inside its frame.
- Updated dependencies, including the Mac app's built-in runtime.

## [0.1.1]

Fixes and polish.

- **Tune the radar asks about sharing first**, even when pressed before the
  sharing state has loaded. If that state cannot be read, setup opens.
- **Your own model's switch** looks like the other off switches. Turning it on
  opens its setup, and it stays off until a connection is saved.
- **Counts are grouped the same way**: every figure in the Followed companies
  and Companies toolbars uses your region's number format.
- **The listing history panel stays on screen** on a phone, even after its
  events load.
- **An empty price chart's key** link and button respond to clicks.
- **Focus stays where you are typing** when a setup step appears, and closing a
  cover returns focus to its row in Safari as well.
- **Messages point to the right place**: three of them now name Decided and
  Settings › AI.
- **Pay text is read in time proportional to its length**, so a page full of
  spaces can no longer stall a scan, and only a SmartRecruiters address counts as
  a SmartRecruiters board.
- **Pay figures are computed faster.**
- Updated dependencies, including the Mac app's built-in runtime.

## [0.1.0]

First public release.

- **Follow companies, see every open role that fits you.** RoleBand reads each
  employer's own careers page, on a schedule or when you start a scan, and
  lists the open roles on the Radar, ranked by the level, craft, places and
  minimum base you set in Profile.
- **Every posting is read the same way**: its level on the company's own
  ladder, role family, places and workplace, and any pay it states, kept with
  the sentence it came from.
- **Pay for every role.** An estimate of base, equity and total pay per posting,
  and a company profile with its level ladder, pay by level and benefits, all
  from datasets that ship with RoleBand.
- **A posting's whole life.** When it appeared, how long it has stayed open,
  reposts and closures. A posting is closed only when a complete read of its
  board no longer lists it.
- **Runs on your computer.** No account and no RoleBand server. On macOS it can
  run in the background, and it picks up an update after a `git pull`.
- **Languages:** English, Spanish and Simplified Chinese.
- **Plugins are a preview.** None ships in this release, and Settings shows them
  as coming soon. The plugin SDK (1.0.0) and template are there for authors; their
  interface may still change.
