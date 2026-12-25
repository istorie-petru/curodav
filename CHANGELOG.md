# Changelog

All notable changes to this project are documented here, one entry per
tagged release. Format loosely follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [5.9.1]

Every app in its place: each app sits in the sidebar with its own colour, Plack splits into Books, Asiart, Video and Games, Feeds moves into Pineart, Teaching joins Academic, and every table of data has one look. There is no new Android release with this one.

Updating from 5.9.0:

- Back up the database first. Three migrations run once on the first start and only add: 190 gives the apps beside the hub a links registry and a changes feed, 191 lets an Academic course you teach keep each lesson's plans, worksheet and note (and a syllabus topic its hours), 192 keeps Pineart on, now a module of its own that holds Feeds.
- Teaching joins Academic: try `sudo curodav-ctl academic merge --dry-run` first, then run it without `--dry-run`. It copies the database aside first, moves each school year to a period and each class to a course you teach, and leaves Teaching's records where they are. Afterwards /teaching and its class pages open Academic.
- `sudo curodav-ctl update` sets up the curodav-watchdog timer, which restarts Curodav when it stops answering or one of its background jobs stops. `curodav-ctl system status` shows it, with automatic security updates, the clock and the disk.

New:

- Academic is one dashboard for the courses you study and the ones you teach. A course is one you study or one you teach (its sheet's role row). A course you teach has Course, Lessons and Year plan views: lessons month by month with their plans, worksheet and note, units with hours planned against the period's classes, and each dated exam shows the plans of the lessons before it.
- Attendance in Academic: a course you study has an Attendance view with every class held and quick marks, + adds a class on a date, and Soon warns of absence limits and asks about last week's unmarked classes until All checked.
- Plack splits into parts at /plack/books, /plack/asiart, /plack/video and /plack/games, each with its own sidebar, kinds, Home, tracker, filters and favicon. An entry, and a source's result, is a page of its own: the cover large on the left with Read or Play, the title, one line of tracking, the description and its details as text, and Related below (the same series, authors and keywords, then what the sources find).
- Pineart reads too: Articles (Unread, All, Saved; an article opens as a reading window; Your feeds follows, changes and stops feeds) and Bookmarks as a table, where several can be picked to add or remove a keyword or be deleted. Pineart's phone token reads and edits articles and links too; older tokens read pictures only until paired again.
- Curodav for GNOME connects with one code: Settings > Connections > Computers shows the code and lists each connected computer with Remove. The computer pairs only in person on the home network, with the code and the account password, and gets its own connection for tasks, calendar, contacts, music and folder sync. Folder sync stops a folder that a computer empties or rewrites and rings the bell; the Bin keeps 90 days.
- Apps beside the hub (Captures first) keep links to their items in the hub and tell the bell; the AI connector's plack_set_genres sets the genres of up to 500 Plack items in one call with one Undo.
- Background jobs are watched: /health?deep=1 says when one stopped, workers that die come back with a growing wait and the bell says so after three failures, and nightly care at 04:00 keeps the databases tidy.

Changed:

- Every app sits in the sidebar with its own colour square, and spaces look like apps; All apps and the pins are gone, and Settings > Appearance hides or orders each app. The web apps (Plack's parts, Sound, Pineart, Captures) are in the profile menu.
- One sidebar rule for every app: Sound, Plack, Pineart and Captures fold to the icon rail like the hub and remember it, all at one width, and every app opens its drawer from the header button on a phone. Their sidebars are shorter: Sound keeps Home, Songs, Albums, Artists and five playlists; Plack five collections; Captures five albums.
- One table look for every table of data (Settings, Explorer's list, Library care, Plack's table, Sound's songs, Pineart Bookmarks, Academic): no box, small grey heads that stay on screen, rows with round corners and a gap between them, one grey on hover and one green when picked.
- University is called Academic and a semester is a Period wherever it shows; a name you gave the app stays.
- Feeds lives in Pineart: its settings hold the feeds followed, OPML and new-feed defaults, and the hub's Feeds page, sidebar app, Explorer folder and Settings page are gone; their addresses open Pineart.
- Captures wears the frame of Sound and Plack (the avatar menu, Settings at the sidebar's foot, a phone bar of places), has one timeline with filters, a Shared page under Photos, calmer album covers and a clearer text hierarchy.
- Sound is calmer: no heading repeats the sidebar, one + in the bar, a plainer bulk bar with a select-all box, a dragged song stays where it is dropped, Liked songs has its own cover, and lyrics are laid out at the size of the sung line so nothing jumps.
- A sign-in that is used stays: a page load renews the browser's session for another 30 days once it has under 15 left, and Sign out everywhere still ends it. The AI connector's sign-in lasts 400 days.
- Teaching keeps no student list on a class; records made before stay in the database and the export.

Fixed:

- Background jobs no longer set up the database schema on every pass, which made a busy moment fail with "database is locked".
- The apps' changes feed drops rows older than 30 days.
- Icon-only pills are the same 24px square wherever they sit.

## [5.9.0]

One kit, one look: every page and web app is built from the same parts, the API is typed from end to end, time on the calendar is planned with time allocations, and the Library lives in Plack. There is no new Android release with this one.

Updating from 5.8.1:

- Back up the database first. Five migrations run once on the first start and cannot be undone: 183 lets phones paired with Mini read University (for its Academic card), 184 gives every song and video an id that never changes, 185 turns dated work sessions into Work time allocations (their tasks stay; undated sessions are dropped), 186 moves cited works to Notebook Sources (below), 189 gives every timed event that had no reminder a reminder at its start (it takes a copy of the database first). 187 and 188 only add: long lists remember their last few versions, so a phone can ask for what changed, and tasks keep their own reminders.
- Captures now runs as its own app beside the hub, with its own accounts. Try `sudo curodav-ctl apps split captures --dry-run` first, then run it without `--dry-run`; `--revert` puts it back.
- Install and update bring restic: backups keep only differences and are on by default. The app makes the backup password at its first backup; Settings > Backups shows it after your account's password and the bell reminds you weekly until you say you wrote it down (`curodav-ctl backup password` shows it too).
- If 5.8.0 left the Atlas environment, `sudo curodav-ctl atlas remove` drops it.
- Migration 186 (one-way) turns every cited work into a Notebook source and takes out of Plack the works that have no file and that you never tracked, rated, collected or read. The backup taken before it keeps them.

New:

- Time allocations on the calendar: Sleep, Leisure and Work by rule (Settings > Calendar > Time allocations), and Work, Leisure, Sleep or Transport made from a picked slot. Work and Leisure are a line on the day's edge with an optional aim and tasks; Sleep and Transport are soft cards. They never overlap each other and never nag. They replace work sessions.
- Calendar views are 4 weeks, Plan (three days, the arrows move one day) and Week; the one-day view is gone and its links open Plan. A picked slot opens New event beside the grid, with Type for time. The right panel has All day, Time and Habits tabs; Today (T) sits in the header bar.
- Captures is the first app with its own accounts: each account has its own phones, people and albums, albums can be shared between accounts, videos get playable copies, photos can be brought from Immich, and its local AI finds pictures by words and people by face.
- Backups that keep only differences (restic), on one disk or two; pictures are included when there is room.
- Backups are checked before they are kept and rehearsed weekly: a restore into a throw-away copy (Settings > Backups, Restore check, Rehearse now; `curodav-ctl backup rehearse`). Old backups, a failed rehearsal or a stale second disk show in the bell. Backups are kept in tiers (all of 2 days, daily for 2 weeks, weekly for 2 months, monthly for a year).
- Settings has Storage, Backups and Data as separate pages (old links lead there). Storage: a donut for the whole disk with one slice per app, cards for total, free and other volumes, and a row per part counted in the background. Backups lists the differences-only snapshots: each is compared with now like a database copy and brings back one note or one discipline, only the database, or everything: files and databases go back as they were, a snapshot of now is made first, files made since stay, syncing waits meanwhile, and sign-ins, API tokens and paired phones stay as they are (`curodav-ctl backup restore SNAPSHOT --live` on the server). Put into a folder restores one beside the live data. `curodav-ctl backup now` makes a copy and a snapshot on demand.
- Sound plays every song at the same loudness, measured by the server.
- Plack's Library care is calm and quick: sure matches are written at once with one Undo per run, unsure ones wait in Review, one at a time, in Plack and Sound.
- Plack's Library care works as Sound's: doubles merge into the one you keep (its reading status and dates, ratings, highlights, bookmarks, reading time, collections, Sources links and missing details move over; the others' files go to the Bin); Keep my own details on an entry makes every lookup and the whole-library run leave it alone; every value found can be typed over before Apply, in Plack and in Sound; an entry with thin details shows the first words of its book and offers the title read from them. A care run is safe to stop: what it wrote keeps its Undo and what it found waits in Review.
- A contact's view lists its accounts from the vault while the vault is open.
- Sources, a view of the Notebook page beside Notes and Entries, grouped by type: the works your notes cite, each with its handle and details, kept in one sources.bib in the Notes folder that Zotero, JabRef or LaTeX may read and edit. A source can point to the book you own in Plack, to read it from the note. Citing never adds anything to Plack. The API and the AI connector list, read and save sources.
- Plack's Library care chooses what counts as a double, as Sound's What counts as a copy does (the same title always; the same kind, a shared author and the same volume unless turned off), and the first pages of a book also suggest its author.
- Repeats and reminders through the API: tasks and events take a repeat rule and reminders, and an event's change or delete can cover this date, the following ones or all, as on the web (a University class or exam keeps its course sheet's dates).
- Long task groups show 100 tasks and Load more brings the rest of that group.
- The AI connector (MCP) does more: Today gives the day at a glance (events, tasks due, habits, time allocations, the next class and exam); time allocations are listed and set; Finance adds accounts, monthly limits and a year's Insights, and a transfer between currencies takes what arrives; Plack's books are read further (300,000 characters an hour per book), their details edited, their highlights and bookmarks read, notes written on them, and items put into collections; it tidies Plack like Library care does (what each item lacks, authors spelled two ways merged, details looked up online and accepted from Review, the whole-library run started, book folders named after their details, new book files added, proposals skipped, collections made and filled, each change with its Undo); note_guide teaches it every form a note holds (callouts, coloured quotes, timelines, citations of every kind, wikilinks, mentions); Sound makes playlists; backup status (read only) and server info. Plack's tools have Plack names (the old Library names still work in 5.9.x). A tool's own failure answers as a readable error and shows in Logs, and the connector tells its real version. Nothing is deleted through it.

Changed:

- The Library lives in Plack: it leaves the sidebar and All apps (a pinned Library pins Plack), /library and an entry's address open Plack, Explorer and Add open a library entry straight in Plack, and Plack's ⋯ has New note about it. Plack keeps files, reading and tracking; citation details and handles moved to Notebook Sources. Explorer's Books folder loses its Set details and Find details windows (Plack's Library care does that), and Settings > Plack's Find details is now Online sources.
- One header bar on every page and web app: the search names what it searches (a web app's only its own), Filters sit inside it, Up shows only where there is a real parent, and Settings > Appearance chooses between the accent bar and a calm one.
- Every window is one of a few kinds (View, New, Upload, Find, Action, Question, Reader) with the same widths and footers: rows on soft cards, one input per row, a row looks the same before and after a click, ⋯ beside Close with Delete last, Done alone at the bottom. Uploads always wait for the Upload button.
- One shared Add window for the Library, Plack and Sound: files first, then one entry per file.
- No bold in the interface.
- Faster: Notebook and Contacts lists come 200 rows at a time and load the rest as you scroll (3,000 notes went from 3.6 MB to 0.3 MB of page); search answers in about 70 ms instead of 550 on a big files tree; Sound's care lists open two to three times faster, and its Names and Lyrics checks a third faster; a backup's window compares every discipline in a few queries (a sixth of them when opened again), and a new scheduled backup is unpacked ahead so its first open is quick; University pages, its overview and search read each thing once (a semester's page in under half the queries, the overview in a third); album covers are made ahead after a scan and sent again only when they changed (25 at once: 542 ms each before, 81 after), and Explorer asks for scaled ones; Notebook and the phone file list read tags and spaces once a request; Sound, Plack, Pineart, Captures, Home and most pages no longer load the 500 KB icon set on their first visit.
- Songs, pictures and Plack items over the API take a `since=` cursor and answer with only what changed (a song list of 4,099 tracks: 2.2 MB the first time, 0.3 KB after). Web Pineart uses it.
- Time set aside on the calendar reads clearly in Week and Plan: its words in a deep shade of its kind's colour (light in a dark theme), its hours in the secondary text colour.
- Pictures picked from Pineart (in Plack and elsewhere) scroll in plain columns: nothing overlaps, each keeps its shape, one tap picks.
- Settings > Logs: Copy all, quiet text beside the heading, copies every kept line as text, debug lines and full tracebacks included, and every timing of the last 7 days.
- Enter presses Delete in a delete prompt, as it confirms any other; Esc cancels.
- Plack and Sound's Library care share one table and one picker for every view (no tabs); every row has ⋯ and a right-click menu.
- An event is told only at the reminders it lists: an empty list means no reminder. New events take the default reminder of Settings.
- Notebook: + makes a blank note at once in the space or tag shown and opens it in the note window with the cursor in its title; closed with nothing written, it goes away. The note window edits its title, space and tags at the top. From a template sits in the folder sidebar.
- A note's right sidebar looks like the Notebook's folder sidebar: no tab strip, one column, empty parts hidden, every row the same height. A new note made on the Notebook page opens in the note window there, and the Notes or Entries tab stays lit after Back.
- One look for every right sidebar: Notebook, note page, Documents, Explorer, Calendar, Plack, Sound, the reader and Captures.
- Menus open smoothly from their button and stay in the free space; a right click opens a menu only for the thing under the pointer.
- Settings: Apps lists every app's settings page in the sidebar's order, with its icon; Spaces and tags have their own group; the Library module is called Plack. Connections says what each paired phone app may read and edit.
- Search lists library entries under Plack and opens them there.
- The API is typed: every /api/v1 call has a named body and answer in the OpenAPI contract and the generated clients, and tasks, events and files refuse a change made from an older copy (409). Sound, Plack, Pineart and Captures use it, with short tokens and a media cookie of their own.
- Trust tests: one test file per promise Curodav makes (backups restore, the rehearsal catches a broken one, updates, sessions, two-step sign-in, no open addresses, no deletes, Syncthing paused around moves). The fixes they led to are under Fixed.

Removed:

- Published lists: nothing in Curodav is shared by a link that works without an account.
- Work sessions (now time allocations) and the calendar's one-day view.

Fixed:

- A restore keeps who is signed in, today's API tokens, connected apps and paired phones (so does `curodav-ctl revert`), never takes the name of a backup made the same minute, and refuses a damaged backup.
- The file tree no longer makes a linked folder's link again each time a backup lands in it (it went missing for a moment), and two passes never run at once.
- The phone file API finds a file renamed outside Curodav ten times faster, and refuses a save made from an older copy (If-Match).
- Without a token, /api/v1 no longer tells whether a song or video id exists.
- If one Syncthing folder cannot be paused before a move, the ones already paused are resumed.
- Finance > Insights fits the year: with income, the cards read against it (income against last year, spent %, left kept or over); with almost none, the months compare against an average month and the cards show spending a month, the biggest month, the main tag and how long the balance lasts. Shares stop at 999%+ and the cards fill the row.
- Sound shows the song's cover, artist and album in the desktop's media controls (GNOME, KDE), and so does the main app's player bar; a song without a cover shows Sound's icon.
- A tag pill opens its space filtered by that tag; on a task row too (it gave a 404), and a tag in no space is plain text.
- Plack's header bar on a phone in Library care is the usual bar with its search in the middle (it sat low).
- A reload with a window open no longer needs an extra Back to close it.

## [5.8.1]

Headings as written: a hotfix for parts copied from a note in Documents.

Fixed:

- Documents: a part copied from a note never offers the note's title as a heading. Normalise the headings, on by default, prints the text's highest heading as the top level (## and ### become # and ##); switched off, the headings stay as written.

## [5.8.0]

Safe backups, friendly documents: two-step sign-in, backups that are checked and kept for a year, Documents made friendlier, Finance and Teaching reworked, and notes stored as Markdown only.

Updating from 5.7.2:

- Back up the database and the Files folder first. Three migrations run once on the first start: 180 gives Finance accounts a colour, a closing date, a goal and a limit, and adds monthly limits per tag; 181 lets a contact be an organisation; 182 stores notes as Markdown only and drops the old block column. 182 cannot be undone: the database file is copied first, and a note whose Markdown cannot hold everything its blocks did keeps the blocks in `notebook_json_archive` (listed in the log).
- Atlas has left Curodav for its own project, Cphy. The maps it built stay as files in C: > Maps, and an old map figure in a note or document shows one line with a link to it. `sudo curodav-ctl atlas remove` drops the leftover Atlas environment and asks before deleting its data.
- `curodav-ctl` installs g++ and python3-dev, so packages without a ready-made build for the server's Python compile (this stopped the 5.7.1 update on Debian 13).

New:

- Two-step sign-in: an authenticator code after the password, turned on in Settings > Your Profile > Sign-in with a QR code and one code, with ten one-time backup codes. Turning it on or off never logs you out. `curodav-ctl login reset` turns it off. Phone apps, MCP and OPDS readers sign in as before.
- Backups are checked before they are kept and kept in tiers: everything from the last two days, then one a day for two weeks, one a week for two months, one a month for a year. A copy with nothing changed since the last one is not made again. When backups take too much room, the oldest go first and the bell says so.
- A weekly restore rehearsal into a throw-away copy (Settings > Data, Restore check; `curodav-ctl backup rehearse`), and `curodav-ctl backup disk` copies every backup and the picture files to a second disk.
- Settings > Data opens with Storage: a donut for the whole disk, a slice per app, and cards for total, free and other volumes, counted in the background.
- Syncthing holds still while files move: migrations that move files pause every Syncthing folder that holds them and resume it only when it kept its files; otherwise it stays paused with Resume syncing in Settings > Connections.
- Contacts can be organisations, with a logo, their people and what refers to them.
- Finance: Accounts and Insights tabs, transfers between currencies, Set balance, closing accounts, monthly limits per tag, net worth per currency, and a Decimals setting.
- Teaching: school years as blocks with programmes above classes, a year plan by month (unit, dates, hours), and lesson plans as plain notes. The question bank is put away until it returns as an app; its records stay.
- Documents: New shows the kinds as cards and a new document opens ready to type; Add a part offers the everyday parts first and the rest in All parts; Spacing, Between questions and worksheet tabs (Worksheet | Answer sheet); Screen versions and picture covers that pick their type colour from the photo; the web preview pages as the PDF prints; Print and Export show their progress in a corner toast; bibliography only where you add it.
- Books choose how notes are numbered (restart each chapter, or run through) and where endnotes go (end of each chapter, or one Notes chapter at the end).
- Plack: Library care for files (books without an entry, entries whose file is gone, folders named after their details, with Undo), its own Settings, covers from this computer or from Pineart, Find details online for one entry.
- Sound and Plack pictures can come from Pineart; one crop editor (zoom, ratios, rotate) for Curodav and Pineart.
- Pineart's picture window takes the picture's own shape, with Boards, Tags and More like this beside it, and its own address.

Changed:

- Pages behave as expected: an opened item or note has its own address, so Back closes it; a right click or long press opens a row's menu everywhere; an empty calendar day makes an event on double click or drag.
- Documents makes worksheets, articles, books, plans and slides. Letter, Form, Poster and CV are no longer offered for new documents; old ones still open and print.
- Settings rows on phones keep their text and control on one line.

Fixed:

- Old backups are no longer removed when the disk is full of other things and removing them would not give the room back.
- The Export window no longer misses a build step when a step and its result arrive together.

## [5.7.2]

Add any song: Sound's Add a song no longer refuses a song over a missing or unknown detail.

Fixed:

- Sound Add a song has no required fields. A file's own genres are kept even when they are not on the genre list (at most three), an empty title becomes the file name, and a track number like "3/12" is read as 3 instead of stopping the add.

## [5.7.1]

Manga folders and romaji: your notes and own files in one volume, manga folders as one entry, and Sound in Latin letters.

Updating from 5.7.0:

- Back up the database and the Files folder first. On the first start, Home moves into α (Collections/Notes on disk) once: its files and folders keep their paths inside α, a file whose name is already taken gets " (Home)", and every move is listed in System/alpha-move-<time>.json. Nothing is deleted. If Home is shared with Syncthing, that share is paused during the move and then points at α, so the phones see the same files.
- One migration, music 008, adds the tables for Sound's country, language and Latin readings. It cannot be undone.
- New Python packages for Sound's Latin letters (cutlet, fugashi, unidic-lite, koroman, pypinyin). `sudo curodav-ctl update` installs them; the Japanese dictionary alone is about 250 MB.

New:

- α, the first volume of the explorer: your notes and any file of your own, in folders of your own. Templates shows inside it. Volumes are named with Greek letters by default (Settings, Appearance, Volume names still offers C: and A:).
- A book, song, photo or film in α goes to its app with a right click, Add to Plack, Sound or Photos.
- Plack Add takes a manga folder as one entry: its chapter .cbz files are joined into one .cbz, details.json fills the title, authors, summary and genres, and cover.png is the cover. Volumes come from ComicInfo, file names or volume folders. Chapters added later join the same file. Loose chapter files that differ only by their number ("Ember Road - Chapter 1", "Chapter 2") also join as one manga.
- MangaDex places chapters that name no volume (exact title only; a source in Settings, Library, that can be switched off). The reader's contents list volumes, then chapters.
- Sound fills in country (the artist's own, from MusicBrainz) and language (from the release, the lyrics, the title's script, the album or the artist) by itself in the background, only into empty fields and never into the music files. What it cannot work out waits in Library care > Country and language.
- Sound shows Japanese, Korean, Chinese and Cyrillic titles, names and lyrics in Latin letters; search still finds the originals. On by default, with a switch in Sound's settings that also covers the phone; lyrics have their own switch.
- Sound Edit details for several songs can change their cover at once, with the same square crop as one song's cover; Undo puts every cover back.
- Sound Library care > Review lists songs that earlier MusicBrainz matches turned into other songs or albums, with Put back (one change, undoable).

Changed:

- The apps' own folders (Books, Music, Photos, Pictures, Videos...) are no longer listed in the explorer; they stay on disk where they are and open in Plack, Sound, Pineart and Photos. The setting that hid them is gone.
- A note's space follows its tags, and its file stays in the folder you put it in.

Fixed:

- A MusicBrainz match never turns a song into another one: a release with as many tracks as the folder no longer hands its leftover tracks to files with their own titles, an album with a song the release lacks waits for a choice, and a song is matched by itself only when the row keeps its own title, artist and album.
- Sound covers load fast in long lists: songs of an album share one scaled cover, and songs without a cover ask for none.
- Plack's collection icon picker follows dark themes and is never cut off by the window.

## [5.7.0]

Plack stands on its own: a reading and watching app with its own editing, Library care, Add and collections, like Sound.

Updating from 5.6.6:

- Three migrations, run once on the first start: 177 gives every library entry up to three broad genres read from its keywords, 178 makes the tables for Plack collections, 179 gives collections an icon. Back up the database first; they cannot be undone.

New:

- Plack collections, in the sidebar: hand-picked (drag an entry onto one, or ⋯ > Add to collection), or filled by rules (kind, genre, status, author, year) like Sound's smart playlists. Each has its own icon (searchable) and cover (with the crop editor).
- Plack Add (+ in the header) is built on dropping files, as Sound's: drop books, comics, films or episodes anywhere in Plack; each file is read first, then one step per file with Next, Skip and Done, and the sources' pick fills the details. Films and episodes go into Videos; episodes of one show share its page and entry. Films, series and anime can also be added without a file.
- Plack Library care: missing details, author spellings, duplicates, each change reviewed before it is written, one Undo per run.
- Plack Authors and Genres pages. Genres are broad (romance, not romcom): up to three per entry from one list, mapped from the sources and the keywords by whole words.
- Plack inspector: every detail edits in place, including the started and finished dates, the description and the genres. Its ⋯ menu has Remove reading progress (also out of Continue reading) and Delete, which puts the entry's files in the Bin, all or nothing.
- Plack View, sort and filter is its own header button, with list, table and grid.
- Plack search shows starter shelves before you type, searches every kind at once, and shows every filter as a pill; no filter is needed.
- Bell: notifications and processes are cards. A click opens a notification, brings a running process back to the corner, or removes a finished one. Long runs (library jobs, music scan, Sound care, PDF OCR, video repack) have Stop; a stopped run keeps what it did and ends as Stopped.
- Guess the song: songs can come from one playlist or Liked songs instead of the filters.

Changed:

- Plack's header stays at the top of the screen. Collections take the sidebar place Series had.
- Sound's header tabs look like the header views (Plack's Books, Comics, Shows).
- Library care > Tags > Genres: Change to and Merge into take up to three genres, so one genre off the list can become two on it.
- Toasts are at least 320px wide, so short and long ones line up.

Fixed:

- Books dropped as "Title - Author" files read right, as do "Author - Title" ones, and typed author names keep their particles ("Le Guin").
- A book with no title inside is no longer called "book" where Calibre reads it.

## [5.6.6]

One artist, one name: artist spellings and songs MusicBrainz lacks.

Updating from 5.6.5:

- No migrations.

New:

- Library care > Tags > Artists has Merge artists. It joins several names of one artist (such as "3 Sud Est" and "3rei Sud Est") into one, writes the files, and remembers the other names so later matches keep yours. Merged names are listed with Undo. An artist page's menu has Merge with another artist.
- Review proposes names that are probably one artist written two ways.
- Library care > Tags > Songs matches songs without a release, such as Unknown album or Unknown artist, on MusicBrainz: by their sound first (with an AcoustID key), then by their title. The original studio album comes first. Only the details change, never the file's place.
- An album or song MusicBrainz does not have can keep its own details. It is never matched by itself again, and its menu makes it matchable again.

Changed:

- A MusicBrainz match writes the artist's own MusicBrainz name, not how one release credits them.
- Edit song: when the song's artist changes and the album artist was the old name, Save offers to change the album artist of the whole album too.

Fixed:

- Edit song: an artist typed in the Artists list but not yet added is no longer dropped on Save.

## [5.6.5]

Faster pages and Guess the song.

Updating from 5.6.4:

- No migrations.

New:

- Sound has Guess the song in the sidebar. It plays short clips from your library, and you guess the title, artist or album. You choose the clip length, the time to guess, and the genres, languages and countries.

Fixed:

- Settings > Data & Maintenance opens quickly. It no longer adds up every backup file on each visit.
- The phone library list and the Explorer's background job need far fewer database queries: 10 instead of 6,746, and 47 instead of 9,040.
- Opening the same backup a second time is quick.
- Covers in browse and search lists are kept on the server after the first fetch, so scrolling the same list again is quick.

Changed:

- Settings > Connections warns when a phone would refuse the address in the code. Phone apps accept plain http:// only on the home network or over Tailscale. The Docker notes say which address to open before Connect all.

## [5.6.4]

Updating from 5.6.3:

- No migrations.

Fixed:

- The + button is back on every page, also on Notebook, Tasks, Library and Contacts on a wide screen.
- Back on a note goes back where you opened it from, for example the Notebook, and no longer jumps to the Explorer.
- Reminders no longer pop up again as toasts or pile up in the bell. Only new notifications show a toast.
- The bin in the bell empties the whole list, unread ones too. Finished runs stay quiet, and the library job toast stays closed once closed.
- On the phone, a long press on a list row selects it only when the finger lifts without moving, the next tap is never lost, and the selection bar stays above the bottom bar.
- In the Explorer one click opens an item. The tick boxes, Shift and Ctrl select.

New:

- The phone apps report their crashes and freezes to the server. They show in Settings > Logs.
- Sound on the phone shows the artists' own pictures.
- Documents: pick several parts at once and move, duplicate, remove or change them together.
- Menus open where there is room, one at a time, in every web app.

Changed:

- NSFW links stay in Pineart's NSFW mode. Feeds, search, the Explorer and assistants leave them out, even when a search names the tag. On the web the mode ends when the tab closes, and a phone with the mode off gets no NSFW links.

## [5.6.3]

Updating from 5.6.2:

- No migrations.

New:

- MCP: assistants can build designed documents. document_guide explains how a good worksheet, exam, article or book is made and lists every part, question type and look choice. list_documents, get_document, create_document, edit_document, copy_document and print_document read, write, copy and print them.
- edit_document applies its steps all or none, keeps the version before each edit, and changes nothing when the document was changed in the editor since it was read.

Changed:

- A document an assistant wrote or changed is marked as such until you save it in the editor. Until then its questions stay out of the Teaching question bank.

## [5.6.2]

Updating from 5.6.1:

- No migrations. To give Plack a host name of its own: `sudo curodav-ctl apps add plack`.

New:

- Settings > Web apps: one page for Sound, Plack, Pineart and Captures, each with its address, profile-menu switch, on/off and phone app. Plack's part holds what was Settings > Library, without Calibre, and a Needs a look card for books whose title is a file name or that have no author, cover or year.
- Sound: a song takes up to three genres. Every picture upload opens the square crop editor.

Changed:

- Explorer opens folders much faster (Books: about 3,900 database reads down to 130), the tree keeps its folders when you move between them, and Hide app folders also leaves out Books, Articles, Library and Videos.
- Background scans that find nothing end quietly, with no toast and no bell line.
- Sound Library care remembers the artist and album spellings you choose; MusicBrainz matches and artist pages keep them.
- MCP and API: note edits find a passage or a heading in the note's Markdown instead of block ids, can delete text and sections, and get_note_version reads an old version.

## [5.6.1]

Updating from 5.6.0:

- One migration: music 007 adds a Country and a Language to every song (new columns only).

New:

- Plack on the web at /plack: Home, Search (your library plus AniList, TMDB, TVmaze and Open Library in one field), Tracking and Library, with Books, Comics and Shows as the header's views. An entry opens in the right panel with Read or Play; books read full screen in the Library reader with Plack's thin bar, films and episodes play in the browser.

Changed:

- The profile's banner sits behind the header bar of every page. Search results are grouped as on Home (Events, Tasks, Notes, Contacts, Library and more), a few of each with an N more link.
- Notebook: a pick in the tree, the tabs, a search or a filter swaps only the list in place; Entries are grouped by type with their subject and space.
- Sound opens at once (the library is kept in the browser and checked by its ETag), has filters and search on every page, adds a whole album on one page filled from MusicBrainz, gives artists a picture and a page with Popular, Discography and Appears on, and songs a Country and a Language. The Folders page is gone; genres are edited in Settings.
- Pineart: the narrow rail shows its icons again, sort sits in the header bar, settings keep only General, Tags and Bin; with NSFW mode off, NSFW tags are hidden everywhere but Settings. Wide and Skyscraper shapes in Pineart and Captures.
- Toasts have two levels: a plain success on a Settings page goes quietly to the bell's list; anything that asks for something stays in the corner. The profile bio editor gets its padding back.
- Explorer: a big folder opens with its first page and loads the rest while you scroll. Settings > Appearance > Hide app folders keeps Music, Photos and Pictures out of C:.
- Tasks, Contacts and Finance share one calm look: one centred column, a select box in the margin, one floating bar for a selection. On a computer a task dragged to another section of the list changes its day, tag, space or status. Transactions are split into Income and Expenses with their totals.
- Library reader: a calm right panel with Contents, Highlights and About, bookmarks grouped with highlights by chapter, and search in the book.

Fixed:

- Books moved out of Calibre into Collections/Books get Syncthing's folder marker again, so the Books share no longer stops with "folder marker missing".
- Romanian for the newest Sound texts.
- Documents in Atkinson Hyperlegible print with TeX Live 2025 too, whose package renamed the font files.

## [5.6.0]

Updating from 5.5.0:

- Two migrations: 175 adds stored notifications and the process list, 176 rewrites each book's format list from the files on the disk (Plack shows Read again for every book whose file is there).
- The Atlas place database is now built by the setup: run `sudo curodav-ctl atlas install` after `sudo curodav-ctl update`. Without it, the Place database page says what to run.
- Teaching's old sheet and exam pages redirect to Documents; their sheets and exams are moved once.

Pages:

- One frame for every page: the main sidebar, one header bar (Back, Forward, a search with filters, a few icon buttons, the rest in a ⋯ menu) and, on a computer, a docked right panel. Contacts, Tasks, Library, Transactions, Accounts and Habits open an item in that panel and keep the list usable beside it.
- Calm windows and panels: only filled rows, the rest under Add a detail; Done is the one button, every other action sits in one ⋯ menu; empty pages show a title and one action; no zero counts.
- The sidebar holds Home, a few pinned apps and the spaces, with All apps at its foot (also in Sound, Pineart and Captures); on a phone the drawer shows every app as a grouped icon grid. A one-row phone header.
- Notifications and running processes under a bell next to the profile menu, with a phone API for the apps.
- Notebook and Feeds without a second column; Notebook and Explorer get a resizable right sidebar. Documents and Atlas are views of the Notebook.
- Speed: pages load only the icons they show, long lists draw only rows near the screen, Sound covers are scaled once and cached. Sidebars and panels open and close with one 200 ms motion (off with reduced motion).

Documents (Texign):

- Documents are made in a designer: parts in sections and columns, dragged on the tree or the pages, each part's settings on the right, and each document's look (paper, margins, fonts, spacing, accent, header and footer, watermark).
- Worksheets and bank exams are document kinds, with question types (choice, true or false, cloze, matching, ordering, short, long), marking criteria, points rules, exam variants, answer sheets, a Cambridge-style answer grid and an answer key. Kind, Style and Theme are chosen apart, with defaults per kind in Settings.
- A sleeker print: Literata, Noto Sans and IBM Plex, compact or airy spacing, exam paper layouts with roman sections and points flush right.
- Settings has one PDF engine page for Documents and Atlas: Engines, Documents, Themes, Maps, Place database and Builds.

Atlas:

- The map maker is laid out like the Documents designer: a tree of the map's layers, a right panel for the map, a layer or a place, styles of your own and full exports.
- The place database is a Curodav page: filter by years and by a region drawn on a world map, see the records on a map, add a town with its citation, and review gaps and sources.

Library and Sound:

- The Library opens as a grid of covers. An entry's footer is the ⋯ menu and one main button (Read, Track, Open link). An entry with no file behind it is a Cited work and keeps its book, article or film shape for citations.
- Sound looks like Curodav: its own flat sidebar, the queue as the right panel, a flat player bar. Add a song takes several songs one after another. Mixes get covers made from their albums or from abstract palette shapes.
- Audio, video and pictures are sent uncompressed, so seeking in songs and films works again.
- Add a feed and Save a link are two-column windows with one input per cell.

## [5.5.0]

Updating from 5.4.0:

- Radicale is retired. The first `sudo curodav-ctl update` imports what Radicale holds that Curodav lacks (matched by UID; something deleted stays deleted), sets older or unclear items aside in `radicale-leftovers` files with a report, packs `/srv/radicale` into a backup, and removes the service and its nginx route. This happens once. The phone's calendar and contacts now sync through Curodav Mini instead of DAVx5.
- Books leave Calibre. Migration 173 moves them into `Collections/Books/<Author>/<Title>`, only where a Calibre library is set, and takes a backup first.
- Notes become Markdown files (migration 172), and custom library kinds become the built-in kind their name says (migration 174; unclear ones stay and are logged).
- Atlas needs its map engine on the server: `sudo curodav-ctl atlas install`. Documents (Texign) is bundled now; `sudo curodav-ctl texign install` installs TeX Live and test-builds it.
- Backups now copy the photos too by default (Settings, Data, Files in backups: With pictures and photos), so the first backup after the update is much bigger and slower.
- `curodav-ctl` has new commands: one per part, such as `curodav-ctl network setup` or `curodav-ctl apps add`. The old flag forms are gone. A 5.4.0 host is adopted once after the update, and hand-edited configs are kept as backups.
- Sound's "Recognise by its sound" needs an AcoustID key (Settings, Library, Find details); `fpcalc` is installed with the book tools.

Files and the explorer:

- Files are the truth, shown as volumes. The explorer root lists the volumes and the Bin. C: is Curodav's own managed volume (Books, Articles, Notes, Music, Videos, Pictures, Photos, Maps and Templates), and each of its folders takes only its own file types; a PDF dropped in Articles becomes an article in the Library.
- Your own files go in volumes of your own: Home, which Curodav's Syncthing can offer to a paired device (Settings, Connections), or a folder a device shares. Volume names can be letters from C:, from A:, or Greek letters (Settings, Appearance).
- A rewritten folder tree: folders load as they open, open branches are remembered, and it works with the keyboard. Every item opens inside the explorer frame, with one reader for all books, and folders get an info pane.
- Text and code files open in CodeMirror.
- Notebook, Feeds, Contacts, Finance, Accounts and the Library have their own pages again. Notes and articles open in a window over the page.
- The sidebar can be ordered and its apps switched on or off in Settings, Appearance.

Notes:

- Notes are Markdown files in `Collections/Notes/<space>/<tag>/<title>.md`. A note is read from its file when it opens, so a change made by hand or by Syncthing shows at once, in the editor and over the API. Moving a file changes its space and tag; renaming it changes its title and the links to it. Syncthing conflict copies become versions.
- The note page: the title and one line of properties sit on the page and are edited in place, the live view is the default, and a right panel has Outline, Links, Sources and Highlights. A cited book can be read beside the note and quoted into it. Back returns to the explorer folder the note came from.
- Editor fixes: a block handle beside every block, whose grip drags the block and opens a menu for it; headings without numbers in the text; quieter tables; picture grids with empty places; timelines with Tab between fields; code blocks with a language picker and Copy.
- One editor for long text in windows: the note editor's core in a compact size. Full screen is offered only on notes, text files and articles.

New and integrated apps:

- Curodav Captures, a photos app: a timeline, months, places, videos, albums (manual and automatic), folders, a bin and an archive. Resumable uploads, HEIC and RAW pictures (shown from their embedded preview), Change date for one picture or a selection with Undo, Similar pictures to review, and an edited picture that can take its original's place. It uses Collections, Photos as its Syncthing folder, and a picture moved or renamed on disk keeps its item. Photos sits in the sidebar, and search, the API and MCP reach it.
- Documents: Texign lives inside Curodav, with mdpdf's covers, a colophon and cover details, checks before a build with a word count, and a Documents page with builds, recipes and a theme editor.
- Atlas: Curodav's own map engine, from Cartobench, with a map maker inside Curodav. Finished maps live in C:, Maps, can be figures in notes (printed with their sources), and blank maps can be Teaching worksheets with numbered places.
- Sound takes three Forgesmith features: songs recognised by their sound, a search language (`artist:`, `year:>1990`, `is:liked`, `-live`, `or`), and playlists exported and imported as M3U.

Pages and settings:

- Every app page has a header bar like the explorer's: Back and Forward (or Undo and Redo), a wide search, and a few icon buttons, with the rest in a ⋯ menu. The bar carries no text.
- Documents, Atlas and Captures get their own settings tabs under Modules, and Feeds one under Core, with OPML import and export.
- English and Romanian: a Language card in Settings, General, and a separate Region format for dates and numbers. The interface follows the Interface row: the pages and the toasts, menus and buttons of every web app, Pineart, Sound and Captures included. Each other row sets its own output: Documents (Texign PDFs), Atlas map legends, the wording of Chicago citations, and the worksheet and course-pack exports. Background notifications, some server error messages and the phone apps are still in English.

Calendar, tasks and the library:

- Events and tasks get a Recurrence rules section: Ends, Holiday calendar and one Weekends dropdown (Keep, Skip Saturdays, Skip Sundays, Skip weekends). A repeating event lists its cancelled occurrences with Restore. Agenda task pills mark a task done.
- Add to the library: Kind, Space and one File on the left, search and results on the right. One library entry holds one file; several files are refused.
- Window buttons sit only in the footer, and a row holds only one input.
- Finance: scheduled payments are gone everywhere.
- Films and episodes play from the Library.

Phone apps and the server:

- The phone apps keep working when files move: renamed songs and films keep their number and history, old paths follow renames, books moved on disk are found again, and a missing file answers 404. New `/api/v1/server`, `/api/v1/media/videos`, `/api/v1/habits`, `/api/v1/teaching` and Captures routes. Captures gets its own token in Connect all.
- Search and the AI connector reach every app: files, songs, articles, links, transactions and pictures, with new MCP tools for finance, feeds, habits, music, files, pictures, tasks, events and contacts. None of them deletes, and Teaching is read-only.
- Sound and the main app's music bar share one player, and the explorer viewer and Sound share one set of video controls. Sound matches albums in bulk or by a manual search, and its lyrics settings sit in a small panel beside Lyrics.

## [5.4.0]

- Updating: Debian 13 is now the oldest server Curodav supports. On Debian 12, `curodav-ctl` and `curodav-update` stop with a message; upgrade the host first, or set `CURODAV_ALLOW_OLD_OS=1` to go on unsupported. The Docker image is built on trixie.
- Teaching module (Settings, Modules, off by default): classes with a timetable, examinations, bibliography and students, standing apart from University with its own school year. Timetabled hours become weekly calendar events. Settings live under Settings, Modules, Teaching.
- Teaching worksheets are written as blocks: headings, instructions with bold, italic and underline, coloured callouts with an icon, text passages, and questions (short or long answer with adjustable answer lines, multiple choice with the right answers ticked, true or false). Their questions and texts form the question bank, from which automatic worksheets are made in many variants. Worksheets and answer sheets export to PDF.
- Lesson plans are notes from a template, with their keywords on their own row in the note window.
- Feeds: news sources, articles and saved links, with a fetcher, OPML import and export, and `/api/v1` routes (`read:feeds`, `write:feeds`). Sources and links appear in the explorer as `.rss` and `.link` files. Pineart's links move into Feeds links, with their covers; Pineart's link window asks for a title, an address and a keyword.
- Contacts API: `read:contacts` and `write:contacts` to list, read, change and delete, for the phone app.
- Study: a note per book gathers its highlights and is never overwritten; read aloud can read only the selected text; the semester book binds a course's notes into one PDF from the course sheet.
- One picture picker for profile pictures, banners and covers, with Pineart's tabs and filters. One images module makes thumbnails and covers everywhere.
- Web apps share one set of tokens, buttons, windows, toasts, menus and Lucide icons, and one theme read from the account. Pineart's import and settings move into the avatar menu; dropped folders are read with their subfolders.
- Sound: skips a broken song, scrolls the queue to the one playing, keyboard shortcuts with Space to play and pause, and lyrics that follow changed files.
- Tasks: In Progress and Waiting get their own groups, crowded tag pills shrink to dots, and multiselect shows a count.
- Explorer: New offers only what a folder can hold, also from a right click; a note shows only in its own tag folder.
- Install: `sudo curodav-ctl install --guided` asks three plain questions; Docker pulls a published image and leaves Radicale optional. A first-run guide with demo data.

## [5.3.3]

- Curodav Sound: each singer on a song has an artist page and a place in Artists, and names on songs are links. A credit is split at "feat.", "ft." and ";", and at "&", "," and "x" only when one of the names also appears on its own.
- Sound's Edit details: artists from a searchable checkbox list that also adds names, cover and lyrics saved into the file, "Delete track" to the bin with Undo, and "Fill from MusicBrainz" under the Save button. Two fields per row.
- Several songs at once: select them and "Edit details" to give them the same artists, album artist, album, date, disc or genre, undone in one step.
- Library care look-ups: a busy or slow service is asked again with pauses, a lyrics miss is not asked again for 30 days, and one failed song no longer ends the whole run. The progress toast shows what was found and what went unanswered.
- Updating: every music file is read once more on the first visit to Sound, so that first load is slower.

## [5.3.2]

- Curodav Sound: Home shows shortcuts, mixes, songs, playlists, albums and artists, with the full song list behind "All"; the library column folds; long work shows a progress bar that stays across pages; pages redraw only what changed.
- Sound's top bar is one line with the search field and Curodav's profile menu. Library care keeps its tabs, actions and rules there, and its tables fit a phone.
- Sound: an "Edit details" window in every song menu; genres come from a fixed list, in Sound and in the explorer; playlists are made and edited in one window, with rules for genre, years and order. A genre rule now matches that genre alone.
- One profile, owned by Curodav: name, picture, banner and bio under Settings, Profile, shown and edited in Pineart and read by the phone apps. A separate Pineart profile is no longer used, and any connected app's token can read the profile.
- Installer: self-update refreshes only the scripts, and installer files move to root even when their folder already was.

## [5.3.1]

- Updating the server: run `sudo curodav-update` twice this time (the first run is still done by the 5.3.0 script, the second applies the new file ownership). From now on once is enough: it adds missing tools, hands over to the new script by itself, redeploys nothing when the latest release is already running, and has `--dry-run` and `--force`. `curodav-ctl status` shows the release, services and missing tools. Release folders and the installer's own files now belong to root. Fixed: a build failure could still be deployed, and a server without CalDAV ended `install` and `update` with an error. A first install on Debian 12 no longer fails to build.
- Texign: exporting notes opens an Export window. Sources are notes, every note with a tag, or Markdown files from Files. Library citations, also written in the text as `[@handle, page]`, become footnotes or endnotes with a bibliography of only what is cited. Chicago is the default and Academia Română a choice.
- Texign module (Settings, Modules): PDFs are built in the background and kept in Files under `Documents/Exports`, each beside a `.texign.json` that builds it again. Saved recipes, a one-line form, custom themes, and the same through the API and MCP. `sudo curodav-ctl install --texign` installs TeX Live and Texign on a Debian 12 or 13 server.
- Curodav Sound: Library care (duplicates, genres, artists, lyrics, MusicBrainz matching, file names) with undo and a bin; word by word lyrics with duets, backing vocals, offset and text size; add to playlist as a grid of covers; right-click menus, song selection, a playlists page, themes, a new icon and the phone app's features.
- Explorer: desktop-style right-click menus with cut, copy and paste, bulk selection everywhere, new files from a `Templates` folder, a tree that matches the folders on disk, and a Bin under System. Notebook templates are Markdown files in `Templates/Notes`.
- Settings and organisation windows show one field per row, with the actions in a three-dots menu. Web apps get their own addresses and links in the profile menu.
- Themes: Redpine, Pineart's look, in every web app; Curodav's themes in Pineart.
- Security: an install without a login answers only to local names; push, CalDAV and Syncthing keys moved out of the database; backups are private; used refresh tokens are refused; passwords with non-English letters work; weak vault passwords are warned about. Packages with published advisories are updated (Pillow 13, aiohttp, urllib3, dnspython, certifi).

## [5.3.0]

- Curodav Sound in the browser, at `/sound`: music laid out as a library column, song tables and a player bar, with a queue, playlists, liked songs, synced lyrics and a full screen player.
- Films and series in Sound, from Collections, Videos: continue watching, seasons and episodes, resume, subtitles and next episode. Nothing is converted; a file the browser cannot open is repackaged once with ffmpeg. Settings, Connections takes a Videos folder through Syncthing.
- Pineart in the browser, at `/pineart`: the feed, boards, pictures with versions and crops, links, the tag graph and the trash, on the same pictures as the phone app.
- Sound and Pineart are listed under Settings, Modules, Services beside Curodav. A host named `sound.` or `pineart.` opens the app at its root; `EXTRA_DOMAINS` in `deploy.env` adds such hosts to the Cloudflare tunnel.
- Comics added to the Library take their series and volume from `ComicInfo.xml` or the file name; pages and files named in capital letters open.
- Phone apps: money over the API for Curodav Purse (scopes `read:finance` and `write:finance`), a dictionary lookup, and tappable checklists in the phone editor. Posting a scheduled payment early now moves it past the date it stood for.
- Updating: `curodav-ctl` now installs ffmpeg. On a server installed earlier, run `curodav-ctl update` a second time so the new script installs it.

## [5.2.2]

- Duplicate: tasks and events can be duplicated, also through the API. Duplicating a University class makes an extra class of its course.
- Attendance: a class's status and note are edited in place in its window.
- Explorer: Collections/Notes is grouped by space and tag, Collections/Books by space.
- University: "Taught as" now comes from the weekly timetable.
- The new note window and the note properties window are laid out as labelled rows, with split Create and Done buttons.

## [5.2.1]

- Academic timetable: a class that two week types share (odd and even weeks in the same timeslot) is drawn as one cell split along its diagonal, odd weeks top left and even weeks bottom right. The grid's hour lines now follow the hour labels at any height, the first label is no longer cut off, and the "Ahead" strip is gone (the list stays).
- Academic timetable: adding or editing a weekly class applies to every class from the semester start, so an edit is no longer refused once the class end date has passed. The same weekday and weeks change the classes where they are (notes and attendance stay); another day or weeks rebuild them and ask before dropping notes or attendance.
- Saving a weekly class: a class made up on another day no longer changes what the slot says or shifts the other classes, saving twice no longer moves a class twice, editing a slot twice no longer brings its earlier half back, and a window opened before an edit finds its slot. Refusals say why.
- Windows that edit a whole object (a class slot, a semester, a discipline and others) keep a change in a buffer: nothing is saved until Done, a refused save keeps the window open with what was typed, and leaving without Done asks to discard. A change that would drop notes asks first and Done waits for the answer.
- A start and end time keep their length when the start moves: a 6:00 to 8:00 class moved to start at 8:00 ends at 10:00 instead of reporting an error.
- A class's window opens the move dialog from its "When" row and the weekly slot from its "Repeats" row.

## [5.2.0]

- Themes: Settings, Appearance has a Theme (Fidelity, Nord, Gruvbox, Black, White) next to the Mode (system, light, dark). Black is always dark and White always light. Each theme has its own accent colours and a Custom hex colour; tag and event colours take the theme's palette.
- Settings: four groups (General, Apps, Connections, Data); Core and Modules split; backups and activity folded into Data and Connections; Library settings split into Reader, Word lookups and Find details; notifications regrouped.
- Visual rework: overdue and due-soon pills, "from ... to ..." dates, accent-gradient headers, an avatar menu in every header, Home keeps only the Secretariat. Flairs and seasonal banners are gone and defaults are neutral.
- The widget dashboard is removed (stored widget rows stay in the database).
- Explorer: a root split into Collections (managed) and Home (yours), Applications with no subfolders, Music and Pictures as applications, new folder and page icons, Library as type folders with an editable table, volumes for folders shared through Syncthing.
- Speed: the file tree is rebuilt only when data changed, page helpers share one connection, per-item queries are batched; every page reports Server-Timing (`?timing=1` shows a badge).
- Editor: the slash menu follows scrolling, code is guessed by language, Markdown view colours only the selection, heading 4 and 5 in the menus.
- Docker: the Radicale container writes its own password file, so `docker compose up -d --build` is the only step; the wiki has Windows PowerShell steps.

## [5.1.6]

- Explorer, books: the book folder is a table whose title, author, year and publisher are edited in place. A bar at the foot of the folder edits the selected books together (set details, tidy titles that are file names, swap title and author, find details online, delete), with undo. The view menu filters by what is missing. The information pane edits every detail.
- Find details online reads the ISBN inside a file, asks Open Library and Google Books (a new source, with an optional free key in Settings, Library; searched titles are sent to Google) and shows what was found for review before anything changes.
- Find details checks answers against the first one to five pages of the book (ISBN, title page lines, author). Settings, Library, Find details runs it over every book with something missing, fills empty covers and authors from sure matches (can be switched off) and keeps the rest for review. It replaces "Find missing covers and authors".
- Explorer: an entry with a file has Read as its main button, and a double click opens the reader. Library has a Pictures folder with the pictures from Pineart.
- Phone app Plack: `/api/v1` can browse trending and popular titles from the lookup sources, search them and add a result to the library with its status and rating.
- Online lyrics: when LRCLIB has no record with the same album and length, the song is searched by artist and title; timed lines are taken only from a recording of about the same length. The phone app can read whether online lyrics are allowed.

## [5.1.5]

- Pineart sync: Settings, Syncthing takes Pineart's data folder as a third folder, receive only. New pictures, keywords, boards, links and graph rules come into Art on their own, and a change made in Pineart comes over unless the same thing was changed in Curodav. Deletions in Pineart are not carried over, and Pineart's password is never taken.
- Art for the phone: `/api/v1` can edit pictures, keywords, categories, graph rules, boards, links and the profile, crop and add versions, use the bin and list look-alike pictures. A new link's title and cover are looked up from public addresses only.
- Phone apps: one Curodav Mini token replaces the Files, Notes and Productivity ones.

## [5.1.4]

- Syncthing: setting it up works with 1.x and 2.x (it failed with "unknown flag --no-port-probing"). `curodav-ctl` and the Docker image install it.
- Library import: when a synced folder finishes, new books from the Calibre library and new songs are imported in the background, with progress on Settings, Library. A song with missing tags is named from its folders and file name. Settings, Library, Books has a job that looks up missing covers and authors online (Open Library, AniList for manga), filling only empty fields.
- Safer sync: a synced Calibre folder never gets a new empty database of Curodav's own, a library that already holds books is not replaced by a synced one, and the server keeps what a sync deletes or replaces for 30 days.
- Uploads: one file may be a quarter of the free disk space, between 512 MB and 4 GB (`CC_MAX_UPLOAD_MB` fixes it). The browser sends big files in 32 MB parts, so Cloudflare's 100 MB limit does not apply to them; `curodav-ctl update` raises nginx's limit from the second update on.
- Explorer: files can be dropped into an empty folder.

## [5.1.3]

- Views edit in place: the edit windows for tasks, events, habits, contacts, library and glossary entries, transactions, accounts, tags, spaces, notebook properties, published lists, settings lists and University items are gone. A view's row opens where it is and looks like its text (no box, fill or pencil; pills keep their colour), a change saves as it is made (a pick at once, a text box when left or on Enter), Esc puts a row back, and New opens the view directly.
- One field per row: a library entry shows title, author, type, original year, status, publisher, year, file, series, volume and ISBN for books, DOI for articles, keywords and space, and offers Find details only when adding; a contact has home and work phone and email and one website, address and profile; a transaction, a way of evaluating, a weekly class, homework, a course book and a semester have a row per field. An event's Where is one box: a link becomes the meeting link, anything else the place. Fields without a row stay stored.
- Library: one entry is one edition with one file. Migration 99 (after a backup) turns every extra edition of an entry into an entry of its own, with its file, handle, note links and the note text that cites it. Any readable file (25 formats) or a link can be attached to any entry that is not a film or game.
- Citations: a source gets a handle when first cited (editable, unique, migration 97), BibLaTeX export is keyed by handle, and a note cites with `[@` or the slash command Cite a source, with Ibid. and op. cit. worked out and a page box beside the new endnote.
- Notes as Markdown: every note keeps its body as Markdown beside the block list (migration 98, after a backup), and the Markdown view is the main editor, with line numbers, list continuation, find and replace, folding, a slash menu and floating block controls. The phone apps read and save notes as Markdown.
- Settings: one Connections page with a single code that connects every phone app, each with its own token (Plack, Sound and Pineart replace Media); settings that opened windows (reader, lookups, ratings, Find details, export, new passwords, backups) are edited on their pages. Phone apps check in for their own reminders, and their browsers then get no Web Push for them.
- Explorer: a Bin window with restore, picture thumbnails and playlists in Music.

## [5.1.2]

- Phone apps: this release is the server for the Curodav Android apps (Files, Notes, Productivity, Media). `/api/v1` gains file browsing, search, recent files, thumbnails, streaming downloads, uploads, rename, move and a bin; task, event and habit writes; the whole notebook with offline-safe saves, history, journal weeks, sources, entries and pictures; the library with book files, covers, citations, reading places, highlights, bookmarks, ratings and statistics.
- Pairing: a new token under Settings, API access is shown once with a link and a QR code that connect an app. New switches cover reading and editing files and the media library, and the page says which each app needs.
- Rules: tasks and events written through the API take only existing tags from one space, habits are not changed as tasks, and University classes and exams follow the same rules as in the web app.
- Music for phones: the track index, streams, covers, lyrics, plays, favourites, playlists by hand and by rules, collections and listening figures. A music folder that was never scanned is scanned on the first request.
- Art: a new part of the Library that keeps pictures with tags and boards for the Media app, with a read-only importer for a Pineart folder. It has no web page yet.
- Reader: a book with no saved web position opens at the fraction saved by a phone.
- The server now installs the libraries that read music tags (mutagen) and draw the QR code (segno).

## [5.1.1]

- Explorer: one page at `/explorer` replaces the Notebook and Library browsers (their old addresses open it). A folder tree with quick links (All items, Recent, Pinned), the disk (`/`), an Applications group (Notebook, Library with Music, Contacts, Finance, Accounts) and the Spaces with their tags; a list or grid in the middle with folders first; an information pane that edits titles, tags, status and year in place. One click selects, a double click opens, right click on an item gives its actions and on empty space a New menu that fits the folder. The address bar doubles as search, folders switch in place without a page load and are fetched ahead when the pointer rests on them, and each folder remembers grid or list. The View menu holds sorting (name, last edited, tag), item size, grouping and filters. Contacts, Finance and the Accounts vault live in the explorer and left the sidebar.
- File tree: `files/` next to the database is laid out like a home computer. Home has Documents (every note as Markdown, book entries and their files, other library kinds, contacts as vCards, finance as monthly CSV files), Music, Pictures, Videos and Downloads; Applications opens each app; System shows backups, logs and the vault file. The copies are read-only and kept current every two minutes or from Data, File tree; a local build links real files where they are, a server copies them in. Home takes uploads by drag and drop, new folders, renames, moves and deletes into a bin.
- Viewers: files open in windows: a text editor for Markdown, LaTeX, text and code with highlighting, line numbers and settings; a picture editor with rotate, flip, a crop box with shapes and resize; a video player with its controls in the footer and in full screen; books, comics and PDFs in the reader; audio in the player bar.
- Music, part of the Library: one music folder, `libraries/Music` next to the database, indexed into artists, albums with covers, genres and recently added; a player bar that keeps playing across pages; tags edited from the information pane; an album filled from MusicBrainz (now a Find details source) with its cover. Tags are read with mutagen.
- Libraries from your computer: Curodav runs its own Syncthing to sync the music folder and the Calibre library both ways with your computer, paired and set up in Settings, Library, Sync from your computer.
- Notebook: export to PDF through Texign, LaTeX or Markdown, one document or one file each; a print view; a calmer editor design (justified 70-character column, quieter blocks, timeline with a date column); a contextual toolbar (selection bubble, block handle, undo and Insert at the top); figures as a grid of pictures that can be resized and reordered.
- Modules: a module declares its routes, file types, worker process, migrations, search and dashboard widgets in one place; services named in `services.toml` beside the database (for example Jellyfin) can be started, stopped and watched from Settings, Modules.
- Settings and header: the page header lost its menu button and title (the sidebar's own toggle is at the top of the ribbon), and keeps a back chevron on pages with a parent. Settings, Library is two short cards of rows that open windows; exports moved into the Notebook, Library and Accounts settings.

## [5.1.0]

- Accounts: a new module that keeps logins, identities, cards and other secrets in an encrypted KeePass vault (KDBX 4 with Argon2id and ChaCha20, KDBX 3.1 read), opened with a master password and an optional key file. Entries have types with their own fields (the KeePass fields can be added from a menu), a history of every change, a bin, one-time codes, password health and a generator whose rule is set once in Settings. The vault page has a right sidebar with the spaces, health, search and menu; several entries can be selected, moved, changed together, binned or restored. A changed password offers an Undo toast. The vault locks after a set idle time, detects and merges edits made by another program, keeps dated copies, holds secrets sealed in memory and keeps its throttle of wrong tries across restarts. The vault is never reachable through the API or MCP.
- Spaces and tags: the shelf is gone as a data model. A tag belongs to exactly one space, and every item keeps its own space, so when its tag is deleted its pill shows the space's icon, colour and name. Tags from two spaces on one item are refused. Settings has one Tags page and form; the sidebar lists every tag of a space; an old shelf or tag address opens the space page filtered by the tag. Notebook folders are spaces with the tags as sub-folders, and a note may carry several tags. Tasks and Contacts group by space or tag. Calendar and contact sync send tag names in CATEGORIES and the space in `X-CURODAV-SPACE`. The API and MCP speak of spaces and tags; old backups still import. Migration 95 turns shelves into tags and keeps every item's space.
- University: the semester is a code that its discipline tags carry, and the semester page is a top-level University app at `/university` (renamable in its settings), with discipline pages at `/university/disciplines/<name>`. Old addresses redirect.
- Library: an attached file can name its language, which reading aloud, lookups and Calibre follow. Entries belong to a space instead of carrying tags, keywords are a search-and-add dropdown, and the `shelf:` search term is gone.
- Modules: Notebook, Library and Finance can be switched off like University and Accounts, on a Modules page of their own. An existing installation keeps them on; a new one starts without them. A module that is off has no sidebar entry and no pages, and its data is kept. Migration 96.
- Settings: the hub groups are Account, Preferences, Modules, Apps, Organise and System, and each app has one settings page holding its own settings (default currency under Finance, event reminder and length under Calendar, auto-archive under Tasks, note tag and folder templates under Notebook, quiet hours under Notifications). The Defaults page is gone. Every page uses the same sections of rows with equal-width controls; tables have rows of one height with titles that end in dots and a three-dots menu. Calibre, Backups (now a table of kept copies with a Back up now button), Data, Logs, Academic, Accounts (which can unlock the vault in place) and the Notebook lists of entry types, subjects and fields were reworked to match.

## [5.0.15]

- Library: one list, reading first and the rest by title, as a table or cover cards, showing as many works as fit the window, with a pager under it that swaps pages in place. Clicking a work opens its window (status, rating, year, publisher and ISBN edit in place); Read, Edit and Delete are in its menu. Search and filters are one split window with a live list of matches. Add books takes several files at once and reads their title and author.
- Reader: EPUB, MOBI, AZW3, FB2, PDF and comics (CBZ, and CBR and CB7 converted to CBZ) in a page reader built on foliate-js and PDF.js, in the manner of Foliate: two justified columns or two pages with the first alone, a progress bar with chapter marks, right-to-left manga, full screen, touch and keys. Word, OpenDocument, RTF and text books are converted once to EPUB with Calibre. Highlights in five colours with notes edited in the sidebar, bookmarks, search with context, chapters, citation, Define, online lookups, read aloud from the open page (the browser's voice or espeak-ng on the server) and OCR for scanned PDFs. The reader remembers where you stopped. Its settings, lookup sources and the library maintenance actions are in Settings, Library, which is now a short list of rows that open windows.
- Notebook: a quote's toolbar can fill it from a book highlight, with its citation, and the book joins the note's bibliography. Editor.js is removed; Tiptap is the only editor, and a note it cannot hold opens read-only with a convert button.
- Calibre: the import runs once at a time in the background and links a book to a matching entry instead of copying it, which caused the duplicates of large imports. Settings, Organise, Calibre lists the differences between the library and Curodav with a fix for each; maintenance actions (check and remove duplicates, reimport the list or metadata, write metadata to Calibre) run with a progress toast.
- Reading statistics in the backend (`/library/stats`, `/api/v1/library/stats`): time read, progress, books finished, streaks. Goals are left for the habits feature.
- `curodav-ctl` installs Calibre, LibreOffice Writer, poppler-utils, ocrmypdf with tesseract and espeak-ng when missing; `install --ocr --langs=eng+ron` adds OCR languages. `install --voice --voices=en_US-lessac-medium,ro_RO-mihai-medium` adds natural read-aloud voices: Piper in its own service on 127.0.0.1, used for each book in its language, with espeak-ng as the fallback; a reader setting can prefer the browser's voices. The Docker image includes ocrmypdf, tesseract and espeak-ng; Calibre and LibreOffice are left for you to add. Migrations 86 to 90.

## [5.0.14]

- Academic: an event of a way of evaluating (an exam, a test) can be moved to another day. The window kept a hidden old end date, so any later date saved the error "The event ends before it starts"; a moved event now keeps its length in days.
- Notebook: entries have a Subject, a coloured pill such as Archeology or Ancient Greece. Subjects are created, recoloured, renamed and deleted (only when no entry uses them) in Settings, Notebook, under the Table dropdown's new Subjects view. The Subject field of the entry window picks one or types a new one. The Entries page groups by type and then by subject (Person Archeology, Person Ancient Greece, Term Archeology, then the entries with no subject) and has a Subject filter; the entry's view window shows its subject.
- MCP and API: footnotes in `create_note` and `edit_note` Markdown can cite a library source. A definition written `[@citation-uid, page]` becomes a generated note in the citation style of Settings, the first citation in full, then Ibid. or op. cit. by position, and the source joins the bibliography; `[cf. @uid]`, `[idem @uid]`, `[passim @uid]`, `[full @uid]` and `[apud @uid in @uid]` force a kind.
- MCP and API: new tools `search_book`, `book_contents` and `read_book` (and `/api/v1/citations/{uid}/book/...`) search a library entry's book by words, phrase or regex and read the passage around a hit, without sending the book. EPUB, text and FB2 are read in Python, PDF with `pdftotext`, other formats through Calibre's `ebook-convert` when present; the Docker image now includes poppler-utils. One call returns at most about 6,000 characters and one token at most 60,000 an hour per book. The index is a rebuildable `book_search.sqlite` next to the database. `list_entry_subjects` and a `subject` filter and field on the entry tools were added; nothing in the API or MCP can delete an entry or a note.

## [5.0.13]

- The University module is now Academic. Its semester page belongs to the semester shelf (`/labels/<shelf>`), so the space that holds the shelf stays an ordinary space for any shelves and tags. The semester window has a Space field; a new semester has no space until one is picked, and the module never creates or restyles a space. Discipline pages moved to `/labels/<shelf>/disciplines/<name>`, and the old addresses redirect. Migration 84 renames the stored keys, gives spaces that held the study page their default page back and pins the current semester shelf.
- API and MCP: the university tools are now `academic_*` (the old names still work for one release), the semester tool takes a space, and a new `save_entry` tool adds and edits notebook entries under the notes write scope. Nothing in the API or MCP can delete a note or an entry.
- Notebook: the Citations folder is gone from the notebook browser.
- Pages: the summary line is gone from group and shelf pages; the contacts widget shows only name and email; the Teachers column of the Academic settings shows contacts with their avatar, and text columns in settings tables keep their own width.
- Timings: every page now reports how long it takes to open (and to open with Back), how much was waiting for the server and how much was the browser. Radicale timeouts and sync runs over 30 seconds are written to the log.

## [5.0.12]

- View windows: the people of a task or event show their real contact photo in the avatar, with the colored initial only for a contact who has none.
- University: an exam on a course sheet that overlaps a class marks that class cancelled (noted "Exam: ...") and the calendar hides it; moving or removing the exam lifts the cancel, and a class you marked by hand is left alone.
- Settings, Organise: the University shelf opens in the normal shelf window, where its look, space and name can be changed (the semester follows a rename). Its tag list is read only, and each discipline tag opens the discipline edit window, also from the Tags list.
- Entry types: a Detection dropdown in the add and edit windows picks how entries of that type are found in a note: Exact (the whole name only), Relative (the name and its inflected forms, as before) or Allow abbreviations (also shortened names, so Abraham Louis Lincon is found as A.L. Lincon or A. L. Lincon). Existing types stay Relative; the dotted links in the editor follow the same forms.
- Header back arrow: goes one level up (Settings, Defaults to Settings) and opens the parent on the view and query it was last on in this tab.

## [5.0.11]

- View windows: task, event, class, exam, contact, habit, library entry, glossary entry, space and shelf windows read as one quiet table of 44px rows. Quick fields are edited in place with the app's own components and no frame: due date, status, description, location, notes. The editor closes after a save, on Escape or when you click away, and a saved value is kept when it is opened again.
- The footer of a view window is one primary Done button whose arrow holds Edit fields and the actions of that object: Mark done, attendance marks, Way of evaluating, Grading, Attach to a way of evaluating, Call, Email, Mark today done. Delete is a labelled button; for a repeating event it splits into this event, this and the following, or all.
- Exam items made by a way of evaluating open in the normal edit form, so their description, reminders and contacts can be edited; the date stays on the course sheet. Linked events and tasks are compact rows with the date on the right and past items gray. The contact window lists every phone, email, website, address and profile as a row and shows the nickname beside the name. The library entry puts its cover on the right.
- Habits: a new Mark today done action that never toggles a day back.
- Notebook editor: Backspace in an empty paragraph after a list removes it and goes to the end of the list; clicking below the last block adds a paragraph there; empty table rows no longer shift by a column; table actions are one Table menu (with a header column); timeline colour, Details (date, description) and entry controls were reworked.
- Notebook browse: the folder readme is gone, the agenda and pinned notes are one block, and the subfolders of a shelf are rows above the notes with a folder icon.
- Phones: the Add button of the bar and the sidebar opens the add window of the page you are on.

## [5.0.10]

- University attendance: a new state, Marked present, for a class that was missed but written as present by the teacher; it is not an absence. The attendance menu of a class offers Cancel class again (the class stays on the calendar, faded). Both states reach the API and MCP through the class status.

## [5.0.9]

- Library: one page that lists entries only when searching, with key:value search; Find details and cover editing live inside the entry window, with sharper covers. Settings: editable sources, help for the book library, a Games kind, and no custom kinds.
- Note editor: saves can no longer be refused or freeze after a title, tag or property change. Text is kept in the browser as it is typed and sent to the server within 0.6 s, saves run one at a time, and the last typed text is sent when the page changes or closes. What a save replaces is kept in the note's history, saves and load failures are logged, and a note that fails to load is never opened empty.
- University: the course sheet is one roomier page; attendance shows a percent; grades and absences have their own windows with tables; the bibliography is backed by the library; timeline actions and the month line were reworked. Classes are never deleted, made-up classes can be moved, attendance survives timetable edits, and the items of a way of evaluating are edited and attached on their own. Eliminatory ways count as failed until passed; topics leave the API and MCP.

## [5.0.8]

- Course sheet: the sections (Identification, Teaching, Content, Examination) are stacked in one column, and each way of evaluating has an edit button of its own.
- An exam's deadline task can no longer be moved from the task form; the date of an exam is changed on the course sheet.

## [5.0.7]

- Fix: a discipline page no longer crashes when the timetable slots have teachers (a missing import in the course sheet code), and a test now renders every view of such a discipline.
- Cards: the University and Library cards use the app's own tile look, a soft filled surface with no border, the app's card corner radius and the filled card's lift on hover; the exam card and the discipline-coloured cards are the filled style with white text.

## [5.0.6]

- University group pages: the Overview keeps the next class, examination and due card with the timetable; the Disciplines view is tall cards in each discipline's colour, sorted by colour then name, with the next exam and the next task; the Examination timeline has a header per month.
- University discipline page: Overview, Course sheet, Bibliography and Examination. The next class card flips between the lecture and its time, the timetable is a card, and the classes table moved to the Overview with quick attendance for any class, in advance too, and a way to clear a mark. A class on a date of its own can be added (a make-up or extra class). Moving a class in the calendar cancels it and makes up a new class; exams cannot be moved outside the course sheet. Classes no longer carry competences, only planned content and what else was covered; the attendance note is gone.
- Course sheet: the one place to edit the timetable (weekly lectures, seminars and labs), the absences allowed, the summary and the ways of evaluating. Teachers come from the timetable and are tagged from it; the earlier sheet teachers move to the timetable in migration 67. Objectives and prerequisites are no longer asked for; the timetable editor left Settings. Edit buttons of an exam or class open the course sheet or its window instead of the plain event form.
- Undo history: every change a connected app makes through the API or MCP is saved as a snapshot (notes, library entries, semesters and whole disciplines), and Settings > API access has an Undo for each, which first checks that nothing has been changed since (migration 81).
- Automatic backups: the data is backed up at 10:00, 18:00 and when the server starts, and kept for a week. Settings > Backups shows them on a timeline, compares one with the data now, and restores everything (after typing a confirmation) or only one note or discipline.
- Recent activity (API access): one log-style card per visit, with who and when, opening to a short line per call with what and where (migration 82).

## [5.0.5]

- University: the Examination page is a timeline of every exam, deadline, homework and reading in date order, with today marked and the undated last. The weekly timetable is one general week at the height it needs, with solid class blocks and no scrolling, and the cards are smaller.
- Notebook editor: a note the new editor cannot hold (raw HTML, unknown blocks, heading level 6, styled text) shows a banner with a Convert to the new editor button. It strips the markup that cannot be held, lowers level 6 headings to 5, removes blocks that cannot be held (and says which before it does) and keeps the earlier version in the note's history.
- Switches: a switch toggles when clicked anywhere on it, not only on the thumb.
- API access: tokens, addresses and connection details have Copy buttons.
- MCP library: a connected assistant can list library entries and their tracking, and create a single note, rename it, tag it and set its properties. Contacts are no longer part of the API.
- Radicale sync: the per-item lookup is skipped when the collection was just listed.
- README: the Everyday commands section says that updating also refreshes the curodav-ctl script itself.

## [5.0.4]

- API access: a token holds five separate permissions (read notes, entries and the library; read tasks, events and contacts; read university; edit notes; edit university), each a switch in the token window. A token's permissions can be changed after it is made, from the edit button in its row, and the table shows what each one may do. An app connecting through the sign-in page gets the same switches, and nothing is granted when they are all off. A request outside a token's permissions gets 403, and MCP lists only the tools a token may use.
- University over MCP: with the edit university permission, a connected assistant can save a semester and disciplines, fill a discipline's course sheet and its own fields, set lecture and seminar teachers, add weekly classes to the timetable, add or change a way of evaluating with its exams, set the planned topics, and add readings and homework. Each edit goes through the same checks as the University windows. Reading a discipline now includes its course sheet, topics and the ids these edits take.
- Switches: an on switch fills with the accent color and a white thumb, so on and off read apart in both themes.
- Saving feedback: a switch or dropdown that saves as soon as it changes shows a "Saved" toast once the page is back, and a window's save message (such as "Access saved") stays visible when the page reloads to show the change.

## [5.0.3]

- Notebook editor, leaving blocks: Enter adds a paragraph to a quote, and Enter on an empty line (or Ctrl+Enter anywhere in a quote, callout, timeline, table, code block or list) leaves the block. A second Enter leaves a callout, Enter on an empty timeline item leaves the timeline, and Backspace in an empty callout, timeline item or quote source removes it.
- Notebook editor, lists: Backspace at the start of an item with text takes it out of the list (or one level out when nested), and the list buttons remove the bullets, numbers or checkboxes of the whole list when the list is already on.
- Notebook editor, timeline: the description is optional, and the toolbar adds, deletes and moves items and deletes the timeline.
- Notebook editor, tables: while the caret is in a table, a grip above each column and beside each row selects it and plus buttons at the edges add a column or row. Enter moves to the cell below and adds a row at the end, columns resize and can be aligned left, center or right, and these are saved with the note (legacy alignment is kept).
- Notebook editor, keyboard: Tab and Shift+Tab indent code, Backspace turns a heading into a paragraph, Escape selects any block, Ctrl+A selects the current block before the note, and Ctrl+K, Ctrl+Shift+H, Alt+Up and Down and Ctrl+D link, highlight, move and duplicate.
- Notebook editor, saving: a failed save retries by itself and when the connection returns, leaving with unsaved changes (or with a note too large for a closing request) asks first, and the note is converted only when it is saved instead of on every keystroke. A read-only note shows a banner that says why.
- Notebook editor, adding blocks: typing `/` on an empty line opens a slash menu (headings, lists, quote, callout, timeline, table, code, divider, figure, endnote, link to a note) that filters as you type and works with the arrow keys, Enter and Escape. The toolbar no longer has an Add menu; it only edits what is there.
- Notebook editor, toolbar: the controls for what the caret is in (table, timeline, quote, callout, figure, link, text color) follow the other editing icons on the same row, and start a second row of the same bar only when they would not all fit. Colors and the callout type are chosen from a dropdown. On a wide window the toolbar wraps onto more rows (its bar grows to hold them) instead of scrolling; on a phone, inside such a block, only that block's controls show, with a button to bring the rest back. The timeline's add button reads "+ Entry".
- Notebook editor, hints: every empty field of a custom block (timeline date, title and description, callout, quote source) shows its hint as faint text.
- Journal: the week jump is a navigator like the calendar's, with an arrow to the week before, the open week's name, an arrow to the week after and a "This week" button.
- Page header: the bar has roomier spacing at normal widths; when its controls or title run out of room the spacing is the first thing to shrink, before the title is cut or anything moves into the ... menu.
- Notebook editor, spacing: paragraphs sit closer, list and quote indents share one value, and the legacy table and list stylesheets no longer load for the new editor.

## [5.0.2]

- Notebook conversion: notes written by the former editor keep their content when opened. Lists whose items were stored as plain text no longer open empty, old separate checklist blocks become task lists, a note with an empty table no longer fails to open, a timeline date containing `&` no longer forces the note read-only, and a plain highlight no longer gains an empty class. The round-trip tests cover each case.
- Journal: the week jump (the week before, this week, the week after) now sits in the header bar of a journal note and of a year folder instead of in its own row under it.

## [5.0.1]

- Cards: the University and Library pages use one widget card (a quiet label, a title, a muted line, an arrow that opens something), equal height in a row, with one gradient card at most per page for something urgent. List sections and the course sheet are plain, without boxes.
- University: the space has Overview, Disciplines and Examination (exams and work merged); the Attendance view is gone. A discipline has Overview, Course sheet, Classes (contents and attendance together), Bibliography and Examination. Windows show only the essential inputs, with the rest under Details; an evaluation starts with a name, a weight and the exam date; weekly hours left the course sheet and long names get initials on the timetable.
- Class and exam windows: attendance replaces the delete button as a menu (missed, excused, cancelled, made up, delete); a class shows what it covers and the next class, an exam shows its way of evaluating and every step. Class contents are no longer written into the event description. The header add button on a discipline is a menu for the view that is open, and a new homework asks only for a title and a due date.
- Library: Now (the default) and All are views in the header bar and share search and filters; Now is a grid of covers. Tracking is the status alone. Rating is one rating, or one per criterion when Advanced rating is on in Settings (the overall is their mean). The book window shows title, author, type, status and rating, with everything else, including a file or link, under Details. A work can belong to a series (migration 64).
- Add: the sidebar has one Add button above Settings that opens the find-or-add window; each page's own add button sits in its header, and the add buttons inside pages and empty states are gone.
- Notebook: Citations is a table of title, author and keywords from the Library; entries match inflected words (magazin matches magazine and magazinul, not magazinare); the entry window lists short text and sections first and references last; the journal offers a jump to the week before, this week and the week after; a new note from a subfolder takes the subfolder as its tag; a note no longer asks for an author.

## [5.0.0]

- Library: books, manga, films, series, anime and your own kinds in one place, with status, ratings (one rating, or one per criterion), covers, Find details from public services, tags and shelves, and a Now page of what is being read and watched (migrations 60 to 63).
- Books and manga live in a Calibre library you choose: editions are Calibre books, uploads are formats, and changes made in Calibre or Calibre-Web are read back. An OPDS catalogue serves the books to e-book readers, signed in with HTTP Basic over HTTPS or locally.
- Media lists in open formats: MyAnimeList XML for anime and manga, Letterboxd CSV for films, JSON for everything, and import of the same.
- A note can cite one edition of a work; the bibliography reads publisher and year from it.
- API and MCP read what is being watched and read, with tracking and ratings on citations.
- `curodav-ctl install --library` sets up the book library folder; the TMDB key is kept with the secrets, outside the database.

## [4.9.0]

- University: a setup page with a click-to-add timetable, Exams, Attendance and Work views, attendance (missed, excused, cancelled and made-up classes), entry conditions and grades per way of evaluating, quick disciplines and defaults (migrations 65 and 66).
- API and MCP: personal bearer tokens, an OAuth 2.0 server for Claude connectors (discovery, registration, PKCE, rotating refresh) with consent behind the login, full-text search, read tools, and write tools for notes with a revision check, protected custom blocks and restorable earlier versions (migrations 78 to 80). Settings, API access manages tokens and shows activity.
- Notebook editor saves name their revision: a stale save is refused with a Reload toast, and editor saves keep note versions.
- Modals and inputs: keyboard for dropdowns, menus and pickers, a discard question on unsaved windows, a collapsible split pane, an upload input and one font size in every modal; hint text and reference tables are gone from windows.
- Defaults page for quiet hours, calendar view, event and class reminders, habit reminder, the note tag and where Tasks opens. Spaces choose whether the sidebar lists shelves or tags (migrations 73 and 74).
- Contacts list is A to Z with tag pills and Group by; Tasks group by date sections; global search reaches notes; the Notebook home lists the five most recent notes; the contact form has a plain Birthday field with a Year unknown switch.
- Styles: duplicate card, pill, tag and checkbox rules merged into shared classes and unused rules removed.

## [4.8.7]

- University: the description of a class or an exam can be edited in the calendar and on the task page. The title can too, and a new title is applied everywhere: to every class of the slot, or to the exam's event and task together and to its entry in the evaluation. The edit forms say so under the title.

## [4.8.6]

- Contents: the edit window of a class also holds its date, start and end time and room, and a delete button, so one lecture or seminar can be moved, given another room or removed without touching the rest of its slot.
- Deleting a class, from Contents or from the calendar, now changes the weekly slot itself instead of leaving a gap in it: the earlier classes keep a rule that ends before the deleted one, the later ones become a slot of their own with the same kind, and the timetable still lists one slot. Other repeating events in the calendar behave as before.
- Timetable edits: changing the kind, the day or the hour of a slot after some classes were held no longer leaves the past classes as a second timetable row or drops them from Contents. The held classes stay as they were and the rest follow the new slot. An edit that leaves nothing to change now says so instead of doing nothing, and editing a whole slot before term keeps the class it started from (migration 42).

## [4.8.5]

- University: Other tasks and events on a discipline now lists only what is tracked nowhere else. Repeating events (the timetable), habits, and anything linked to an event or task, such as exam and homework dates, are left out because they show under the timetable and evaluation.
- Evaluation: a way of evaluating has an icon button beside its weight that marks it as an elimination round. The weight is greyed out and left out of the 100% check, and the card says Elimination instead of a percentage. A short notes line under the type and weight holds an estimate or remarks.

## [4.8.4]

- University: the semester window has a Shelf dropdown showing the shelf that holds the semester. A new semester can take over a shelf you already have (its items stay, its tags become the disciplines) or create one from its name, and an existing semester can be pointed at another shelf. Shelves managed by a module or already used by a semester are not offered.

## [4.8.3]

- Shelves: a shelf can be merged into another from its row in Settings or from its own page. Its items and tags move to the destination and the shelf is removed. The merge picker used to post to an address that does not exist, which is fixed.

## [4.8.2]

- Tags: a tag can be merged into another from Settings, Tags. Every item carrying it gets the destination instead and the tag is removed; a shelf keeps at least one tag.
- Safer sign-in: passwords are hashed with 600,000 rounds and older hashes upgrade the next time you log in. Each login is recorded, so logging out ends it and Settings, Your profile has a Sign out everywhere button. The signing secret, password hash and recovery token now live in an owner-only `secrets.json` next to the database, so a backup of the database no longer carries a way to log in (one data step moves them, after a backup).
- Smaller data: banner images are stored as files in a `banners` folder next to the database instead of inside it (one data step moves them, after a backup), and older pre-migration copies beyond the newest three are compressed.
- Curodav names: settings can be given as `CURODAV_...` (for example `CURODAV_DB_PATH`); the old `CC_...` names still work. The login cookie is now `curodav_session`, which logs you out once. New installs keep their data in `~/.curodav/curodav.sqlite`; an existing `~/.command_center_web` keeps working, and `scripts/move_data_folder.py` moves it after a backup. The old app name is gone from the login page and the feeds.
- One description everywhere (README, package files, app manifest) and the README now uses spaces, shelves and tags and explains the name.
- When both the old and the new data folder hold a database, the old one is used and a warning is logged, so an update never opens a stale copy.
- Two stray files (`curodav.db`, `encrypted.data`) are no longer tracked, and a core test now rejects SQL built from strings outside a reviewed list of files.

## [4.8.1]

- University follow-up. A discipline has its own page with the views Overview, Course sheet, Contents, Bibliography and Examination, and the disciplines of the current semester are listed under the University space in the sidebar. The space page shows four widgets and the weekly schedule; the Disciplines view is a card per discipline. The course sheet has Identification, Teaching and Content sections with typed fields, repeatable rows and fields of your own, and a semester has a credits target. Windows save at once and a short toast says what was removed or replaced.
- Examination: exams are replaced by ways of evaluating. A way has a name, a type, a weight, optional components and its own events (a start and an end) and tasks (a deadline), added with the plus button of the Examination page and shown as coloured cards. Nothing is added by itself, so continuous assessment is only a weight. Tasks and events made by hand under a discipline are listed below with edit and delete. Existing exams become ways with one milestone each (migrations 35 and 36).
- Editing a timetable slot changes only the classes from today on, and a toast says that past classes were not moved. The semester is picked and created in Settings, University; the header menu is gone.
- Library: the citation library moved out of the Notebook to its own page with its own sidebar entry, and its pages highlight it in the sidebar. A book has editions, each with a link or a stored PDF, a status, a rating, keywords and a DOI. The list is searched on the server with full-text search and pages by keyset, a duplicate is caught before saving, deleting a book shows where it is used, and a discipline's bibliography points at library books with a page or chapter (migrations 34, 40 and 41).
- Modules are turned on and off in Settings, General. `CC_MODULES` still forces one on for a run.
- Updates are safer. The migration runner refuses a database that a newer release has migrated, backs up with SQLite's own backup, rolls a failing migration back and names the backup. `curodav-update` (the same as `curodav-ctl update`) tries the pending migrations on a copy of the database first, snapshots the data, and rolls code and data back if the health check fails. `curodav-update --revert` restores that snapshot together with the previous release.

## [4.8.0]

- University module: turn it on with `CC_MODULES=university`. Settings, Modules, University describes a semester: its dates and class end date, its disciplines (a tag each, with colour, icon and teachers) and, for each discipline, its timetable, syllabus, exams and readings. Classes are real repeating events, an exam is a task plus an event, a reading is a task, and a teacher is a contact. Anything that creates many rows shows a preview first. The University semester or a single discipline exports to and imports from a versioned JSON file through the system's own Export data and Import data windows (Settings, Data), as a separate data type; the University pages carry no import or export buttons.
- Study page: the page of the space shows four small widgets (the next examination, the next two homeworks, the next two tasks and how much of the semester is left) above the weekly schedule. The schedule is the timetable, not a calendar week: weekly classes take the whole width of a day, odd-week classes the left half and even-week classes the right half, and nothing is highlighted. The page has only the views Overview and Disciplines, no Agenda or Board, and no settings button; the semester menu in the header leads to the University settings.
- The Back chevron in a modal header now goes back to the previous window instead of leaving the page.

## [4.7.0]

- Modal windows: every modal is now built from one skeleton, so the same things sit in the same places. The header has the Back arrow (only when the window was opened from another), the title and the close button. The footer has Cancel or Done on the left, then one Archive and Delete button, then the one filled button on the right. Back always returns to the previous window and Cancel always closes. New objects say Create and existing ones say Save. The Settings pages and a few special dialogs keep their own layout.
- Archiving is manual: a shelf deadline no longer archives the shelf. Archive and Restore are the only ways, and restoring keeps the deadline.
- Tasks and events link to each other with a kind (related, work session or exam). The task edit window has a Linked events field and the event edit window a Linked tasks field, and both detail windows list the links. One data step names the kind of existing links (it takes a backup first); work session hours, difficulty and titles are untouched.
- Groundwork for modules: a shelf can be marked as managed by a module, which makes it read only in Organise and refuses changes from anywhere but that module's own settings, including from sync and the API. Modules can register their own page type and Settings entry, and a University module exists in the code but is off and shows nothing. A new data step adds its tables.

## [4.6.2]

- Repeating events: every occurrence now carries the event's tags, so the tag colour shows on all of them, not only the first. Occurrences added later copy the tags too, and a data step fixes existing series (it takes a backup first).
- Tasks list: tasks are grouped under their shelf, with a sub-heading per tag when a shelf has several. A shelf header is plain text linking to the shelf page, and tag pills link to that page filtered by the tag. A date due within two days, or overdue, gets a small exclamation mark and red text.
- Notebook: a shelf folder shows a sub-folder for each tag its notes carry, and a sub-folder lists only that tag's notes.

## [4.6.1]

- Tags: each row of the Tags table has a Move action that opens a window to file the tag under another shelf. Items keep the tag and follow it to the new shelf. A shelf keeps at least one tag, so its last tag cannot be moved.
- Projects are now tags: every remaining project becomes a tag on a new shelf called Projects, which takes the farthest of their deadlines. The Projects table in Settings, the Convert to project action and Auto shelves are gone, and any shelf can have a deadline. One data step runs at the first start (it takes a backup first).

## [4.6.0]

- Spaces, shelves and tags: groups are now called spaces and labels are called shelves. A shelf belongs to one space and holds one or more tags; a tag is the only level you put on an item. One Tag dropdown replaces the Label and Project pickers on tasks, events, notes, contacts and transactions. It only picks existing tags, and tags are made in the Tags section of a shelf's edit window, where each tag has its own name, colour and icon. The first tag of a new shelf has the shelf's own name.
- Tags look their own: pills, agenda icons, board cards and calendar colours use the tag's colour and icon, and tag pills never link anywhere. A shelf page groups its tasks by tag and has a tag filter; the Calendar and Contacts filters list tags. Settings has a Tags view under Organise listing every tag with its shelf, look and use.
- Projects are retired as a model: a deadline sits on the shelf, and a passed deadline archives it once a day. A shelf is Active or Archived, restoring clears the deadline, and the shelves and contacts lists have a Show filter (Active, Archived, All).
- Habits are marked by their own flag instead of the Habit label, and the Habit label setting is gone.
- Finance: transactions and scheduled transactions use the same tags. Old finance tags move under a Finance shelf in the space Personal. The finance tag tables, the old unused tags and projects tables are removed.
- Settings: Calendar is a subsection of Modules, one page with Holidays and Sleep & Leisure as views of one table. Bulk edit of tasks, notes and contacts picks tags.
- Events and phone: the edit window of an event is one form with the event fields on the left and the series rules on the right and a Save button with a scope menu; the All day row is simpler; the phone calendar has short labels, an in-grid scroll and an agenda list; task and note rows in agendas are coloured by their first tag.
- Sync: reading a contact list takes one request instead of one per card, and published lists push only the items that changed.
- Data: three data steps run at the first start (they take a backup first): tags tables, habits as a flag, finance tags and old tables removed.

## [4.5.1]

- Page views: the Overview of a group, label or project is a quiet summary (open, overdue, due today, this week; a progress bar on projects), a Next row (next event and next three tasks), then what is happening (open tasks by status, overdue, deadlines needing attention) beside what belongs (labels of a group with open and overdue counts, contacts, notebook). The old card stack is gone. The Agenda view is the Secretariat list scoped to the page, 30 days ahead with overdue tasks, events and label deadlines, and no habits.
- Kanban board restyle: title first, one meta line (due date, project, label icons) that is left out when empty, a calmer column header (status pill and count pill) and roomier spacing. Label and event icons now sit in small icon-only pills instead of loose colored glyphs, on the board, the Overview and the Agenda.
- Phone: the header is a flat bar, the find-or-add matches sit under the title, and the bottom bar holds menu, home, add and settings.
- Notebook: no automatic fallback to the old editor; labels and projects show their folder readme and an agenda card.

## [4.5.0]

- Kanban cards: a short banner strip on top (the project's banner or color, else the label's), label icons next to the title and the project always as a pill; clearer card borders and a lift on hover.
- Bulk edit of labels and projects also sets group, end date (deadline for plain labels), removes it, and archives or restores. Tables with row checkboxes get a select-all checkbox in the header.
- Header bar: no page icon, bare sidebar and back buttons, one glass look for secondary controls, an accent quick-add and a search button on the right, and a view switch next to them. Search and New leave the sidebar; Planner and Habits leave it too and become views of Calendar (4 weeks, Day, Plan) and Tasks (List, Board, Habits). Tasks has a Board of all open tasks.
- Home, groups and labels get three views: Overview (at a glance, labels in a group, agenda, contacts, notes), Agenda and Board. The per-label widget dashboard and Secretariat page types no longer apply to labels and groups.
- Settings: the hub lists five pages (Account, Preferences, Organise, Modules, System); each page switches between its subsections with the header views (for example Organise: Labels, Groups, Projects, Holidays). The search box is gone. The Page type field is gone from label and group forms.
- New window: the plus button and Ctrl+K open one window with the task or event form on the left and what is coming up (or the matches for the title you type) on the right. Contacts and labels are added from their own pages. Label and Project share one row in every form. Every header has a back chevron (to the parent page, or Home), and Home shows a home icon. The header search button is gone, the sidebar toggle of Notes sits next to the plus, active views get an underline, and Home has no views, filter or edit button.

- Page header: one flat bar fixed to the top of the window at full width and 56px tall at any width, with the sidebar beneath it and its toggle first in the bar. Controls that do not fit move into a ⋯ menu; the Notes editor toolbar sits flat under it, each row on one line.

- Timing tracking, kept small: the app times startup, the Radicale sync and reminder ticks, the main pages (Home, Tasks, Calendar, Contacts, Notebook) and, in the browser, the Notebook editor (opening, typing lag, change handling, saving). Only daily totals are stored in the local database for 30 days; nothing leaves the machine. The log stays quiet for a single slow moment and warns, once a day per item, only when something is slow often, much slower than the week before, or extremely slow. Settings > Logs shows a Timings table with a trend.

- Notebook editor: notes now open in a new editor (Tiptap) with standard mouse, selection and arrow-key behavior, markdown shortcuts as you type (`#`, `-`, `>`, `[ ]`, `**bold**`, `> [!tip] `, and so on) and a toolbar under the header. Quote, callout, timeline, divider, tables, figures, endnotes, `[[` links, mentions and the outline are ported. Markdown is recognized the way Obsidian does it: pasted Markdown becomes blocks (headings, lists, task lists, tables, callouts), and `**bold**`, `*italic*`, `~~strike~~`, `==mark==`, `` `code` `` and links are found anywhere in a paragraph, whichever marker was typed first and however long ago. The editor stays minimal: block colors, text alignment and merged or colored table cells are dropped on the first save. Only a note with markup the editor cannot hold (raw HTML blocks) opens in the old editor; `?editor=legacy` forces it. The toolbar icons are Lucide font characters. Stored notes keep the same format, so search, links and Markdown export are unchanged. The editor bundle is built from `tools/editor-bundle` and committed.
- Icons as text: Lucide's icon font is bundled; the `:` picker inserts the icon as a character that can be typed and pasted, and callouts draw their icons from the font.

## [4.4.5]

- Fix: the first Radicale sync no longer runs before the app opens its port. With a working Radicale and many published items it could take minutes, so the deploy health check failed and `curodav-ctl update` never finished. It now runs in the background thread alongside normal use.

## [4.4.4]

- Radicale: requests to the server time out after 15 seconds, so a hung Radicale can no longer block the background sync and delay shutdown or a deploy's health check.
- Phones: the header strip is 46px tall (was 56px, or about 72px without a banner) and always as tall as its tallest control, so a wrapping row grows instead of clipping; pages without a banner use the same single row.

## [4.4.3]

- Radicale: when the connection fails at startup (wrong credentials or server down), the background sync no longer starts or claims to run, and a rejected login logs one clear line with the URL and user instead of a traceback.
- Fix: events, tasks and contacts with `::` or other unsafe characters in their ID (birthday events) are stored under a safe file name, so Radicale accepts them.
- Fix: a repeating task with no start or due date no longer publishes an invalid repeat rule.
- Fix: in the four-week and month views, holding an event or bar for a moment lets you drag it to another day on a phone; a swipe still scrolls.

## [4.4.2]

- Repeating events: choosing "Apply changes to" comes first in the edit form, and while it says "This event" the recurrence, holiday calendar and weekend fields are locked, so saving one occurrence never changes the series. Changing the rule with "This and following" or "All events" asks for confirmation, since it rebuilds the affected events.
- Fix: changing the rule of "All events" from a later occurrence no longer deletes the earlier ones; the series keeps its first date.
- Holidays: adding, changing or removing a holiday in Settings, or changing a series' weekend or holiday settings, now updates its existing events (events moved or deleted by hand are left alone).
- Fix: extending an open-ended series no longer copies a single renamed or relocated occurrence into the new events; a day shift that would break an every-other-week rule is refused.

## [4.4.1]

- Entries: every section (the short text, each field of the kind, and each extra section) has one bibliography reference with its pages, or the page's address for a web page, shown under its text in the entry view. The general reference list stays only on entries that already have one, and the citation view still lists the entries that cite it.

## [4.4.0]

- Notebook figures: the image block is now a figure with a grid of up to 12 images in 1 to 4 columns, mouse resize and drag to reorder, a caption, source line and optional "Figure N." numbering edited in the block menu, and lazy-loaded downscaled images. Old image blocks load as one-image figures; Markdown export includes the caption.
- Notebook tables: the + button is replaced by hover strips on the bottom and right edge; column, row and block menus are compact icon toolbars with short dropdowns; columns wrap between words instead of splitting them.
- Notebook menus: the block menu uses icon rows for alignment, heading level, divider style and Duplicate, Move and Delete; the endnote menu is icon-only; the wikilink picker no longer leaves a placeholder behind.
- Timeline: a color per timeline, the line stays between the circles when dates are shown, dates share one column width.
- Editor fixes: a heading's handle sits level with its text; dividers are as tall as an empty block with spacing; menu changes on dividers, quotes, callouts and timelines now save and undo as one step.
- Entries: each reference is one row with a single-choice citation dropdown and its start and end page; a + button adds another row. A reference to a web page citation takes the page's address (http or https) instead of page numbers and shows it as a link.
- Banners: the header banner is exactly 12:1 at every desktop width (no 56 to 88px clamp); on phones it keeps a 56px minimum so the controls fit.
- Notebook images and saving: figure pictures are kept once in an image store (a 15-photo note went from 7 MB to under 300 KB and from a 6.7 second save to 0.3 seconds); entry detection is about 45 times faster; saves send nothing when nothing changed and happen when the page is left. Existing notes convert when opened.
- Notebook consistency: one nine-color palette for inline color, tables, quotes and timelines; one wikilink picker for the toolbar button, the slash command and `[[`; alignment only in the block menu; one icon-row style across notebook menus.
- Editor: the dotted drop line shown while moving a block no longer stays behind after the drop, a cancelled drag or a mouse released outside the window.
- Tests: a green run leaves no files in the temp folder.

## [4.3.1]

- Banners: the header banner is 12:1 (the crop shape), at most 88px and at least 56px tall; header icons and buttons line up and stay on one row on phones.
- Entries: each reference links to its citation and can carry a start and end page (migration 17).
- Citations: a view modal; the main author sits near the top of the edit modal, other authors at the bottom, with labelled first and last name boxes. Entry and citation view modals share one sectioned layout.

## [4.3.0]

- Mobile: the header and bottom navbar stay put on every page and only the content scrolls. Task rows and the Sleep & Leisure table no longer overflow. In the planner, a touch hold of 250 ms starts moving an event, and a swipe still scrolls.
- Settings: Taxonomy & Data is split back into Labels, Groups, Projects and Holidays pages; transaction tags moved to Finance accounts and frontmatter fields to Notebook settings, where Entry types and fields share one table card with a toolbar and view dropdown. Data & Maintenance is reorganised into Backups, Export and import, Cleanup, Connection and a Danger zone.
- Logs: one thin card per distinct message with a count and a copy button; each filter shows only its own category.
- Projects: an "Auto labels" field applies labels when the project is added to an item, live in the modal.
- Contacts: Relations shows a repeating event as one row with its rule, next date and more dates.
- Published lists: "everything" now includes habit tasks and leaves out archived and draft contacts.
- Banners: crop ratio is 12:1 and the header height follows it, between 56px and 88px.
- Terminology: one Standard / Playful setting (replaces two); playful wording now also covers empty states, some toasts and the greeting.

## [4.2.0]

- Notebook: notes now live in generated folders (by project, then label, plus Unfiled), with gradient folder icons, a Contacts-style list per folder, pinned notes on the Notebook home, and a Back button. Folders sort by date created by default. A note has at most one label and one project (migration 10 merges extras and keeps a report).
- Weekly Journal: one note per week (`2026-50`), grouped by year, with a week strip always visible.
- Entries: glossary terms became entries with an editable kind (Settings > Notebook), per-kind default fields and extra boxes, dotted links with hover cards and a view modal, and a sidebar list grouped by kind.
- Citations: more complete academic fields, a Chicago and Academia Română format setting, a folder-style list with search, filters and sort.
- Editor: `[[` and slash wikilinks with a better picker, markdown shortcuts on already-written text, a manual Timeline block (rich title and description), more spacing between blocks, better arrow keys in tables and lists, Markdown export, and note-level undo kept.
- Tasks: a compact read-only list grouped by project, then label; the status dropdown is the only inline editor. Transactions no longer have a status (all are posted).
- Fixes from the audit: one empty-state component, toasts for errors, single modal window, server-side input validation, a friendly 404 page, an error log with a live view in Settings > Logs, row menus working after in-place refreshes, and the Entries header staying on one row.

## [4.1.2]

- Fixed the Add new modal: changing the data type from its dropdown did not switch the form, because the open dropdown lives outside the modal. A test now covers it.

## [4.1.1]

- Repeating events are now real events: every occurrence is its own event in a series, so each one can be edited, moved or deleted. Edit and delete ask whether the change applies to this event, this and following, or all. Dragging an occurrence moves only that one, with a toast offering to move all future ones. Open-ended series are extended automatically each day.
- Migration 9 turns every existing repeating event (with its cancelled and moved occurrences) into a series of real events, with a copy of the database made first. Events that arrive from CalDAV or an imported file become single events.
- Planner: the unscheduled count is gone and the All day sidebar rows show a color dot and the title.
- Transactions: the ledger is plain rows (no section headings or fills), more compact, with edit icons on hover.
- Notebook: pills on the Browse page are bold; a small space after headings.

## [4.1.0]

- Transactions is now a monthly ledger: a month mover and an accounts filter in the header, then income, total income, expenses, total expenses, profit and savings. Transfers move money between accounts without appearing in the table. The Overview page, labels, groups and projects on transactions, and the other filters are gone; tags stay.
- Notebook editor: minimal rounded table grips, Alt+arrow cell moves, tables fill the writing area; distinct heading sizes, numbers only in headings and more space before them; delimiter as tall as a text line; compact popover with one font and icon size; `:` icons as inline text glyphs; typing `[` opens a ranked document picker (same project, same label, then A-Z); Markdown typed live (bold, italic, strike, code).
- Selected blocks can be deleted with Delete and dragged as a group by a grip beside the selection; dragging across list items selects the list block.
- Planner and calendar: items that have ended turn gray by the current time; the all-day row moved into the planner sidebar as a second view; fast double clicks on next and previous week no longer repeat the same week.
- Agenda rows: icon, title, and day and hour at the far right, no label pill, past items gray.
- Glossary: one-line description column, custom titled text sections per term (not shown in the sidebar), references limited to citations and searchable, editor sidebar numbered, alphabetical and clickable.
- Document properties: labels and project as two dropdowns on one row; Kind as a dropdown.
- Quick add: a Type dropdown beside the title replaces the tabs; date and template rows are full width.
- Mobile: Add new in the sidebar drawer; dropdowns and sheets no longer hide behind the bottom bar; dark colors for the installed app's system bars.
- Fixed pending transaction pickers on added rows and hid empty work sessions in the task view.

## [4.0.2]

- Removed a stray package file that was committed with 4.0.1 by mistake.

## [4.0.1]

- Finance: Duplicate on every transaction row; amounts colored; dates as "05 Apr"; the type shown as an icon left of the description; accounts as pills with a short abbreviation set in the account form, used throughout.
- Finance overview in two columns: one 6-month line chart (savings on its own right axis, income, expenses, profit; empty lines hidden), a spending pie, and an income pie when there is more than one income label. Average spending and cash runway shown when there is no income.
- Transaction tags are free-standing (no group) and carry a color and icon, chosen in the Look picker and shown as pills.
- The Look picker is a color row above a scrollable category sidebar and icon grid, covering the full Lucide library with search.
- Light theme uses soft pastel label colors; eight new colors (coral, amber, sage, sky, violet, plum, rose, sand); thin themed scrollbars everywhere.
- Fixed: the page scrollbar that came back on pages that scroll inside themselves (the icon library sheet was visible), bulk select in Taxonomy & Data, and scroll position lost on partial region refreshes.

## [4.0.0]

- Notebook templates: frontmatter cleanup, a Templates page, and a New note modal with a template picker (type, labels, project and frontmatter set at creation; also a Note tab in the sidebar New modal).
- Personal finance: accounts in Settings, transactions in quick add, overview and Transactions filters (period, label, custom range) in the header bar, CSV import, tags, and a finance export in Settings.
- Scheduled transactions: pending one-off and recurring transactions, linkable to a task, with type-dependent account rows.
- Import and export: notes as Markdown (endnotes as footnotes), finance, citations and glossary, with a supported-data table in each dialog.
- Event edit modal reworked: full-width recurrence, Format on its own row, "This occurrence" as date and time.
- Input laws applied app-wide (labels, one font size, no spinners, equal heights, switches); full Lucide icon library with a 16px minimum.
- Code health: db and dashboard router split into packages, numbered migrations, backend core tests, size-limit test.
- Notebook Browse keeps the page header title weight.

## [3.9.2]

- View modals are read-only: every part is a header with its information below it, no card styling and no editing. Event occurrences are cancelled, moved or restored from the event's edit modal.
- Work sessions are rows in the edit modal (title, hours, difficulty, start and end), saved with the form's Save; the view modal only lists them.
- Archive and Restore are one icon-only button in the edit modal's footer, and nowhere else.
- A contact carries one label and one project; contacts are grouped by label.
- Groups & Labels widget: no deadline, no progress bar; one "Attention needed" pill when a task is due this month.
- Boxes that share a row in a modal never wrap.
- The date picker stays open when you change month.

## [3.9.1]

- The event form's Format dropdown (In person, Online, None) is visible again, with Location or Meeting URL beside it.
- Recurrence Ends has an "At project's deadline" option when the chosen project has a deadline.
- The contact avatar in the view modal is 70% of the banner height with a 20% top margin.

## [3.9.0]

- Settings: every subsection is a page again (Taxonomy & Data stays), Notebook and Frontmatter are one page, the Database, Backup and Sync cards live in Data & Maintenance, and the top of Settings shows the app banner with its version and release title.
- Release commits and GitHub releases carry a short, catchy title; the Settings banner shows it.
- Icons inside pills are 1.2em.
- Notebook: the sidebar shows only the add button for its current view; the inline toolbar icons match in size; `:` opens the icon picker at once and the icons sit level with the text; block Color on text blocks colors all its text like the inline tool, with the same swatch grid; the Type column shows the type's icon, color and case.
- A dropdown with one pick shows that item's name instead of "1 selected".
- README and SECURITY brought up to date for the Notebook, Secretariat and password recovery.

## [3.8.0]

- Settings > Taxonomy & Data: labels, groups, projects and holidays in one table with a view dropdown in the header; switching swaps only the rows.
- Labels, projects and groups can be duplicated into a pre-filled create modal, and labels and projects can be archived and restored from the row.
- UI rules audit: one search component, custom dropdowns replace native selects, modal footers, core tests.
- Contact photo: the avatar in the contact modal opens the upload modal.
- Sections pages hide empty sections and no longer show New document; unscheduled work rows fit two lines.
- Secretariat section headings are larger and have no icon.
- Calendar and contacts label filters offer groups first, then labels; picking a group filters by all its labels.
- Agendas show a recurring event once, at its nearest date, with a repeat icon and a tooltip counting the remaining occurrences.
- The phone status and navigation bar colors match the page background in both themes.

## [3.7.0]

- Notebook Browse is a table with load more, bulk edit and bulk delete, and filters that toggle on and off.
- Editor: inline tools, text and background color, a More menu, markdown paste and block color and duplicate. Undo loads the saved document first, updates in place and keeps its history between sessions.
- Endnotes are created from the inline toolbar, are rich text, and each has a menu to generate a citation.
- Tables are a first-party spreadsheet-like block: merged cells, header row and column, sorting, cell colors, simple formulas (text, joining with &, comparisons, IF, AND, OR, NOT, ranges) and markdown, TSV and CSV paste and export.
- Mentions: `@` for contacts, `$` for tasks and events and `:` for icons, in text, tables and formulas.
- Glossary: an Auto-fill button attaches every term found in the document.
- Properties: each Settings > Notebook field gets an input for its type and is validated when saved.
- Search contents: find and replace across notes with a preview first, a per-note choice and a warning toast when more than five notes change.
- One rule for floating menus and bars: they close on an outside click, Escape, or when another opens.
- Password recovery: the recovery token is no longer shown in Settings. `curodav-ctl token` prints it (`--new` replaces it) and `curodav-ctl password-reset` uses it; a new password needs at least 8 characters.
- Touch devices: long-press a row to select it instead of using checkboxes, and the phone status bar follows the light and dark theme.

## [3.6.0]

- Home, groups and labels can each show as the Secretariat, Sections or a dashboard. Home defaults to the Secretariat, which hides empty sections, lists events today, tasks due today and this week on the left and other reminders on the right, shows label pills, and keeps completed tasks until the day ends.
- Work sessions have a title, an hours estimate and a difficulty. The Planner has an Unscheduled work sidebar.
- Contacts have a pseudonym, a role and an honorary title, and each published contact list chooses which name it syncs.
- Task and event details describe repeats in plain words instead of the raw rule.
- Label views list habits due today in the agenda, show eight items, and have an Archive button.
- `./run.sh skipauth` skips the login for a local run only, and refuses to start over a stale server.
- Date-dependent tests read the injected clock.

## [3.5.0]

- Settings: General, Your Profile, Notifications, Appearance, Data & Maintenance and Notebook open as modals that stay open while a setting saves. The Database, Backup and Sync status cards now sit on the main Settings page. Notebook settings split into Notebook (sidebar layout) and Frontmatter (custom fields).
- Bulk select: buttons are icon-only with tooltips, and an Edit button changes the same fields on every selected row (tasks: status, dates, repeat, labels; contacts: label, organization, title; labels: color).
- Habits and Contacts share one section heading; cards share title, body and footer parts; amount habits use the same check button as other habits and show their count in the row.
- Contacts field: type a new name to create a contact straight from a task or event.
- Password recovery: Settings shows a recovery token, and `curodav-ctl password-reset` (or `scripts/password_reset.py`) resets the login with it. Local dev builds can clear the stored login with `--dev-clear`.
- Tests: files renamed by feature, rules about assets and templates moved to core tests, and tests that asserted on CSS, script or template text removed.

## [3.4.0]

- Shared interface components: round radio and square checkbox, named input
  components for every form control, one empty-state component, one pill
  look, a shared drag-and-drop upload zone, and icon-only header buttons
  with tooltips. Placeholder text is gone from forms (search boxes use a
  magnifier icon instead); the contact form's address parts have labels.
- Dropdowns: search turns on automatically above seven items, and a long
  dropdown that can add items merges search and add-new into one box.
- Modals keep a back-stack: Escape and Cancel walk back through the modals
  you opened.
- Contacts: a new contact is a hidden buffer contact from the moment the
  form opens, so its photo can be uploaded and cropped before saving; the
  photo can be re-cropped later from the upload modal. Tasks and events have
  a Contacts field, and a contact lists the tasks and events it is involved
  in.
- Event and accent colors are checked against both themes for readability;
  dark-theme fills are lighter, with dark text.
- Test suite reorganized (dashboard, auth and offline-sync areas) with new
  core tests for the interface rules.

## [3.3.0]

- Added Notebook, a new block-based note-taking module (Editor.js, vendored
  with no CDN dependency) -- a top-level nav destination with its own All
  Documents view, organized through the existing Groups/Labels system
  (not folders): a Notebook dashboard widget lists a label/group's
  documents, with a "New document" action that pre-attaches the current
  label and opens straight into the Editor. Document content autosaves;
  title and delete are plain, no-JS-required forms.
- Removed the old quick-capture `notes` feature outright (no migration --
  nothing had real data in it) -- absorbed into Notebook instead. Its
  router, table, and search/quick-capture/command-palette integration are
  gone.

## [3.2.0]

- Command palette and full search page: past events no longer clutter the
  default empty-query browsing view (`exclude_past_events`, whole-day
  cutoff) -- a real typed query still surfaces them, and the relation-
  picker mode (for_task/for_event) is untouched.
- Command palette rows and search-page results collapsed from two lines
  to one: title and subtitle now sit on a single flex row with a "·"
  separator, truncating the title first instead of always wrapping to a
  second line.
- Dropped the `.main-shell-body` `margin-bottom:6dvh` outright (and the
  Dashboard-only `--flush` modifier that had opted just Dashboard out of
  it) -- the same "veil that hides content" symptom reported for
  Dashboard on 2026-09-24 was confirmed across Tasks/Contacts/Notes/
  Habits too.
- Removed the top border between contact list sections (label groups).

## [3.1.0]

- 24 more flair ids: 18 real event-type icons (bills, delivery, doctor,
  flight, hotel, interview, online classes, party, photography, shopping,
  studying, trip, tv, video call, vote, ...), `restaurant` split out of
  `dinner` as its own id, and 8 scenery/color backgrounds (university,
  museum, mountain, sea, sky, wood, ...).
- Months and seasons are matched by an object's own due/start DATE, not
  by keyword against its name -- a new month tier (`db.MONTH_BANNER_
  SCOPES`, one tier more specific than the existing season tier) joins
  the app's existing season fallback. Both tiers now also read an
  operator's `flairs_dir` as their default photo source (drop `july.jpg`/
  `summer.jpg` in directly, same as any other flair), falling back from
  an explicit banner-editor upload on that scope.
- A task/event's own flair match now also tries its description, as a
  backstop when the title alone matches nothing usable -- title stays
  the dominant signal, description never outranks a real title match.
- New Settings > Flairs page: shows how many of the ~106 known flair ids
  currently have a photo configured, and a bulk-upload dropzone accepting
  a `.zip`, a whole folder, or several photos at once -- a zip's contents
  are smart-filtered by filename at any depth, with a result summary
  reporting anything skipped and why.

## [3.0.0]

- Habit/task "mark done" checkboxes consolidated onto one shared component:
  the Habit Check-in widget, the Agenda widget's habit and task rows, and
  the Calendar day-grid's all-day habit chips all now share the same
  toggle/quantity/avoid form markup, sizing, colors, and hover styling
  instead of four hand-rolled copies.
- A checked-off task or habit stays visible (checked, struck through) for a
  short grace period instead of disappearing the instant a widget re-fetches.
- Fixed a habit check-in not refreshing sibling Dashboard widgets that
  also showed the same habit (e.g. Habit Check-in staying stale after a
  check-in from the Agenda widget) until a full reload.
- Widget row title size/weight, checkbox sizing/hover, and the week
  strip's "today" cell fill unified across widgets.
- Unscheduled Work row tightened; the "Labels in this group" widget always
  renders as a card grid now (Groups & Labels style), with square card
  sizing and padding fixes.
- "Labels in this group" is no longer a separate, always-pinned full-width
  widget. A group's page now gets the same 25/50/25 layout Home has --
  quarter-width Today, half-width At a glance/Upcoming stack, and its own
  label list in a quarter-width third column instead.
- Edit label / Edit group are icon-only square buttons now, pinned to the
  right edge of the page header's actions row.
- Contacts/Labels bulk delete now refreshes the page's live region in
  place instead of a full reload (`CCBulkSelect`'s new `changeType`
  option, same claim protocol every other async-CRUD mutation uses).
- Tasks table label pills link to the label preview again, now that the
  Labels cell is a plain read-only cell rather than an editable dropdown
  trigger a link couldn't nest inside.
- Event markers everywhere (label preview modal, label/project Agenda
  cards) finished moving from a plain color dot to a colored `calendar`
  icon (`widget_event_dot` renamed `widget_event_icon`).
- Widget "Limit" field's default and its `0` (no limit) cap both lowered
  from 20 to 8.
- Fixed a crash opening a group's page (`TypeError: 'NoneType' object is
  not iterable`) from an incomplete `_filtered_tasks` edit.

## [2.9.0]

- Docker Compose deploy path (`deploy/docker/`): an alternative to
  `curodav-ctl`'s systemd install, app + Radicale as containers.
- README: app icon and screenshots, a new Docker Compose install section.
- Fixed `uv.lock`'s workspace manifest, stale since the v2.8.0
  `command-center` -> `curodav` rename -- `uv sync --frozen` (used by both
  the new Docker build and `curodav-ctl`'s own install/update) was failing
  outright with "Missing workspace member `curodav`".

## [2.8.0]

- Settings notifications reworked onto its own dedicated page; accent-color
  and banner pickers redesigned.
- Unscheduled Work panel redesigned, plus a "Labels in this group" widget.
- Row hover, header icons, and habit check-in styling standardized to one
  shared token across the app.
- Default banner/avatar photos restored as an operator-supplied, keyword-matched
  "flairs" system instead of bundled copyrighted images (see the Wiki's
  [Flairs](https://github.com/istorie-petru/curodav/wiki/Flairs) page).
- Icon set reverted to Lucide stroke icons.

## [2.7.0]

- Habits: amount habits, one Notifications settings page, per-habit reminder
  time, compact rows with a history panel, an approved edit-modal redesign.
- Calendar/Labels/flat-UI audit fixes merged: contrast, headers, now-line, day
  popover, agenda, label rail titles and icon fallback, banner icon chip.
- Typed date/time fields replace the old range picker app-wide.
- Contacts: single label per contact, grouped rows, a real archived flag.
- Groups: rename + member checklist, a dedicated dashboard widget.

## [2.6.0]

- Habits rebuilt as a dedicated feature: its own page, detail view (month
  calendar, day notes, log-a-day), amount units and avoid habits, vacation/
  pause, strength score and insights.
- Web Push notifications: VAPID subscriptions, a reminder scheduler for
  events/tasks/habits/sleep, configurable reminder types and a morning digest.
- Labels reorganized into modules: one page per label, old URLs redirect,
  text groups get their own pages, label preview modal.

## [2.5.0]

- Relative-date shorthand (Tmw/Yest), the card UI model removed app-wide in
  favor of flat pages, icon set swapped to Material Design Icons, design
  tokens tightened.
- Responsive tables via container queries; image editor aspect-ratio locking.
- Habits: first slice of the current model (a shared habit view over a
  habit-labeled task, schedule-aware streaks, a visible heatmap).

## [2.4.0]

- Contacts and label-color polish across task/event dots.
- Modal header restyle: circular close button, banner carries into edit.
- Labels table: grouped-row coloring and inheritance fixes.

## [2.3.0]

- Deploy hardening: `curodav-ctl` install/update reliability fixes, Radicale
  auth rate-limited via nginx.
- "Spaces" reworked into a labels-as-membership model (superseded again in
  2.6 by the label-modules rework).
- Published Lists gained negative (exclude) label filtering.
- Contact photos served transcoded to WebP regardless of source format.

## [2.2.0]

- `curodav-ctl` automates the DAVx5/Radicale public-access setup end to end.
- Published Lists' public URL fixed.

## [2.1.0]

- Settings reorganized: a merged Data & Maintenance hub, holidays and sleep/
  leisure time blocks moved onto the grouped-list + modal pattern.
- Kanban drag-and-drop, a reworked Calendar/Planner, Contacts field parity
  work, the bulk-actions bar relocated out of table headers.

## [2.0.0]

- The audit-fixes gate that closed out the 1.x series: a large pass of UI/UX
  fixes across Calendar, Dashboard, banners, published lists, and Settings.
- Deploy scaffolding for public CalDAV/CardDAV access (Cloudflare Tunnel +
  Radicale + nginx).
- README rewritten for first-time installers.

## [1.9.0]

- Tasks table pagination.
- The Schedule module and its University Space section removed entirely
  (superseded by ordinary recurring Calendar events with odd/even-week
  support, shipped in 1.6).

## [1.8.0]

- Offline-first PWA: installable app shell, a local IndexedDB mirror and
  write path, and tombstone garbage collection for the sync engine.

## [1.7.0]

- Information architecture rework: dedicated Today and Week planning
  surfaces (both later folded back into the Dashboard and Calendar once
  those covered the same ground — see 1.9's notes and the Wiki's
  [Feature Map](https://github.com/istorie-petru/curodav/wiki/Feature-Map) page).

## [1.6.0]

- Configurable recurrence terminology, manual per-occurrence recurrence
  exceptions, generalized holiday calendars, classes linked as project
  labels.

## [1.5.0]

- The deadline-vs-work-allocation distinction: a task's due date and its
  scheduled work sessions are explicitly separate concepts.

## [1.4.0]

- Work allocations (scheduled work sessions) and the project week calendar.

## [1.3.0]

- The project-enabled label stack: a project is a label with a date range,
  not a separate entity.

## [1.2.0]

- The task model settled: flat tasks plus work allocations, subtasks
  removed outright.

## [1.1.0]

- Virtual and derived task states (later replaced by the simpler, purely
  temporal derivation described in the Wiki's
  [Feature Map](https://github.com/istorie-petru/curodav/wiki/Feature-Map) page).

## [1.0.0]

- First stable release of the FastAPI webapp as the sole client: home
  dashboard, calendar, tasks, contacts, habits, and the universal label
  system.
