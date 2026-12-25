/* The browser's client of Curodav's API: a method for every call of /api/v1, with a token of this page's own. Written by scripts/build_api_clients.py from api/openapi.json. Change the server's routes and models, not this file.
   Types: curodav-api.types.js. canon: 23. Spheres and the ecosystem */

/** operation: [method, path, what it sends, what it gives] */
const OPERATIONS = {
  addFeed: ["POST", "/feeds", "json", "json"],
  apiDocument: ["GET", "/openapi.json", "", "json"],
  apps: ["GET", "/apps", "", "json"],
  artAddBoard: ["POST", "/media/art/boards", "json", "json"],
  artAddLink: ["POST", "/media/art/links", "json", "json"],
  artAddRule: ["POST", "/media/art/rules", "json", "json"],
  artAddVersion: ["POST", "/media/art/items/{uid}/versions", "form", "json"],
  artBoardItems: ["PUT", "/media/art/boards/{uid}/items", "json", "json"],
  artBulk: ["POST", "/media/art/bulk", "json", "json"],
  artChangeBoard: ["PATCH", "/media/art/boards/{uid}", "json", "json"],
  artChangeItem: ["PATCH", "/media/art/items/{uid}", "json", "json"],
  artChangeLink: ["PATCH", "/media/art/links/{uid}", "json", "json"],
  artCollection: ["GET", "/media/art", "", "json"],
  artCrop: ["POST", "/media/art/items/{uid}/crop", "json", "json"],
  artDeleteBoard: ["DELETE", "/media/art/boards/{uid}", "", "json"],
  artDeleteCategory: ["DELETE", "/media/art/categories/{name}", "", "json"],
  artDeleteItem: ["DELETE", "/media/art/items/{uid}", "", "json"],
  artDeleteKeyword: ["DELETE", "/media/art/keywords/{name}", "", "json"],
  artDeleteLink: ["DELETE", "/media/art/links/{uid}", "", "json"],
  artDeleteRule: ["DELETE", "/media/art/rules/{uid}", "", "json"],
  artDetachVersion: ["DELETE", "/media/art/items/{uid}/versions/{version}", "", "json"],
  artImage: ["GET", "/media/art/items/{uid}/image", "", "file"],
  artLinkCover: ["PUT", "/media/art/links/{uid}/cover", "form", "json"],
  artMergeKeyword: ["POST", "/media/art/keywords/{name}/merge", "json", "json"],
  artNearDuplicates: ["GET", "/media/art/near-duplicates", "", "json"],
  artProfile: ["PUT", "/media/art/profile", "json", "json"],
  artRelated: ["GET", "/media/art/items/{uid}/related", "", "json"],
  artRestoreItem: ["POST", "/media/art/items/{uid}/restore", "", "json"],
  artSave: ["POST", "/media/art/items", "form", "json"],
  artSaveCategory: ["PUT", "/media/art/categories/{name}", "json", "json"],
  artSaveKeyword: ["PUT", "/media/art/keywords/{name}", "json", "json"],
  artShowVersion: ["PUT", "/media/art/items/{uid}/shown", "json", "json"],
  bookContents: ["GET", "/citations/{uid}/book/contents", "", "json"],
  capturesAccounts: ["GET", "/captures/accounts", "", "json"],
  capturesAddFile: ["POST", "/captures/files", "form", "json"],
  capturesAlbum: ["GET", "/captures/albums/{uid}", "", "json"],
  capturesAlbumChoices: ["GET", "/captures/albums/choices", "", "json"],
  capturesAlbumItems: ["POST", "/captures/albums/{uid}/items", "json", "json"],
  capturesAlbumMembers: ["GET", "/captures/albums/{uid}/members", "", "json"],
  capturesAlbumPreview: ["POST", "/captures/albums/preview", "json", "json"],
  capturesAlbums: ["GET", "/captures/albums", "", "json"],
  capturesAlbumsWith: ["GET", "/captures/{uid}/albums", "", "json"],
  capturesChangeAlbum: ["PATCH", "/captures/albums/{uid}", "json", "json"],
  capturesChangeDates: ["POST", "/captures/items/date", "json", "json"],
  capturesChangeMany: ["POST", "/captures/items", "json", "json"],
  capturesChangePerson: ["PATCH", "/captures/people/{person}", "json", "json"],
  capturesChoices: ["GET", "/captures/choices", "", "json"],
  capturesDays: ["GET", "/captures/days", "", "json"],
  capturesDeleteAlbum: ["DELETE", "/captures/albums/{uid}", "", "json"],
  capturesFaceApart: ["POST", "/captures/faces/{face}/apart", "", "json"],
  capturesFaceImage: ["GET", "/captures/faces/{face}", "", "file"],
  capturesFinishUpload: ["POST", "/captures/uploads/{upload_id}/finish", "json", "json"],
  capturesFolders: ["GET", "/captures/folders", "", "json"],
  capturesItem: ["GET", "/captures/{uid}", "", "json"],
  capturesKeepSimilar: ["POST", "/captures/similar/keep", "json", "json"],
  capturesKnown: ["POST", "/captures/known", "json", "json"],
  capturesLeaveAlbum: ["POST", "/captures/albums/{uid}/leave", "", "json"],
  capturesMergePeople: ["POST", "/captures/people/{person}/merge", "json", "json"],
  capturesMonths: ["GET", "/captures/months", "", "json"],
  capturesNewAlbum: ["POST", "/captures/albums", "json", "json"],
  capturesOriginal: ["GET", "/captures/{uid}/file", "", "file"],
  capturesPeople: ["GET", "/captures/people", "", "json"],
  capturesPeopleIn: ["GET", "/captures/{uid}/people", "", "json"],
  capturesPerson: ["GET", "/captures/people/{person}", "", "json"],
  capturesPinAlbum: ["POST", "/captures/albums/{uid}/pin", "json", "json"],
  capturesPlaces: ["GET", "/captures/places", "", "json"],
  capturesPlay: ["GET", "/captures/{uid}/play", "", "file"],
  capturesRendition: ["GET", "/captures/{uid}/rendition", "", "file"],
  capturesReportProblems: ["POST", "/captures/problems", "json", "json"],
  capturesRestoreAlbumItems: ["POST", "/captures/albums/{uid}/restore", "", "json"],
  capturesScan: ["POST", "/captures/scan", "", "json"],
  capturesShareAlbum: ["POST", "/captures/albums/{uid}/share", "json", "json"],
  capturesSignin: ["POST", "/captures/signin", "json", "json"],
  capturesSignout: ["POST", "/captures/signout", "", "none"],
  capturesSimilar: ["GET", "/captures/similar", "", "json"],
  capturesStartUpload: ["POST", "/captures/uploads", "json", "json"],
  capturesSuggest: ["GET", "/captures/suggest", "", "json"],
  capturesSummary: ["GET", "/captures/summary", "", "json"],
  capturesTimeline: ["GET", "/captures", "", "json"],
  capturesUnshareAlbum: ["POST", "/captures/albums/{uid}/unshare", "json", "json"],
  capturesUploadChunk: ["PUT", "/captures/uploads/{upload_id}", "bytes", "json"],
  capturesUploadStatus: ["GET", "/captures/uploads/{upload_id}", "", "json"],
  changeContact: ["PATCH", "/contacts/{uid}", "json", "json"],
  changeEvent: ["PATCH", "/events/{uid}", "json", "json"],
  changeFeed: ["PATCH", "/feeds/{uid}", "json", "json"],
  changeLink: ["PATCH", "/links/{uid}", "json", "json"],
  changeTask: ["PATCH", "/tasks/{uid}", "json", "json"],
  contactPhoto: ["GET", "/contacts/{uid}/photo", "", "file"],
  createContact: ["POST", "/contacts", "json", "json"],
  createEvent: ["POST", "/events", "json", "json"],
  createLink: ["POST", "/links", "json", "json"],
  createSource: ["POST", "/sources", "json", "json"],
  createTask: ["POST", "/tasks", "json", "json"],
  createTimeAllocation: ["POST", "/time-allocations", "json", "json"],
  deleteContact: ["DELETE", "/contacts/{uid}", "", "json"],
  deleteEvent: ["DELETE", "/events/{uid}", "", "json"],
  deleteFeed: ["DELETE", "/feeds/{uid}", "", "json"],
  deleteFile: ["DELETE", "/files", "", "json"],
  deleteLink: ["DELETE", "/links/{uid}", "", "json"],
  deleteTask: ["DELETE", "/tasks/{uid}", "", "json"],
  deleteTimeAllocation: ["DELETE", "/time-allocations/{uid}", "", "json"],
  documentsBuild: ["POST", "/documents", "json", "json"],
  documentsBuilds: ["GET", "/documents/jobs", "", "json"],
  documentsChangeFront: ["PATCH", "/documents/front", "json", "json"],
  documentsChangeSettings: ["PATCH", "/documents/settings", "json", "json"],
  documentsCheck: ["POST", "/documents/check", "json", "json"],
  documentsDeleteRecipe: ["DELETE", "/documents/recipes/{name}", "", "json"],
  documentsDeleteTheme: ["DELETE", "/documents/themes/{name}", "", "json"],
  documentsFront: ["GET", "/documents/front", "", "json"],
  documentsJob: ["GET", "/documents/jobs/{job_id}", "", "json"],
  documentsOptions: ["GET", "/documents/options", "", "json"],
  documentsRecipes: ["GET", "/documents/recipes", "", "json"],
  documentsSaveRecipe: ["PUT", "/documents/recipes/{name}", "json", "json"],
  documentsSaveTheme: ["PUT", "/documents/themes/{name}", "json", "json"],
  duplicateEvent: ["POST", "/events/{uid}/duplicate", "", "json"],
  duplicateTask: ["POST", "/tasks/{uid}/duplicate", "", "json"],
  editNote: ["PATCH", "/notes/{uid}/blocks", "json", "json"],
  exportOpml: ["GET", "/feeds/opml", "", "file"],
  fileContent: ["GET", "/files/content", "", "file"],
  fileThumbnail: ["GET", "/files/thumbnail", "", "file"],
  financeAdd: ["POST", "/finance/transactions", "json", "json"],
  financeAddAccount: ["POST", "/finance/accounts", "json", "json"],
  financeChange: ["PUT", "/finance/transactions/{uid}", "json", "json"],
  financeDelete: ["DELETE", "/finance/transactions/{uid}", "", "json"],
  financeDeleteLimit: ["DELETE", "/finance/limits/{tag}", "", "json"],
  financeOverview: ["GET", "/finance", "", "json"],
  financeSetLimit: ["PUT", "/finance/limits", "json", "json"],
  financeTransactions: ["GET", "/finance/transactions", "", "json"],
  forgetAppLink: ["DELETE", "/app-links/{app}/{kind}/{item}", "", "json"],
  getAppLink: ["GET", "/app-links/{app}/{kind}/{item}", "", "json"],
  getCitation: ["GET", "/citations/{uid}", "", "json"],
  getContact: ["GET", "/contacts/{uid}", "", "json"],
  getDiscipline: ["GET", "/university/disciplines/{name}", "", "json"],
  getEntry: ["GET", "/entries/{uid}", "", "json"],
  getEvent: ["GET", "/events/{uid}", "", "json"],
  getHabit: ["GET", "/habits/{uid}", "", "json"],
  getNote: ["GET", "/notes/{uid}", "", "json"],
  getNoteVersion: ["GET", "/note-versions/{version_uid}", "", "json"],
  getSource: ["GET", "/sources/{ref}", "", "json"],
  getTask: ["GET", "/tasks/{uid}", "", "json"],
  habitChange: ["PATCH", "/habits/{uid}", "json", "json"],
  habitCreate: ["POST", "/habits", "json", "json"],
  habitPause: ["POST", "/habits/{uid}/pause", "json", "json"],
  habitResume: ["POST", "/habits/{uid}/resume", "", "json"],
  imagesAlbums: ["GET", "/images/albums", "", "json"],
  imagesFile: ["GET", "/images/{uid}", "", "file"],
  imagesList: ["GET", "/images", "", "json"],
  imagesSlot: ["PUT", "/images/slots/{kind}/{target}", "json", "json"],
  imagesUpload: ["POST", "/images", "form", "json"],
  importOpml: ["POST", "/feeds/opml", "bytes", "json"],
  keepAppLink: ["PUT", "/app-links/{app}/{kind}/{item}", "json", "json"],
  keepAppLinks: ["POST", "/app-links/{app}/batch", "json", "json"],
  libraryStats: ["GET", "/library/stats", "", "json"],
  linkCover: ["GET", "/links/{uid}/cover", "", "file"],
  listAppLinks: ["GET", "/app-links/{app}", "", "json"],
  listChanges: ["GET", "/changes", "", "json"],
  listCitations: ["GET", "/citations", "", "json"],
  listContacts: ["GET", "/contacts", "", "json"],
  listEntries: ["GET", "/entries", "", "json"],
  listEntryKinds: ["GET", "/entry-kinds", "", "json"],
  listEntrySubjects: ["GET", "/entry-subjects", "", "json"],
  listEvents: ["GET", "/events", "", "json"],
  listExams: ["GET", "/university/exams", "", "json"],
  listFeedItems: ["GET", "/feeds/items", "", "json"],
  listFeeds: ["GET", "/feeds", "", "json"],
  listFiles: ["GET", "/files", "", "json"],
  listHabits: ["GET", "/habits", "", "json"],
  listLinks: ["GET", "/links", "", "json"],
  listNoteVersions: ["GET", "/notes/{uid}/versions", "", "json"],
  listNotes: ["GET", "/notes", "", "json"],
  listSources: ["GET", "/sources", "", "json"],
  listSpaces: ["GET", "/spaces", "", "json"],
  listTags: ["GET", "/tags", "", "json"],
  listTasks: ["GET", "/tasks", "", "json"],
  listTimeAllocations: ["GET", "/time-allocations", "", "json"],
  markFeedItem: ["PATCH", "/feeds/items/{uid}", "json", "json"],
  markFeedsRead: ["POST", "/feeds/items/read", "json", "json"],
  mediaAdd: ["POST", "/media/items", "json", "json"],
  mediaAddBookmark: ["POST", "/media/items/{uid}/bookmarks", "json", "json"],
  mediaAddEntry: ["POST", "/media/add", "json", "json"],
  mediaAddHighlight: ["POST", "/media/items/{uid}/highlights", "json", "json"],
  mediaAddToCollection: ["POST", "/media/collections/{uid}/add", "json", "json"],
  mediaAuthor: ["GET", "/media/author", "", "json"],
  mediaBrowse: ["GET", "/media/browse", "", "json"],
  mediaBrowseCover: ["GET", "/media/browse/cover", "", "file"],
  mediaCareApply: ["POST", "/media/care/apply", "json", "json"],
  mediaCareAuthors: ["GET", "/media/care/authors", "", "json"],
  mediaCareDismiss: ["POST", "/media/care/dismiss", "json", "json"],
  mediaCareDoublesRule: ["POST", "/media/care/doubles-rule", "json", "json"],
  mediaCareDuplicates: ["GET", "/media/care/duplicates", "", "json"],
  mediaCareFiles: ["GET", "/media/care/files", "", "json"],
  mediaCareFilesAdd: ["POST", "/media/care/files/add", "", "json"],
  mediaCareFilesForget: ["POST", "/media/care/files/forget", "json", "json"],
  mediaCareFilesTidy: ["POST", "/media/care/files/tidy", "json", "json"],
  mediaCareFind: ["POST", "/media/care/find", "json", "json"],
  mediaCareFirstWords: ["GET", "/media/care/first-words/{uid}", "", "json"],
  mediaCareHistory: ["GET", "/media/care/history", "", "json"],
  mediaCareJob: ["GET", "/media/care/job", "", "json"],
  mediaCareMerge: ["POST", "/media/care/merge-authors", "json", "json"],
  mediaCareMergeDoubles: ["POST", "/media/care/merge-doubles", "json", "json"],
  mediaCareMissing: ["GET", "/media/care/missing", "", "json"],
  mediaCareOverview: ["GET", "/media/care/overview", "", "json"],
  mediaCareOwn: ["POST", "/media/care/own", "json", "json"],
  mediaCareReview: ["GET", "/media/care/review", "", "json"],
  mediaCareRun: ["POST", "/media/care/run", "json", "json"],
  mediaCareSkip: ["POST", "/media/care/skip", "json", "json"],
  mediaCareSuggest: ["POST", "/media/care/suggest-genres", "json", "json"],
  mediaCareUndo: ["POST", "/media/care/undo/{change}", "", "json"],
  mediaChangeCollection: ["PATCH", "/media/collections/{uid}", "json", "json"],
  mediaChangeHighlight: ["PATCH", "/media/items/{uid}/highlights/{highlight}", "json", "json"],
  mediaCitation: ["GET", "/media/items/{uid}/citation", "", "json"],
  mediaClearCover: ["DELETE", "/media/items/{uid}/cover", "", "json"],
  mediaCollectionPicture: ["PUT", "/media/collections/{uid}/picture", "form", "json"],
  mediaCollectionPictureFile: ["GET", "/media/collections/{uid}/picture", "", "file"],
  mediaCover: ["GET", "/media/items/{uid}/cover", "", "file"],
  mediaDefine: ["GET", "/media/define", "", "json"],
  mediaDelete: ["DELETE", "/media/items/{uid}", "", "json"],
  mediaDeleteCollection: ["DELETE", "/media/collections/{uid}", "", "json"],
  mediaDetails: ["PATCH", "/media/items/{uid}", "json", "json"],
  mediaFile: ["GET", "/media/items/{uid}/file", "", "file"],
  mediaForgetPlace: ["DELETE", "/media/items/{uid}/position", "", "json"],
  mediaIncoming: ["POST", "/media/incoming", "form", "json"],
  mediaIncomingDrop: ["DELETE", "/media/incoming/{waiting}", "", "json"],
  mediaItem: ["GET", "/media/items/{uid}", "", "json"],
  mediaItems: ["GET", "/media/items", "", "json"],
  mediaLibrary: ["GET", "/media/library", "", "json"],
  mediaLookups: ["GET", "/media/lookups", "", "json"],
  mediaMark: ["PUT", "/media/items/{uid}/mark", "json", "json"],
  mediaNewCollection: ["POST", "/media/collections", "json", "json"],
  mediaNewNote: ["POST", "/media/items/{uid}/note", "", "json"],
  mediaNow: ["GET", "/media/now", "", "json"],
  mediaPosition: ["PUT", "/media/items/{uid}/position", "json", "json"],
  mediaRating: ["GET", "/media/items/{uid}/rating", "", "json"],
  mediaReading: ["GET", "/media/items/{uid}/reading", "", "json"],
  mediaRemoveBookmark: ["DELETE", "/media/items/{uid}/bookmarks/{bookmark}", "", "none"],
  mediaRemoveFromCollection: ["POST", "/media/collections/{uid}/remove", "json", "json"],
  mediaRemoveHighlight: ["DELETE", "/media/items/{uid}/highlights/{highlight}", "", "none"],
  mediaSaveSettings: ["PUT", "/media/settings", "json", "json"],
  mediaSearch: ["GET", "/media/search", "", "json"],
  mediaSearchKinds: ["GET", "/media/search/kinds", "", "json"],
  mediaSetCover: ["PUT", "/media/items/{uid}/cover", "form", "json"],
  mediaSettings: ["GET", "/media/settings", "", "json"],
  mediaStarter: ["GET", "/media/starter", "", "json"],
  mediaStats: ["GET", "/media/stats", "", "json"],
  mediaTime: ["POST", "/media/items/{uid}/time", "json", "json"],
  mediaTracking: ["PATCH", "/media/items/{uid}/tracking", "json", "json"],
  mediaYear: ["GET", "/media/year", "", "json"],
  moveFile: ["POST", "/files/move", "json", "json"],
  musicArtistPicture: ["GET", "/media/music/artists/picture", "", "file"],
  musicCareAddSong: ["POST", "/media/music/care/incoming/{waiting}", "json", "json"],
  musicCareAlbums: ["GET", "/media/music/care/albums", "", "json"],
  musicCareApplyLoose: ["POST", "/media/music/care/loose/{track_id}", "json", "json"],
  musicCareApplyMatch: ["POST", "/media/music/care/match", "json", "json"],
  musicCareApplyNames: ["POST", "/media/music/care/names", "json", "json"],
  musicCareArtists: ["GET", "/media/music/care/artists", "", "json"],
  musicCareChangeArtists: ["POST", "/media/music/care/artists", "json", "json"],
  musicCareChangeGenres: ["POST", "/media/music/care/genres", "json", "json"],
  musicCareChangeSong: ["POST", "/media/music/care/songs/{track_id}", "json", "json"],
  musicCareChangeSongs: ["POST", "/media/music/care/bulk", "json", "json"],
  musicCareChanges: ["GET", "/media/music/care/changes", "", "json"],
  musicCareDropSong: ["POST", "/media/music/care/incoming/{waiting}/drop", "", "none"],
  musicCareDuplicates: ["GET", "/media/music/care/duplicates", "", "json"],
  musicCareEmptyBin: ["POST", "/media/music/care/bin/empty", "", "json"],
  musicCareFetchLyrics: ["POST", "/media/music/care/fetch-lyrics", "json", "json"],
  musicCareFindLoose: ["GET", "/media/music/care/loose/{track_id}/find", "", "json"],
  musicCareGenres: ["GET", "/media/music/care/genres", "", "json"],
  musicCareIdentify: ["GET", "/media/music/care/identify/{track_id}", "", "json"],
  musicCareJob: ["GET", "/media/music/care/job", "", "json"],
  musicCareKeepOwn: ["POST", "/media/music/care/albums/own", "json", "json"],
  musicCareKeepOwnSongs: ["POST", "/media/music/care/loose-own", "json", "json"],
  musicCareLoose: ["GET", "/media/music/care/loose", "", "json"],
  musicCareLyrics: ["GET", "/media/music/care/lyrics", "", "json"],
  musicCareLyricsOf: ["GET", "/media/music/care/lyrics/{track_id}", "", "json"],
  musicCareLyricsSearch: ["GET", "/media/music/care/lyrics/{track_id}/search", "", "json"],
  musicCareMatch: ["GET", "/media/music/care/match", "", "json"],
  musicCareMatchAlbums: ["POST", "/media/music/care/match-albums", "json", "json"],
  musicCareMatchLoose: ["POST", "/media/music/care/match-loose", "json", "json"],
  musicCareMatchPairs: ["POST", "/media/music/care/match/pairs", "json", "json"],
  musicCareMatchSongs: ["GET", "/media/music/care/match-songs", "", "json"],
  musicCareNames: ["GET", "/media/music/care/names", "", "json"],
  musicCareOriginAlbum: ["POST", "/media/music/care/origins/album", "json", "json"],
  musicCareOriginArtist: ["POST", "/media/music/care/origins/artist", "json", "json"],
  musicCareOrigins: ["GET", "/media/music/care/origins", "", "json"],
  musicCarePutBack: ["POST", "/media/music/care/wrong-matches/put-back", "json", "json"],
  musicCareReceiveSong: ["POST", "/media/music/care/incoming", "form", "json"],
  musicCareRelease: ["GET", "/media/music/care/release/{release_id}", "", "json"],
  musicCareReleaseCover: ["GET", "/media/music/care/release/{release_id}/cover", "", "file"],
  musicCareSetLyrics: ["POST", "/media/music/care/lyrics/{track_id}", "json", "json"],
  musicCareSong: ["GET", "/media/music/care/songs/{track_id}", "", "json"],
  musicCareTrash: ["POST", "/media/music/care/trash", "json", "json"],
  musicCareUndo: ["POST", "/media/music/care/changes/{batch}/undo", "", "json"],
  musicCareUndoMerge: ["POST", "/media/music/care/artists/merges/{batch}/undo", "", "json"],
  musicCareWrongMatches: ["GET", "/media/music/care/wrong-matches", "", "json"],
  musicChangePlaylist: ["PATCH", "/media/music/playlists/{uid}", "json", "json"],
  musicCover: ["GET", "/media/music/tracks/{track_id}/cover", "", "file"],
  musicDeletePlaylist: ["DELETE", "/media/music/playlists/{uid}", "", "none"],
  musicFavourite: ["PUT", "/media/music/favourites", "json", "json"],
  musicGain: ["GET", "/media/music/tracks/{track_id}/gain", "", "json"],
  musicGenreList: ["GET", "/media/music/genres", "", "json"],
  musicImportPlaylist: ["POST", "/media/music/playlists/import", "form", "json"],
  musicLetters: ["PUT", "/media/music/letters", "json", "json"],
  musicLibrary: ["GET", "/media/music/library", "", "json"],
  musicLyrics: ["GET", "/media/music/tracks/{track_id}/lyrics", "", "json"],
  musicLyricsOnline: ["PUT", "/media/music/lyrics-online", "json", "json"],
  musicLyricsOnlineState: ["GET", "/media/music/lyrics-online", "", "json"],
  musicNewPlaylist: ["POST", "/media/music/playlists", "json", "json"],
  musicPicture: ["GET", "/media/music/playlists/{uid}/picture", "", "file"],
  musicPlaylistM3u: ["GET", "/media/music/playlists/{uid}/m3u", "", "file"],
  musicPlaylists: ["GET", "/media/music/playlists", "", "json"],
  musicPlays: ["POST", "/media/music/plays", "json", "json"],
  musicRestorePlaylist: ["POST", "/media/music/playlists/{uid}/restore", "", "json"],
  musicScan: ["POST", "/media/music/scan", "", "json"],
  musicSetArtistPicture: ["PUT", "/media/music/artists/picture", "form", "json"],
  musicSetGenreList: ["PUT", "/media/music/genres", "json", "json"],
  musicSetPicture: ["PUT", "/media/music/playlists/{uid}/picture", "form", "json"],
  musicStats: ["GET", "/media/music/stats", "", "json"],
  musicStream: ["GET", "/media/music/tracks/{track_id}/stream", "", "file"],
  musicTracks: ["GET", "/media/music/tracks", "", "json"],
  newFolder: ["POST", "/files/folder", "json", "json"],
  notebookBodies: ["POST", "/notebook/bodies", "json", "json"],
  notebookImage: ["GET", "/notebook/images/{image_id}", "", "file"],
  notebookIndex: ["GET", "/notebook/index", "", "json"],
  notebookLibrary: ["GET", "/notebook/library", "", "json"],
  notebookNames: ["GET", "/notebook/names", "", "json"],
  notebookSaveEntry: ["PUT", "/notebook/entries/{uid}", "json", "json"],
  notebookSaveNote: ["PUT", "/notebook/notes/{uid}", "json", "json"],
  notebookSaveSource: ["PUT", "/notebook/sources/{uid}", "json", "json"],
  notebookSourceCitation: ["GET", "/notebook/sources/{uid}/citation", "", "json"],
  notebookSources: ["PUT", "/notebook/notes/{uid}/sources", "json", "json"],
  notebookUploadImage: ["POST", "/notebook/images", "bytes", "json"],
  notificationsClear: ["POST", "/notifications/clear", "", "json"],
  notificationsClearProcesses: ["POST", "/notifications/processes/clear", "", "json"],
  notificationsEverything: ["GET", "/notifications", "", "json"],
  notificationsRead: ["POST", "/notifications/read", "json", "json"],
  notifyFromApp: ["POST", "/app-notifications/{app}", "json", "json"],
  organisation: ["GET", "/organisation", "", "json"],
  phoneCheckin: ["POST", "/reminders/phone", "json", "json"],
  profile: ["GET", "/profile", "", "json"],
  profilePicture: ["GET", "/profile/{kind}", "", "file"],
  readBook: ["GET", "/citations/{uid}/book/read", "", "json"],
  recentFiles: ["GET", "/files/recent", "", "json"],
  refreshFeed: ["POST", "/feeds/{uid}/refresh", "", "json"],
  reminderSettings: ["GET", "/reminders", "", "json"],
  renameFile: ["POST", "/files/rename", "json", "json"],
  reportCrashes: ["POST", "/crashes", "json", "json"],
  reportProblems: ["POST", "/problems", "json", "json"],
  restoreNoteVersion: ["POST", "/note-versions/{version_uid}/restore", "", "json"],
  saveFile: ["PUT", "/files/content", "json", "json"],
  search: ["GET", "/search", "", "json"],
  searchBook: ["GET", "/citations/{uid}/book/search", "", "json"],
  searchFiles: ["GET", "/files/search", "", "json"],
  server: ["GET", "/server", "", "json"],
  setHabitDay: ["PUT", "/habits/{uid}/days/{day}", "json", "json"],
  syncAcceptFolder: ["POST", "/sync/folders", "json", "json"],
  syncAnswerTrip: ["POST", "/sync/trips/{folder_id}/{answer}", "", "json"],
  syncBin: ["GET", "/sync/bin", "", "json"],
  syncChallenge: ["GET", "/sync/challenge", "", "json"],
  syncExpect: ["POST", "/sync/expect", "json", "json"],
  syncLeave: ["POST", "/sync/leave", "", "json"],
  syncPairComputer: ["POST", "/sync/pair", "json", "json"],
  syncPairDevice: ["POST", "/sync/devices", "json", "json"],
  syncRestoreBin: ["POST", "/sync/bin/restore", "json", "json"],
  syncShare: ["POST", "/sync/share", "json", "json"],
  syncStart: ["POST", "/sync/start", "", "json"],
  syncStatus: ["GET", "/sync", "", "json"],
  syncTrips: ["GET", "/sync/trips", "", "json"],
  teachingCourse: ["GET", "/teaching/courses/{uid}", "", "json"],
  teachingOverview: ["GET", "/teaching", "", "json"],
  teachingPlans: ["GET", "/teaching/plans", "", "json"],
  teachingWorksheets: ["GET", "/teaching/worksheets", "", "json"],
  timeBlocks: ["GET", "/time-blocks", "", "json"],
  tokenEnd: ["DELETE", "/token", "", "json"],
  tokenInfo: ["GET", "/token", "", "json"],
  trash: ["GET", "/files/trash", "", "json"],
  trashPurge: ["DELETE", "/files/trash", "", "none"],
  trashRestore: ["POST", "/files/trash/restore", "json", "json"],
  universityNext: ["GET", "/university/next", "", "json"],
  universityOverview: ["GET", "/university", "", "json"],
  updateSource: ["PATCH", "/sources/{ref}", "json", "json"],
  uploadFile: ["POST", "/files/upload", "form", "json"],
  videoFile: ["GET", "/media/videos/{video_id}/file", "", "file"],
  videoItem: ["GET", "/media/videos/{video_id}", "", "json"],
  videoList: ["GET", "/media/videos", "", "json"],
  videoPlace: ["PUT", "/media/videos/{video_id}/place", "json", "json"],
  videoPoster: ["GET", "/media/videos/{video_id}/poster", "", "file"],
  videoPrepare: ["POST", "/media/videos/{video_id}/prepare", "", "json"],
  videoSubtitles: ["GET", "/media/videos/{video_id}/subtitles/{which}", "", "file"],
};

const PREFIX = "/api/v1";
const RENEW = 60_000; // a token is renewed when less than this is left of it
const say = (text) => (typeof globalThis.t === "function" ? globalThis.t(text) : text);

/** What went wrong, in words fit for a toast. `status` is 0 when nothing answered; `signedOut` when this browser is no longer signed in. */
export class CurodavError extends Error {
  constructor(message, { status = 0, code = "", kind = "server", signedOut = false } = {}) {
    super(message);
    this.name = "CurodavError";
    Object.assign(this, { status, code, kind, signedOut });
  }
}

let leaving = false; // a page being left cuts its requests off: nothing failed
globalThis.addEventListener?.("pagehide", () => { leaving = true; });
globalThis.addEventListener?.("pageshow", () => { leaving = false; });

class Client {
  #app; #tokenUrl; #media; #renewal = 0; #token = ""; #until = 0; #asking = null; #problems = new Map(); #telling = 0; #tell;

  /** @param {{app: string, tokenUrl?: string, problems?: string}} options `app` names the web app whose token this page uses; an app
   *  beside the hub gives its tokens itself (`tokenUrl`) and hears of what failed itself (`problems`, a path of the API). With `media` the page's pictures, songs and videos come from the API too:
   *  they are opened by a cookie that arrives with the token, so the token is renewed in time even while the page asks for nothing. */
  constructor({ app, tokenUrl = "/web-token/" + app, problems = "/problems", media = false }) {
    this.#app = app;
    this.#media = media;
    this.#tell = PREFIX + problems;
    this.#tokenUrl = tokenUrl;
  }

  async #newToken() {
    let resp;
    try {
      resp = await fetch(this.#tokenUrl, { method: "POST", headers: { Accept: "application/json", "X-Requested-With": "fetch" }, credentials: "same-origin", cache: "no-store" });
    } catch (e) {
      this.#problem("POST", this.#tokenUrl, "network", String(e && e.message));
      throw new CurodavError(say("Curodav did not answer. Check the connection and try again."), { kind: "network" });
    }
    if (resp.redirected || resp.status === 401) throw new CurodavError(say("You are signed out. Sign in again."), { status: 401, code: "signed_out", kind: "token", signedOut: true });
    const made = resp.ok ? await resp.json().catch(() => null) : null;
    if (!made || !made.token) {
      this.#problem("POST", this.#tokenUrl, "token", "answered " + resp.status);
      throw new CurodavError(say("The page could not connect to Curodav. Try again."), { status: resp.status, kind: "token" });
    }
    this.#token = made.token;
    this.#until = Date.now() + made.expires_in * 1000;
    if (this.#media) this.#renewLater(made.expires_in * 1000 - RENEW);
    return made.token;
  }

  #renewLater(wait) {
    clearTimeout(this.#renewal);
    this.#renewal = setTimeout(() => { this.#ready().catch((e) => { if (!e.signedOut) this.#renewLater(RENEW); }); }, wait);
  }

  /** The page's token, asked for once however many calls wait for it. */
  #ready() {
    if (this.#token && Date.now() < this.#until - RENEW) return Promise.resolve(this.#token);
    this.#asking ||= this.#newToken().finally(() => { this.#asking = null; });
    return this.#asking;
  }

  /**
   * One call, answered with the Response itself once it is good.
   * @param {string} operation @param {Record<string, any>} [params] @param {any} [body]
   * @param {RequestInit & {timeout?: number, fetch?: Function}} [options] `timeout` in milliseconds; there is none by itself, since some work takes minutes. `fetch` sends it instead (cd.send.by, which tells how much has gone)
   * @returns {Promise<Response>}
   */
  async response(operation, params, body, options = {}) {
    const [method, template, sends] = OPERATIONS[operation], rest = { ...params };
    let path = PREFIX + template.replace(/\{(\w+)\}/g, (_, name) => { const value = rest[name]; delete rest[name]; return encodeURIComponent(value); });
    const query = new URLSearchParams();
    for (const [name, value] of Object.entries(rest)) for (const v of Array.isArray(value) ? value : [value]) if (v !== undefined && v !== null) query.append(name, v);
    const headers = new Headers({ Accept: "application/json", ...options.headers });
    let content;
    if (sends === "form") content = body instanceof FormData ? body : form(body);
    else if (sends === "bytes") content = body;
    else if (sends === "json") { content = JSON.stringify(body ?? {}); headers.set("Content-Type", "application/json"); }
    const ask = path + (query.size ? "?" + query : "");
    for (let again = false; ; again = true) {
      headers.set("Authorization", "Bearer " + await this.#ready());
      const used = this.#token;
      let resp;
      try {
        const signal = options.signal ?? (options.timeout ? AbortSignal.timeout(options.timeout) : undefined);
        resp = await (options.fetch || fetch)(ask, { ...options, method, headers, body: content, signal, credentials: "omit" });
      } catch (e) {
        if (e && e.name === "AbortError") throw e; // the page itself gave up on it
        const slow = e && e.name === "TimeoutError";
        this.#problem(method, path, slow ? "timeout" : "network", String(e && e.message));
        throw new CurodavError(say("Curodav did not answer. Check the connection and try again."), { kind: slow ? "timeout" : "network" });
      }
      if (resp.ok || resp.status === 304) return resp;
      if (resp.status === 401 && !again) { // ended early (a sign-out elsewhere, a restarted server): once more with a new one
        if (this.#token === used) this.#until = 0;
        continue;
      }
      throw await failure(resp);
    }
  }

  /** One call, answered with its JSON, its file as a Blob, or null. */
  async call(operation, params, body, options) {
    const resp = await this.response(operation, params, body, options), gives = OPERATIONS[operation][3];
    if (gives === "none" || resp.status === 204) return null;
    try {
      return gives === "file" ? await resp.blob() : await resp.json();
    } catch (e) {
      if (e && e.name === "AbortError") throw e;
      this.#problem(OPERATIONS[operation][0], PREFIX + OPERATIONS[operation][1], "unreadable", String(e && e.message));
      throw new CurodavError(say("The answer from Curodav could not be read. Try again."), { status: resp.status, kind: "unreadable" });
    }
  }

  // What the server cannot see by itself goes to its log (Settings, Logs) a moment later; it is kept while nothing can be reached.
  #problem(method, path, kind, reason) {
    if (leaving) return;
    const key = method + path + kind, had = this.#problems.get(key);
    if (had) had.times++;
    else if (this.#problems.size < 20) this.#problems.set(key, { method, path, kind, reason, times: 1 });
    this.#tellSoon(4000);
  }

  #tellSoon(wait) {
    clearTimeout(this.#telling);
    this.#telling = setTimeout(async () => {
      const problems = [...this.#problems.values()];
      if (!problems.length) return;
      try {
        const token = await this.#ready();
        const resp = await fetch(this.#tell, { method: "POST", headers: { "Content-Type": "application/json", Authorization: "Bearer " + token }, body: JSON.stringify({ problems }), credentials: "omit", keepalive: true });
        if (resp.ok) this.#problems.clear(); else this.#tellSoon(60_000);
      } catch (e) { this.#tellSoon(Math.min(wait * 4, 300_000)); }
    }, wait);
  }
}

function form(fields) {
  const made = new FormData();
  for (const [name, value] of Object.entries(fields || {})) if (value !== undefined && value !== null) made.append(name, value);
  return made;
}

async function failure(resp) {
  const body = await resp.json().catch(() => null), detail = body?.detail ?? body;
  const told = resp.status < 500 || resp.status === 502 ? (typeof detail === "string" ? detail : detail?.message) : "";
  return new CurodavError(told ? say(told) : resp.status < 500 ? say("Curodav could not do that.") : say("Something went wrong on the server. Settings, Logs says what."),
    { status: resp.status, code: detail?.error ?? "" });
}

export class CurodavApi extends Client {
  /** Body: {"url": a feed or a page that has one, and optionally title, keyword, importance, keep_limit}. @param {import('./curodav-api.types.js').NewFeedBody} body @returns {Promise<import('./curodav-api.types.js').FeedSource>} */
  addFeed(body, options) { return this.call("addFeed", undefined, body, options); }
  /** This document. @returns {Promise<Record<string, any>>} */
  apiDocument(options) { return this.call("apiDocument", undefined, undefined, options); }
  /** The hub's "All apps" (sidebar_apps.grouped), so an app that runs on its own can show the same panel. Names and headings are the English keys of the catalogs: the app translates them into its own reader's language. @returns {Promise<import('./curodav-api.types.js').Apps>} */
  apps(options) { return this.call("apps", undefined, undefined, options); }
  /** Add Board @param {import('./curodav-api.types.js').ArtBoardBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artAddBoard(body, options) { return this.call("artAddBoard", undefined, body, options); }
  /** Add Link @param {import('./curodav-api.types.js').ArtLinkBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artAddLink(body, options) { return this.call("artAddLink", undefined, body, options); }
  /** Add Rule @param {import('./curodav-api.types.js').ArtRuleBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artAddRule(body, options) { return this.call("artAddRule", undefined, body, options); }
  /** Add Version @param {{uid: string}} params @param {import('./curodav-api.types.js').Body_artAddVersion|FormData} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artAddVersion(params, body, options) { return this.call("artAddVersion", params, body, options); }
  /** Board Items @param {{uid: string}} params @param {import('./curodav-api.types.js').ArtBoardItemsBody} body @returns {Promise<import('./curodav-api.types.js').EmptyAnswer>} */
  artBoardItems(params, body, options) { return this.call("artBoardItems", params, body, options); }
  /** Bulk @param {import('./curodav-api.types.js').ArtBulkBody} body @returns {Promise<import('./curodav-api.types.js').EmptyAnswer>} */
  artBulk(body, options) { return this.call("artBulk", undefined, body, options); }
  /** Change Board @param {{uid: string}} params @param {import('./curodav-api.types.js').ArtBoardBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artChangeBoard(params, body, options) { return this.call("artChangeBoard", params, body, options); }
  /** Change Item @param {{uid: string}} params @param {import('./curodav-api.types.js').ArtItemBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artChangeItem(params, body, options) { return this.call("artChangeItem", params, body, options); }
  /** Change Link @param {{uid: string}} params @param {import('./curodav-api.types.js').ArtLinkBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artChangeLink(params, body, options) { return this.call("artChangeLink", params, body, options); }
  /** Every picture and board, with the keywords, categories, graph rules, links, profile and bin. Pictures with a keyword marked sensitive are left out unless asked for. @param {{sensitive?: boolean, since?: string}} [params] @returns {Promise<import('./curodav-api.types.js').ArtCollection>} */
  artCollection(params, options) { return this.call("artCollection", params, undefined, options); }
  /** `{box, target?, board?, width?, show?}`: `box` is left, top, right and bottom as fractions; `target` is a new picture (new) or another version of this one (version), which `show` makes the one shown; `width` makes it smaller, in pixels. @param {{uid: string}} params @param {import('./curodav-api.types.js').ArtCropBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artCrop(params, body, options) { return this.call("artCrop", params, body, options); }
  /** Delete Board @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').EmptyAnswer>} */
  artDeleteBoard(params, options) { return this.call("artDeleteBoard", params, undefined, options); }
  /** Delete Category @param {{name: string}} params @returns {Promise<import('./curodav-api.types.js').EmptyAnswer>} */
  artDeleteCategory(params, options) { return this.call("artDeleteCategory", params, undefined, options); }
  /** Delete Item @param {{uid: string, forever?: boolean}} params @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artDeleteItem(params, options) { return this.call("artDeleteItem", params, undefined, options); }
  /** Delete Keyword @param {{name: string}} params @returns {Promise<import('./curodav-api.types.js').EmptyAnswer>} */
  artDeleteKeyword(params, options) { return this.call("artDeleteKeyword", params, undefined, options); }
  /** Delete Link @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').EmptyAnswer>} */
  artDeleteLink(params, options) { return this.call("artDeleteLink", params, undefined, options); }
  /** Delete Rule @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').EmptyAnswer>} */
  artDeleteRule(params, options) { return this.call("artDeleteRule", params, undefined, options); }
  /** Detach Version @param {{uid: string, version: string}} params @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artDetachVersion(params, options) { return this.call("artDetachVersion", params, undefined, options); }
  /** The picture; `size` asks for a smaller copy for walls or for the screen, `own` for this file even when another version is chosen. @param {{uid: string, size?: number, own?: boolean}} params @returns {Promise<Blob>} */
  artImage(params, options) { return this.call("artImage", params, undefined, options); }
  /** Link Cover @param {{uid: string}} params @param {import('./curodav-api.types.js').Body_artLinkCover|FormData} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artLinkCover(params, body, options) { return this.call("artLinkCover", params, body, options); }
  /** Merge Keyword @param {{name: string}} params @param {import('./curodav-api.types.js').ArtMergeBody} body @returns {Promise<import('./curodav-api.types.js').ArtName>} */
  artMergeKeyword(params, body, options) { return this.call("artMergeKeyword", params, body, options); }
  /** Near Duplicates @returns {Promise<import('./curodav-api.types.js').ArtNearDuplicates>} */
  artNearDuplicates(options) { return this.call("artNearDuplicates", undefined, undefined, options); }
  /** Profile @param {import('./curodav-api.types.js').ArtProfileBody} body @returns {Promise<import('./curodav-api.types.js').EmptyAnswer>} */
  artProfile(body, options) { return this.call("artProfile", undefined, body, options); }
  /** Related @param {{uid: string, sensitive?: boolean}} params @returns {Promise<import('./curodav-api.types.js').ArtRelated>} */
  artRelated(params, options) { return this.call("artRelated", params, undefined, options); }
  /** Restore Item @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artRestoreItem(params, options) { return this.call("artRestoreItem", params, undefined, options); }
  /** Keeps one picture; `tags` is comma-separated. A picture already kept gains the tags and board. @param {import('./curodav-api.types.js').Body_artSave|FormData} body @returns {Promise<import('./curodav-api.types.js').ArtSaved>} */
  artSave(body, options) { return this.call("artSave", undefined, body, options); }
  /** Save Category @param {{name: string}} params @param {import('./curodav-api.types.js').ArtCategoryBody} body @returns {Promise<import('./curodav-api.types.js').ArtName>} */
  artSaveCategory(params, body, options) { return this.call("artSaveCategory", params, body, options); }
  /** Save Keyword @param {{name: string}} params @param {import('./curodav-api.types.js').ArtKeywordBody} body @returns {Promise<import('./curodav-api.types.js').ArtName>} */
  artSaveKeyword(params, body, options) { return this.call("artSaveKeyword", params, body, options); }
  /** Show Version @param {{uid: string}} params @param {import('./curodav-api.types.js').ArtShownBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  artShowVersion(params, body, options) { return this.call("artShowVersion", params, body, options); }
  /** Book Contents @param {{uid: string, edition?: string, format?: string}} params @returns {Promise<import('./curodav-api.types.js').BookContents>} */
  bookContents(params, options) { return this.call("bookContents", params, undefined, options); }
  /** The other accounts on this Captures, the only ones anything can be shared with. @returns {Promise<import('./curodav-api.types.js').CapturesShareAccounts>} */
  capturesAccounts(options) { return this.call("capturesAccounts", undefined, undefined, options); }
  /** One file in one piece, for a browser that cannot work out its hash. A file the account already keeps is not stored twice. @param {import('./curodav-api.types.js').Body_capturesAddFile|FormData} body @returns {Promise<import('./curodav-api.types.js').CapturesFileKept>} */
  capturesAddFile(body, options) { return this.call("capturesAddFile", undefined, body, options); }
  /** An album, the account's own or one shared with it (`role`, `owner_name`). @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').CapturesAlbum>} */
  capturesAlbum(params, options) { return this.call("capturesAlbum", params, undefined, options); }
  /** Album Choices @returns {Promise<import('./curodav-api.types.js').CapturesAlbumChoices>} */
  capturesAlbumChoices(options) { return this.call("capturesAlbumChoices", undefined, undefined, options); }
  /** `{add, remove}`; in an auto album removing takes an item out and adding puts a taken-out one back. A contributor adds and takes out its own photos of an album shared with it. @param {{uid: string}} params @param {import('./curodav-api.types.js').CapturesAlbumItemsBody} body @returns {Promise<import('./curodav-api.types.js').CapturesAlbumItemsChanged>} */
  capturesAlbumItems(params, body, options) { return this.call("capturesAlbumItems", params, body, options); }
  /** Who the account's album is shared with, and the accounts it could be shared with. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').CapturesAlbumMembers>} */
  capturesAlbumMembers(params, options) { return this.call("capturesAlbumMembers", params, undefined, options); }
  /** How many items a set of rules matches. @param {import('./curodav-api.types.js').CapturesPreviewBody} body @returns {Promise<import('./curodav-api.types.js').CapturesCount>} */
  capturesAlbumPreview(body, options) { return this.call("capturesAlbumPreview", undefined, body, options); }
  /** The account's albums with their count and cover (an auto album's `rules` say what it gathers), then the albums shared with it, with `role` (viewer or contributor) and `owner_name`; `shared` marks an own album that has members. @returns {Promise<import('./curodav-api.types.js').CapturesAlbums>} */
  capturesAlbums(options) { return this.call("capturesAlbums", undefined, undefined, options); }
  /** The manual albums one of the account's pictures is in, its own and the ones it contributed it to. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').CapturesAlbumIds>} */
  capturesAlbumsWith(params, options) { return this.call("capturesAlbumsWith", params, undefined, options); }
  /** Change Album @param {{uid: string}} params @param {import('./curodav-api.types.js').CapturesAlbumChangeBody} body @returns {Promise<import('./curodav-api.types.js').CapturesOwnAlbum>} */
  capturesChangeAlbum(params, body, options) { return this.call("capturesChangeAlbum", params, body, options); }
  /** When a selection was taken: `{uids, day, time?}` gives a new date (each keeps its own time unless `time` is set), `{uids, shift_minutes}` moves the dates (a wrong camera clock), `{exact: {uid: taken_at}}` puts back the dates `before` named. @param {import('./curodav-api.types.js').CapturesDatesBody} body @returns {Promise<import('./curodav-api.types.js').CapturesDatesChanged>} */
  capturesChangeDates(body, options) { return this.call("capturesChangeDates", undefined, body, options); }
  /** A selection, `{uids, favourite?, archived?, bin?: true, restore?: true}`: favourite or archive it, put it in the bin or take it out. The bin never removes a file, and nothing here deletes on the server what a phone deleted. Answers `{changed}`. @param {import('./curodav-api.types.js').CapturesItemsBody} body @returns {Promise<import('./curodav-api.types.js').CapturesChanged>} */
  capturesChangeMany(body, options) { return this.call("capturesChangeMany", undefined, body, options); }
  /** `{name?, hidden?}`. @param {{person: string}} params @param {import('./curodav-api.types.js').CapturesPersonBody} body @returns {Promise<import('./curodav-api.types.js').CapturesPerson>} */
  capturesChangePerson(params, body, options) { return this.call("capturesChangePerson", params, body, options); }
  /** What the filters offer: years, places, countries, cameras and albums. @returns {Promise<import('./curodav-api.types.js').CapturesSearchChoices>} */
  capturesChoices(options) { return this.call("capturesChoices", undefined, undefined, options); }
  /** The days that have something, with how many pictures and videos each holds. @param {{before?: string, limit?: number, kind?: string}} [params] @returns {Promise<import('./curodav-api.types.js').CapturesDays>} */
  capturesDays(params, options) { return this.call("capturesDays", params, undefined, options); }
  /** The album goes; its pictures stay. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Ok>} */
  capturesDeleteAlbum(params, options) { return this.call("capturesDeleteAlbum", params, undefined, options); }
  /** This face is not the person it was put with; it is never put back by itself. @param {{face: string}} params @returns {Promise<import('./curodav-api.types.js').Ok>} */
  capturesFaceApart(params, options) { return this.call("capturesFaceApart", params, undefined, options); }
  /** A face, cut round from its picture, as WebP. @param {{face: string}} params @returns {Promise<Blob>} */
  capturesFaceImage(params, options) { return this.call("capturesFaceImage", params, undefined, options); }
  /** Keeps the uploaded file. `{replaces: uid}` makes it the edited version of that item: same uid, date, albums and favourite; the file it replaces is kept in the account's .edits. @param {{upload_id: string}} params @param {import('./curodav-api.types.js').CapturesFinishBody} body @returns {Promise<import('./curodav-api.types.js').CapturesFileKept>} */
  capturesFinishUpload(params, body, options) { return this.call("capturesFinishUpload", params, body, options); }
  /** A real folder of the account's folder: breadcrumb, subfolders with counts and covers, and its own item count. @param {{path?: string}} [params] @returns {Promise<import('./curodav-api.types.js').CapturesFolderListing>} */
  capturesFolders(params, options) { return this.call("capturesFolders", params, undefined, options); }
  /** One picture or video with the timeline's fields, `binned`, and `albums` (manual and auto) it shows in. Another account's shared item comes with `theirs` and `by`, no albums, and is never a favourite here. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').CapturesItemDetail>} */
  capturesItem(params, options) { return this.call("capturesItem", params, undefined, options); }
  /** `{uids}`: keep these as they are; a group of kept items is not offered again. Nothing is binned or removed here. @param {import('./curodav-api.types.js').UidsBody} body @returns {Promise<import('./curodav-api.types.js').CapturesKept>} */
  capturesKeepSimilar(body, options) { return this.call("capturesKeepSimilar", undefined, body, options); }
  /** Which of these SHA-256 hashes are already kept, so the phone sends only what is missing. @param {import('./curodav-api.types.js').CapturesHashesBody} body @returns {Promise<import('./curodav-api.types.js').CapturesKnown>} */
  capturesKnown(body, options) { return this.call("capturesKnown", undefined, body, options); }
  /** Leaves an album shared with the account; the photos it put in leave with it. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Ok>} */
  capturesLeaveAlbum(params, options) { return this.call("capturesLeaveAlbum", params, undefined, options); }
  /** `{others}`: these people's faces become this person's. @param {{person: string}} params @param {import('./curodav-api.types.js').CapturesMergeBody} body @returns {Promise<import('./curodav-api.types.js').CapturesPerson>} */
  capturesMergePeople(params, body, options) { return this.call("capturesMergePeople", params, body, options); }
  /** Months @returns {Promise<import('./curodav-api.types.js').CapturesMonths>} */
  capturesMonths(options) { return this.call("capturesMonths", undefined, undefined, options); }
  /** `{name, kind: manual|auto, description?, sort?, rules?}`. @param {import('./curodav-api.types.js').CapturesNewAlbumBody} body @returns {Promise<import('./curodav-api.types.js').CapturesOwnAlbum>} */
  capturesNewAlbum(body, options) { return this.call("capturesNewAlbum", undefined, body, options); }
  /** The file as stored (a video plays from here: it answers Range requests, so it can seek); `download` names it, so a browser saves it. @param {{uid: string, download?: boolean}} params @returns {Promise<Blob>} */
  capturesOriginal(params, options) { return this.call("capturesOriginal", params, undefined, options); }
  /** The account's people (`people`, how many are `hidden`, whether search by look is `smart`); `off` while faces are off. @param {{hidden?: boolean}} [params] @returns {Promise<import('./curodav-api.types.js').CapturesPeople>} */
  capturesPeople(params, options) { return this.call("capturesPeople", params, undefined, options); }
  /** The named or gathered people in one of the account's own pictures. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').CapturesPeopleIn>} */
  capturesPeopleIn(params, options) { return this.call("capturesPeopleIn", params, undefined, options); }
  /** A person with their `faces` (each with the picture it is in); their pictures are the timeline with `person`. @param {{person: string}} params @returns {Promise<import('./curodav-api.types.js').CapturesPersonFaces>} */
  capturesPerson(params, options) { return this.call("capturesPerson", params, undefined, options); }
  /** `{pinned: bool}`: a pinned album stays in the sidebar. @param {{uid: string}} params @param {import('./curodav-api.types.js').CapturesPinBody} body @returns {Promise<import('./curodav-api.types.js').Ok>} */
  capturesPinAlbum(params, body, options) { return this.call("capturesPinAlbum", params, body, options); }
  /** Where things were taken, a list of place names with counts. @returns {Promise<import('./curodav-api.types.js').CapturesPlaces>} */
  capturesPlaces(options) { return this.call("capturesPlaces", undefined, undefined, options); }
  /** A video for the player: its playable copy when one was made (videos.py), else the original. @param {{uid: string}} params @returns {Promise<Blob>} */
  capturesPlay(params, options) { return this.call("capturesPlay", params, undefined, options); }
  /** A smaller copy as WebP with no metadata, at the next step of 160, 480, 960, 1600 or 2400 above `w`. @param {{uid: string, w?: number}} params @returns {Promise<Blob>} */
  capturesRendition(params, options) { return this.call("capturesRendition", params, undefined, options); }
  /** `{"problems": [{"method", "path", "kind", "reason", "times"}]}`: what a page or a phone could not reach. Each becomes a line in Settings, Logs. @param {import('./curodav-api.types.js').ProblemsBody} body @returns {Promise<import('./curodav-api.types.js').Written>} */
  capturesReportProblems(body, options) { return this.call("capturesReportProblems", undefined, body, options); }
  /** Puts back every item taken out of an auto album: `{restored}`. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').CapturesRestored>} */
  capturesRestoreAlbumItems(params, options) { return this.call("capturesRestoreAlbumItems", params, undefined, options); }
  /** Keeps what arrived in the account's folder by itself (Syncthing). @returns {Promise<import('./curodav-api.types.js').CapturesScan>} */
  capturesScan(options) { return this.call("capturesScan", undefined, undefined, options); }
  /** `{account, role: viewer|contributor}`: shares the account's album with another account on this Captures, or changes its role. @param {{uid: string}} params @param {import('./curodav-api.types.js').CapturesShareBody} body @returns {Promise<import('./curodav-api.types.js').CapturesMembers>} */
  capturesShareAlbum(params, body, options) { return this.call("capturesShareAlbum", params, body, options); }
  /** Phone Signin @param {import('./curodav-api.types.js').SignInBody} body @returns {Promise<import('./curodav-api.types.js').PhoneSignedIn>} */
  capturesSignin(body, options) { return this.call("capturesSignin", undefined, body, options); }
  /** Phone Signout @returns {Promise<null>} */
  capturesSignout(options) { return this.call("capturesSignout", undefined, undefined, options); }
  /** Groups of alike photos, for review. Without the AI, photos from the same day by their small copies, and each visit works out more while `waiting`; with it (`by_look`), any two photos by their look, `waiting` for the AI worker. @returns {Promise<import('./curodav-api.types.js').CapturesSimilar>} */
  capturesSimilar(options) { return this.call("capturesSimilar", undefined, undefined, options); }
  /** Starts an upload, or finds the one for the same file: `{id, received}`, or `{duplicate}` when it is already kept. @param {import('./curodav-api.types.js').CapturesUploadBody} body @returns {Promise<import('./curodav-api.types.js').CapturesUploadStarted>} */
  capturesStartUpload(body, options) { return this.call("capturesStartUpload", undefined, body, options); }
  /** Search suggestions for what is typed, grouped by kind; each entry carries the filter it becomes. @param {{q?: string}} [params] @returns {Promise<import('./curodav-api.types.js').CapturesSuggestions>} */
  capturesSuggest(params, options) { return this.call("capturesSuggest", params, undefined, options); }
  /** Everything around the timeline in one answer: how many items, the months (with the partners' photos the account shows), places, the sidebar's albums, and what is switched on. @returns {Promise<import('./curodav-api.types.js').CapturesSummary>} */
  capturesSummary(options) { return this.call("capturesSummary", undefined, undefined, options); }
  /** A page of pictures and videos, newest first. The search filters (q, kind, place, camera, album, folder, name, favourites, shape, from, to) narrow it and add `count` and `months` on the first page; `album` alone is that album in its own order; `inside` is a folder's own items; `state` is archive or bin for those lists instead of the timeline; `until` (a day) makes the page reach back to that day in one go (up to 5000 items), for the scrubber. @param {{cursor?: string, limit?: number, day?: string, inside?: (string|null), state?: string, until?: string, q?: string, look?: string, person?: string, kind?: string, place?: string, camera?: string, album?: string, folder?: string, name?: string, favourites?: string, shape?: string, from?: string, to?: string}} [params] @returns {Promise<import('./curodav-api.types.js').CapturesTimeline>} */
  capturesTimeline(params, options) { return this.call("capturesTimeline", params, undefined, options); }
  /** `{account}`: takes an account off the album, with the photos it put in. @param {{uid: string}} params @param {import('./curodav-api.types.js').CapturesUnshareBody} body @returns {Promise<import('./curodav-api.types.js').CapturesMembers>} */
  capturesUnshareAlbum(params, body, options) { return this.call("capturesUnshareAlbum", params, body, options); }
  /** One chunk of the file, starting at `offset`. A 409 says where the server is, so the phone can carry on from there. @param {{upload_id: string, offset?: number}} params @param {BodyInit} body @returns {Promise<import('./curodav-api.types.js').CapturesReceived>} */
  capturesUploadChunk(params, body, options) { return this.call("capturesUploadChunk", params, body, options); }
  /** Upload Status @param {{upload_id: string}} params @returns {Promise<import('./curodav-api.types.js').CapturesUploadStatus>} */
  capturesUploadStatus(params, options) { return this.call("capturesUploadStatus", params, undefined, options); }
  /** Change Contact @param {{uid: string}} params @param {import('./curodav-api.types.js').ContactBody} body @returns {Promise<import('./curodav-api.types.js').Contact>} */
  changeContact(params, body, options) { return this.call("changeContact", params, body, options); }
  /** Change Event options.headers may name if-match. @param {{uid: string, scope?: ("this"|"following"|"all")}} params @param {import('./curodav-api.types.js').EventBody} body @returns {Promise<import('./curodav-api.types.js').Event>} */
  changeEvent(params, body, options) { return this.call("changeEvent", params, body, options); }
  /** Change Feed @param {{uid: string}} params @param {import('./curodav-api.types.js').FeedBody} body @returns {Promise<import('./curodav-api.types.js').FeedSource>} */
  changeFeed(params, body, options) { return this.call("changeFeed", params, body, options); }
  /** Change Link @param {{uid: string}} params @param {import('./curodav-api.types.js').LinkBody} body @returns {Promise<import('./curodav-api.types.js').FeedLink>} */
  changeLink(params, body, options) { return this.call("changeLink", params, body, options); }
  /** Change Task options.headers may name if-match. @param {{uid: string}} params @param {import('./curodav-api.types.js').TaskBody} body @returns {Promise<import('./curodav-api.types.js').Task>} */
  changeTask(params, body, options) { return this.call("changeTask", params, body, options); }
  /** Add `?v=` with the contact's `photo_version` so the phone can keep it. @param {{uid: string}} params @returns {Promise<Blob>} */
  contactPhoto(params, options) { return this.call("contactPhoto", params, undefined, options); }
  /** Create Contact @param {import('./curodav-api.types.js').ContactBody} body @returns {Promise<import('./curodav-api.types.js').Contact>} */
  createContact(body, options) { return this.call("createContact", undefined, body, options); }
  /** Create Event @param {import('./curodav-api.types.js').EventBody} body @returns {Promise<import('./curodav-api.types.js').Event>} */
  createEvent(body, options) { return this.call("createEvent", undefined, body, options); }
  /** Create Link @param {import('./curodav-api.types.js').LinkBody} body @returns {Promise<import('./curodav-api.types.js').FeedLink>} */
  createLink(body, options) { return this.call("createLink", undefined, body, options); }
  /** Create Source @param {import('./curodav-api.types.js').SourceBody} body @returns {Promise<import('./curodav-api.types.js').Source>} */
  createSource(body, options) { return this.call("createSource", undefined, body, options); }
  /** Create Task @param {import('./curodav-api.types.js').TaskBody} body @returns {Promise<import('./curodav-api.types.js').Task>} */
  createTask(body, options) { return this.call("createTask", undefined, body, options); }
  /** Time made by hand for one day; it takes its hours out of any rule's that day. @param {import('./curodav-api.types.js').TimeAllocationBody} body @returns {Promise<import('./curodav-api.types.js').TimeAllocation>} */
  createTimeAllocation(body, options) { return this.call("createTimeAllocation", undefined, body, options); }
  /** Delete Contact @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').ContactDeleted>} */
  deleteContact(params, options) { return this.call("deleteContact", params, undefined, options); }
  /** Delete Event options.headers may name if-match. @param {{uid: string, scope?: ("this"|"following"|"all")}} params @returns {Promise<import('./curodav-api.types.js').CalendarDeleted>} */
  deleteEvent(params, options) { return this.call("deleteEvent", params, undefined, options); }
  /** Delete Feed @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').FeedDeleted>} */
  deleteFeed(params, options) { return this.call("deleteFeed", params, undefined, options); }
  /** Moves to the trash; the answer's trash_id restores it (POST /files/trash/restore). options.headers may name if-match. @param {{path: string}} params @returns {Promise<import('./curodav-api.types.js').FileBinned>} */
  deleteFile(params, options) { return this.call("deleteFile", params, undefined, options); }
  /** Delete Link @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').FeedDeleted>} */
  deleteLink(params, options) { return this.call("deleteLink", params, undefined, options); }
  /** Delete Task options.headers may name if-match. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').CalendarDeleted>} */
  deleteTask(params, options) { return this.call("deleteTask", params, undefined, options); }
  /** Takes away time made by hand; a rule's changed day is freed instead, and the rule stays. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Ok>} */
  deleteTimeAllocation(params, options) { return this.call("deleteTimeAllocation", params, undefined, options); }
  /** Body: a spec, or {"text": "--article a.md --tag x"}, or {"recipe": name, ...changes}. @param {import('./curodav-api.types.js').DocumentBody} body @returns {Promise<import('./curodav-api.types.js').DocumentJob>} */
  documentsBuild(body, options) { return this.call("documentsBuild", undefined, body, options); }
  /** Builds @returns {Promise<import('./curodav-api.types.js').DocumentJobs>} */
  documentsBuilds(options) { return this.call("documentsBuilds", undefined, undefined, options); }
  /** Change Front @param {import('./curodav-api.types.js').DocumentFrontBody} body @returns {Promise<import('./curodav-api.types.js').DocumentFrontAnswer>} */
  documentsChangeFront(body, options) { return this.call("documentsChangeFront", undefined, body, options); }
  /** Change Settings @param {import('./curodav-api.types.js').DocumentChoicesBody} body @returns {Promise<import('./curodav-api.types.js').DocumentDefaultsAnswer>} */
  documentsChangeSettings(body, options) { return this.call("documentsChangeSettings", undefined, body, options); }
  /** What to fix before building (unknown sources, missing notes, figures without captions, skipped headings) and the length. @param {import('./curodav-api.types.js').DocumentBody} body @returns {Promise<import('./curodav-api.types.js').DocumentChecks>} */
  documentsCheck(body, options) { return this.call("documentsCheck", undefined, body, options); }
  /** Delete Recipe @param {{name: string}} params @returns {Promise<import('./curodav-api.types.js').DocumentDeleted>} */
  documentsDeleteRecipe(params, options) { return this.call("documentsDeleteRecipe", params, undefined, options); }
  /** Delete Theme @param {{name: string}} params @returns {Promise<import('./curodav-api.types.js').DocumentDeleted>} */
  documentsDeleteTheme(params, options) { return this.call("documentsDeleteTheme", params, undefined, options); }
  /** Front @returns {Promise<import('./curodav-api.types.js').DocumentFrontAnswer>} */
  documentsFront(options) { return this.call("documentsFront", undefined, undefined, options); }
  /** Job @param {{job_id: string}} params @returns {Promise<import('./curodav-api.types.js').DocumentJob>} */
  documentsJob(params, options) { return this.call("documentsJob", params, undefined, options); }
  /** Options @returns {Promise<import('./curodav-api.types.js').DocumentOptions>} */
  documentsOptions(options) { return this.call("documentsOptions", undefined, undefined, options); }
  /** Recipes @returns {Promise<import('./curodav-api.types.js').DocumentRecipes>} */
  documentsRecipes(options) { return this.call("documentsRecipes", undefined, undefined, options); }
  /** Save Recipe @param {{name: string}} params @param {import('./curodav-api.types.js').DocumentSpecBody} body @returns {Promise<import('./curodav-api.types.js').DocumentRecipe>} */
  documentsSaveRecipe(params, body, options) { return this.call("documentsSaveRecipe", params, body, options); }
  /** Save Theme @param {{name: string}} params @param {import('./curodav-api.types.js').DocumentThemeBody} body @returns {Promise<import('./curodav-api.types.js').DocumentThemeSaved>} */
  documentsSaveTheme(params, body, options) { return this.call("documentsSaveTheme", params, body, options); }
  /** Duplicate Event @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Event>} */
  duplicateEvent(params, options) { return this.call("duplicateEvent", params, undefined, options); }
  /** Duplicate Task @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Task>} */
  duplicateTask(params, options) { return this.call("duplicateTask", params, undefined, options); }
  /** Body: {"ops": [...], "summary": "..."} with the Markdown operations of MCP's edit_note (find, heading); the revision comes from If-Match (or "revision" in the body). The path keeps its old name so clients need no new URL. options.headers may name if-match. @param {{uid: string}} params @param {import('./curodav-api.types.js').NoteEditBody} body @returns {Promise<import('./curodav-api.types.js').NoteEdited>} */
  editNote(params, body, options) { return this.call("editNote", params, body, options); }
  /** Export Opml @returns {Promise<Blob>} */
  exportOpml(options) { return this.call("exportOpml", undefined, undefined, options); }
  /** The file's bytes, with Range support for streaming and resuming downloads. @param {{path: string}} params @returns {Promise<Blob>} */
  fileContent(params, options) { return this.call("fileContent", params, undefined, options); }
  /** File Thumbnail @param {{path: string, size?: number}} params @returns {Promise<Blob>} */
  fileThumbnail(params, options) { return this.call("fileThumbnail", params, undefined, options); }
  /** Finance Add @param {import('./curodav-api.types.js').MoneyBody} body @returns {Promise<import('./curodav-api.types.js').Transaction>} */
  financeAdd(body, options) { return this.call("financeAdd", undefined, body, options); }
  /** Body: {"uid", "name", "type": cash, bank, savings or credit_card, "currency", "opening_balance", "opening_date", "abbreviation"}. The phone makes the uid; sent twice it makes one account. Balance, date and currency may be left out: 0, today, the default one. @param {import('./curodav-api.types.js').MoneyAccountBody} body @returns {Promise<import('./curodav-api.types.js').Account>} */
  financeAddAccount(body, options) { return this.call("financeAddAccount", undefined, body, options); }
  /** Finance Change @param {{uid: string}} params @param {import('./curodav-api.types.js').MoneyBody} body @returns {Promise<import('./curodav-api.types.js').Transaction>} */
  financeChange(params, body, options) { return this.call("financeChange", params, body, options); }
  /** Finance Delete @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Uid>} */
  financeDelete(params, options) { return this.call("financeDelete", params, undefined, options); }
  /** Takes a tag's limit away: in `currency`, or in every one. @param {{tag: string, currency?: string}} params @returns {Promise<import('./curodav-api.types.js').LimitGone>} */
  financeDeleteLimit(params, options) { return this.call("financeDeleteLimit", params, undefined, options); }
  /** Finance Overview @returns {Promise<import('./curodav-api.types.js').FinanceOverview>} */
  financeOverview(options) { return this.call("financeOverview", undefined, undefined, options); }
  /** Body: {"tag", "amount", "currency"}: what the tag may cost in a month. Makes the limit or changes the one there is. @param {import('./curodav-api.types.js').MoneyLimitBody} body @returns {Promise<import('./curodav-api.types.js').MonthlyLimit>} */
  financeSetLimit(body, options) { return this.call("financeSetLimit", undefined, body, options); }
  /** Finance Transactions @param {{since?: string, offset?: number, limit?: number}} [params] @returns {Promise<import('./curodav-api.types.js').Transactions>} */
  financeTransactions(params, options) { return this.call("financeTransactions", params, undefined, options); }
  /** Forget Link @param {{app: string, kind: string, item: string}} params @returns {Promise<import('./curodav-api.types.js').AppLinkGone>} */
  forgetAppLink(params, options) { return this.call("forgetAppLink", params, undefined, options); }
  /** Get Link @param {{app: string, kind: string, item: string}} params @returns {Promise<import('./curodav-api.types.js').AppLink>} */
  getAppLink(params, options) { return this.call("getAppLink", params, undefined, options); }
  /** Get Citation @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').CitationDetail>} */
  getCitation(params, options) { return this.call("getCitation", params, undefined, options); }
  /** Get Contact @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Contact>} */
  getContact(params, options) { return this.call("getContact", params, undefined, options); }
  /** Get Discipline @param {{name: string, semester_uid?: string}} params @returns {Promise<import('./curodav-api.types.js').UniversityDisciplineDetail>} */
  getDiscipline(params, options) { return this.call("getDiscipline", params, undefined, options); }
  /** Get Entry @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').EntryDetail>} */
  getEntry(params, options) { return this.call("getEntry", params, undefined, options); }
  /** Get Event @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Event>} */
  getEvent(params, options) { return this.call("getEvent", params, undefined, options); }
  /** Get Habit @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').HabitDetail>} */
  getHabit(params, options) { return this.call("getHabit", params, undefined, options); }
  /** Get Note @param {{uid: string, include_blocks?: boolean}} params @returns {Promise<import('./curodav-api.types.js').Note>} */
  getNote(params, options) { return this.call("getNote", params, undefined, options); }
  /** Get Note Version @param {{version_uid: string}} params @returns {Promise<import('./curodav-api.types.js').NoteVersionText>} */
  getNoteVersion(params, options) { return this.call("getNoteVersion", params, undefined, options); }
  /** One source by its ref or handle, with the notes that cite it. @param {{ref: string}} params @returns {Promise<import('./curodav-api.types.js').SourceDetail>} */
  getSource(params, options) { return this.call("getSource", params, undefined, options); }
  /** Get Task @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Task>} */
  getTask(params, options) { return this.call("getTask", params, undefined, options); }
  /** Any of the create fields, and "archived": true to stop tracking it (false brings it back). @param {{uid: string}} params @param {import('./curodav-api.types.js').HabitBody} body @returns {Promise<import('./curodav-api.types.js').HabitSaved>} */
  habitChange(params, body, options) { return this.call("habitChange", params, body, options); }
  /** {"title", "repeat": {"every": "day"}, "target", "unit", "avoid", "icon", "color", "reminder_time", "tags"}. @param {import('./curodav-api.types.js').HabitBody} body @returns {Promise<import('./curodav-api.types.js').HabitSaved>} */
  habitCreate(body, options) { return this.call("habitCreate", undefined, body, options); }
  /** {"start": "2026-12-20", "end": "2026-12-27"}; start defaults to today. @param {{uid: string}} params @param {import('./curodav-api.types.js').HabitPauseBody} body @returns {Promise<import('./curodav-api.types.js').HabitDetail>} */
  habitPause(params, body, options) { return this.call("habitPause", params, body, options); }
  /** Resume @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').HabitDetail>} */
  habitResume(params, options) { return this.call("habitResume", params, undefined, options); }
  /** Albums @param {{sensitive?: boolean}} [params] @returns {Promise<import('./curodav-api.types.js').ImageAlbums>} */
  imagesAlbums(params, options) { return this.call("imagesAlbums", params, undefined, options); }
  /** The picture as WebP, as wide as the next step of 160, 480, 960, 1600 or 2400 above `w`. @param {{uid: string, w?: number, sensitive?: boolean}} params @returns {Promise<Blob>} */
  imagesFile(params, options) { return this.call("imagesFile", params, undefined, options); }
  /** A page of pictures, newest first; `fit` (width over height) keeps those that suit that shape. Pictures with a sensitive keyword are left out unless asked for. @param {{q?: string, album?: string, cursor?: string, limit?: number, sensitive?: boolean, fit?: number}} [params] @returns {Promise<import('./curodav-api.types.js').ImagePage>} */
  imagesList(params, options) { return this.call("imagesList", params, undefined, options); }
  /** Copies a picture to where `kind` (profile, contact, banner, cover, playlist) keeps its own, cut to `box` (left, top, right, bottom as fractions) or the middle. `target` is the avatar or banner of the profile, a contact, page, entry or playlist uid; empty for Home's banner. @param {{kind: string, target: string}} params @param {import('./curodav-api.types.js').ImageSlotBody} body @returns {Promise<import('./curodav-api.types.js').ImageSlot>} */
  imagesSlot(params, body, options) { return this.call("imagesSlot", params, body, options); }
  /** Keeps one picture, once however often it is sent; `album` is a board filled by hand. @param {import('./curodav-api.types.js').Body_imagesUpload|FormData} body @returns {Promise<import('./curodav-api.types.js').ArtSaved>} */
  imagesUpload(body, options) { return this.call("imagesUpload", undefined, body, options); }
  /** Import Opml @param {BodyInit} body @returns {Promise<import('./curodav-api.types.js').FeedImported>} */
  importOpml(body, options) { return this.call("importOpml", undefined, body, options); }
  /** Keep Link @param {{app: string, kind: string, item: string}} params @param {import('./curodav-api.types.js').AppLinkBody} body @returns {Promise<import('./curodav-api.types.js').AppLink>} */
  keepAppLink(params, body, options) { return this.call("keepAppLink", params, body, options); }
  /** Keep Links @param {{app: string}} params @param {import('./curodav-api.types.js').AppLinksBody} body @returns {Promise<import('./curodav-api.types.js').AppLinksKept>} */
  keepAppLinks(params, body, options) { return this.call("keepAppLinks", params, body, options); }
  /** Reading statistics: time read, progress, books finished, streaks, for the week, month, year or all time. @param {{range?: string}} [params] @returns {Promise<import('./curodav-api.types.js').ReadingStats>} */
  libraryStats(params, options) { return this.call("libraryStats", params, undefined, options); }
  /** The preview picture of a link; `size` asks for a smaller copy. @param {{uid: string, size?: number}} params @returns {Promise<Blob>} */
  linkCover(params, options) { return this.call("linkCover", params, undefined, options); }
  /** List Links @param {{app: string, kind?: string, tag?: string, space?: string, day?: string, cursor?: string, limit?: number}} params @returns {Promise<import('./curodav-api.types.js').AppLinkPage>} */
  listAppLinks(params, options) { return this.call("listAppLinks", params, undefined, options); }
  /** List Changes @param {{since?: string, areas?: string, limit?: number}} [params] @returns {Promise<import('./curodav-api.types.js').Changes>} */
  listChanges(params, options) { return this.call("listChanges", params, undefined, options); }
  /** List Citations @param {{q?: string, types?: (Array<string>|null), cursor?: string, limit?: number}} [params] @returns {Promise<import('./curodav-api.types.js').CitationPage>} */
  listCitations(params, options) { return this.call("listCitations", params, undefined, options); }
  /** List Contacts @param {{q?: string, updated_since?: string, include_archived?: boolean}} [params] @returns {Promise<import('./curodav-api.types.js').Contacts>} */
  listContacts(params, options) { return this.call("listContacts", params, undefined, options); }
  /** List Entries @param {{q?: string, kind?: string, subject?: string}} [params] @returns {Promise<import('./curodav-api.types.js').Entries>} */
  listEntries(params, options) { return this.call("listEntries", params, undefined, options); }
  /** List Entry Kinds @returns {Promise<import('./curodav-api.types.js').EntryKinds>} */
  listEntryKinds(options) { return this.call("listEntryKinds", undefined, undefined, options); }
  /** List Entry Subjects @returns {Promise<import('./curodav-api.types.js').EntrySubjects>} */
  listEntrySubjects(options) { return this.call("listEntrySubjects", undefined, undefined, options); }
  /** List Events @param {{start?: string, end?: string, tag?: string, cursor?: string, limit?: number}} [params] @returns {Promise<import('./curodav-api.types.js').EventPage>} */
  listEvents(params, options) { return this.call("listEvents", params, undefined, options); }
  /** List Exams @param {{semester_uid?: string, discipline?: string, upcoming?: boolean}} [params] @returns {Promise<import('./curodav-api.types.js').UniversityExams>} */
  listExams(params, options) { return this.call("listExams", params, undefined, options); }
  /** List Items @param {{source?: string, state?: string, q?: string, before?: string, importance?: string, limit?: number}} [params] @returns {Promise<import('./curodav-api.types.js').FeedItems>} */
  listFeedItems(params, options) { return this.call("listFeedItems", params, undefined, options); }
  /** List Feeds @returns {Promise<import('./curodav-api.types.js').FeedSources>} */
  listFeeds(options) { return this.call("listFeeds", undefined, undefined, options); }
  /** List Files @param {{path?: string}} [params] @returns {Promise<import('./curodav-api.types.js').FileFolder>} */
  listFiles(params, options) { return this.call("listFiles", params, undefined, options); }
  /** List Habits @returns {Promise<import('./curodav-api.types.js').HabitList>} */
  listHabits(options) { return this.call("listHabits", undefined, undefined, options); }
  /** List Links @param {{q?: string}} [params] @returns {Promise<import('./curodav-api.types.js').FeedLinks>} */
  listLinks(params, options) { return this.call("listLinks", params, undefined, options); }
  /** List Note Versions @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').NoteVersions>} */
  listNoteVersions(params, options) { return this.call("listNoteVersions", params, undefined, options); }
  /** List Notes @param {{space?: string, tag?: string, note_type?: string, updated_since?: string, cursor?: string, limit?: number}} [params] @returns {Promise<import('./curodav-api.types.js').NotePage>} */
  listNotes(params, options) { return this.call("listNotes", params, undefined, options); }
  /** Notebook Sources, the works notes cite, by title. @param {{q?: string, limit?: number}} [params] @returns {Promise<import('./curodav-api.types.js').SourcePage>} */
  listSources(params, options) { return this.call("listSources", params, undefined, options); }
  /** List Spaces @returns {Promise<import('./curodav-api.types.js').Spaces>} */
  listSpaces(options) { return this.call("listSpaces", undefined, undefined, options); }
  /** List Tags @param {{space?: string}} [params] @returns {Promise<import('./curodav-api.types.js').Tags>} */
  listTags(params, options) { return this.call("listTags", params, undefined, options); }
  /** List Tasks @param {{status?: string, tag?: string, due_before?: string, due_after?: string, cursor?: string, limit?: number}} [params] @returns {Promise<import('./curodav-api.types.js').TaskPage>} */
  listTasks(params, options) { return this.call("listTasks", params, undefined, options); }
  /** Each day's time allocations from `start` to `end` (both YYYY-MM-DD, at most 42 days), rules and hand-made ones together. @param {{start: string, end?: string}} params @returns {Promise<import('./curodav-api.types.js').TimeAllocations>} */
  listTimeAllocations(params, options) { return this.call("listTimeAllocations", params, undefined, options); }
  /** Mark Item @param {{uid: string}} params @param {import('./curodav-api.types.js').FeedItemBody} body @returns {Promise<import('./curodav-api.types.js').FeedItem>} */
  markFeedItem(params, body, options) { return this.call("markFeedItem", params, body, options); }
  /** Mark All Read @param {import('./curodav-api.types.js').FeedReadBody} body @returns {Promise<import('./curodav-api.types.js').FeedMarked>} */
  markFeedsRead(body, options) { return this.call("markFeedsRead", undefined, body, options); }
  /** Adds a browse or search result to the library, with its status and rating. @param {import('./curodav-api.types.js').MediaNewBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaAdd(body, options) { return this.call("mediaAdd", undefined, body, options); }
  /** Media Add Bookmark @param {{uid: string}} params @param {import('./curodav-api.types.js').BookmarkBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaAddBookmark(params, body, options) { return this.call("mediaAddBookmark", params, body, options); }
  /** The Add window: {"chosen", "kind", "status", "token"}; the token names a file sent to /media/incoming before. A manga folder comes as "folder" (plack_web.add_manga) instead of a token. @param {import('./curodav-api.types.js').MediaAddBody} body @returns {Promise<import('./curodav-api.types.js').MediaAdded>} */
  mediaAddEntry(body, options) { return this.call("mediaAddEntry", undefined, body, options); }
  /** Media Add Highlight @param {{uid: string}} params @param {import('./curodav-api.types.js').HighlightBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaAddHighlight(params, body, options) { return this.call("mediaAddHighlight", params, body, options); }
  /** Add To Collection @param {{uid: string}} params @param {import('./curodav-api.types.js').EntriesBody} body @returns {Promise<import('./curodav-api.types.js').MediaCollectionAdded>} */
  mediaAddToCollection(params, body, options) { return this.call("mediaAddToCollection", params, body, options); }
  /** Other works by an author, from the sources. @param {{name: string}} params @returns {Promise<import('./curodav-api.types.js').MediaFoundList>} */
  mediaAuthor(params, options) { return this.call("mediaAuthor", params, undefined, options); }
  /** Lists of things to add: trending, popular and highest rated, from the lookup sources. @param {{kind: string, genre?: string, year?: number}} params @returns {Promise<import('./curodav-api.types.js').BrowseLists>} */
  mediaBrowse(params, options) { return this.call("mediaBrowse", params, undefined, options); }
  /** Media Browse Cover @param {{u: string}} params @returns {Promise<Blob>} */
  mediaBrowseCover(params, options) { return this.call("mediaBrowseCover", params, undefined, options); }
  /** {"picks": [{"uid", "fields": [names]}]}: writes the ticked proposals as one run. @param {import('./curodav-api.types.js').ReviewPicksBody} body @returns {Promise<import('./curodav-api.types.js').MediaApplied>} */
  mediaCareApply(body, options) { return this.call("mediaCareApply", undefined, body, options); }
  /** Names that are spellings of one author. @returns {Promise<import('./curodav-api.types.js').MediaAuthorGroups>} */
  mediaCareAuthors(options) { return this.call("mediaCareAuthors", undefined, undefined, options); }
  /** Care Dismiss @param {import('./curodav-api.types.js').WorksBody} body @returns {Promise<import('./curodav-api.types.js').MediaDismissed>} */
  mediaCareDismiss(body, options) { return this.call("mediaCareDismiss", undefined, body, options); }
  /** What counts as a double besides the same title; each left out stays as it was. @param {import('./curodav-api.types.js').DoublesRuleBody} body @returns {Promise<import('./curodav-api.types.js').MediaDoublesRule>} */
  mediaCareDoublesRule(body, options) { return this.call("mediaCareDoublesRule", undefined, body, options); }
  /** Care Duplicates @returns {Promise<import('./curodav-api.types.js').MediaDuplicates>} */
  mediaCareDuplicates(options) { return this.call("mediaCareDuplicates", undefined, undefined, options); }
  /** Books without an entry (new), entries whose book is gone (gone) and folders not named after their book (moved). @returns {Promise<import('./curodav-api.types.js').MediaCareFiles>} */
  mediaCareFiles(options) { return this.call("mediaCareFiles", undefined, undefined, options); }
  /** Books without an entry get one, in the background. @returns {Promise<import('./curodav-api.types.js').MediaStarted>} */
  mediaCareFilesAdd(options) { return this.call("mediaCareFilesAdd", undefined, undefined, options); }
  /** {"editions": [...]}: entries whose book is gone become Cited works. @param {import('./curodav-api.types.js').EditionsBody} body @returns {Promise<import('./curodav-api.types.js').MediaForgotten>} */
  mediaCareFilesForget(body, options) { return this.call("mediaCareFilesForget", undefined, body, options); }
  /** {"books": [store uuids]}: each moves to the Author/Title folder its details give; one Undo. @param {import('./curodav-api.types.js').BooksBody} body @returns {Promise<import('./curodav-api.types.js').MediaTidied>} */
  mediaCareFilesTidy(body, options) { return this.call("mediaCareFilesTidy", undefined, body, options); }
  /** {"uids": [...]}: looked up online (at most 25 a run); what a sure match would fill waits in Review. @param {import('./curodav-api.types.js').WorksBody} body @returns {Promise<import('./curodav-api.types.js').MediaLookedUp>} */
  mediaCareFind(body, options) { return this.call("mediaCareFind", undefined, body, options); }
  /** Care First Words @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').MediaFirstWords>} */
  mediaCareFirstWords(params, options) { return this.call("mediaCareFirstWords", params, undefined, options); }
  /** Care History @returns {Promise<import('./curodav-api.types.js').MediaChanges>} */
  mediaCareHistory(options) { return this.call("mediaCareHistory", undefined, undefined, options); }
  /** Care Job @returns {Promise<import('./curodav-api.types.js').MediaCareJob>} */
  mediaCareJob(options) { return this.call("mediaCareJob", undefined, undefined, options); }
  /** {"names": [...], "into": name}. @param {import('./curodav-api.types.js').MergeAuthorsBody} body @returns {Promise<import('./curodav-api.types.js').MediaMerged>} */
  mediaCareMerge(body, options) { return this.call("mediaCareMerge", undefined, body, options); }
  /** The entry kept takes over the others' tracking, ratings, highlights, collections and missing details; the others are deleted, their files to the Explorer's Bin. @param {import('./curodav-api.types.js').MergeDoublesBody} body @returns {Promise<import('./curodav-api.types.js').MediaDoublesMerged>} */
  mediaCareMergeDoubles(body, options) { return this.call("mediaCareMergeDoubles", undefined, body, options); }
  /** Entries without an author, a year, a cover or genres, and what each lacks. @returns {Promise<import('./curodav-api.types.js').MediaMissing>} */
  mediaCareMissing(options) { return this.call("mediaCareMissing", undefined, undefined, options); }
  /** Review in one call: figures, proposals not skipped, book files to look at, the run. @returns {Promise<import('./curodav-api.types.js').MediaCareOverview>} */
  mediaCareOverview(options) { return this.call("mediaCareOverview", undefined, undefined, options); }
  /** Keep my own details: lookups (the whole-library run and picked ones) leave these entries alone; own=false lets them in again. @param {import('./curodav-api.types.js').OwnDetailsBody} body @returns {Promise<import('./curodav-api.types.js').MediaOwnDetails>} */
  mediaCareOwn(body, options) { return this.call("mediaCareOwn", undefined, body, options); }
  /** Details found online or in keywords that wait to be ticked. @returns {Promise<import('./curodav-api.types.js').MediaReview>} */
  mediaCareReview(options) { return this.call("mediaCareReview", undefined, undefined, options); }
  /** Tidies the whole library (no `uids`) or looks up the entries given, in the background: sure matches are written as one change with one Undo, the rest wait in Review. @param {import('./curodav-api.types.js').CareRunBody} body @returns {Promise<import('./curodav-api.types.js').MediaCareJob>} */
  mediaCareRun(body, options) { return this.call("mediaCareRun", undefined, body, options); }
  /** {"keys": [...], "skip": true}: proposals hidden until shown again ({"keys": [], "skip": false} shows them all). @param {import('./curodav-api.types.js').CareSkipBody} body @returns {Promise<import('./curodav-api.types.js').MediaSkipped>} */
  mediaCareSkip(body, options) { return this.call("mediaCareSkip", undefined, body, options); }
  /** Care Suggest @param {import('./curodav-api.types.js').WorksBody} body @returns {Promise<import('./curodav-api.types.js').MediaLookedUp>} */
  mediaCareSuggest(body, options) { return this.call("mediaCareSuggest", undefined, body, options); }
  /** Care Undo @param {{change: string}} params @returns {Promise<import('./curodav-api.types.js').MediaUndone>} */
  mediaCareUndo(params, options) { return this.call("mediaCareUndo", params, undefined, options); }
  /** Change Collection @param {{uid: string}} params @param {import('./curodav-api.types.js').MediaCollectionBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaChangeCollection(params, body, options) { return this.call("mediaChangeCollection", params, body, options); }
  /** Media Change Highlight @param {{uid: string, highlight: string}} params @param {import('./curodav-api.types.js').HighlightChangeBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaChangeHighlight(params, body, options) { return this.call("mediaChangeHighlight", params, body, options); }
  /** Media Citation @param {{uid: string, edition?: string}} params @returns {Promise<import('./curodav-api.types.js').CitationForms>} */
  mediaCitation(params, options) { return this.call("mediaCitation", params, undefined, options); }
  /** Takes the entry's own cover off; one found online shows again. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').MediaEntry>} */
  mediaClearCover(params, options) { return this.call("mediaClearCover", params, undefined, options); }
  /** Keeps the picture sent; without a file it is removed. @param {{uid: string}} params @param {import('./curodav-api.types.js').Body_mediaCollectionPicture|FormData} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaCollectionPicture(params, body, options) { return this.call("mediaCollectionPicture", params, body, options); }
  /** The picture of a collection; `picture` in the list is its address, new with every change. @param {{uid: string}} params @returns {Promise<Blob>} */
  mediaCollectionPictureFile(params, options) { return this.call("mediaCollectionPictureFile", params, undefined, options); }
  /** The cover; `size` asks for a smaller JPEG for grids. @param {{uid: string, size?: number}} params @returns {Promise<Blob>} */
  mediaCover(params, options) { return this.call("mediaCover", params, undefined, options); }
  /** The dictionary the web reader shows for selected words. @param {{q?: string, lang?: string}} [params] @returns {Promise<import('./curodav-api.types.js').WordDefinition>} */
  mediaDefine(params, options) { return this.call("mediaDefine", params, undefined, options); }
  /** Deletes the entry; its files go to the Explorer's Bin, `binned` of them. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').MediaDeleted>} */
  mediaDelete(params, options) { return this.call("mediaDelete", params, undefined, options); }
  /** The collection goes; its entries stay in the library. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaDeleteCollection(params, options) { return this.call("mediaDeleteCollection", params, undefined, options); }
  /** Any of title, authors, year, series, volume, publisher, isbn, summary, keywords, genres, started_on, finished_on. @param {{uid: string}} params @param {import('./curodav-api.types.js').MediaDetailsBody} body @returns {Promise<import('./curodav-api.types.js').MediaEntry>} */
  mediaDetails(params, body, options) { return this.call("mediaDetails", params, body, options); }
  /** A book file, with Range support so a download can resume. @param {{uid: string, edition: string, format: string}} params @returns {Promise<Blob>} */
  mediaFile(params, options) { return this.call("mediaFile", params, undefined, options); }
  /** Forgets the place read or played; status, dates and watched episodes stay. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaForgetPlace(params, options) { return this.call("mediaForgetPlace", params, undefined, options); }
  /** A file is sent once and kept aside; the answer is what it says about itself, and its token for /media/add. `part`: one file of a manga folder, only kept until Add joins them. @param {{part?: boolean}} [params] @param {import('./curodav-api.types.js').Body_mediaIncoming|FormData} body @returns {Promise<import('./curodav-api.types.js').MediaIncoming>} */
  mediaIncoming(params, body, options) { return this.call("mediaIncoming", params, body, options); }
  /** Incoming Drop @param {{waiting: string}} params @returns {Promise<import('./curodav-api.types.js').MediaIncomingDropped>} */
  mediaIncomingDrop(params, options) { return this.call("mediaIncomingDrop", params, undefined, options); }
  /** An entry's details, its rating with the criteria, its videos and its reference. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').MediaEntry>} */
  mediaItem(params, options) { return this.call("mediaItem", params, undefined, options); }
  /** Media Items @param {{since?: string}} [params] @returns {Promise<import('./curodav-api.types.js').Catalogue>} */
  mediaItems(params, options) { return this.call("mediaItems", params, undefined, options); }
  /** Every entry with what a cover or a row shows, the collections, the genre list, the rating scale and the status words. Sent with an ETag: asked again with If-None-Match, an unchanged library is a short 304. @returns {Promise<import('./curodav-api.types.js').MediaLibrary>} */
  mediaLibrary(options) { return this.call("mediaLibrary", undefined, undefined, options); }
  /** Media Lookups @returns {Promise<import('./curodav-api.types.js').LookupSources>} */
  mediaLookups(options) { return this.call("mediaLookups", undefined, undefined, options); }
  /** {"status"}, {"rating"} or {"criteria": {name: value}}, in the library's own scale; answers the rating as it is now. @param {{uid: string}} params @param {import('./curodav-api.types.js').MediaMarkBody} body @returns {Promise<import('./curodav-api.types.js').MediaMarked>} */
  mediaMark(params, body, options) { return this.call("mediaMark", params, body, options); }
  /** {"name", "description", "icon", "entries"} for a hand-picked one, or "rules" for one that fills itself. @param {import('./curodav-api.types.js').MediaCollectionBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaNewCollection(body, options) { return this.call("mediaNewCollection", undefined, body, options); }
  /** A new note about the entry, with the entry in its bibliography; `url` is where it opens on the web. @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').NoteMade>} */
  mediaNewNote(params, options) { return this.call("mediaNewNote", params, undefined, options); }
  /** Media Now @param {{finished_days?: number}} [params] @returns {Promise<import('./curodav-api.types.js').CitationsNow>} */
  mediaNow(params, options) { return this.call("mediaNow", params, undefined, options); }
  /** Body: {"cfi", "fraction", "at"}. Not logged: a reader sends it every few pages. @param {{uid: string}} params @param {import('./curodav-api.types.js').MediaPositionBody} body @returns {Promise<import('./curodav-api.types.js').ReadingPlaceSaved>} */
  mediaPosition(params, body, options) { return this.call("mediaPosition", params, body, options); }
  /** Media Rating @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').MediaRating>} */
  mediaRating(params, options) { return this.call("mediaRating", params, undefined, options); }
  /** Media Reading @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').BookReading>} */
  mediaReading(params, options) { return this.call("mediaReading", params, undefined, options); }
  /** Media Remove Bookmark @param {{uid: string, bookmark: string}} params @returns {Promise<null>} */
  mediaRemoveBookmark(params, options) { return this.call("mediaRemoveBookmark", params, undefined, options); }
  /** Remove From Collection @param {{uid: string}} params @param {import('./curodav-api.types.js').EntriesBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaRemoveFromCollection(params, body, options) { return this.call("mediaRemoveFromCollection", params, body, options); }
  /** Media Remove Highlight @param {{uid: string, highlight: string}} params @returns {Promise<null>} */
  mediaRemoveHighlight(params, options) { return this.call("mediaRemoveHighlight", params, undefined, options); }
  /** {"genres": [...] or null, "scale": key, "source": {"key", "on"}}. @param {import('./curodav-api.types.js').MediaSettingsBody} body @returns {Promise<import('./curodav-api.types.js').MediaSettings>} */
  mediaSaveSettings(body, options) { return this.call("mediaSaveSettings", undefined, body, options); }
  /** Media Search @param {{kind: string, q: string}} params @returns {Promise<import('./curodav-api.types.js').MediaFoundList>} */
  mediaSearch(params, options) { return this.call("mediaSearch", params, undefined, options); }
  /** Looks in the sources of several kinds at once (`kinds` joined by commas), a section for each. @param {{kinds: string, q: string}} params @returns {Promise<import('./curodav-api.types.js').MediaFoundByKind>} */
  mediaSearchKinds(params, options) { return this.call("mediaSearchKinds", params, undefined, options); }
  /** Set Cover @param {{uid: string}} params @param {import('./curodav-api.types.js').Body_mediaSetCover|FormData} body @returns {Promise<import('./curodav-api.types.js').MediaEntry>} */
  mediaSetCover(params, body, options) { return this.call("mediaSetCover", params, body, options); }
  /** Settings @returns {Promise<import('./curodav-api.types.js').MediaSettings>} */
  mediaSettings(options) { return this.call("mediaSettings", undefined, undefined, options); }
  /** The shelves Search shows before anything is typed, kept on disk so they show at once; old ones are fetched again after. @returns {Promise<import('./curodav-api.types.js').MediaStarter>} */
  mediaStarter(options) { return this.call("mediaStarter", undefined, undefined, options); }
  /** Reading statistics for the week, month, year or all time. @param {{range?: string}} [params] @returns {Promise<import('./curodav-api.types.js').ReadingStats>} */
  mediaStats(params, options) { return this.call("mediaStats", params, undefined, options); }
  /** Body: {"seconds", "day"}. Not logged, like the position. @param {{uid: string}} params @param {import('./curodav-api.types.js').MediaTimeBody} body @returns {Promise<import('./curodav-api.types.js').ReadingTime>} */
  mediaTime(params, body, options) { return this.call("mediaTime", params, body, options); }
  /** Media Tracking @param {{uid: string}} params @param {import('./curodav-api.types.js').MediaTrackingBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  mediaTracking(params, body, options) { return this.call("mediaTracking", params, body, options); }
  /** This year's reading: seconds read and books finished. @returns {Promise<import('./curodav-api.types.js').MediaYear>} */
  mediaYear(options) { return this.call("mediaYear", undefined, undefined, options); }
  /** Move File options.headers may name if-match. @param {import('./curodav-api.types.js').FileMoveBody} body @returns {Promise<import('./curodav-api.types.js').FileItem>} */
  moveFile(body, options) { return this.call("moveFile", undefined, body, options); }
  /** An artist's own picture, as the web keeps it; 404 when they have none. @param {{name?: string}} [params] @returns {Promise<Blob>} */
  musicArtistPicture(params, options) { return this.call("musicArtistPicture", params, undefined, options); }
  /** Add a song, second step: the checked details go into the file, which moves into the music. @param {{waiting: string}} params @param {import('./curodav-api.types.js').SongAddBody} body @returns {Promise<import('./curodav-api.types.js').MusicAddedSong>} */
  musicCareAddSong(params, body, options) { return this.call("musicCareAddSong", params, body, options); }
  /** Albums @returns {Promise<import('./curodav-api.types.js').MusicAlbums>} */
  musicCareAlbums(options) { return this.call("musicCareAlbums", undefined, undefined, options); }
  /** Apply Loose @param {{track_id: string}} params @param {import('./curodav-api.types.js').SongMatchBody} body @returns {Promise<import('./curodav-api.types.js').MusicChanged>} */
  musicCareApplyLoose(params, body, options) { return this.call("musicCareApplyLoose", params, body, options); }
  /** Apply Match @param {import('./curodav-api.types.js').SongsReleaseBody} body @returns {Promise<import('./curodav-api.types.js').MusicChanged>} */
  musicCareApplyMatch(body, options) { return this.call("musicCareApplyMatch", undefined, body, options); }
  /** Apply Names @param {import('./curodav-api.types.js').SongsNamesBody} body @returns {Promise<import('./curodav-api.types.js').MusicMoved>} */
  musicCareApplyNames(body, options) { return this.call("musicCareApplyNames", undefined, body, options); }
  /** Artists @returns {Promise<import('./curodav-api.types.js').MusicCareArtists>} */
  musicCareArtists(options) { return this.call("musicCareArtists", undefined, undefined, options); }
  /** Change Artists @param {import('./curodav-api.types.js').MusicArtistNamesBody} body @returns {Promise<import('./curodav-api.types.js').MusicChanged>} */
  musicCareChangeArtists(body, options) { return this.call("musicCareChangeArtists", undefined, body, options); }
  /** Change Genres @param {import('./curodav-api.types.js').MusicNamesBody} body @returns {Promise<import('./curodav-api.types.js').MusicChanged>} */
  musicCareChangeGenres(body, options) { return this.call("musicCareChangeGenres", undefined, body, options); }
  /** Change Song @param {{track_id: string}} params @param {import('./curodav-api.types.js').SongBody} body @returns {Promise<import('./curodav-api.types.js').MusicChanged>} */
  musicCareChangeSong(params, body, options) { return this.call("musicCareChangeSong", params, body, options); }
  /** Change Songs @param {import('./curodav-api.types.js').SongsChangeBody} body @returns {Promise<import('./curodav-api.types.js').MusicChanged>} */
  musicCareChangeSongs(body, options) { return this.call("musicCareChangeSongs", undefined, body, options); }
  /** Changes @returns {Promise<import('./curodav-api.types.js').MusicChanges>} */
  musicCareChanges(options) { return this.call("musicCareChanges", undefined, undefined, options); }
  /** Drop Song @param {{waiting: string}} params @returns {Promise<null>} */
  musicCareDropSong(params, options) { return this.call("musicCareDropSong", params, undefined, options); }
  /** Duplicates @param {{artist?: boolean, title?: boolean, duration?: boolean}} [params] @returns {Promise<import('./curodav-api.types.js').MusicDuplicates>} */
  musicCareDuplicates(params, options) { return this.call("musicCareDuplicates", params, undefined, options); }
  /** Empty Bin @returns {Promise<import('./curodav-api.types.js').MusicFreed>} */
  musicCareEmptyBin(options) { return this.call("musicCareEmptyBin", undefined, undefined, options); }
  /** Fetch Lyrics @param {import('./curodav-api.types.js').SongsBody} body @returns {Promise<import('./curodav-api.types.js').MusicJob>} */
  musicCareFetchLyrics(body, options) { return this.call("musicCareFetchLyrics", undefined, body, options); }
  /** Find Loose @param {{track_id: string, sound?: boolean, title?: string, artist?: string, album?: string}} params @returns {Promise<import('./curodav-api.types.js').MusicFoundSongs>} */
  musicCareFindLoose(params, options) { return this.call("musicCareFindLoose", params, undefined, options); }
  /** Genres @returns {Promise<import('./curodav-api.types.js').MusicCareGenres>} */
  musicCareGenres(options) { return this.call("musicCareGenres", undefined, undefined, options); }
  /** MusicBrainz's candidates for a song recognised by its sound (AcoustID). @param {{track_id: string}} params @returns {Promise<import('./curodav-api.types.js').MusicFoundSongs>} */
  musicCareIdentify(params, options) { return this.call("musicCareIdentify", params, undefined, options); }
  /** Job @returns {Promise<import('./curodav-api.types.js').MusicJob>} */
  musicCareJob(options) { return this.call("musicCareJob", undefined, undefined, options); }
  /** Albums kept with their own details, never matched by themselves again; own false makes them matchable again. @param {import('./curodav-api.types.js').AlbumsOwnBody} body @returns {Promise<import('./curodav-api.types.js').MusicChanged>} */
  musicCareKeepOwn(body, options) { return this.call("musicCareKeepOwn", undefined, body, options); }
  /** Keep Own Songs @param {import('./curodav-api.types.js').SongsOwnBody} body @returns {Promise<import('./curodav-api.types.js').MusicChanged>} */
  musicCareKeepOwnSongs(body, options) { return this.call("musicCareKeepOwnSongs", undefined, body, options); }
  /** Songs not matched on MusicBrainz (Library care, Tags, Songs). @returns {Promise<import('./curodav-api.types.js').MusicLooseSongs>} */
  musicCareLoose(options) { return this.call("musicCareLoose", undefined, undefined, options); }
  /** Lyrics @returns {Promise<import('./curodav-api.types.js').MusicCareLyrics>} */
  musicCareLyrics(options) { return this.call("musicCareLyrics", undefined, undefined, options); }
  /** Lyrics Of @param {{track_id: string}} params @returns {Promise<import('./curodav-api.types.js').MusicWords>} */
  musicCareLyricsOf(params, options) { return this.call("musicCareLyricsOf", params, undefined, options); }
  /** Lyrics Search @param {{track_id: string}} params @returns {Promise<import('./curodav-api.types.js').MusicLyricsResults>} */
  musicCareLyricsSearch(params, options) { return this.call("musicCareLyricsSearch", params, undefined, options); }
  /** Match @param {{artist?: string, album?: string, tracks?: number}} [params] @returns {Promise<import('./curodav-api.types.js').MusicFoundReleases>} */
  musicCareMatch(params, options) { return this.call("musicCareMatch", params, undefined, options); }
  /** Match Albums @param {import('./curodav-api.types.js').AlbumsBody} body @returns {Promise<import('./curodav-api.types.js').MusicJob>} */
  musicCareMatchAlbums(body, options) { return this.call("musicCareMatchAlbums", undefined, body, options); }
  /** Match Loose @param {import('./curodav-api.types.js').SongsMatchBody} body @returns {Promise<import('./curodav-api.types.js').MusicJob>} */
  musicCareMatchLoose(body, options) { return this.call("musicCareMatchLoose", undefined, body, options); }
  /** Match Pairs @param {import('./curodav-api.types.js').SongsReleaseBody} body @returns {Promise<import('./curodav-api.types.js').MusicPairs>} */
  musicCareMatchPairs(body, options) { return this.call("musicCareMatchPairs", undefined, body, options); }
  /** Match Songs @param {{title?: string, artist?: string, album?: string}} [params] @returns {Promise<import('./curodav-api.types.js').MusicFoundSongs>} */
  musicCareMatchSongs(params, options) { return this.call("musicCareMatchSongs", params, undefined, options); }
  /** Names @param {{folder?: string, file?: string}} [params] @returns {Promise<import('./curodav-api.types.js').MusicMovePlan>} */
  musicCareNames(params, options) { return this.call("musicCareNames", params, undefined, options); }
  /** Body: {"ids": [...], "language": "jpn"}. Written into the album's files, as a song's Language row does. @param {import('./curodav-api.types.js').SongsLanguageBody} body @returns {Promise<import('./curodav-api.types.js').MusicChanged>} */
  musicCareOriginAlbum(body, options) { return this.call("musicCareOriginAlbum", undefined, body, options); }
  /** Body: {"name": "...", "country": "RO"}. The artist's country, chosen by the user. @param {import('./curodav-api.types.js').ArtistCountryBody} body @returns {Promise<import('./curodav-api.types.js').MusicKept>} */
  musicCareOriginArtist(body, options) { return this.call("musicCareOriginArtist", undefined, body, options); }
  /** What Sound could not fill in by itself: artists without a country, albums without a language (music_fill.py). @returns {Promise<import('./curodav-api.types.js').MusicOrigins>} */
  musicCareOrigins(options) { return this.call("musicCareOrigins", undefined, undefined, options); }
  /** Put Back @param {import('./curodav-api.types.js').SongsPutBackBody} body @returns {Promise<import('./curodav-api.types.js').MusicChanged>} */
  musicCarePutBack(body, options) { return this.call("musicCarePutBack", undefined, body, options); }
  /** Add a song, first step: the file waits aside and its own details come back to be checked. @param {import('./curodav-api.types.js').Body_musicCareReceiveSong|FormData} body @returns {Promise<import('./curodav-api.types.js').MusicIncoming>} */
  musicCareReceiveSong(body, options) { return this.call("musicCareReceiveSong", undefined, body, options); }
  /** One MusicBrainz release with its tracks, for Add an album. @param {{release_id: string}} params @returns {Promise<import('./curodav-api.types.js').MusicRelease>} */
  musicCareRelease(params, options) { return this.call("musicCareRelease", params, undefined, options); }
  /** Release Cover @param {{release_id: string}} params @returns {Promise<Blob>} */
  musicCareReleaseCover(params, options) { return this.call("musicCareReleaseCover", params, undefined, options); }
  /** Set Lyrics @param {{track_id: string}} params @param {import('./curodav-api.types.js').LyricsBody} body @returns {Promise<import('./curodav-api.types.js').MusicTrackId>} */
  musicCareSetLyrics(params, body, options) { return this.call("musicCareSetLyrics", params, body, options); }
  /** Song @param {{track_id: string}} params @returns {Promise<import('./curodav-api.types.js').MusicSong>} */
  musicCareSong(params, options) { return this.call("musicCareSong", params, undefined, options); }
  /** Trash @param {import('./curodav-api.types.js').SongsTrashBody} body @returns {Promise<import('./curodav-api.types.js').MusicRemoved>} */
  musicCareTrash(body, options) { return this.call("musicCareTrash", undefined, body, options); }
  /** Undo @param {{batch: string}} params @returns {Promise<import('./curodav-api.types.js').MusicUndone>} */
  musicCareUndo(params, options) { return this.call("musicCareUndo", params, undefined, options); }
  /** Undo Merge @param {{batch: string}} params @returns {Promise<import('./curodav-api.types.js').MusicUndone>} */
  musicCareUndoMerge(params, options) { return this.call("musicCareUndoMerge", params, undefined, options); }
  /** Songs a match made into other songs, with the details they had (Library care, Review). @returns {Promise<import('./curodav-api.types.js').MusicWrongMatches>} */
  musicCareWrongMatches(options) { return this.call("musicCareWrongMatches", undefined, undefined, options); }
  /** Change Playlist @param {{uid: string}} params @param {import('./curodav-api.types.js').PlaylistBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  musicChangePlaylist(params, body, options) { return this.call("musicChangePlaylist", params, body, options); }
  /** Cover @param {{track_id: string, size?: number}} params @returns {Promise<Blob>} */
  musicCover(params, options) { return this.call("musicCover", params, undefined, options); }
  /** Delete Playlist @param {{uid: string}} params @returns {Promise<null>} */
  musicDeletePlaylist(params, options) { return this.call("musicDeletePlaylist", params, undefined, options); }
  /** Favourite @param {import('./curodav-api.types.js').MusicFavouriteBody} body @returns {Promise<import('./curodav-api.types.js').MusicPath>} */
  musicFavourite(body, options) { return this.call("musicFavourite", undefined, body, options); }
  /** The song's own volume correction (ReplayGain, in dB), null when its file says none. @param {{track_id: string}} params @returns {Promise<import('./curodav-api.types.js').MusicGain>} */
  musicGain(params, options) { return this.call("musicGain", params, undefined, options); }
  /** Genre List @returns {Promise<import('./curodav-api.types.js').MusicGenreList>} */
  musicGenreList(options) { return this.call("musicGenreList", undefined, undefined, options); }
  /** A new playlist from an M3U or M3U8 file of any player. @param {import('./curodav-api.types.js').Body_musicImportPlaylist|FormData} body @returns {Promise<import('./curodav-api.types.js').MusicImported>} */
  musicImportPlaylist(body, options) { return this.call("musicImportPlaylist", undefined, body, options); }
  /** Body: {"on": false}. Whether Japanese, Korean, Chinese and Cyrillic show in Latin letters (web and phone). @param {import('./curodav-api.types.js').MusicSwitchBody} body @returns {Promise<import('./curodav-api.types.js').MusicLetters>} */
  musicLetters(body, options) { return this.call("musicLetters", undefined, body, options); }
  /** The whole library as Sound in the browser shows it: songs, playlists, collections, favourites and pictures. Sent with an ETag: asked again with If-None-Match, an unchanged library is a short 304. @returns {Promise<import('./curodav-api.types.js').MusicLibrary>} */
  musicLibrary(options) { return this.call("musicLibrary", undefined, undefined, options); }
  /** The words, in Latin letters when Settings say so, with the ones the song has under `original`. `beside` always gives the song's own words, with their Latin letters under `latin`. @param {{track_id: string, again?: boolean, beside?: boolean}} params @returns {Promise<import('./curodav-api.types.js').MusicLyrics>} */
  musicLyrics(params, options) { return this.call("musicLyrics", params, undefined, options); }
  /** Body: {"on": true}. Whether missing lyrics may be asked of LRCLIB. @param {import('./curodav-api.types.js').MusicSwitchBody} body @returns {Promise<import('./curodav-api.types.js').MusicOnline>} */
  musicLyricsOnline(body, options) { return this.call("musicLyricsOnline", undefined, body, options); }
  /** Lyrics Online State @returns {Promise<import('./curodav-api.types.js').MusicOnline>} */
  musicLyricsOnlineState(options) { return this.call("musicLyricsOnlineState", undefined, undefined, options); }
  /** New Playlist @param {import('./curodav-api.types.js').PlaylistBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  musicNewPlaylist(body, options) { return this.call("musicNewPlaylist", undefined, body, options); }
  /** Picture @param {{uid: string}} params @returns {Promise<Blob>} */
  musicPicture(params, options) { return this.call("musicPicture", params, undefined, options); }
  /** The playlist as an M3U file, its paths relative to the music folder. @param {{uid: string}} params @returns {Promise<Blob>} */
  musicPlaylistM3u(params, options) { return this.call("musicPlaylistM3u", params, undefined, options); }
  /** Playlists @returns {Promise<import('./curodav-api.types.js').MusicPlaylists>} */
  musicPlaylists(options) { return this.call("musicPlaylists", undefined, undefined, options); }
  /** Plays @param {import('./curodav-api.types.js').MusicPlaysBody} body @returns {Promise<import('./curodav-api.types.js').MusicAdded>} */
  musicPlays(body, options) { return this.call("musicPlays", undefined, body, options); }
  /** Restore Playlist @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').Uid>} */
  musicRestorePlaylist(params, options) { return this.call("musicRestorePlaylist", params, undefined, options); }
  /** Scan @returns {Promise<import('./curodav-api.types.js').MusicScan>} */
  musicScan(options) { return this.call("musicScan", undefined, undefined, options); }
  /** The artist's own picture, kept as artist.jpg in their folder; without a file it is removed. @param {import('./curodav-api.types.js').Body_musicSetArtistPicture|FormData} body @returns {Promise<import('./curodav-api.types.js').MusicKept>} */
  musicSetArtistPicture(body, options) { return this.call("musicSetArtistPicture", undefined, body, options); }
  /** The genre list songs pick from; null goes back to the built-in one. Songs keep the genres they have. @param {import('./curodav-api.types.js').MusicGenresBody} body @returns {Promise<import('./curodav-api.types.js').MusicGenreNames>} */
  musicSetGenreList(body, options) { return this.call("musicSetGenreList", undefined, body, options); }
  /** Sends the picture; without a file the picture is removed. @param {{uid: string}} params @param {import('./curodav-api.types.js').Body_musicSetPicture|FormData} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  musicSetPicture(params, body, options) { return this.call("musicSetPicture", params, body, options); }
  /** Stats @param {{range?: string}} [params] @returns {Promise<import('./curodav-api.types.js').MusicStats>} */
  musicStats(params, options) { return this.call("musicStats", params, undefined, options); }
  /** Stream @param {{track_id: string}} params @returns {Promise<Blob>} */
  musicStream(params, options) { return this.call("musicStream", params, undefined, options); }
  /** Tracks @param {{since?: string}} [params] @returns {Promise<import('./curodav-api.types.js').MusicTracks>} */
  musicTracks(params, options) { return this.call("musicTracks", params, undefined, options); }
  /** Body: {"path": parent folder, "name": new folder name}. @param {import('./curodav-api.types.js').FileNameBody} body @returns {Promise<import('./curodav-api.types.js').FileItem>} */
  newFolder(body, options) { return this.call("newFolder", undefined, body, options); }
  /** Body: {"uids": [...]}; the text of up to 100 notes. @param {import('./curodav-api.types.js').UidsBody} body @returns {Promise<import('./curodav-api.types.js').NotebookBodies>} */
  notebookBodies(body, options) { return this.call("notebookBodies", undefined, body, options); }
  /** Image @param {{image_id: string}} params @returns {Promise<Blob>} */
  notebookImage(params, options) { return this.call("notebookImage", params, undefined, options); }
  /** Index @returns {Promise<import('./curodav-api.types.js').NotebookIndex>} */
  notebookIndex(options) { return this.call("notebookIndex", undefined, undefined, options); }
  /** Library @returns {Promise<import('./curodav-api.types.js').NotebookLibrary>} */
  notebookLibrary(options) { return this.call("notebookLibrary", undefined, undefined, options); }
  /** Note titles, glossary terms, contacts, tasks, events and citation handles, for writing and reading Markdown. @returns {Promise<import('./curodav-api.types.js').NotebookNames>} */
  notebookNames(options) { return this.call("notebookNames", undefined, undefined, options); }
  /** Save Entry @param {{uid: string}} params @param {import('./curodav-api.types.js').EntryBody} body @returns {Promise<import('./curodav-api.types.js').Uid>} */
  notebookSaveEntry(params, body, options) { return this.call("notebookSaveEntry", params, body, options); }
  /** Not logged: the app saves as the user types. @param {{uid: string}} params @param {import('./curodav-api.types.js').NoteBody} body @returns {Promise<import('./curodav-api.types.js').NotebookSaved>} */
  notebookSaveNote(params, body, options) { return this.call("notebookSaveNote", params, body, options); }
  /** Body: {"fields": {...}, "allow_duplicate": false}. 409 names the uid of the source it looks like. @param {{uid: string}} params @param {import('./curodav-api.types.js').SourceBody} body @returns {Promise<import('./curodav-api.types.js').NotebookSourceSaved>} */
  notebookSaveSource(params, body, options) { return this.call("notebookSaveSource", params, body, options); }
  /** Source Citation @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').CitationForms>} */
  notebookSourceCitation(params, options) { return this.call("notebookSourceCitation", params, undefined, options); }
  /** Sources @param {{uid: string}} params @param {import('./curodav-api.types.js').NoteSourcesBody} body @returns {Promise<import('./curodav-api.types.js').NotebookSources>} */
  notebookSources(params, body, options) { return this.call("notebookSources", params, body, options); }
  /** A figure's picture as the raw request body; the answer's url is what the note refers to it by. @param {BodyInit} body @returns {Promise<import('./curodav-api.types.js').NotebookImage>} */
  notebookUploadImage(body, options) { return this.call("notebookUploadImage", undefined, body, options); }
  /** Clear @returns {Promise<import('./curodav-api.types.js').Ok>} */
  notificationsClear(options) { return this.call("notificationsClear", undefined, undefined, options); }
  /** Clear Processes @returns {Promise<import('./curodav-api.types.js').Ok>} */
  notificationsClearProcesses(options) { return this.call("notificationsClearProcesses", undefined, undefined, options); }
  /** Everything @returns {Promise<import('./curodav-api.types.js').Notifications>} */
  notificationsEverything(options) { return this.call("notificationsEverything", undefined, undefined, options); }
  /** Read @param {import('./curodav-api.types.js').NotificationReadBody} body @returns {Promise<import('./curodav-api.types.js').Ok>} */
  notificationsRead(body, options) { return this.call("notificationsRead", undefined, body, options); }
  /** Notify From App @param {{app: string}} params @param {import('./curodav-api.types.js').AppNotificationBody} body @returns {Promise<import('./curodav-api.types.js').AppNotified>} */
  notifyFromApp(params, body, options) { return this.call("notifyFromApp", params, body, options); }
  /** Organisation @returns {Promise<import('./curodav-api.types.js').Organisation>} */
  organisation(options) { return this.call("organisation", undefined, undefined, options); }
  /** A phone app says which reminder types it now makes, so phone browsers stop getting them as Web Push. @param {import('./curodav-api.types.js').ReminderTypesBody} body @returns {Promise<import('./curodav-api.types.js').ReminderSettings>} */
  phoneCheckin(body, options) { return this.call("phoneCheckin", undefined, body, options); }
  /** The account's name, bio and pictures, plus its theme key, accent hex and interface language so the phone apps can match the web. @returns {Promise<import('./curodav-api.types.js').Profile>} */
  profile(options) { return this.call("profile", undefined, undefined, options); }
  /** `avatar` or `banner`; the caller adds `?v=` with the version from /profile to cache it. @param {{kind: string}} params @returns {Promise<Blob>} */
  profilePicture(params, options) { return this.call("profilePicture", params, undefined, options); }
  /** Read Book @param {{uid: string, hit?: (number|null), section?: (number|null), before?: number, after?: number, edition?: string, format?: string}} params @returns {Promise<import('./curodav-api.types.js').BookPassage>} */
  readBook(params, options) { return this.call("readBook", params, undefined, options); }
  /** Recent Files @param {{limit?: number}} [params] @returns {Promise<import('./curodav-api.types.js').FileList>} */
  recentFiles(params, options) { return this.call("recentFiles", params, undefined, options); }
  /** Refresh Feed @param {{uid: string}} params @returns {Promise<import('./curodav-api.types.js').FeedRefreshed>} */
  refreshFeed(params, options) { return this.call("refreshFeed", params, undefined, options); }
  /** How the web is set to remind, for a phone app that makes its reminders itself. @returns {Promise<import('./curodav-api.types.js').ReminderSettings>} */
  reminderSettings(options) { return this.call("reminderSettings", undefined, undefined, options); }
  /** Rename File options.headers may name if-match. @param {import('./curodav-api.types.js').FileNameBody} body @returns {Promise<import('./curodav-api.types.js').FileItem>} */
  renameFile(body, options) { return this.call("renameFile", undefined, body, options); }
  /** Crashes @param {import('./curodav-api.types.js').CrashesBody} body @returns {Promise<import('./curodav-api.types.js').Written>} */
  reportCrashes(body, options) { return this.call("reportCrashes", undefined, body, options); }
  /** Body: {"problems": [{"method", "path", "kind", "reason", "times"}]}, `kind` one of network, timeout, unreadable, token, server, other. Each becomes a line in Settings, Logs. @param {import('./curodav-api.types.js').ProblemsBody} body @returns {Promise<import('./curodav-api.types.js').Written>} */
  reportProblems(body, options) { return this.call("reportProblems", undefined, body, options); }
  /** Restore Note Version @param {{version_uid: string}} params @returns {Promise<import('./curodav-api.types.js').NoteRestored>} */
  restoreNoteVersion(params, options) { return this.call("restoreNoteVersion", params, undefined, options); }
  /** Body: {"text": "..."}; saves a text file under Home that is the user's own (up to 2 MB). With If-Match (the ETag of the read, the file's `modified`), a file that changed since is refused with 409 and the file as it is now. options.headers may name if-match. @param {{path: string}} params @param {import('./curodav-api.types.js').FileTextBody} body @returns {Promise<import('./curodav-api.types.js').FileItem>} */
  saveFile(params, body, options) { return this.call("saveFile", params, body, options); }
  /** Search @param {{q: string, kinds?: (Array<string>|null), limit?: number}} params @returns {Promise<import('./curodav-api.types.js').SearchResults>} */
  search(params, options) { return this.call("search", params, undefined, options); }
  /** Search Book @param {{uid: string, q: string, mode?: string, edition?: string, format?: string, limit?: number}} params @returns {Promise<import('./curodav-api.types.js').BookHits>} */
  searchBook(params, options) { return this.call("searchBook", params, undefined, options); }
  /** Search Files @param {{q: string}} params @returns {Promise<import('./curodav-api.types.js').FileSearch>} */
  searchFiles(params, options) { return this.call("searchFiles", params, undefined, options); }
  /** Version, modules on and API features: an app that needs something newer says "update your server". @returns {Promise<import('./curodav-api.types.js').ServerInfo>} */
  server(options) { return this.call("server", undefined, undefined, options); }
  /** Set Habit Day @param {{uid: string, day: string}} params @param {import('./curodav-api.types.js').HabitDayBody} body @returns {Promise<import('./curodav-api.types.js').HabitDetail>} */
  setHabitDay(params, body, options) { return this.call("setHabitDay", params, body, options); }
  /** Takes a folder a paired device offers: as a library kind (music, calibre, pineart...) or, with `volume`, as a volume. @param {import('./curodav-api.types.js').SyncFolderBody} body @returns {Promise<import('./curodav-api.types.js').SyncFolder>} */
  syncAcceptFolder(body, options) { return this.call("syncAcceptFolder", undefined, body, options); }
  /** Sync Answer Trip @param {{folder_id: string, answer: string}} params @returns {Promise<import('./curodav-api.types.js').SyncAnswered>} */
  syncAnswerTrip(params, options) { return this.call("syncAnswerTrip", params, undefined, options); }
  /** Sync Bin @param {{folder_id: string}} params @returns {Promise<import('./curodav-api.types.js').SyncBin>} */
  syncBin(params, options) { return this.call("syncBin", params, undefined, options); }
  /** A fresh challenge, only for a computer on the list (X-Curodav-Computer). @returns {Promise<import('./curodav-api.types.js').SyncChallenge>} */
  syncChallenge(options) { return this.call("syncChallenge", undefined, undefined, options); }
  /** The computer's own fuse asked and got "Yes, remove": the server's fuse lets exactly these paths through (sync_fuse.expect). @param {import('./curodav-api.types.js').SyncExpectBody} body @returns {Promise<import('./curodav-api.types.js').SyncExpected>} */
  syncExpect(body, options) { return this.call("syncExpect", undefined, body, options); }
  /** Disconnect on the computer: off the list, its API connection and its Syncthing device gone, as Remove in Settings does. @returns {Promise<import('./curodav-api.types.js').SyncLeft>} */
  syncLeave(options) { return this.call("syncLeave", undefined, undefined, options); }
  /** Home network only, with the one-time code from Settings, Connections and the account password. A refusal, for whatever reason, is the answer of any API address (`_refuse`), so it says nothing about why. @param {import('./curodav-api.types.js').SyncPairBody} body @returns {Promise<import('./curodav-api.types.js').SyncComputerPaired>} */
  syncPairComputer(body, options) { return this.call("syncPairComputer", undefined, body, options); }
  /** Sync Pair Device @param {import('./curodav-api.types.js').SyncDeviceBody} body @returns {Promise<import('./curodav-api.types.js').SyncPaired>} */
  syncPairDevice(body, options) { return this.call("syncPairDevice", undefined, body, options); }
  /** Sync Restore Bin @param {import('./curodav-api.types.js').SyncRestoreBody} body @returns {Promise<import('./curodav-api.types.js').SyncRestored>} */
  syncRestoreBin(body, options) { return this.call("syncRestoreBin", undefined, body, options); }
  /** Shares the server's Music, Books, Notes, Videos, Pineart or Photos folder, or with kind "home" α, with a paired device. @param {import('./curodav-api.types.js').SyncShareBody} body @returns {Promise<import('./curodav-api.types.js').SyncShared>} */
  syncShare(body, options) { return this.call("syncShare", undefined, body, options); }
  /** Starts the server's Syncthing; it stays on, as the switch in Settings does. @returns {Promise<import('./curodav-api.types.js').SyncRunning>} */
  syncStart(options) { return this.call("syncStart", undefined, undefined, options); }
  /** Sync Status @returns {Promise<import('./curodav-api.types.js').SyncStatus>} */
  syncStatus(options) { return this.call("syncStatus", undefined, undefined, options); }
  /** The paused folders shared with the calling computer (not the others'). @returns {Promise<import('./curodav-api.types.js').SyncTrips>} */
  syncTrips(options) { return this.call("syncTrips", undefined, undefined, options); }
  /** One class; `month` (YYYY-MM) picks the lessons listed, this month by default. @param {{uid: string, month?: string}} params @returns {Promise<import('./curodav-api.types.js').TeachingCourseDetail>} */
  teachingCourse(params, options) { return this.call("teachingCourse", params, undefined, options); }
  /** Overview @returns {Promise<import('./curodav-api.types.js').TeachingOverview>} */
  teachingOverview(options) { return this.call("teachingOverview", undefined, undefined, options); }
  /** Plans @param {{q?: string, tag?: string}} [params] @returns {Promise<import('./curodav-api.types.js').TeachingPlans>} */
  teachingPlans(params, options) { return this.call("teachingPlans", params, undefined, options); }
  /** Worksheets @returns {Promise<import('./curodav-api.types.js').TeachingWorksheets>} */
  teachingWorksheets(options) { return this.call("teachingWorksheets", undefined, undefined, options); }
  /** Sleep and leisure time as set on the web, for the phone's own reminders and its calendar. @returns {Promise<import('./curodav-api.types.js').TimeBlocks>} */
  timeBlocks(options) { return this.call("timeBlocks", undefined, undefined, options); }
  /** Ends the presented token: an app that signed its admin in with Curodav needs it no longer (canon 23). @returns {Promise<import('./curodav-api.types.js').Ok>} */
  tokenEnd(options) { return this.call("tokenEnd", undefined, undefined, options); }
  /** What the presented token may do: the apps beside the hub (Captures) ask this for a phone's token (canon 23). @returns {Promise<import('./curodav-api.types.js').TokenInfo>} */
  tokenInfo(options) { return this.call("tokenInfo", undefined, undefined, options); }
  /** Trash @returns {Promise<import('./curodav-api.types.js').FileTrash>} */
  trash(options) { return this.call("trash", undefined, undefined, options); }
  /** Permanently removes one item from the trash. @param {{id: string}} params @returns {Promise<null>} */
  trashPurge(params, options) { return this.call("trashPurge", params, undefined, options); }
  /** Trash Restore @param {import('./curodav-api.types.js').TrashBody} body @returns {Promise<import('./curodav-api.types.js').FileItem>} */
  trashRestore(body, options) { return this.call("trashRestore", undefined, body, options); }
  /** The next class, and the next exam, deadline or homework, for a card on the phone. Each is null when there is none, and all three are without a current semester. @returns {Promise<import('./curodav-api.types.js').UniversityNext>} */
  universityNext(options) { return this.call("universityNext", undefined, undefined, options); }
  /** University Overview @param {{semester_uid?: string}} [params] @returns {Promise<import('./curodav-api.types.js').UniversityOverview>} */
  universityOverview(params, options) { return this.call("universityOverview", params, undefined, options); }
  /** Update Source @param {{ref: string}} params @param {import('./curodav-api.types.js').SourceBody} body @returns {Promise<import('./curodav-api.types.js').Source>} */
  updateSource(params, body, options) { return this.call("updateSource", params, body, options); }
  /** Multipart: `path` is the folder, `file` the content; `conflict` (keep_both, replace, skip) says what to do when the name is taken. @param {import('./curodav-api.types.js').Body_uploadFile|FormData} body @returns {Promise<import('./curodav-api.types.js').FileUploaded>} */
  uploadFile(body, options) { return this.call("uploadFile", undefined, body, options); }
  /** The playable copy; `original=true` sends the file as it is, for a player that opens MKV and other containers itself. @param {{video_id: string, original?: boolean}} params @returns {Promise<Blob>} */
  videoFile(params, options) { return this.call("videoFile", params, undefined, options); }
  /** One @param {{video_id: string}} params @returns {Promise<import('./curodav-api.types.js').VideoDetail>} */
  videoItem(params, options) { return this.call("videoItem", params, undefined, options); }
  /** Every film and episode, or only those of one Library entry; `entry` on each item is its entry's uid or "". @param {{entry?: string}} [params] @returns {Promise<import('./curodav-api.types.js').VideoList>} */
  videoList(params, options) { return this.call("videoList", params, undefined, options); }
  /** {"position", "duration"} in seconds, or {"watched": true|false}. Playing to the end marks the Library entry on. @param {{video_id: string}} params @param {import('./curodav-api.types.js').VideoPlaceBody} body @returns {Promise<import('./curodav-api.types.js').Video>} */
  videoPlace(params, body, options) { return this.call("videoPlace", params, body, options); }
  /** Poster @param {{video_id: string}} params @returns {Promise<Blob>} */
  videoPoster(params, options) { return this.call("videoPoster", params, undefined, options); }
  /** Starts repackaging a file the phone cannot play as it is; answers its state (ready, running or why it failed). @param {{video_id: string}} params @returns {Promise<import('./curodav-api.types.js').VideoState>} */
  videoPrepare(params, options) { return this.call("videoPrepare", params, undefined, options); }
  /** Subtitles @param {{which: string, video_id: string}} params @returns {Promise<Blob>} */
  videoSubtitles(params, options) { return this.call("videoSubtitles", params, undefined, options); }
}
