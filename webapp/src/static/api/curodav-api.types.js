/* What the API answers, as types for an editor; no page loads this. Written by scripts/build_api_clients.py from api/openapi.json. Change the server's routes and models, not this file. */

/**
 * @typedef {object} Account
 * @property {string} uid
 * @property {string} name
 * @property {string} short
 * @property {string} type
 * @property {string} currency
 * @property {number} balance
 * @property {number} opening_balance
 * @property {string} opening_date
 * @property {boolean} closed
 */
/**
 * @typedef {object} AlbumsBody
 * @property {(Array<Array<string>>|null)} [albums] [artist, album] pairs; every album when left out
 */
/**
 * @typedef {object} AlbumsOwnBody
 * @property {Array<Array<string>>} albums [artist, album] pairs
 * @property {(boolean|null)} [own]
 */
/**
 * @typedef {object} AllocationTask
 * @property {string} uid
 * @property {string} title
 * @property {boolean} done
 */
/** An app's item as the hub knows it. `item` is the app's own id for it; `uid` the hub's.
 * @typedef {object} AppLink
 * @property {string} uid
 * @property {string} app
 * @property {string} kind
 * @property {string} item
 * @property {string} title
 * @property {string} url
 * @property {string} day
 * @property {string} space
 * @property {Array<string>} tags
 * @property {string} created_at
 * @property {string} updated_at
 */
/** An app's item in the hub's links registry. On a change, `tags` and `space` left out keep what is stored.
 * @typedef {object} AppLinkBody
 * @property {string} title
 * @property {string} url where the item opens, under the app's own path, such as /captures/ab12
 * @property {(string|null)} [day] the day the item belongs to, YYYY-MM-DD; "" or left out for none
 * @property {(Array<string>|null)} [tags] tags that exist, all from one space; [] takes them all off
 * @property {(string|null)} [space] a space that exists; "" takes it off
 */
/**
 * @typedef {object} AppLinkGone
 * @property {boolean} gone
 */
/**
 * @typedef {object} AppLinkItemBody
 * @property {string} title
 * @property {string} url where the item opens, under the app's own path, such as /captures/ab12
 * @property {(string|null)} [day] the day the item belongs to, YYYY-MM-DD; "" or left out for none
 * @property {(Array<string>|null)} [tags] tags that exist, all from one space; [] takes them all off
 * @property {(string|null)} [space] a space that exists; "" takes it off
 * @property {string} kind
 * @property {string} item
 */
/**
 * @typedef {object} AppLinkKeyBody
 * @property {string} kind
 * @property {string} item
 */
/** `next` is the cursor of the page after this one, "" at the end.
 * @typedef {object} AppLinkPage
 * @property {Array<AppLink>} items
 * @property {string} next
 */
/**
 * @typedef {object} AppLinkRefused
 * @property {string} kind
 * @property {string} item
 * @property {string} error
 * @property {string} message
 */
/** Up to 500 links to keep and 500 to forget, of the app in the address.
 * @typedef {object} AppLinksBody
 * @property {(Array<AppLinkItemBody>|null)} [items]
 * @property {(Array<AppLinkKeyBody>|null)} [gone]
 */
/**
 * @typedef {object} AppLinksKept
 * @property {number} kept
 * @property {number} gone
 * @property {Array<AppLinkRefused>} refused
 */
/** A bell notification from the app in the address. The key is the app's own: told twice, it is stored once.
 * @typedef {object} AppNotificationBody
 * @property {string} key
 * @property {string} kind reminder or problem
 * @property {string} title
 * @property {(string|null)} [body]
 * @property {(string|null)} [url] Opens inside the app; the app's start page when empty
 */
/** `told` is false when the app's key was told before.
 * @typedef {object} AppNotified
 * @property {boolean} told
 */
/** One app of the hub's "All apps": `href` is a path on the hub, `icon` a kit icon name.
 * @typedef {object} AppTile
 * @property {string} key
 * @property {string} name
 * @property {string} icon
 * @property {string} href
 */
/**
 * @typedef {object} AppTileGroup
 * @property {string} title
 * @property {Array<AppTile>} apps
 */
/** Every app that is on, under the headings of the sidebar's "All apps", for the apps that run on their own (Captures).
 * @typedef {object} Apps
 * @property {Array<AppTileGroup>} groups
 */
/**
 * @typedef {object} ArtBinned
 * @property {string} uid
 * @property {string} title
 * @property {string} deleted_at
 * @property {string} version
 * @property {number} width
 * @property {number} height
 * @property {string} color
 */
/** `items` are uids of pictures. An automatic board (this day, a busy keyword) has no `query` and no `match_mode`. `cover` is empty for a board without pictures.
 * @typedef {object} ArtBoard
 * @property {string} uid
 * @property {string} name
 * @property {string} description
 * @property {boolean} automatic
 * @property {boolean} by_hand
 * @property {string} cover
 * @property {Array<string>} sub_tags
 * @property {Array<string>} items
 * @property {Array<string>} [query]
 * @property {string} [match_mode]
 */
/**
 * @typedef {object} ArtBoardBody
 * @property {(string|null)} [name] a new board needs one
 * @property {(string|null)} [description]
 * @property {(boolean|number|null)} [dynamic] only for a new one: a saved search
 * @property {(string|null)} [match_mode] any or all
 * @property {(string|null)} [cover]
 * @property {(Array<string>|null)} [query]
 * @property {(Array<string>|null)} [sub_tags]
 */
/**
 * @typedef {object} ArtBoardItemsBody
 * @property {(Array<string>|null)} [add]
 * @property {(Array<string>|null)} [remove]
 * @property {(Array<string>|null)} [order]
 */
/**
 * @typedef {object} ArtBulkBody
 * @property {(Array<string>|null)} [uids]
 * @property {(Array<string>|null)} [add] keywords
 * @property {(Array<string>|null)} [remove] keywords
 * @property {(string|null)} [board]
 * @property {(boolean|null)} [delete]
 */
/**
 * @typedef {object} ArtCategory
 * @property {string} name
 * @property {string} color
 * @property {string} icon
 * @property {boolean} links_enabled
 */
/**
 * @typedef {object} ArtCategoryBody
 * @property {(string|null)} [name]
 * @property {(string|null)} [color]
 * @property {(string|null)} [icon]
 * @property {(boolean|number|null)} [links_enabled]
 */
/** `synced` is when Pineart was last imported, empty when never. Asked with `since=<cursor>` (feature changes.since), `items` holds only the pictures new or changed since, `removed` the uids of those gone, and `partial` is true; the rest is always whole, and a cursor that cannot be served gets every picture with `partial` false.
 * @typedef {object} ArtCollection
 * @property {Array<ArtItem>} items
 * @property {Array<ArtBoard>} boards
 * @property {string} synced
 * @property {Array<ArtKeyword>} keywords
 * @property {Array<ArtCategory>} categories
 * @property {Array<ArtRule>} rules
 * @property {Array<ArtLink>} links
 * @property {ArtProfile} profile
 * @property {Array<ArtBinned>} trash
 * @property {string} [cursor]
 * @property {boolean} [partial]
 * @property {Array<string>} [removed]
 */
/**
 * @typedef {object} ArtCropBody
 * @property {Array<(number)>} box
 * @property {(string|null)} [target] new, or version for another version of this one
 * @property {(string|null)} [board]
 * @property {(number|null)} [width]
 * @property {(boolean|null)} [show]
 */
/** `shown` is the uid of the version shown, the picture's own when none was chosen; `width`, `height`, `filesize` and `version` are that file's. `versions` starts with the picture itself and is empty when it has no other.
 * @typedef {object} ArtItem
 * @property {string} uid
 * @property {string} title
 * @property {string} description
 * @property {string} source_url
 * @property {number} width
 * @property {number} height
 * @property {string} color
 * @property {string} added_at
 * @property {string} version
 * @property {Array<string>} tags
 * @property {number} filesize
 * @property {string} shown
 * @property {Array<ArtVersion>} versions
 */
/**
 * @typedef {object} ArtItemBody
 * @property {(string|null)} [title]
 * @property {(string|null)} [description]
 * @property {(string|null)} [source_url]
 * @property {(string|null)} [variant_label]
 * @property {(Array<string>|null)} [tags]
 */
/**
 * @typedef {object} ArtKeyword
 * @property {string} name
 * @property {string} color
 * @property {string} category
 * @property {boolean} sensitive
 * @property {string} link_url
 * @property {string} icon
 */
/**
 * @typedef {object} ArtKeywordBody
 * @property {(string|null)} [name]
 * @property {(string|null)} [color]
 * @property {(string|null)} [category]
 * @property {(string|null)} [link_url]
 * @property {(string|null)} [icon]
 * @property {(boolean|number|null)} [sensitive]
 */
/** `cover` is the uid of a picture, empty when the link has none.
 * @typedef {object} ArtLink
 * @property {string} uid
 * @property {string} title
 * @property {string} url
 * @property {string} description
 * @property {string} group_name
 * @property {string} icon
 * @property {string} cover
 * @property {Array<string>} keywords
 * @property {boolean} nsfw
 */
/**
 * @typedef {object} ArtLinkBody
 * @property {(string|null)} [url] a new link needs one
 * @property {(string|null)} [title]
 * @property {(string|null)} [description]
 * @property {(string|null)} [group_name]
 * @property {(string|null)} [icon] passed over; the page still sends it
 */
/**
 * @typedef {object} ArtMergeBody
 * @property {string} into
 */
/** The name as it is kept, which may differ from the one sent.
 * @typedef {object} ArtName
 * @property {string} name
 */
/** Pairs of picture uids.
 * @typedef {object} ArtNearDuplicates
 * @property {Array<Array<string>>} pairs
 */
/** `avatar` and `banner` are picture uids for artImage, empty when there is none.
 * @typedef {object} ArtProfile
 * @property {string} display_name
 * @property {string} description
 * @property {string} avatar
 * @property {string} banner
 */
/**
 * @typedef {object} ArtProfileBody
 * @property {(string|null)} [display_name]
 * @property {(string|null)} [description]
 */
/** Uids of pictures, the closest first.
 * @typedef {object} ArtRelated
 * @property {Array<string>} items
 */
/** Pictures of two categories are joined in the graph through a third.
 * @typedef {object} ArtRule
 * @property {string} uid
 * @property {string} name
 * @property {string} from_category
 * @property {string} to_category
 * @property {string} via_category
 */
/**
 * @typedef {object} ArtRuleBody
 * @property {string} from_category
 * @property {string} to_category
 * @property {string} via_category
 * @property {(string|null)} [name]
 */
/** `new` is false for a picture that was already kept.
 * @typedef {object} ArtSaved
 * @property {string} uid
 * @property {boolean} new
 */
/**
 * @typedef {object} ArtShownBody
 * @property {(string|null)} [version]
 */
/** One file of a picture that has several. `version` changes with the file; `label` is the user's own name for it.
 * @typedef {object} ArtVersion
 * @property {string} uid
 * @property {number} width
 * @property {number} height
 * @property {number} filesize
 * @property {string} label
 * @property {string} version
 */
/**
 * @typedef {object} ArtistCountryBody
 * @property {string} name
 * @property {string} country
 */
/**
 * @typedef {object} AuthorBody
 * @property {(string|null)} [family]
 * @property {(string|null)} [given]
 */
/**
 * @typedef {object} Body_artAddVersion
 * @property {Blob} file
 * @property {string} [label]
 */
/**
 * @typedef {object} Body_artLinkCover
 * @property {Blob} file
 */
/**
 * @typedef {object} Body_artSave
 * @property {Blob} file
 * @property {string} [title]
 * @property {string} [tags]
 * @property {string} [board]
 * @property {string} [source_url]
 */
/**
 * @typedef {object} Body_capturesAddFile
 * @property {Blob} file
 */
/**
 * @typedef {object} Body_imagesUpload
 * @property {Blob} file
 * @property {string} [title]
 * @property {string} [album]
 */
/**
 * @typedef {object} Body_mediaCollectionPicture
 * @property {(Blob|null)} [file]
 */
/**
 * @typedef {object} Body_mediaIncoming
 * @property {Blob} file
 */
/**
 * @typedef {object} Body_mediaSetCover
 * @property {Blob} file
 */
/**
 * @typedef {object} Body_musicCareReceiveSong
 * @property {Blob} file
 */
/**
 * @typedef {object} Body_musicImportPlaylist
 * @property {Blob} file
 */
/**
 * @typedef {object} Body_musicSetArtistPicture
 * @property {string} [name]
 * @property {(Blob|null)} [file]
 */
/**
 * @typedef {object} Body_musicSetPicture
 * @property {(Blob|null)} [file]
 */
/**
 * @typedef {object} Body_uploadFile
 * @property {string} [path]
 * @property {string} [conflict]
 * @property {Blob} file
 */
/**
 * @typedef {object} BookBookmark
 * @property {string} uid
 * @property {number} section
 * @property {string} cfi
 * @property {string} label
 * @property {(number)} fraction a number, whole or not
 * @property {string} created_at
 */
/** A book in chapters lists them in `items`; one in pages has `note` instead.
 * @typedef {object} BookContents
 * @property {string} format
 * @property {("chapters"|"pages")} kind
 * @property {number} sections
 * @property {number} passages
 * @property {string} [note]
 * @property {Array<BookSection>} [items]
 * @property {boolean} [truncated]
 */
/**
 * @typedef {object} BookHighlight
 * @property {string} uid
 * @property {number} section
 * @property {string} cfi
 * @property {string} quote
 * @property {string} note
 * @property {string} color
 * @property {string} created_at
 */
/**
 * @typedef {object} BookHit
 * @property {number} section
 * @property {string} title
 * @property {(number|null)} page
 * @property {number} hit
 * @property {string} snippet
 */
/**
 * @typedef {object} BookHits
 * @property {string} format
 * @property {number} passages
 * @property {("words"|"phrase"|"regex")} mode
 * @property {Array<BookHit>} hits
 */
/** `next_hit` is where to read on, left out at the end of the book.
 * @typedef {object} BookPassage
 * @property {BookPlace} from
 * @property {string} text
 * @property {number} first_hit
 * @property {number} last_hit
 * @property {number} [next_hit]
 */
/** `page` is null for a book without pages.
 * @typedef {object} BookPlace
 * @property {number} section
 * @property {string} title
 * @property {(number|null)} page
 */
/**
 * @typedef {object} BookReading
 * @property {(ReadingPlace|null)} position
 * @property {Array<BookHighlight>} highlights
 * @property {Array<BookBookmark>} bookmarks
 */
/**
 * @typedef {object} BookSection
 * @property {number} section
 * @property {string} title
 * @property {number} passages
 */
/**
 * @typedef {object} BookmarkBody
 * @property {((number)|null)} [section]
 * @property {((number)|null)} [fraction]
 * @property {(string|null)} [cfi]
 * @property {(string|null)} [label]
 * @property {(string|null)} [uid] made by the phone, so sending twice makes one
 */
/**
 * @typedef {object} BooksBody
 * @property {(Array<string>|null)} [books]
 */
/** `note` says why there is nothing, or is "". `genres` are those the lists can be narrowed to.
 * @typedef {object} BrowseLists
 * @property {Array<MediaFoundSection>} sections
 * @property {string} note
 * @property {Array<string>} genres
 */
/** A task or an event that is gone.
 * @typedef {object} CalendarDeleted
 * @property {string} uid
 * @property {boolean} deleted
 */
/** An album, the account's own or one shared with it. `shared` marks an own album that has members.
 * @typedef {object} CapturesAlbum
 * @property {string} uid
 * @property {string} name
 * @property {string} description
 * @property {("manual"|"auto")} kind
 * @property {("newest"|"oldest")} sort
 * @property {Record<string, any>} rules
 * @property {string} cover
 * @property {boolean} cover_set
 * @property {number} count
 * @property {string} first
 * @property {string} last
 * @property {number} excluded
 * @property {string} created_at
 * @property {boolean} pinned
 * @property {("owner"|"viewer"|"contributor")} role
 * @property {boolean} shared
 * @property {string} owner_name
 */
/**
 * @typedef {object} CapturesAlbumChangeBody
 * @property {(string|null)} [name]
 * @property {(string|null)} [description]
 * @property {(("newest"|"oldest")|null)} [sort]
 * @property {(string|null)} [cover]
 * @property {(CapturesRulesBody|null)} [rules]
 */
/**
 * @typedef {object} CapturesAlbumChoices
 * @property {Array<number>} years
 * @property {Array<string>} places
 * @property {Array<string>} countries
 * @property {Array<string>} cameras
 */
/** The manual albums a picture is in, by uid.
 * @typedef {object} CapturesAlbumIds
 * @property {Array<string>} albums
 */
/**
 * @typedef {object} CapturesAlbumItemsBody
 * @property {(Array<string>|null)} [add]
 * @property {(Array<string>|null)} [remove]
 */
/**
 * @typedef {object} CapturesAlbumItemsChanged
 * @property {number} added
 * @property {number} removed
 */
/**
 * @typedef {object} CapturesAlbumMembers
 * @property {Array<CapturesMember>} members
 * @property {Array<CapturesShareAccount>} accounts
 */
/**
 * @typedef {object} CapturesAlbums
 * @property {Array<CapturesAlbum>} albums
 */
/**
 * @typedef {object} CapturesChanged
 * @property {number} changed
 */
/**
 * @typedef {object} CapturesChoiceAlbum
 * @property {string} uid
 * @property {string} name
 * @property {boolean} auto
 */
/**
 * @typedef {object} CapturesChoicePerson
 * @property {string} uid
 * @property {string} name
 * @property {(string|null)} face_uid
 */
/**
 * @typedef {object} CapturesCount
 * @property {number} count
 */
/**
 * @typedef {object} CapturesCountedPerson
 * @property {number} id
 * @property {string} uid
 * @property {string} name
 * @property {boolean} hidden
 * @property {(number|null)} face
 * @property {(string|null)} face_uid
 * @property {number} count
 */
/**
 * @typedef {object} CapturesCrumb
 * @property {string} name
 * @property {string} path
 */
/**
 * @typedef {object} CapturesDatesBody
 * @property {(Array<string>|null)} [uids]
 * @property {(string|null)} [day]
 * @property {(string|null)} [time] each keeps its own when left out
 * @property {((string|number)|null)} [shift_minutes]
 * @property {(Record<string, string>|null)} [exact] {uid: taken_at}, as an answer's `before` gave them
 */
/** `before` holds the dates to send back as `exact` to undo it.
 * @typedef {object} CapturesDatesChanged
 * @property {number} changed
 * @property {Record<string, string>} before
 */
/**
 * @typedef {object} CapturesDay
 * @property {string} day
 * @property {number} count
 * @property {number} photos
 * @property {number} videos
 */
/**
 * @typedef {object} CapturesDays
 * @property {Array<CapturesDay>} days
 * @property {number} total
 * @property {number} photos
 * @property {number} videos
 */
/** `uid` is the picture it is in.
 * @typedef {object} CapturesFace
 * @property {number} id
 * @property {string} face_uid
 * @property {string} uid
 */
/**
 * @typedef {object} CapturesFileKept
 * @property {string} uid
 * @property {boolean} new
 */
/**
 * @typedef {object} CapturesFinishBody
 * @property {(string|null)} [replaces]
 */
/**
 * @typedef {object} CapturesFolder
 * @property {string} name
 * @property {string} path
 * @property {number} count
 * @property {string} first
 * @property {string} last
 * @property {string} cover
 */
/**
 * @typedef {object} CapturesFolderListing
 * @property {string} path
 * @property {string} name
 * @property {Array<CapturesCrumb>} crumbs
 * @property {Array<CapturesFolder>} folders
 * @property {number} count
 */
/**
 * @typedef {object} CapturesHashesBody
 * @property {Array<string>} hashes SHA-256, at most 5000
 */
/** A picture or a video. `theirs` and `by` are there only for another account's, shared with this one.
 * @typedef {object} CapturesItem
 * @property {string} uid
 * @property {("photo"|"video")} kind
 * @property {string} mime
 * @property {number} width
 * @property {number} height
 * @property {(number)} duration a number, whole or not
 * @property {string} taken_at
 * @property {string} taken_day
 * @property {string} camera
 * @property {string} place
 * @property {boolean} favourite
 * @property {boolean} archived
 * @property {number} filesize
 * @property {string} name
 * @property {boolean} raw
 * @property {boolean} [theirs]
 * @property {string} [by]
 */
/**
 * @typedef {object} CapturesItemAlbum
 * @property {string} uid
 * @property {string} name
 * @property {("manual"|"auto")} kind
 */
/**
 * @typedef {object} CapturesItemDetail
 * @property {string} uid
 * @property {("photo"|"video")} kind
 * @property {string} mime
 * @property {number} width
 * @property {number} height
 * @property {(number)} duration a number, whole or not
 * @property {string} taken_at
 * @property {string} taken_day
 * @property {string} camera
 * @property {string} place
 * @property {boolean} favourite
 * @property {boolean} archived
 * @property {number} filesize
 * @property {string} name
 * @property {boolean} raw
 * @property {boolean} [theirs]
 * @property {string} [by]
 * @property {boolean} binned
 * @property {Array<CapturesItemAlbum>} albums
 */
/**
 * @typedef {object} CapturesItemsBody
 * @property {Array<string>} uids
 * @property {(boolean|null)} [favourite]
 * @property {(boolean|null)} [archived]
 * @property {(boolean|null)} [bin]
 * @property {(boolean|null)} [restore]
 */
/**
 * @typedef {object} CapturesKept
 * @property {number} kept
 */
/** Hash to uid, for the files that are already kept.
 * @typedef {object} CapturesKnown
 * @property {Record<string, string>} known
 */
/**
 * @typedef {object} CapturesMember
 * @property {number} id
 * @property {string} name
 * @property {("viewer"|"contributor")} role
 */
/**
 * @typedef {object} CapturesMembers
 * @property {Array<CapturesMember>} members
 */
/**
 * @typedef {object} CapturesMergeBody
 * @property {Array<(string|number)>} others
 */
/**
 * @typedef {object} CapturesMonth
 * @property {string} month
 * @property {number} count
 */
/**
 * @typedef {object} CapturesMonths
 * @property {Array<CapturesMonth>} months
 */
/**
 * @typedef {object} CapturesNewAlbumBody
 * @property {string} name
 * @property {(string|null)} [description]
 * @property {(("newest"|"oldest")|null)} [sort]
 * @property {(string|null)} [cover]
 * @property {(CapturesRulesBody|null)} [rules]
 * @property {(("manual"|"auto")|null)} [kind]
 */
/** What the AI gives this account now.
 * @typedef {object} CapturesOffered
 * @property {boolean} search
 * @property {boolean} faces
 * @property {boolean} alike
 */
/** An album of the account's own. An auto album's `rules` say what it gathers.
 * @typedef {object} CapturesOwnAlbum
 * @property {string} uid
 * @property {string} name
 * @property {string} description
 * @property {("manual"|"auto")} kind
 * @property {("newest"|"oldest")} sort
 * @property {Record<string, any>} rules
 * @property {string} cover
 * @property {boolean} cover_set
 * @property {number} count
 * @property {string} first
 * @property {string} last
 * @property {number} excluded
 * @property {string} created_at
 * @property {boolean} pinned
 */
/** `hidden`: how many are hidden. `smart`: search by look works. `off`: faces are off.
 * @typedef {object} CapturesPeople
 * @property {Array<CapturesCountedPerson>} people
 * @property {number} hidden
 * @property {boolean} smart
 * @property {boolean} off
 */
/**
 * @typedef {object} CapturesPeopleIn
 * @property {Array<CapturesPersonName>} people
 */
/** `face` is the face shown for them. `id` and `face` are the numbers `uid` and `face_uid` replace.
 * @typedef {object} CapturesPerson
 * @property {number} id
 * @property {string} uid
 * @property {string} name
 * @property {boolean} hidden
 * @property {(number|null)} face
 * @property {(string|null)} face_uid
 */
/**
 * @typedef {object} CapturesPersonBody
 * @property {(string|null)} [name]
 * @property {(boolean|null)} [hidden]
 */
/**
 * @typedef {object} CapturesPersonFaces
 * @property {number} id
 * @property {string} uid
 * @property {string} name
 * @property {boolean} hidden
 * @property {(number|null)} face
 * @property {(string|null)} face_uid
 * @property {Array<CapturesFace>} faces
 */
/**
 * @typedef {object} CapturesPersonName
 * @property {number} id
 * @property {string} uid
 * @property {string} name
 */
/**
 * @typedef {object} CapturesPinBody
 * @property {(boolean|null)} [pinned]
 */
/**
 * @typedef {object} CapturesPlace
 * @property {string} place
 * @property {number} count
 * @property {string} latest
 */
/**
 * @typedef {object} CapturesPlaces
 * @property {Array<CapturesPlace>} places
 */
/**
 * @typedef {object} CapturesPreviewBody
 * @property {CapturesRulesBody} rules
 */
/**
 * @typedef {object} CapturesReceived
 * @property {number} received
 */
/**
 * @typedef {object} CapturesRestored
 * @property {number} restored
 */
/**
 * @typedef {object} CapturesRulesBody
 * @property {(("all"|"any")|null)} [match]
 * @property {(string|null)} [date_from]
 * @property {(string|null)} [date_to]
 * @property {((string|number)|null)} [year]
 * @property {((string|number)|null)} [month]
 * @property {(string|null)} [season]
 * @property {(string|null)} [kind]
 * @property {(string|null)} [orientation]
 * @property {(string|null)} [gps]
 * @property {(string|null)} [place]
 * @property {(string|null)} [country]
 * @property {(string|null)} [camera]
 * @property {(string|null)} [path]
 * @property {(boolean|number|string|null)} [favourite]
 * @property {((string|number)|null)} [duration_min]
 * @property {((string|number)|null)} [duration_max]
 */
/**
 * @typedef {object} CapturesScan
 * @property {number} added
 * @property {number} known
 * @property {number} moved
 * @property {number} gone
 * @property {number} skipped
 */
/** `folders` are paths inside Photos, each taking in its subfolders; `people` the named ones, empty while faces are off.
 * @typedef {object} CapturesSearchChoices
 * @property {Array<number>} years
 * @property {Array<string>} places
 * @property {Array<string>} countries
 * @property {Array<string>} cameras
 * @property {Array<CapturesChoiceAlbum>} albums
 * @property {Array<string>} [folders]
 * @property {Array<CapturesChoicePerson>} [people]
 */
/**
 * @typedef {object} CapturesShareAccount
 * @property {number} id
 * @property {string} name
 * @property {string} username
 */
/**
 * @typedef {object} CapturesShareAccounts
 * @property {Array<CapturesShareAccount>} accounts
 */
/**
 * @typedef {object} CapturesShareBody
 * @property {(string|number)} account
 * @property {(("viewer"|"contributor")|null)} [role]
 */
/**
 * @typedef {object} CapturesSideAlbum
 * @property {string} uid
 * @property {string} name
 * @property {("manual"|"auto")} kind
 * @property {number} count
 * @property {string} cover
 * @property {boolean} pinned
 */
/** `by_look`: compared by the AI over all days, not by the day's small copies.
 * @typedef {object} CapturesSimilar
 * @property {Array<CapturesSimilarGroup>} groups
 * @property {number} waiting
 * @property {boolean} by_look
 */
/**
 * @typedef {object} CapturesSimilarGroup
 * @property {string} day
 * @property {Array<CapturesItem>} items
 */
/**
 * @typedef {object} CapturesSuggestion
 * @property {string} label
 * @property {Record<string, any>} filter
 * @property {number} [count]
 * @property {(number|null)} [face]
 * @property {(string|null)} [face_uid]
 * @property {boolean} [auto]
 * @property {string} [cover]
 * @property {string} [uid]
 */
/**
 * @typedef {object} CapturesSuggestionGroup
 * @property {string} kind
 * @property {string} title
 * @property {Array<CapturesSuggestion>} entries
 */
/**
 * @typedef {object} CapturesSuggestions
 * @property {Array<CapturesSuggestionGroup>} groups
 */
/** What the page around the timeline shows. `immich` is the state of an import from Immich, empty without one.
 * @typedef {object} CapturesSummary
 * @property {number} total
 * @property {number} photos
 * @property {number} videos
 * @property {Array<CapturesMonth>} months
 * @property {Array<CapturesPlace>} places
 * @property {Array<CapturesSideAlbum>} albums
 * @property {CapturesOffered} ai
 * @property {boolean} videos_playable
 * @property {string} immich
 */
/** `next` is the cursor of the page after this one, empty at the end. `count` and `months` come with the first page of a search.
 * @typedef {object} CapturesTimeline
 * @property {Array<CapturesItem>} items
 * @property {string} next
 * @property {number} [count]
 * @property {Array<CapturesMonth>} [months]
 */
/**
 * @typedef {object} CapturesUnshareBody
 * @property {(string|number)} account
 */
/**
 * @typedef {object} CapturesUploadBody
 * @property {string} name
 * @property {number} size
 * @property {string} sha256
 */
/** `duplicate` (the item's uid) alone when the file is already kept, else `id` and how much is `received`.
 * @typedef {object} CapturesUploadStarted
 * @property {string} [id]
 * @property {number} [received]
 * @property {string} [duplicate]
 */
/**
 * @typedef {object} CapturesUploadStatus
 * @property {string} id
 * @property {number} size
 * @property {number} received
 */
/**
 * @typedef {object} CareRunBody
 * @property {(Array<string>|null)} [uids] the entries to look up; left out: the whole library
 */
/**
 * @typedef {object} CareSkipBody
 * @property {(Array<string>|null)} [keys]
 * @property {(boolean|null)} [skip]
 */
/** Asked with `since=<cursor>` (feature changes.since), `items` holds only the entries new or changed since, `removed` the uids of those gone, and `partial` is true; a cursor that cannot be served gets every entry with `partial` false.
 * @typedef {object} Catalogue
 * @property {Array<CatalogueEntry>} items
 * @property {string} [cursor]
 * @property {boolean} [partial]
 * @property {Array<string>} [removed]
 */
/** `score` is 0 to 100 whatever the scale. `read_fraction` is 0 to 1, null when it was never opened. `cover` changes with the picture.
 * @typedef {object} CatalogueEntry
 * @property {string} uid
 * @property {string} type
 * @property {string} kind_name
 * @property {string} verb
 * @property {string} unit
 * @property {string} title
 * @property {Array<string>} authors
 * @property {string} year
 * @property {string} series
 * @property {string} volume
 * @property {Array<string>} tags
 * @property {Array<string>} genres
 * @property {string} status
 * @property {number} progress
 * @property {number} progress_total
 * @property {((number)|null)} score
 * @property {string} cover
 * @property {string} added_at
 * @property {string} updated_at
 * @property {string} started_on
 * @property {string} finished_on
 * @property {Array<MediaFile>} files
 * @property {((number)|null)} read_fraction
 * @property {(string|null)} read_at
 */
/** `key` is a space's or tag's name, `<app>/<kind>/<item>` of a link, or the uid of a task or event.
 * @typedef {object} Change
 * @property {number} seq
 * @property {string} at
 * @property {("space"|"tag"|"link"|"task"|"event")} area
 * @property {string} key
 * @property {("set"|"gone")} action
 */
/** `reset`: the cursor was missing or too old, so read everything once and go on from `cursor`. `more`: ask again at once.
 * @typedef {object} Changes
 * @property {string} cursor
 * @property {boolean} reset
 * @property {boolean} more
 * @property {Array<Change>} items
 */
/** `handle` is what a note cites it by, "" until it was cited.
 * @typedef {object} Citation
 * @property {string} uid
 * @property {string} type
 * @property {string} title
 * @property {string} subtitle
 * @property {Array<CitationAuthor>} authors
 * @property {string} editors
 * @property {string} year
 * @property {string} container_title
 * @property {string} publisher
 * @property {string} place
 * @property {string} edition
 * @property {string} volume
 * @property {string} issue
 * @property {string} pages
 * @property {string} doi
 * @property {string} isbn
 * @property {string} issn
 * @property {string} url
 * @property {string} accessed
 * @property {string} institution
 * @property {string} degree
 * @property {Array<string>} keywords
 * @property {string} note
 * @property {(string|null)} created_at
 * @property {(string|null)} updated_at
 * @property {string} display
 * @property {string} url_in_app
 * @property {boolean} cited_work
 * @property {CitationTracking} media
 * @property {string} handle
 */
/**
 * @typedef {object} CitationAuthor
 * @property {string} family
 * @property {string} given
 */
/**
 * @typedef {object} CitationDetail
 * @property {string} uid
 * @property {string} type
 * @property {string} title
 * @property {string} subtitle
 * @property {Array<CitationAuthor>} authors
 * @property {string} editors
 * @property {string} year
 * @property {string} container_title
 * @property {string} publisher
 * @property {string} place
 * @property {string} edition
 * @property {string} volume
 * @property {string} issue
 * @property {string} pages
 * @property {string} doi
 * @property {string} isbn
 * @property {string} issn
 * @property {string} url
 * @property {string} accessed
 * @property {string} institution
 * @property {string} degree
 * @property {Array<string>} keywords
 * @property {string} note
 * @property {(string|null)} created_at
 * @property {(string|null)} updated_at
 * @property {string} display
 * @property {string} url_in_app
 * @property {boolean} cited_work
 * @property {CitationTrackingDetail} media
 * @property {Array<string>} handles
 * @property {Array<CitationEdition>} editions
 * @property {Array<NoteLink>} notes
 */
/**
 * @typedef {object} CitationEdition
 * @property {string} uid
 * @property {string} year
 * @property {string} publisher
 * @property {string} place
 * @property {string} edition
 * @property {string} isbn
 * @property {string} doi
 * @property {string} url
 * @property {string} file_label
 */
/** A source written in the user's style. The page goes in place of {page}, `chapter_prefix` and the chapter in place of {locator}.
 * @typedef {object} CitationForms
 * @property {string} style
 * @property {string} reference
 * @property {string} reference_html
 * @property {string} footnote
 * @property {string} footnote_html
 * @property {string} page_template
 * @property {string} page_template_html
 * @property {string} chapter_template
 * @property {string} chapter_template_html
 * @property {string} chapter_prefix
 */
/** `next` is the cursor of the page after this one, "" at the end.
 * @typedef {object} CitationPage
 * @property {Array<Citation>} items
 * @property {string} next
 * @property {number} total
 */
/** `rating` is in the user's scale, which `rating_scale` names. `progress` counts `unit`s.
 * @typedef {object} CitationTracking
 * @property {string} kind
 * @property {string} verb
 * @property {string} unit
 * @property {(string|null)} status
 * @property {(string|null)} status_label
 * @property {number} progress
 * @property {number} progress_total
 * @property {number} season
 * @property {number} repeats
 * @property {(string|null)} started_on
 * @property {(string|null)} finished_on
 * @property {((number)|null)} rating
 * @property {string} rating_scale
 */
/** `criteria` holds the ratings by the criterion's name.
 * @typedef {object} CitationTrackingDetail
 * @property {string} kind
 * @property {string} verb
 * @property {string} unit
 * @property {(string|null)} status
 * @property {(string|null)} status_label
 * @property {number} progress
 * @property {number} progress_total
 * @property {number} season
 * @property {number} repeats
 * @property {(string|null)} started_on
 * @property {(string|null)} finished_on
 * @property {((number)|null)} rating
 * @property {string} rating_scale
 * @property {Record<string, (number)>} criteria
 * @property {string} summary
 */
/** What is being read or watched now, on hold, planned, and finished lately.
 * @typedef {object} CitationsNow
 * @property {Array<TrackedCitation>} current
 * @property {Array<TrackedCitation>} paused
 * @property {Array<TrackedCitation>} planned
 * @property {Array<TrackedCitation>} finished
 */
/** `title` is honorary (Dr). `org` is the organisation's name and `org_uid` its own contact, if any. `birthday` is YYYY-MM-DD, or --MM-DD without a year. `photo_version` is "" without a photo.
 * @typedef {object} Contact
 * @property {string} uid
 * @property {("person"|"org")} kind
 * @property {string} org_uid
 * @property {string} full_name
 * @property {string} pseudonym
 * @property {string} title
 * @property {string} role
 * @property {string} org
 * @property {Array<ContactValue>} phones
 * @property {Array<ContactValue>} emails
 * @property {Array<ContactWebsite>} websites
 * @property {Array<ContactAddress>} addresses
 * @property {string} birthday
 * @property {string} notes
 * @property {string} photo_version
 * @property {boolean} archived
 * @property {string} updated_at
 */
/**
 * @typedef {object} ContactAddress
 * @property {string} type
 * @property {string} po_box
 * @property {string} extended
 * @property {string} street
 * @property {string} city
 * @property {string} region
 * @property {string} postal_code
 * @property {string} country
 */
/**
 * @typedef {object} ContactAddressBody
 * @property {(string|null)} [type]
 * @property {(string|null)} [po_box]
 * @property {(string|null)} [extended]
 * @property {(string|null)} [street]
 * @property {(string|null)} [city]
 * @property {(string|null)} [region]
 * @property {(string|null)} [postal_code]
 * @property {(string|null)} [country]
 */
/**
 * @typedef {object} ContactBody
 * @property {(string|null)} [full_name] a new contact needs one
 * @property {(string|null)} [pseudonym]
 * @property {(string|null)} [title]
 * @property {(string|null)} [role]
 * @property {(string|null)} [org]
 * @property {(("person"|"org")|null)} [kind]
 * @property {(string|null)} [notes]
 * @property {(string|null)} [birthday]
 * @property {(Array<ContactValueBody>|null)} [phones]
 * @property {(Array<ContactValueBody>|null)} [emails]
 * @property {(Array<ContactUrlBody>|null)} [websites]
 * @property {(Array<ContactAddressBody>|null)} [addresses]
 */
/** The uid of what was deleted.
 * @typedef {object} ContactDeleted
 * @property {string} deleted
 */
/**
 * @typedef {object} ContactUrlBody
 * @property {(string|null)} [type]
 * @property {(string|null)} [url]
 */
/** A phone number or an email address.
 * @typedef {object} ContactValue
 * @property {string} type
 * @property {string} value
 */
/**
 * @typedef {object} ContactValueBody
 * @property {(string|null)} [type]
 * @property {(string|null)} [value]
 */
/**
 * @typedef {object} ContactWebsite
 * @property {string} type
 * @property {string} url
 */
/**
 * @typedef {object} Contacts
 * @property {Array<Contact>} items
 */
/**
 * @typedef {object} CrashBody
 * @property {string} app
 * @property {string} trace
 * @property {(string|null)} [version]
 * @property {(string|null)} [device]
 * @property {(string|null)} [at]
 */
/**
 * @typedef {object} CrashesBody
 * @property {Array<CrashBody>} reports
 */
/**
 * @typedef {object} DocumentBody
 * @property {(string|null)} [format]
 * @property {(string|boolean|null)} [together]
 * @property {(string|null)} [doc_class]
 * @property {(string|null)} [lang]
 * @property {(string|null)} [notes]
 * @property {(string|null)} [citations]
 * @property {(string|null)} [sides]
 * @property {(string|boolean|null)} [bibliography]
 * @property {(string|null)} [theme]
 * @property {(string|null)} [cover]
 * @property {(string|boolean|null)} [colophon]
 * @property {(string|null)} [endnotes]
 * @property {(string|null)} [notenumbers]
 * @property {(Array<(string|Record<string, string>)>|null)} [sources]
 * @property {(string|null)} [title]
 * @property {(string|null)} [text] the short form instead: --article a.md --tag x
 * @property {(string|null)} [class] the older name of doc_class
 * @property {(string|null)} [recipe] a saved recipe; the other fields change it
 */
/**
 * @typedef {object} DocumentChecks
 * @property {Array<DocumentProblem>} problems
 * @property {number} words
 * @property {number} minutes
 * @property {number} pages
 */
/** The values each choice can have.
 * @typedef {object} DocumentChoices
 * @property {Array<string>} format
 * @property {Array<string>} together
 * @property {Array<string>} doc_class
 * @property {Array<string>} lang
 * @property {Array<string>} notes
 * @property {Array<string>} citations
 * @property {Array<string>} sides
 * @property {Array<string>} bibliography
 * @property {Array<string>} theme
 * @property {Array<string>} cover
 * @property {Array<string>} colophon
 * @property {Array<string>} endnotes
 * @property {Array<string>} notenumbers
 */
/** The choices of a document; `documentsOptions` lists what each may be.
 * @typedef {object} DocumentChoicesBody
 * @property {(string|null)} [format]
 * @property {(string|boolean|null)} [together]
 * @property {(string|null)} [doc_class]
 * @property {(string|null)} [lang]
 * @property {(string|null)} [notes]
 * @property {(string|null)} [citations]
 * @property {(string|null)} [sides]
 * @property {(string|boolean|null)} [bibliography]
 * @property {(string|null)} [theme]
 * @property {(string|null)} [cover]
 * @property {(string|boolean|null)} [colophon]
 * @property {(string|null)} [endnotes]
 * @property {(string|null)} [notenumbers]
 */
/** What a new document starts from. Switches are "1" and "0".
 * @typedef {object} DocumentDefaults
 * @property {string} format
 * @property {string} together
 * @property {string} doc_class
 * @property {string} lang
 * @property {string} notes
 * @property {string} citations
 * @property {string} sides
 * @property {string} bibliography
 * @property {string} theme
 * @property {string} cover
 * @property {string} colophon
 * @property {string} endnotes
 * @property {string} notenumbers
 */
/**
 * @typedef {object} DocumentDefaultsAnswer
 * @property {DocumentDefaults} defaults
 */
/** The name of a theme, or the path of a recipe.
 * @typedef {object} DocumentDeleted
 * @property {string} deleted
 */
/** The user's details that covers, colophons, letters and signatures print; empty where not given.
 * @typedef {object} DocumentFront
 * @property {string} author
 * @property {string} organization
 * @property {string} department
 * @property {string} role
 * @property {string} contact
 * @property {string} version
 * @property {string} status
 * @property {string} location
 * @property {string} copyright
 * @property {string} docid
 * @property {string} address
 * @property {string} phone
 * @property {string} email
 * @property {string} logo
 * @property {string} signature
 */
/**
 * @typedef {object} DocumentFrontAnswer
 * @property {DocumentFront} front
 */
/**
 * @typedef {object} DocumentFrontBody
 * @property {(string|null)} [author]
 * @property {(string|null)} [organization]
 * @property {(string|null)} [department]
 * @property {(string|null)} [role]
 * @property {(string|null)} [contact]
 * @property {(string|null)} [version]
 * @property {(string|null)} [status]
 * @property {(string|null)} [location]
 * @property {(string|null)} [copyright]
 * @property {(string|null)} [docid]
 * @property {(string|null)} [address]
 * @property {(string|null)} [phone]
 * @property {(string|null)} [email]
 * @property {(string|null)} [logo]
 * @property {(string|null)} [signature]
 */
/** `file` is the path in Files once done; `finished_at` is empty until the build ends. `checks` is null for a document of the designer.
 * @typedef {object} DocumentJob
 * @property {string} id
 * @property {("queued"|"running"|"done"|"failed")} state
 * @property {string} error
 * @property {string} file
 * @property {string} source
 * @property {string} created_at
 * @property {string} finished_at
 * @property {DocumentSpec} spec
 * @property {(DocumentChecks|null)} checks
 */
/**
 * @typedef {object} DocumentJobs
 * @property {Array<DocumentJob>} builds
 */
/**
 * @typedef {object} DocumentOptions
 * @property {DocumentChoices} options
 * @property {DocumentDefaults} defaults
 * @property {Array<DocumentTheme>} themes
 * @property {DocumentFront} front
 * @property {Array<string>} source_forms
 * @property {string} text_form
 */
/** `note` is the title of the note it is in, empty for a source or a citation.
 * @typedef {object} DocumentProblem
 * @property {("source"|"empty"|"heading"|"caption"|"link"|"map"|"citation")} kind
 * @property {string} note
 * @property {string} message
 */
/** `spec` is the recipe's file as it stands: a DocumentSpec when saved here, perhaps only part of one when written by hand.
 * @typedef {object} DocumentRecipe
 * @property {string} name
 * @property {string} path
 * @property {Record<string, any>} spec
 */
/**
 * @typedef {object} DocumentRecipes
 * @property {Array<DocumentRecipe>} recipes
 */
/** What a build makes. One made from notes has `sources` and the choices; one of the designer has `document`, its file, with `variant` or `exam` when the answers or every variant are printed. Switches are "1" and "0".
 * @typedef {object} DocumentSpec
 * @property {string} title
 * @property {string} doc_class
 * @property {Array<string>} [sources]
 * @property {string} [lang]
 * @property {string} [notes]
 * @property {string} [citations]
 * @property {string} [sides]
 * @property {string} [together]
 * @property {string} [bibliography]
 * @property {string} [theme]
 * @property {string} [cover]
 * @property {string} [colophon]
 * @property {string} [endnotes]
 * @property {string} [notenumbers]
 * @property {string} [document]
 * @property {string} [variant]
 * @property {string} [exam]
 */
/**
 * @typedef {object} DocumentSpecBody
 * @property {(string|null)} [format]
 * @property {(string|boolean|null)} [together]
 * @property {(string|null)} [doc_class]
 * @property {(string|null)} [lang]
 * @property {(string|null)} [notes]
 * @property {(string|null)} [citations]
 * @property {(string|null)} [sides]
 * @property {(string|boolean|null)} [bibliography]
 * @property {(string|null)} [theme]
 * @property {(string|null)} [cover]
 * @property {(string|boolean|null)} [colophon]
 * @property {(string|null)} [endnotes]
 * @property {(string|null)} [notenumbers]
 * @property {(Array<(string|Record<string, string>)>|null)} [sources]
 * @property {(string|null)} [title]
 * @property {(string|null)} [text] the short form instead: --article a.md --tag x
 * @property {(string|null)} [class] the older name of doc_class
 */
/**
 * @typedef {object} DocumentTheme
 * @property {string} key
 * @property {string} name
 * @property {boolean} built_in
 * @property {DocumentThemeColors} colors
 */
/**
 * @typedef {object} DocumentThemeBody
 * @property {(Record<string, string>|null)} [colors]
 * @property {(string|null)} [base]
 */
/**
 * @typedef {object} DocumentThemeColors
 * @property {string} ink
 * @property {string} muted
 * @property {string} rule
 * @property {string} accent
 * @property {string} example
 * @property {string} remark
 * @property {string} warning
 * @property {string} source
 */
/**
 * @typedef {object} DocumentThemeSaved
 * @property {string} name
 * @property {DocumentThemeColors} colors
 */
/**
 * @typedef {object} DoublesRuleBody
 * @property {(boolean|null)} [kind]
 * @property {(boolean|null)} [author]
 * @property {(boolean|null)} [volume]
 */
/**
 * @typedef {object} EditionsBody
 * @property {(Array<string>|null)} [editions]
 */
/** An empty object. Not called Nothing in the contract: the phones' Kotlin has a Nothing of its own.
 * @typedef {object} EmptyAnswer
 */
/**
 * @typedef {object} Entries
 * @property {Array<Entry>} items
 */
/**
 * @typedef {object} EntriesBody
 * @property {(Array<string>|null)} [entries]
 */
/**
 * @typedef {object} Entry
 * @property {string} uid
 * @property {string} name
 * @property {string} kind
 * @property {(string|null)} subject
 * @property {Array<string>} aliases
 * @property {string} url
 */
/**
 * @typedef {object} EntryBody
 * @property {(string|null)} [name] a new entry needs one
 * @property {(string|null)} [kind]
 * @property {(string|null)} [subject]
 * @property {(Array<string>|null)} [aliases]
 * @property {(string|null)} [definition]
 * @property {(Array<EntrySectionBody>|null)} [sections]
 */
/**
 * @typedef {object} EntryDetail
 * @property {string} uid
 * @property {string} name
 * @property {string} kind
 * @property {(string|null)} subject
 * @property {Array<string>} aliases
 * @property {string} url
 * @property {string} definition
 * @property {Array<EntrySection>} sections
 * @property {(string|null)} wiki_note_uid
 * @property {(string|null)} updated_at
 */
/** `fields` are the names of the texts an entry of the kind has beside its definition.
 * @typedef {object} EntryKind
 * @property {string} name
 * @property {string} icon
 * @property {string} color
 * @property {Array<string>} fields
 */
/**
 * @typedef {object} EntryKinds
 * @property {Array<EntryKind>} items
 */
/**
 * @typedef {object} EntrySection
 * @property {string} title
 * @property {string} text
 */
/**
 * @typedef {object} EntrySectionBody
 * @property {(string|null)} [title]
 * @property {(string|null)} [text]
 * @property {(string|null)} [body] the older name of text
 */
/** `entries` is how many are filed under it.
 * @typedef {object} EntrySubject
 * @property {string} name
 * @property {string} color
 * @property {number} entries
 */
/**
 * @typedef {object} EntrySubjects
 * @property {Array<EntrySubject>} items
 */
/** `series_uid` is null for an event that does not repeat, `recurrence` its series' rule (an RRULE). `reminders` are minutes before the start, 0 at the start; an event with none is not told. `locked_series` is true for a University class or exam, whose dates follow the course sheet: it takes no new rule and no change to later or all dates (`source` is then "university").
 * @typedef {object} Event
 * @property {string} uid
 * @property {string} title
 * @property {string} description
 * @property {string} status
 * @property {(string|null)} start_at
 * @property {(string|null)} end_at
 * @property {boolean} all_day
 * @property {string} location
 * @property {(string|null)} series_uid
 * @property {(string|null)} space
 * @property {Array<string>} tags
 * @property {(string|null)} updated_at
 * @property {string} url
 * @property {Array<number>} reminders
 * @property {(string|null)} [recurrence]
 * @property {boolean} [locked_series]
 * @property {(string|null)} [source]
 */
/**
 * @typedef {object} EventBody
 * @property {(string|null)} [title] a new event needs one
 * @property {(string|null)} [description]
 * @property {(string|null)} [start_at]
 * @property {(string|null)} [end_at]
 * @property {(boolean|null)} [all_day]
 * @property {(string|null)} [location]
 * @property {(string|null)} [meeting_url]
 * @property {(Array<string>|null)} [tags] names of tags that exist
 * @property {(string|null)} [recurrence] the series' repeat rule, an RRULE; "" stops the repeat. On a change it covers the dates the scope names (calendar.repeats)
 * @property {(Array<number>|null)} [reminders] minutes before the start (calendar.repeats)
 * @property {(string|null)} [expected_updated] the event's updated_at as it was read, when If-Match does not say it: a 409 with the event as it is now when it changed since. Only on a change
 */
/** `current` is the event as it is now; null for another reason (`message` says which).
 * @typedef {object} EventChanged
 * @property {string} error
 * @property {string} message
 * @property {(Event|null)} [current]
 */
/** The 409 of a change made from an older copy.
 * @typedef {object} EventConflict
 * @property {EventChanged} detail
 */
/** `next` is the cursor of the page after this one, "" at the end.
 * @typedef {object} EventPage
 * @property {Array<Event>} items
 * @property {string} next
 */
/**
 * @typedef {object} FeedBody
 * @property {(string|null)} [title]
 * @property {(string|null)} [keyword]
 * @property {(("high"|"medium"|"low")|null)} [importance]
 * @property {(number|null)} [keep_limit] 10 to 5000 articles
 */
/** The uid of what was deleted.
 * @typedef {object} FeedDeleted
 * @property {string} deleted
 */
/** `skipped` says for each feed that was not added why.
 * @typedef {object} FeedImported
 * @property {number} added
 * @property {Array<string>} skipped
 */
/** An article; `source` is the uid of its feed.
 * @typedef {object} FeedItem
 * @property {string} uid
 * @property {string} source
 * @property {string} source_title
 * @property {string} keyword
 * @property {("high"|"medium"|"low")} importance
 * @property {string} title
 * @property {string} link
 * @property {string} author
 * @property {string} published
 * @property {string} summary
 * @property {boolean} read
 * @property {boolean} starred
 */
/**
 * @typedef {object} FeedItemBody
 * @property {(boolean|null)} [read]
 * @property {(boolean|null)} [starred]
 */
/** `next` is what `before` takes for the page after this one, empty at the end.
 * @typedef {object} FeedItems
 * @property {Array<FeedItem>} items
 * @property {string} next
 */
/** `cover` is the uid of a picture, empty when the link has none; linkCover sends it.
 * @typedef {object} FeedLink
 * @property {string} uid
 * @property {string} url
 * @property {string} title
 * @property {Array<string>} keywords
 * @property {string} note
 * @property {string} summary
 * @property {string} created_at
 * @property {string} updated_at
 * @property {string} cover
 * @property {number} position
 */
/**
 * @typedef {object} FeedLinks
 * @property {Array<FeedLink>} items
 */
/**
 * @typedef {object} FeedMarked
 * @property {number} marked
 */
/**
 * @typedef {object} FeedReadBody
 * @property {(string|null)} [source] only this feed
 * @property {(string|null)} [before] only what came before this moment
 */
/** `added` is how many articles are new.
 * @typedef {object} FeedRefreshed
 * @property {string} uid
 * @property {string} url
 * @property {string} site_url
 * @property {string} title
 * @property {string} keyword
 * @property {("high"|"medium"|"low")} importance
 * @property {number} keep_limit
 * @property {string} last_fetch
 * @property {number} failures
 * @property {string} last_error
 * @property {number} unread
 * @property {number} added
 */
/** `last_fetch` is empty before the first refresh; `last_error` is empty when the last one went well, `failures` counts those in a row.
 * @typedef {object} FeedSource
 * @property {string} uid
 * @property {string} url
 * @property {string} site_url
 * @property {string} title
 * @property {string} keyword
 * @property {("high"|"medium"|"low")} importance
 * @property {number} keep_limit
 * @property {string} last_fetch
 * @property {number} failures
 * @property {string} last_error
 * @property {number} unread
 */
/**
 * @typedef {object} FeedSources
 * @property {Array<FeedSource>} items
 */
/** `trash_id` restores it.
 * @typedef {object} FileBinned
 * @property {string} trash_id
 */
/** `current` is the file or folder as it is now; null for another reason (`message` says which).
 * @typedef {object} FileChanged
 * @property {string} error
 * @property {string} message
 * @property {(FileItem|null)} [current]
 */
/** The 409 of a change made from an older copy.
 * @typedef {object} FileConflict
 * @property {FileChanged} detail
 */
/**
 * @typedef {object} FileFolder
 * @property {string} path
 * @property {boolean} can_add
 * @property {boolean} can_add_folder
 * @property {Array<FileItem>} items
 */
/** `origin` is the path it was deleted from; it and `deleted` are "" when not known.
 * @typedef {object} FileInTrash
 * @property {string} id
 * @property {string} name
 * @property {("folder"|"file")} type
 * @property {number} size
 * @property {string} deleted
 * @property {string} origin
 */
/** `size` is 0 for a folder. `kind`: own is the user's, managed and generated are kept by Curodav.
 * @typedef {object} FileItem
 * @property {string} name
 * @property {string} path
 * @property {("folder"|"file")} type
 * @property {number} size
 * @property {string} modified
 * @property {("own"|"managed"|"generated"|"protected")} kind
 * @property {boolean} can_change
 */
/**
 * @typedef {object} FileList
 * @property {Array<FileItem>} items
 */
/**
 * @typedef {object} FileMoveBody
 * @property {string} path
 * @property {string} to
 * @property {(string|null)} [expected_updated] the file's `modified` as it was read, when If-Match does not say it: a 409 with the file as it is now when it changed since. Only on a change
 */
/**
 * @typedef {object} FileNameBody
 * @property {string} path
 * @property {string} name
 * @property {(string|null)} [expected_updated] the file's `modified` as it was read, when If-Match does not say it: a 409 with the file as it is now when it changed since. Only on a change
 */
/**
 * @typedef {object} FileSearch
 * @property {string} query
 * @property {Array<FileItem>} items
 */
/**
 * @typedef {object} FileTextBody
 * @property {string} text
 * @property {(string|null)} [expected_updated] the file's `modified` as it was read, when If-Match does not say it: a 409 with the file as it is now when it changed since. A new file compares nothing
 */
/**
 * @typedef {object} FileTrash
 * @property {Array<FileInTrash>} items
 */
/** The file as FileItem gives it. Only `name` comes with `skipped` (the name was taken) or `imported` (what the app that owns the folder made of it, in words).
 * @typedef {object} FileUploaded
 * @property {string} name
 * @property {string} [path]
 * @property {("folder"|"file")} [type]
 * @property {number} [size]
 * @property {string} [modified]
 * @property {("own"|"managed"|"generated"|"protected")} [kind]
 * @property {boolean} [can_change]
 * @property {boolean} [skipped]
 * @property {string} [imported]
 */
/**
 * @typedef {object} FinanceOverview
 * @property {string} currency
 * @property {string} today
 * @property {Array<Account>} accounts
 * @property {Array<MoneyTag>} tags
 * @property {Array<MonthlyLimit>} limits
 * @property {Array<any>} scheduled
 */
/**
 * @typedef {object} HTTPValidationError
 * @property {Array<ValidationError>} [detail]
 */
/** `target` is the amount that keeps a day. Streaks count `streak_unit`s. `completion_rate` is 0 to 1 and `strength` 0 to 100, null before any day counted. An `is_avoid` habit logs relapses. `week` is the calendar week of `today`.
 * @typedef {object} Habit
 * @property {string} uid
 * @property {string} title
 * @property {boolean} is_quantity
 * @property {(number)} target a number, whole or not
 * @property {string} unit
 * @property {string} today
 * @property {(number)} today_value a number, whole or not
 * @property {boolean} done_today
 * @property {boolean} partial_today
 * @property {number} current_streak
 * @property {number} longest_streak
 * @property {string} streak_unit
 * @property {((number)|null)} completion_rate
 * @property {(number|null)} strength
 * @property {boolean} due_today
 * @property {number} period_done
 * @property {number} period_target
 * @property {boolean} is_period
 * @property {boolean} is_avoid
 * @property {boolean} relapsed_today
 * @property {boolean} paused_today
 * @property {(string|null)} paused_until
 * @property {string} recurrence_label
 * @property {(string|null)} icon
 * @property {(string|null)} color
 * @property {(string|null)} reminder_time
 * @property {Array<string>} tags
 * @property {Array<HabitWeekDay>} week
 */
/**
 * @typedef {object} HabitBody
 * @property {(string|null)} [title] a new habit needs one
 * @property {(string|null)} [description]
 * @property {(HabitRepeatBody|null)} [repeat]
 * @property {((number)|null)} [target]
 * @property {(string|null)} [unit]
 * @property {(boolean|null)} [avoid]
 * @property {(string|null)} [icon]
 * @property {(string|null)} [color]
 * @property {(string|null)} [reminder_time] HH:MM, empty for none
 * @property {(Array<string>|null)} [tags]
 * @property {(boolean|null)} [archived] only in a change
 */
/**
 * @typedef {object} HabitDay
 * @property {string} date
 * @property {(number)} value a number, whole or not
 * @property {string} note
 */
/**
 * @typedef {object} HabitDayBody
 * @property {((number)|null)} [value]
 * @property {(string|null)} [note]
 */
/** `days` is every logged day, oldest first.
 * @typedef {object} HabitDetail
 * @property {string} uid
 * @property {string} title
 * @property {boolean} is_quantity
 * @property {(number)} target a number, whole or not
 * @property {string} unit
 * @property {string} today
 * @property {(number)} today_value a number, whole or not
 * @property {boolean} done_today
 * @property {boolean} partial_today
 * @property {number} current_streak
 * @property {number} longest_streak
 * @property {string} streak_unit
 * @property {((number)|null)} completion_rate
 * @property {(number|null)} strength
 * @property {boolean} due_today
 * @property {number} period_done
 * @property {number} period_target
 * @property {boolean} is_period
 * @property {boolean} is_avoid
 * @property {boolean} relapsed_today
 * @property {boolean} paused_today
 * @property {(string|null)} paused_until
 * @property {string} recurrence_label
 * @property {(string|null)} icon
 * @property {(string|null)} color
 * @property {(string|null)} reminder_time
 * @property {Array<string>} tags
 * @property {Array<HabitWeekDay>} week
 * @property {Array<HabitDay>} days
 */
/**
 * @typedef {object} HabitList
 * @property {Array<Habit>} items
 */
/**
 * @typedef {object} HabitPauseBody
 * @property {string} end
 * @property {(string|null)} [start] today when left out
 */
/**
 * @typedef {object} HabitRepeatBody
 * @property {("day"|"days"|"week"|"month")} every
 * @property {(Array<("MO"|"TU"|"WE"|"TH"|"FR"|"SA"|"SU")>|null)} [days] with days
 * @property {(number|null)} [times] with week or month: how many times in one
 */
/** The habit as HabitDetail gives it; one that is archived answers with `uid` and `archived` alone.
 * @typedef {object} HabitSaved
 * @property {string} uid
 * @property {boolean} [archived]
 * @property {string} [title]
 * @property {boolean} [is_quantity]
 * @property {(number)} [target] a number, whole or not
 * @property {string} [unit]
 * @property {string} [today]
 * @property {(number)} [today_value] a number, whole or not
 * @property {boolean} [done_today]
 * @property {boolean} [partial_today]
 * @property {number} [current_streak]
 * @property {number} [longest_streak]
 * @property {string} [streak_unit]
 * @property {((number)|null)} [completion_rate]
 * @property {(number|null)} [strength]
 * @property {boolean} [due_today]
 * @property {number} [period_done]
 * @property {number} [period_target]
 * @property {boolean} [is_period]
 * @property {boolean} [is_avoid]
 * @property {boolean} [relapsed_today]
 * @property {boolean} [paused_today]
 * @property {(string|null)} [paused_until]
 * @property {string} [recurrence_label]
 * @property {(string|null)} [icon]
 * @property {(string|null)} [color]
 * @property {(string|null)} [reminder_time]
 * @property {Array<string>} [tags]
 * @property {Array<HabitWeekDay>} [week]
 * @property {Array<HabitDay>} [days]
 */
/** `off_day`: nothing is due, by the habit's schedule, a pause or a holiday.
 * @typedef {object} HabitWeekDay
 * @property {string} date
 * @property {(number)} value a number, whole or not
 * @property {boolean} done
 * @property {boolean} partial
 * @property {boolean} off_day
 * @property {boolean} future
 */
/**
 * @typedef {object} HighlightBody
 * @property {((number)|null)} [section]
 * @property {string} quote
 * @property {(string|null)} [note]
 * @property {(string|null)} [cfi]
 * @property {(string|null)} [color]
 * @property {(string|null)} [uid] made by the phone, so sending twice makes one
 */
/**
 * @typedef {object} HighlightChangeBody
 * @property {(string|null)} [note]
 * @property {(string|null)} [color]
 */
/** `cover` is the uid of a picture, empty for an album without any.
 * @typedef {object} ImageAlbum
 * @property {string} uid
 * @property {string} name
 * @property {number} count
 * @property {string} cover
 * @property {boolean} by_hand
 */
/**
 * @typedef {object} ImageAlbums
 * @property {Array<ImageAlbum>} albums
 */
/** `version` changes with the file.
 * @typedef {object} ImageItem
 * @property {string} uid
 * @property {string} title
 * @property {number} width
 * @property {number} height
 * @property {string} color
 * @property {string} version
 * @property {string} added_at
 * @property {Array<string>} tags
 */
/** `next` is the cursor of the page after this one, empty at the end.
 * @typedef {object} ImagePage
 * @property {Array<ImageItem>} items
 * @property {string} next
 */
/**
 * @typedef {object} ImageSlot
 * @property {("profile"|"contact"|"banner"|"cover"|"playlist")} kind
 * @property {string} target
 * @property {string} uid
 */
/**
 * @typedef {object} ImageSlotBody
 * @property {string} uid
 * @property {(Array<(number)>|null)} [box] left, top, right and bottom as fractions; the middle when left out
 */
/**
 * @typedef {object} LimitGone
 * @property {string} tag
 */
/**
 * @typedef {object} LinkBody
 * @property {(string|null)} [url] a new link needs one
 * @property {(string|null)} [title]
 * @property {(string|null)} [note]
 * @property {(Array<string>|string|null)} [keywords]
 */
/** `%s` in `url` takes the word.
 * @typedef {object} LookupSource
 * @property {string} name
 * @property {string} url
 */
/**
 * @typedef {object} LookupSources
 * @property {Array<LookupSource>} items
 */
/**
 * @typedef {object} LyricsBody
 * @property {(string|null)} [text] empty takes the words off
 */
/**
 * @typedef {object} MangaChapterBody
 * @property {string} token
 * @property {(Array<string>|null)} [folders]
 */
/**
 * @typedef {object} MangaFolderBody
 * @property {Array<MangaChapterBody>} chapters
 * @property {(string|null)} [details] token of its details.json
 * @property {(string|null)} [cover] token of its cover
 * @property {(string|null)} [into] uid of the manga to add the chapters to
 */
/**
 * @typedef {object} MediaAddBody
 * @property {(MediaFoundBody|null)} [chosen]
 * @property {(string|null)} [kind]
 * @property {(string|null)} [status]
 * @property {(string|null)} [token] the file sent to /media/incoming before
 * @property {(MangaFolderBody|null)} [folder]
 */
/** `file` comes with a film or an episode sent as a file; the counts with a manga folder.
 * @typedef {object} MediaAdded
 * @property {string} uid
 * @property {string} [file]
 * @property {number} [chapters]
 * @property {number} [added]
 * @property {number} [moved]
 * @property {number} [volumes]
 * @property {number} [placed]
 */
/** `change` is the uid to undo it with, "" when nothing was written.
 * @typedef {object} MediaApplied
 * @property {number} applied
 * @property {string} change
 */
/** `sure`: the names differ only in accents, case, dots or order, and the whole-library run merges them by itself.
 * @typedef {object} MediaAuthorGroup
 * @property {Array<MediaAuthorSpelling>} names
 * @property {boolean} [sure]
 */
/**
 * @typedef {object} MediaAuthorGroups
 * @property {Array<MediaAuthorGroup>} items
 */
/**
 * @typedef {object} MediaAuthorName
 * @property {string} family
 * @property {string} given
 */
/**
 * @typedef {object} MediaAuthorSpelling
 * @property {string} name
 * @property {number} entries
 */
/** `edition` comes with a gone one, `want` (the folder its details give) with a moved one; `uid` is "" for a new one.
 * @typedef {object} MediaCareFile
 * @property {("new"|"gone"|"moved")} kind
 * @property {string} uid
 * @property {string} book
 * @property {string} [edition]
 * @property {string} title
 * @property {Array<string>} authors
 * @property {string} path
 * @property {string} [want]
 */
/**
 * @typedef {object} MediaCareFileCounts
 * @property {number} new
 * @property {number} gone
 * @property {number} moved
 */
/**
 * @typedef {object} MediaCareFiles
 * @property {Array<MediaCareFile>} items
 */
/** The run in the background, or the last one; `message` says how it ended.
 * @typedef {object} MediaCareJob
 * @property {boolean} running
 * @property {string} name
 * @property {number} done
 * @property {number} total
 * @property {string} note
 * @property {string} message
 */
/** Review in one call: the figures, the proposals not skipped, the book files to look at and the run.
 * @typedef {object} MediaCareOverview
 * @property {number} total
 * @property {number} complete
 * @property {number} without_cover
 * @property {number} without_genres
 * @property {number} duplicates
 * @property {number} lookable
 * @property {MediaCareFileCounts} files
 * @property {Array<MediaCareProposal>} proposals
 * @property {number} skipped
 * @property {MediaCareJob} job
 */
/** One thing to say yes or no to. `kind` details: found details for one entry (`uid`, `fields`, `now`, `why` it is not sure); authors: spellings of one author (`names`, most used first); duplicate: entries that look doubled (`entries`). `key` skips it.
 * @typedef {object} MediaCareProposal
 * @property {string} key
 * @property {("details"|"authors"|"duplicate")} kind
 * @property {string} [uid]
 * @property {string} [title]
 * @property {string} [type]
 * @property {Array<string>} [authors]
 * @property {string} [year]
 * @property {string} [source]
 * @property {string} [match]
 * @property {string} [why]
 * @property {boolean} [cover]
 * @property {(MediaProposedFields|null)} [fields]
 * @property {(MediaCareProposalNow|null)} [now]
 * @property {Array<MediaAuthorSpelling>} [names]
 * @property {boolean} [sure]
 * @property {Array<MediaDuplicate>} [entries]
 */
/** What the entry has now, for each detail the proposal would fill.
 * @typedef {object} MediaCareProposalNow
 * @property {Array<string>} [authors]
 * @property {string} [year]
 * @property {string} [publisher]
 * @property {string} [isbn]
 * @property {string} [summary]
 * @property {Array<string>} [genres]
 * @property {string} [cover_url]
 */
/** A run of Library care. `undoes` is the uid of the change this one took back, or "".
 * @typedef {object} MediaChange
 * @property {string} uid
 * @property {string} at
 * @property {string} source
 * @property {string} tool
 * @property {string} summary
 * @property {(string|null)} undone_at
 * @property {string} undoes
 * @property {string} token_name
 */
/**
 * @typedef {object} MediaChanges
 * @property {Array<MediaChange>} items
 */
/** `rules` is null for a hand-picked one. `picture` is the address of its own picture, or "".
 * @typedef {object} MediaCollection
 * @property {string} uid
 * @property {string} name
 * @property {string} description
 * @property {string} icon
 * @property {(MediaCollectionRules|null)} rules
 * @property {Array<string>} entries
 * @property {string} picture
 * @property {string} [created_at]
 */
/**
 * @typedef {object} MediaCollectionAdded
 * @property {string} uid
 * @property {number} added
 */
/**
 * @typedef {object} MediaCollectionBody
 * @property {(string|null)} [name] a new collection needs one
 * @property {(string|null)} [description]
 * @property {(string|null)} [icon]
 * @property {(MediaRulesBody|null)} [rules] makes one that fills itself; {} makes it hand-picked again
 * @property {(Array<string>|null)} [entries] a hand-picked one's whole list, in order
 */
/** Only the rules that are set. `view`: books, comics or shows; `status`: a status key, or none for no status; `order`: added, title, year, rating or recent.
 * @typedef {object} MediaCollectionRules
 * @property {string} [view]
 * @property {string} [genre]
 * @property {string} [status]
 * @property {string} [author]
 * @property {number} [year_from]
 * @property {number} [year_to]
 * @property {string} [order]
 * @property {number} [limit]
 */
/**
 * @typedef {object} MediaCriterion
 * @property {string} name
 * @property {((number)|null)} value
 */
/**
 * @typedef {object} MediaDeleted
 * @property {string} uid
 * @property {number} binned
 */
/**
 * @typedef {object} MediaDetailsBody
 * @property {(string|null)} [title]
 * @property {(Array<(string|AuthorBody)>|null)} [authors]
 * @property {((string|number)|null)} [year]
 * @property {(string|null)} [series]
 * @property {(string|number|null)} [volume]
 * @property {(string|null)} [publisher]
 * @property {(string|null)} [isbn]
 * @property {(string|null)} [summary]
 * @property {(Array<string>|null)} [keywords]
 * @property {(Array<string>|null)} [genres]
 * @property {(string|null)} [started_on] YYYY-MM-DD, empty for none
 * @property {(string|null)} [finished_on] YYYY-MM-DD, empty for none
 */
/**
 * @typedef {object} MediaDismissed
 * @property {number} left
 */
/** `binned`: files of the others that went to the Explorer's Bin.
 * @typedef {object} MediaDoublesMerged
 * @property {string} kept
 * @property {number} merged
 * @property {number} binned
 */
/** What counts as a double besides the same title: the same kind, a shared author, the same volume.
 * @typedef {object} MediaDoublesRule
 * @property {boolean} [kind]
 * @property {boolean} [author]
 * @property {boolean} [volume]
 */
/**
 * @typedef {object} MediaDuplicate
 * @property {string} uid
 * @property {string} title
 * @property {string} type
 * @property {string} year
 * @property {Array<string>} authors
 * @property {string} status
 * @property {number} files
 */
/**
 * @typedef {object} MediaDuplicateGroup
 * @property {Array<MediaDuplicate>} entries
 */
/**
 * @typedef {object} MediaDuplicates
 * @property {Array<MediaDuplicateGroup>} items
 * @property {MediaDoublesRule} [rule]
 */
/** `reference` is HTML.
 * @typedef {object} MediaEntry
 * @property {string} uid
 * @property {string} summary
 * @property {string} publisher
 * @property {string} title
 * @property {Array<string>} authors
 * @property {string} year
 * @property {string} series
 * @property {string} volume
 * @property {string} isbn
 * @property {Array<string>} keywords
 * @property {Array<string>} genres
 * @property {string} url
 * @property {string} started_on
 * @property {string} finished_on
 * @property {MediaRating} rating
 * @property {Array<Video>} videos
 * @property {string} reference
 * @property {boolean} own_cover
 * @property {boolean} [own_details]
 * @property {string} [subtitle]
 * @property {string} [edition]
 * @property {string} [pages]
 * @property {string} [place]
 * @property {string} [container_title]
 * @property {string} [issue]
 * @property {string} [doi]
 * @property {string} [editors]
 * @property {string} [added]
 * @property {number} [editions]
 */
/**
 * @typedef {object} MediaFile
 * @property {string} edition
 * @property {string} format
 */
/** The first words of the entry's book and a title read from them; `read_from` is the file's format, or "ocr" for a scan's searchable copy; all empty without a readable file.
 * @typedef {object} MediaFirstWords
 * @property {string} words
 * @property {string} title
 * @property {Array<string>} authors
 * @property {string} read_from
 */
/**
 * @typedef {object} MediaForgotten
 * @property {number} forgotten
 */
/** A work a source knows. `total` counts its pages, chapters or episodes, 0 when unknown; `in_library` is the uid of the entry the library holds for it, or "".
 * @typedef {object} MediaFound
 * @property {string} provider
 * @property {string} id
 * @property {string} title
 * @property {string} subtitle
 * @property {Array<MediaAuthorName>} authors
 * @property {string} year
 * @property {string} publisher
 * @property {string} isbn
 * @property {string} doi
 * @property {string} container_title
 * @property {string} volume
 * @property {string} issue
 * @property {string} pages
 * @property {string} url
 * @property {number} total
 * @property {string} summary
 * @property {string} cover_url
 * @property {string} type
 * @property {Array<string>} [genres]
 * @property {string} in_library
 */
/** A search or browse result as the API gave it, or at least a title.
 * @typedef {object} MediaFoundBody
 * @property {(string|null)} [title]
 * @property {(string|null)} [type]
 * @property {(string|null)} [provider]
 * @property {(string|number|null)} [id]
 * @property {(Array<(string|AuthorBody)>|null)} [authors]
 * @property {((string|number)|null)} [year]
 * @property {(string|null)} [publisher]
 * @property {(string|null)} [isbn]
 * @property {(string|null)} [url]
 * @property {(string|null)} [summary]
 * @property {(Array<string>|null)} [genres]
 * @property {((string|number)|null)} [total]
 * @property {(string|null)} [cover_url]
 * @property {(string|null)} [subtitle]
 * @property {(string|null)} [doi]
 * @property {(string|null)} [container_title]
 * @property {(string|null)} [volume]
 * @property {(string|null)} [issue]
 * @property {(string|null)} [pages]
 * @property {(string|null)} [in_library]
 */
/** `failed`: the kinds whose source did not answer.
 * @typedef {object} MediaFoundByKind
 * @property {Array<MediaFoundSection>} sections
 * @property {Array<string>} failed
 */
/** `note` says why there is nothing, or is "".
 * @typedef {object} MediaFoundList
 * @property {Array<MediaFound>} items
 * @property {string} note
 */
/**
 * @typedef {object} MediaFoundSection
 * @property {string} key
 * @property {string} title
 * @property {Array<MediaFound>} items
 */
/** A file kept aside until Add. All but `token` and `name` is what it says about itself, left out for one file of a manga folder; `kind` is book, manga, film or tv; `season` and `episode` come with a video only.
 * @typedef {object} MediaIncoming
 * @property {string} token
 * @property {string} name
 * @property {string} [title]
 * @property {Array<string>} [authors]
 * @property {string} [year]
 * @property {string} [kind]
 * @property {number} [season]
 * @property {number} [episode]
 */
/**
 * @typedef {object} MediaIncomingDropped
 * @property {string} token
 */
/**
 * @typedef {object} MediaLacking
 * @property {string} uid
 * @property {string} title
 * @property {string} type
 * @property {Array<string>} authors
 * @property {string} year
 * @property {Array<string>} genres
 * @property {Array<("Author"|"Year"|"Cover"|"Genres")>} lacks
 * @property {boolean} [own]
 */
/**
 * @typedef {object} MediaLibrary
 * @property {Array<MediaLibraryEntry>} items
 * @property {MediaWords} words
 * @property {MediaScale} scale
 * @property {Array<string>} genres
 * @property {Array<MediaCollection>} collections
 */
/** `score` is 0 to 100 whatever the scale. `screen` is null without videos on the server. `read_fraction` is 0 to 1.
 * @typedef {object} MediaLibraryEntry
 * @property {string} uid
 * @property {string} type
 * @property {string} kind_name
 * @property {string} verb
 * @property {string} unit
 * @property {string} title
 * @property {Array<string>} authors
 * @property {string} year
 * @property {string} series
 * @property {string} volume
 * @property {Array<string>} tags
 * @property {Array<string>} genres
 * @property {string} status
 * @property {((number)|null)} score
 * @property {string} cover
 * @property {string} added_at
 * @property {string} updated_at
 * @property {string} started_on
 * @property {string} finished_on
 * @property {Array<MediaFile>} files
 * @property {((number)|null)} read_fraction
 * @property {(string|null)} read_at
 * @property {boolean} readable
 * @property {(MediaScreen|null)} screen
 */
/**
 * @typedef {object} MediaLookedUp
 * @property {number} found
 * @property {number} looked
 * @property {number} failed
 */
/**
 * @typedef {object} MediaMarkBody
 * @property {(string|null)} [status]
 * @property {((string|number)|null)} [rating] in the library's own scale
 * @property {(Record<string, ((string|number)|null)>|null)} [criteria]
 */
/**
 * @typedef {object} MediaMarked
 * @property {string} uid
 * @property {MediaRating} rating
 */
/**
 * @typedef {object} MediaMerged
 * @property {number} changed
 * @property {string} change
 */
/**
 * @typedef {object} MediaMissing
 * @property {Array<MediaLacking>} items
 */
/**
 * @typedef {object} MediaNewBody
 * @property {(string|null)} [title]
 * @property {(string|null)} [type]
 * @property {(string|null)} [provider]
 * @property {(string|number|null)} [id]
 * @property {(Array<(string|AuthorBody)>|null)} [authors]
 * @property {((string|number)|null)} [year]
 * @property {(string|null)} [publisher]
 * @property {(string|null)} [isbn]
 * @property {(string|null)} [url]
 * @property {(string|null)} [summary]
 * @property {(Array<string>|null)} [genres]
 * @property {((string|number)|null)} [total]
 * @property {(string|null)} [cover_url]
 * @property {(string|null)} [subtitle]
 * @property {(string|null)} [doi]
 * @property {(string|null)} [container_title]
 * @property {(string|null)} [volume]
 * @property {(string|null)} [issue]
 * @property {(string|null)} [pages]
 * @property {(string|null)} [in_library]
 * @property {(string|null)} [status]
 * @property {((number)|null)} [stars] 1 to 5
 * @property {((string|number)|null)} [rating] in the library's own scale, instead of stars
 */
/**
 * @typedef {object} MediaNextVideo
 * @property {number} id
 * @property {string} uid
 * @property {number} season
 * @property {number} episode
 * @property {(number)} position a number, whole or not
 * @property {(number)} duration a number, whole or not
 */
/**
 * @typedef {object} MediaOwnDetails
 * @property {number} own
 */
/**
 * @typedef {object} MediaPositionBody
 * @property {(string|null)} [at] when it was read, now when left out; an older place than the stored one is not kept
 * @property {((number)|null)} [fraction]
 * @property {(string|null)} [cfi]
 */
/** `source` is where the details come from, `match` the title found there.
 * @typedef {object} MediaProposal
 * @property {string} uid
 * @property {string} title
 * @property {string} source
 * @property {string} match
 * @property {string} [why]
 * @property {MediaProposedFields} fields
 */
/** Only the details that would be filled.
 * @typedef {object} MediaProposedFields
 * @property {Array<string>} [authors]
 * @property {string} [year]
 * @property {string} [publisher]
 * @property {string} [isbn]
 * @property {string} [summary]
 * @property {Array<string>} [genres]
 * @property {string} [cover_url]
 */
/** `rating` is the one set by hand, `overall` what the criteria add up to (or the one set by hand).
 * @typedef {object} MediaRating
 * @property {MediaScale} scale
 * @property {((number)|null)} rating
 * @property {((number)|null)} overall
 * @property {Array<MediaCriterion>} criteria
 */
/**
 * @typedef {object} MediaReview
 * @property {Array<MediaProposal>} items
 */
/**
 * @typedef {object} MediaRulesBody
 * @property {(string|null)} [view]
 * @property {(string|null)} [genre]
 * @property {(string|null)} [status]
 * @property {(string|null)} [author]
 * @property {((string|number)|null)} [year_from]
 * @property {((string|number)|null)} [year_to]
 * @property {(string|null)} [order]
 * @property {((string|number)|null)} [limit]
 */
/** How ratings are shown: from `step` to `top`.
 * @typedef {object} MediaScale
 * @property {string} key
 * @property {string} label
 * @property {number} top
 * @property {(number)} step a number, whole or not
 */
/**
 * @typedef {object} MediaScaleChoice
 * @property {string} key
 * @property {string} label
 */
/** An entry's videos on the server; `next` is the first not watched, null when all are.
 * @typedef {object} MediaScreen
 * @property {number} count
 * @property {number} watched
 * @property {string} played_at
 * @property {(MediaNextVideo|null)} next
 */
/**
 * @typedef {object} MediaSettings
 * @property {Array<string>} genres
 * @property {Array<string>} built_in
 * @property {string} scale
 * @property {Array<MediaScaleChoice>} scales
 * @property {Array<MediaSource>} sources
 */
/**
 * @typedef {object} MediaSettingsBody
 * @property {(Array<string>|null)} [genres] null goes back to the built-in list
 * @property {(string|null)} [scale]
 * @property {(MediaSourceBody|null)} [source]
 */
/**
 * @typedef {object} MediaSkipped
 * @property {number} skipped
 */
/**
 * @typedef {object} MediaSource
 * @property {string} key
 * @property {string} name
 * @property {string} used_for
 * @property {boolean} on
 * @property {boolean} needs_key
 */
/**
 * @typedef {object} MediaSourceBody
 * @property {string} key
 * @property {boolean} on
 */
/**
 * @typedef {object} MediaStarted
 * @property {boolean} started
 */
/**
 * @typedef {object} MediaStarter
 * @property {Array<MediaStarterSection>} sections
 * @property {string} note
 */
/** `list` is the name of the source's list, such as Trending now.
 * @typedef {object} MediaStarterSection
 * @property {string} key
 * @property {string} title
 * @property {Array<MediaFound>} items
 * @property {string} list
 */
/** `change` is the uid to undo it with, "" when nothing moved.
 * @typedef {object} MediaTidied
 * @property {number} moved
 * @property {string} change
 */
/**
 * @typedef {object} MediaTimeBody
 * @property {((number)|null)} [seconds]
 * @property {(string|null)} [day]
 */
/**
 * @typedef {object} MediaTrackingBody
 * @property {(string|null)} [status]
 * @property {((string|number)|null)} [rating] in the library's own scale
 * @property {(Record<string, ((string|number)|null)>|null)} [criteria]
 * @property {(number|null)} [progress]
 * @property {(number|null)} [progress_total]
 * @property {(number|null)} [season]
 * @property {(string|null)} [started_on]
 * @property {(string|null)} [finished_on]
 */
/**
 * @typedef {object} MediaUndone
 * @property {string} change
 */
/** What each status is called, by status key ("" is no status), for what is read, watched, played or listened to.
 * @typedef {object} MediaWords
 * @property {Record<string, string>} read
 * @property {Record<string, string>} watch
 * @property {Record<string, string>} play
 * @property {Record<string, string>} listen
 */
/**
 * @typedef {object} MediaYear
 * @property {number} seconds
 * @property {number} finished
 */
/**
 * @typedef {object} MergeAuthorsBody
 * @property {(Array<string>|null)} [names]
 * @property {string} into
 */
/**
 * @typedef {object} MergeDoublesBody
 * @property {string} keep
 * @property {(Array<string>|null)} [others]
 */
/**
 * @typedef {object} MoneyAccountBody
 * @property {string} uid
 * @property {string} name
 * @property {string} type cash, bank, savings or credit_card
 * @property {(string|null)} [currency]
 * @property {(string|null)} [abbreviation]
 * @property {(number|null)} [opening_balance]
 * @property {(string|null)} [opening_date]
 */
/**
 * @typedef {object} MoneyBody
 * @property {string} date
 * @property {string} type expense, income, transfer or adjustment
 * @property {number} amount in minor units; only an adjustment may be below zero
 * @property {string} account_uid
 * @property {(string|null)} [uid] made by the phone, so sending twice makes one; not needed in a change
 * @property {(string|null)} [to_account_uid] with a transfer
 * @property {(number|null)} [to_amount] what arrives, for a transfer between currencies
 * @property {(string|null)} [description]
 * @property {(Array<string>|null)} [tags]
 */
/**
 * @typedef {object} MoneyLimitBody
 * @property {string} tag
 * @property {number} amount
 * @property {(string|null)} [currency]
 */
/**
 * @typedef {object} MoneyTag
 * @property {string} name
 * @property {(string|null)} color
 */
/** What a tag may cost in a month, in one currency.
 * @typedef {object} MonthlyLimit
 * @property {string} tag
 * @property {string} currency
 * @property {number} amount
 */
/**
 * @typedef {object} MusicAdded
 * @property {number} added
 */
/** `id` is null when the file was put in its place but is not in the index yet.
 * @typedef {object} MusicAddedSong
 * @property {(number|null)} id
 * @property {(string|null)} uid
 * @property {string} path
 */
/** `state` is what the last look-up left: several releases fit (choice), nothing did (none), or it keeps its own details (own).
 * @typedef {object} MusicAlbum
 * @property {string} artist
 * @property {string} album
 * @property {Array<number>} ids
 * @property {Array<string>} uids
 * @property {boolean} matched
 * @property {boolean} cover
 * @property {(""|"own"|"choice"|"none")} state
 */
/**
 * @typedef {object} MusicAlbumOrigin
 * @property {string} artist
 * @property {string} album
 * @property {Array<number>} ids
 * @property {Array<string>} uids
 */
/**
 * @typedef {object} MusicAlbums
 * @property {Array<MusicAlbum>} albums
 */
/**
 * @typedef {object} MusicArtistNamesBody
 * @property {Array<string>} from
 * @property {(string|null)} [to] empty takes the name off
 * @property {string} kind
 */
/**
 * @typedef {object} MusicArtistOrigin
 * @property {string} name
 * @property {number} songs
 */
/**
 * @typedef {object} MusicArtistSuggestion
 * @property {("spelling"|"guests"|"alike")} kind
 * @property {Array<string>} from
 * @property {string} to
 * @property {Array<number>} ids
 * @property {Array<string>} uids
 */
/**
 * @typedef {object} MusicCareArtists
 * @property {Array<MusicArtistSuggestion>} suggestions
 * @property {Array<MusicMerge>} merges
 */
/**
 * @typedef {object} MusicCareGenres
 * @property {Array<MusicGenreCount>} genres
 * @property {number} without
 * @property {Array<MusicGenreSuggestion>} suggestions
 * @property {Array<string>} allowed
 */
/**
 * @typedef {object} MusicCareLyrics
 * @property {Array<MusicWordsOf>} songs
 * @property {MusicWordsCounts} counts
 * @property {boolean} online
 */
/** One action, over `files` files. `undo` when some of it can still be put back.
 * @typedef {object} MusicChange
 * @property {string} batch
 * @property {string} at
 * @property {("tags"|"lyrics"|"move"|"trash")} kind
 * @property {string} summary
 * @property {number} files
 * @property {boolean} undo
 */
/** How many songs (or albums) were changed.
 * @typedef {object} MusicChanged
 * @property {number} changed
 */
/** `bin` is the size of the removed files, in bytes.
 * @typedef {object} MusicChanges
 * @property {Array<MusicChange>} changes
 * @property {number} bin
 */
/** Made from listening, never empty. `since` is the first day it counts, empty when nothing was played.
 * @typedef {object} MusicCollection
 * @property {string} key
 * @property {string} name
 * @property {string} since
 * @property {Array<string>} tracks
 */
/** One of several copies of a song. `size` is in bytes, 0 when the file is gone; `format` is the ending in capitals.
 * @typedef {object} MusicCopy
 * @property {number} id
 * @property {string} uid
 * @property {string} path
 * @property {string} title
 * @property {string} artist
 * @property {string} album
 * @property {number} duration
 * @property {number} size
 * @property {string} format
 * @property {number} plays
 * @property {boolean} favourite
 */
/** In each group the copy to keep comes first.
 * @typedef {object} MusicDuplicates
 * @property {Array<Array<MusicCopy>>} groups
 */
/**
 * @typedef {object} MusicFavouriteBody
 * @property {string} path
 * @property {(boolean|null)} [on]
 */
/**
 * @typedef {object} MusicFoundLyrics
 * @property {string} title
 * @property {string} artist
 * @property {string} album
 * @property {(number)} duration a number, whole or not
 * @property {string} synced
 * @property {string} plain
 */
/**
 * @typedef {object} MusicFoundRelease
 * @property {string} id
 * @property {string} title
 * @property {string} artist
 * @property {string} date
 * @property {string} country
 * @property {number} tracks
 * @property {number} score
 * @property {string} group
 */
/**
 * @typedef {object} MusicFoundReleases
 * @property {Array<MusicFoundRelease>} releases
 * @property {string} asked
 * @property {string} instead
 */
/** A song on one release as MusicBrainz has it. The ids (release, recording, group, albumartist_id) are MusicBrainz's.
 * @typedef {object} MusicFoundSong
 * @property {string} title
 * @property {string} artist
 * @property {Array<string>} artists
 * @property {string} albumartist
 * @property {string} album
 * @property {string} tracknumber
 * @property {string} discnumber
 * @property {string} date
 * @property {string} country
 * @property {string} release
 * @property {string} recording
 * @property {string} group
 * @property {string} albumartist_id
 */
/** `asked` is what was looked for; `instead` the words without marks that were asked after it found nothing, or empty.
 * @typedef {object} MusicFoundSongs
 * @property {Array<MusicFoundSong>} songs
 * @property {string} asked
 * @property {string} instead
 */
/** Bytes.
 * @typedef {object} MusicFreed
 * @property {number} freed
 */
/**
 * @typedef {object} MusicGain
 * @property {(number|null)} gain
 */
/**
 * @typedef {object} MusicGenreCount
 * @property {string} name
 * @property {number} songs
 */
/**
 * @typedef {object} MusicGenreList
 * @property {Array<string>} genres
 * @property {Array<string>} built_in
 */
/**
 * @typedef {object} MusicGenreNames
 * @property {Array<string>} genres
 */
/**
 * @typedef {object} MusicGenreSuggestion
 * @property {Array<string>} from
 * @property {string} to
 * @property {number} songs
 */
/**
 * @typedef {object} MusicGenresBody
 * @property {(Array<string>|null)} genres null goes back to the built-in list
 */
/** `missing` names at most 50 of the `missing_count` songs that were not found.
 * @typedef {object} MusicImported
 * @property {string} uid
 * @property {string} name
 * @property {number} found
 * @property {Array<string>} missing
 * @property {number} missing_count
 */
/** A sent song that waits under `token` until it is added. `same` is a song already in the music that looks like it.
 * @typedef {object} MusicIncoming
 * @property {string} token
 * @property {string} name
 * @property {MusicIncomingTags} tags
 * @property {Array<string>} artists
 * @property {boolean} cover
 * @property {number} duration
 * @property {boolean} taggable
 * @property {(MusicSameSong|null)} same
 * @property {Array<string>} genres
 */
/** As MusicTags, but a file that holds no details (WAV) gives only the title, made from its name.
 * @typedef {object} MusicIncomingTags
 * @property {string} title
 * @property {string} [artist]
 * @property {string} [albumartist]
 * @property {string} [album]
 * @property {string} [tracknumber]
 * @property {string} [discnumber]
 * @property {string} [date]
 * @property {string} [genre]
 * @property {string} [releasecountry]
 * @property {string} [language]
 */
/** The long work in the background, or the last one done; `message` says how it ended.
 * @typedef {object} MusicJob
 * @property {boolean} running
 * @property {string} name
 * @property {number} done
 * @property {number} total
 * @property {string} note
 * @property {string} message
 * @property {MusicProgress} edit
 */
/**
 * @typedef {object} MusicKept
 * @property {boolean} kept
 */
/**
 * @typedef {object} MusicLetters
 * @property {boolean} on
 */
/** `reading` while files are still being read again; `letters` when other scripts show in Latin letters.
 * @typedef {object} MusicLibrary
 * @property {Array<MusicTrack>} tracks
 * @property {Array<MusicPlaylist>} playlists
 * @property {Array<MusicCollection>} collections
 * @property {boolean} reading
 * @property {Record<string, number>} artist_pictures
 * @property {boolean} letters
 */
/** `bare` when the artist or the album is missing; `state` as in MusicAlbum.
 * @typedef {object} MusicLooseSong
 * @property {number} id
 * @property {string} uid
 * @property {string} title
 * @property {string} artist
 * @property {string} album
 * @property {string} path
 * @property {boolean} bare
 * @property {(""|"own"|"choice"|"none")} state
 */
/** `listens` when the server can recognise a song by its sound.
 * @typedef {object} MusicLooseSongs
 * @property {Array<MusicLooseSong>} songs
 * @property {boolean} listens
 */
/** `source` is "file", "tags", "LRCLIB" or empty. `original` is there when `synced` and `plain` are in Latin letters instead of the song's own; `latin` when both were asked for.
 * @typedef {object} MusicLyrics
 * @property {string} synced
 * @property {string} plain
 * @property {string} source
 * @property {boolean} online
 * @property {MusicWords} [original]
 * @property {MusicWords} [latin]
 */
/**
 * @typedef {object} MusicLyricsResults
 * @property {Array<MusicFoundLyrics>} results
 * @property {string} asked
 * @property {string} instead
 */
/**
 * @typedef {object} MusicMerge
 * @property {Array<string>} from
 * @property {string} to
 * @property {string} batch
 * @property {string} at
 */
/** `clash` when another file has or takes that name, so this one is left where it is.
 * @typedef {object} MusicMove
 * @property {number} id
 * @property {string} uid
 * @property {string} from
 * @property {string} to
 * @property {boolean} clash
 */
/**
 * @typedef {object} MusicMovePlan
 * @property {string} folder
 * @property {string} file
 * @property {Array<MusicMove>} moves
 */
/**
 * @typedef {object} MusicMoved
 * @property {number} moved
 */
/** A song's names in one writing. Only the names that have a reading in Latin letters are there.
 * @typedef {object} MusicNames
 * @property {string} [title]
 * @property {string} [album]
 * @property {string} [artist]
 * @property {string} [albumartist]
 * @property {Array<string>} [artists]
 * @property {Array<string>} [album_artists]
 */
/**
 * @typedef {object} MusicNamesBody
 * @property {Array<string>} from
 * @property {(string|null)} [to] empty takes the name off
 */
/**
 * @typedef {object} MusicOnline
 * @property {boolean} online
 */
/**
 * @typedef {object} MusicOrigins
 * @property {Array<MusicArtistOrigin>} artists
 * @property {Array<MusicAlbumOrigin>} albums
 */
/**
 * @typedef {object} MusicOwnNames
 * @property {string} title
 * @property {string} artist
 * @property {string} album
 */
/** A file's title beside the track it would become, empty when it keeps its own details.
 * @typedef {object} MusicPair
 * @property {string} file
 * @property {string} track
 */
/**
 * @typedef {object} MusicPairs
 * @property {number} tracks
 * @property {number} files
 * @property {number} by_title
 * @property {number} kept
 * @property {Array<MusicPair>} pairs
 */
/**
 * @typedef {object} MusicPath
 * @property {string} path
 */
/**
 * @typedef {object} MusicPlayBody
 * @property {string} uid made by the device, so sending twice counts once
 * @property {string} path
 * @property {(string|null)} [at] when it was played, now when left out
 * @property {(string|null)} [day]
 * @property {((number)|null)} [seconds]
 */
/** `tracks` are paths, also of songs that are gone; `rules` is null for a playlist made by hand. `picture` changes with the picture and is empty without one.
 * @typedef {object} MusicPlaylist
 * @property {string} uid
 * @property {string} name
 * @property {string} description
 * @property {(MusicRules|null)} rules
 * @property {string} picture
 * @property {string} updated_at
 * @property {Array<string>} tracks
 */
/**
 * @typedef {object} MusicPlaylists
 * @property {Array<MusicPlaylist>} items
 * @property {Array<MusicCollection>} collections
 */
/**
 * @typedef {object} MusicPlaysBody
 * @property {Array<MusicPlayBody>} plays at most 1000
 */
/** A change to the files that a request waits for.
 * @typedef {object} MusicProgress
 * @property {boolean} running
 * @property {string} name
 * @property {number} done
 * @property {number} total
 */
/**
 * @typedef {object} MusicRelease
 * @property {string} id
 * @property {string} title
 * @property {string} artist
 * @property {string} artist_id
 * @property {string} date
 * @property {string} country
 * @property {string} group
 * @property {Array<MusicReleaseTrack>} tracks
 * @property {number} discs
 */
/**
 * @typedef {object} MusicReleaseTrack
 * @property {number} disc
 * @property {number} number
 * @property {string} title
 * @property {string} artist
 * @property {string} recording
 * @property {string} id
 */
/**
 * @typedef {object} MusicRemoved
 * @property {number} removed
 */
/** What a playlist by rules picks; a rule left out does not count.
 * @typedef {object} MusicRules
 * @property {string} [artist]
 * @property {string} [genre]
 * @property {number} [year_from]
 * @property {number} [year_to]
 * @property {boolean} [favourite]
 * @property {number} [min_plays]
 * @property {number} [added_days]
 * @property {("recently_added"|"most_played"|"title"|"year"|"random")} [order]
 * @property {number} [limit]
 */
/**
 * @typedef {object} MusicRulesBody
 * @property {(string|null)} [artist]
 * @property {(string|null)} [genre]
 * @property {((string|number)|null)} [year_from]
 * @property {((string|number)|null)} [year_to]
 * @property {(boolean|null)} [favourite]
 * @property {((string|number)|null)} [min_plays]
 * @property {((string|number)|null)} [added_days]
 * @property {(string|null)} [order] recently_added, most_played, title, year or random
 * @property {((string|number)|null)} [limit]
 */
/**
 * @typedef {object} MusicSameSong
 * @property {number} id
 * @property {string} uid
 * @property {string} title
 * @property {string} artist
 */
/**
 * @typedef {object} MusicScan
 * @property {number} added
 * @property {number} changed
 * @property {number} moved
 * @property {number} removed
 * @property {number} unreadable
 */
/**
 * @typedef {object} MusicSong
 * @property {string} path
 * @property {MusicTags} tags
 * @property {boolean} cover
 * @property {Array<string>} artists
 * @property {Array<string>} genres
 */
/**
 * @typedef {object} MusicStats
 * @property {string} from
 * @property {string} to
 * @property {number} plays
 * @property {number} seconds
 * @property {number} days
 * @property {Array<MusicTopSong>} songs
 * @property {Array<MusicTopArtist>} artists
 * @property {Array<MusicTopAlbum>} albums
 */
/**
 * @typedef {object} MusicSwitchBody
 * @property {boolean} on
 */
/** The details a song's file holds, as text.
 * @typedef {object} MusicTags
 * @property {string} title
 * @property {string} artist
 * @property {string} albumartist
 * @property {string} album
 * @property {string} tracknumber
 * @property {string} discnumber
 * @property {string} date
 * @property {string} genre
 * @property {string} releasecountry
 * @property {string} language
 */
/**
 * @typedef {object} MusicTopAlbum
 * @property {string} album
 * @property {string} artist
 * @property {number} plays
 * @property {number} seconds
 */
/**
 * @typedef {object} MusicTopArtist
 * @property {string} artist
 * @property {number} plays
 * @property {number} seconds
 */
/**
 * @typedef {object} MusicTopSong
 * @property {string} path
 * @property {string} title
 * @property {string} artist
 * @property {number} plays
 * @property {number} seconds
 */
/** `path` is told from the music folder. `duration` is in seconds, `version` is the file's time (it changes with the file). `latin` (library) holds the readings in Latin letters; `original` (tracks) the names the readings took the place of.
 * @typedef {object} MusicTrack
 * @property {number} id
 * @property {string} uid
 * @property {string} path
 * @property {string} title
 * @property {string} artist
 * @property {string} albumartist
 * @property {string} album
 * @property {number} track
 * @property {number} disc
 * @property {string} date
 * @property {string} genre
 * @property {number} duration
 * @property {string} added_at
 * @property {boolean} has_cover
 * @property {number} version
 * @property {number} plays
 * @property {string} last_played
 * @property {boolean} favourite
 * @property {Array<string>} artists
 * @property {Array<string>} album_artists
 * @property {string} country
 * @property {string} language
 * @property {boolean} matched
 * @property {(number|null)} [gain]
 * @property {MusicNames} [latin]
 * @property {MusicNames} [original]
 */
/**
 * @typedef {object} MusicTrackId
 * @property {number} id
 * @property {string} uid
 */
/** `moved` tells old paths' present ones; `artist_pictures` the artists with a picture of their own and the picture's time. Asked with `since=<cursor>` (feature changes.since), `items` holds only the songs new or changed since, `removed` the paths of those gone, and `partial` is true; a cursor that cannot be served gets every song with `partial` false.
 * @typedef {object} MusicTracks
 * @property {Array<MusicTrack>} items
 * @property {boolean} scannable
 * @property {Record<string, string>} moved
 * @property {Record<string, number>} artist_pictures
 * @property {string} [cursor]
 * @property {boolean} [partial]
 * @property {Array<string>} [removed]
 */
/**
 * @typedef {object} MusicUndone
 * @property {number} undone
 * @property {number} failed
 */
/** A song's words: with times (LRC lines or a TTML document) or plain, empty when it has none of that kind.
 * @typedef {object} MusicWords
 * @property {string} synced
 * @property {string} plain
 */
/**
 * @typedef {object} MusicWordsCounts
 * @property {number} synced
 * @property {number} plain
 * @property {number} none
 */
/**
 * @typedef {object} MusicWordsOf
 * @property {number} id
 * @property {string} uid
 * @property {string} title
 * @property {string} artist
 * @property {string} album
 * @property {("synced"|"plain"|"none")} state
 */
/** `change` names the match to put back; `was` is what the song said before it.
 * @typedef {object} MusicWrongMatch
 * @property {number} change
 * @property {number} id
 * @property {string} uid
 * @property {string} title
 * @property {string} artist
 * @property {string} album
 * @property {MusicOwnNames} was
 */
/**
 * @typedef {object} MusicWrongMatches
 * @property {Array<MusicWrongMatch>} songs
 */
/**
 * @typedef {object} NewFeedBody
 * @property {(string|null)} [title]
 * @property {(string|null)} [keyword]
 * @property {(("high"|"medium"|"low")|null)} [importance]
 * @property {(number|null)} [keep_limit] 10 to 5000 articles
 * @property {string} url a feed, or a page that has one
 */
/**
 * @typedef {object} NextClass
 * @property {string} title
 * @property {string} discipline
 * @property {string} kind
 * @property {string} start
 * @property {string} end
 * @property {string} room
 * @property {string} event_uid
 */
/**
 * @typedef {object} NextDue
 * @property {string} title
 * @property {string} discipline
 * @property {("exam"|"deadline"|"homework")} kind
 * @property {string} date
 * @property {string} start
 * @property {string} end
 * @property {string} room
 * @property {string} event_uid
 * @property {string} task_uid
 */
/** `blocks` comes with include_blocks only.
 * @typedef {object} Note
 * @property {string} uid
 * @property {string} title
 * @property {string} note_type
 * @property {Array<string>} tags
 * @property {(string|null)} space
 * @property {boolean} pinned
 * @property {string} journal_week
 * @property {(string|null)} created_at
 * @property {(string|null)} updated_at
 * @property {string} revision
 * @property {string} url
 * @property {Record<string, string>} properties
 * @property {string} markdown
 * @property {Array<NoteLink>} links_to
 * @property {Array<NoteLink>} linked_from
 * @property {Array<NoteSource>} citations
 * @property {Array<NoteEntryLink>} entries
 * @property {Array<NoteBlock>} [blocks]
 */
/** A block of the editor; what `data` holds depends on `type`. `id` is the block's id where it has one: blocks read from a note's Markdown have none, so a phone keeps the ids it gave them (NoteBlockBody takes them back).
 * @typedef {object} NoteBlock
 * @property {string} type
 * @property {Record<string, any>} data
 * @property {string} [id]
 */
/** A block as older phone apps keep it.
 * @typedef {object} NoteBlockBody
 * @property {string} type
 * @property {(Record<string, any>|null)} [data]
 * @property {(string|null)} [id]
 */
/**
 * @typedef {object} NoteBody
 * @property {(string|null)} [title]
 * @property {(string|null)} [markdown] the whole note; not together with blocks
 * @property {(Array<NoteBlockBody>|null)} [blocks]
 * @property {(string|null)} [base] the updated_at the phone's copy was made from
 * @property {(string|null)} [note_type]
 * @property {(Array<string>|null)} [tags]
 * @property {(boolean|null)} [pinned]
 * @property {(Record<string, (string|number|boolean|null)>|null)} [properties]
 * @property {(string|null)} [journal_week]
 */
/**
 * @typedef {object} NoteEditBody
 * @property {Array<NoteOpBody>} ops
 * @property {(string|null)} [summary]
 * @property {(string|null)} [revision] the note's updated_at as it was read, when If-Match does not say it
 */
/** `blocks` is how many the note has now.
 * @typedef {object} NoteEdited
 * @property {string} uid
 * @property {string} revision
 * @property {string} version
 * @property {number} blocks
 */
/**
 * @typedef {object} NoteEntryLink
 * @property {string} uid
 * @property {string} kind
 * @property {string} name
 */
/**
 * @typedef {object} NoteLink
 * @property {string} uid
 * @property {string} title
 */
/**
 * @typedef {object} NoteMade
 * @property {string} uid
 * @property {string} url
 */
/**
 * @typedef {object} NoteOpBody
 * @property {("replace"|"delete"|"insert_before"|"insert_after"|"append"|"replace_section"|"delete_section")} op
 * @property {(string|null)} [find] text of the note, found once unless `all`
 * @property {(string|null)} [with] what `replace` puts there
 * @property {(string|null)} [markdown]
 * @property {(string|null)} [heading]
 * @property {(boolean|null)} [all]
 */
/** `next` is the cursor of the page after this one, "" at the end.
 * @typedef {object} NotePage
 * @property {Array<NoteSummary>} items
 * @property {string} next
 */
/** `version` is the uid under which the note as it was before is kept.
 * @typedef {object} NoteRestored
 * @property {string} uid
 * @property {string} revision
 * @property {string} version
 */
/** `display` is the source on one line, as the lists show it.
 * @typedef {object} NoteSource
 * @property {string} uid
 * @property {string} display
 */
/**
 * @typedef {object} NoteSourcesBody
 * @property {Array<string>} sources
 */
/** `revision` is what an edit names; `journal_week` is "" for a note that is no journal entry.
 * @typedef {object} NoteSummary
 * @property {string} uid
 * @property {string} title
 * @property {string} note_type
 * @property {Array<string>} tags
 * @property {(string|null)} space
 * @property {boolean} pinned
 * @property {string} journal_week
 * @property {(string|null)} created_at
 * @property {(string|null)} updated_at
 * @property {string} revision
 * @property {string} url
 */
/** The note before a change. `source`: web, api or mcp.
 * @typedef {object} NoteVersion
 * @property {string} uid
 * @property {string} title
 * @property {string} revision
 * @property {string} source
 * @property {string} summary
 * @property {string} created_at
 */
/**
 * @typedef {object} NoteVersionText
 * @property {string} uid
 * @property {string} title
 * @property {string} revision
 * @property {string} source
 * @property {string} summary
 * @property {string} created_at
 * @property {string} note_uid
 * @property {string} markdown
 */
/**
 * @typedef {object} NoteVersions
 * @property {Array<NoteVersion>} items
 */
/**
 * @typedef {object} NotebookBodies
 * @property {Array<NotebookBody>} notes
 */
/** `sources` are the uids of the sources attached to the note.
 * @typedef {object} NotebookBody
 * @property {string} uid
 * @property {string} revision
 * @property {Array<NoteBlock>} blocks
 * @property {string} markdown
 * @property {Record<string, string>} properties
 * @property {Array<string>} sources
 */
/**
 * @typedef {object} NotebookEntry
 * @property {string} uid
 * @property {string} name
 * @property {string} kind
 * @property {string} subject
 * @property {Array<string>} aliases
 * @property {string} definition
 * @property {Array<EntrySection>} sections
 * @property {string} updated_at
 */
/** `url` is what a note refers to the picture by.
 * @typedef {object} NotebookImage
 * @property {string} id
 * @property {string} url
 */
/** `tag_colors` goes by the tag's name; `journal_template` is a template's uid or "".
 * @typedef {object} NotebookIndex
 * @property {Array<NotebookNote>} notes
 * @property {Array<NotebookSpace>} spaces
 * @property {Record<string, string>} tag_colors
 * @property {Array<string>} note_types
 * @property {string} journal_template
 * @property {string} citation_style
 */
/** `types` goes from a source type's key to its name.
 * @typedef {object} NotebookLibrary
 * @property {string} style
 * @property {Array<NotebookSource>} sources
 * @property {Record<string, string>} types
 * @property {Array<NotebookEntry>} entries
 * @property {Array<string>} entry_kinds
 * @property {Array<string>} entry_subjects
 */
/** Every map goes from a uid: to a note's title and type, an entry's, a contact's or a task's name, an event's [title, date], and a source's (or source@edition's) citation handle.
 * @typedef {object} NotebookNames
 * @property {Record<string, NotebookNoteName>} notes
 * @property {Record<string, string>} entries
 * @property {Record<string, string>} contacts
 * @property {Record<string, string>} tasks
 * @property {Record<string, Array<string>>} events
 * @property {Record<string, string>} handles
 */
/**
 * @typedef {object} NotebookNote
 * @property {string} uid
 * @property {string} title
 * @property {string} note_type
 * @property {boolean} template
 * @property {string} journal_week
 * @property {boolean} pinned
 * @property {Array<string>} tags
 * @property {string} space
 * @property {string} created_at
 * @property {string} updated_at
 */
/**
 * @typedef {object} NotebookNoteName
 * @property {string} title
 * @property {string} note_type
 */
/** `merged_into` comes when the journal week was already started on the server: the uid of the note that holds both texts.
 * @typedef {object} NotebookSaved
 * @property {string} uid
 * @property {string} revision
 * @property {Array<NoteBlock>} blocks
 * @property {string} markdown
 * @property {Record<string, string>} properties
 * @property {Array<string>} sources
 * @property {string} [merged_into]
 */
/**
 * @typedef {object} NotebookSource
 * @property {string} uid
 * @property {string} type
 * @property {string} title
 * @property {string} subtitle
 * @property {string} year
 * @property {string} container_title
 * @property {string} publisher
 * @property {string} place
 * @property {string} edition
 * @property {string} series
 * @property {string} volume
 * @property {string} issue
 * @property {string} pages
 * @property {string} doi
 * @property {string} isbn
 * @property {string} issn
 * @property {string} url
 * @property {string} accessed
 * @property {string} institution
 * @property {string} degree
 * @property {string} editors
 * @property {string} note
 * @property {string} summary
 * @property {Array<CitationAuthor>} authors
 * @property {Array<string>} keywords
 * @property {string} updated_at
 */
/**
 * @typedef {object} NotebookSourceSaved
 * @property {string} uid
 * @property {boolean} new
 */
/**
 * @typedef {object} NotebookSources
 * @property {string} uid
 * @property {Array<string>} sources
 */
/**
 * @typedef {object} NotebookSpace
 * @property {string} name
 * @property {Array<string>} tags
 * @property {string} color
 */
/** `key` stops a problem from being stored twice; null when it has none.
 * @typedef {object} NotificationItem
 * @property {number} id
 * @property {string} kind
 * @property {string} title
 * @property {string} body
 * @property {string} url
 * @property {(string|null)} key
 * @property {string} created_at
 * @property {(string|null)} read_at
 */
/**
 * @typedef {object} NotificationNewest
 * @property {number} id
 * @property {string} kind
 * @property {string} title
 * @property {string} body
 * @property {string} url
 */
/**
 * @typedef {object} NotificationReadBody
 * @property {(number|null)} [id] every one when left out
 */
/** `newest` is one from the last minutes, for a toast; `ended` the last run that finished.
 * @typedef {object} NotificationSummary
 * @property {number} unread
 * @property {number} running
 * @property {(NotificationNewest|null)} newest
 * @property {(ProcessEnded|null)} ended
 */
/**
 * @typedef {object} Notifications
 * @property {NotificationSummary} summary
 * @property {Array<NotificationItem>} items
 * @property {Array<ProcessItem>} processes
 */
/**
 * @typedef {object} Ok
 * @property {boolean} ok
 */
/**
 * @typedef {object} Organisation
 * @property {Array<OrganisationSpace>} spaces
 * @property {Array<OrganisationTag>} tags
 */
/**
 * @typedef {object} OrganisationSpace
 * @property {string} name
 * @property {Array<string>} tags
 */
/** `space` is "" for a tag in none.
 * @typedef {object} OrganisationTag
 * @property {string} name
 * @property {string} space
 */
/**
 * @typedef {object} OwnDetailsBody
 * @property {(Array<string>|null)} [uids]
 * @property {(boolean|null)} [own]
 */
/**
 * @typedef {object} PhoneAccount
 * @property {number} id
 * @property {string} username
 * @property {string} name
 */
/** What a phone's sign-in answers, typed so the phone clients follow the OpenAPI.
 * @typedef {object} PhoneSignedIn
 * @property {string} token
 * @property {PhoneAccount} account
 */
/**
 * @typedef {object} PlaylistBody
 * @property {(string|null)} [name] a new playlist needs one
 * @property {(string|null)} [description]
 * @property {(MusicRulesBody|null)} [rules] makes one that fills itself
 * @property {(Array<string>|null)} [tracks] the paths of its songs, in order
 * @property {(string|null)} [uid] only for a new one: made by the phone, so sending twice makes one
 */
/**
 * @typedef {object} ProblemBody
 * @property {(string|null)} [method]
 * @property {(string|null)} [path]
 * @property {(string|null)} [kind] network, timeout, unreadable, token, server or other
 * @property {(string|null)} [reason]
 * @property {(number|null)} [times]
 */
/**
 * @typedef {object} ProblemsBody
 * @property {Array<ProblemBody>} problems
 */
/** `mark` grows with every run that ends.
 * @typedef {object} ProcessEnded
 * @property {number} id
 * @property {string} title
 * @property {string} state
 * @property {string} message
 * @property {string} finished_at
 * @property {string} mark
 */
/** Work that runs for a while; `ref` names the job. `total` is 0 when its length is not known.
 * @typedef {object} ProcessItem
 * @property {number} id
 * @property {string} ref
 * @property {string} kind
 * @property {string} title
 * @property {string} state
 * @property {number} done
 * @property {number} total
 * @property {string} note
 * @property {string} message
 * @property {string} url
 * @property {string} started_at
 * @property {(string|null)} finished_at
 * @property {boolean} stoppable
 */
/** `avatar` and `banner` are the pictures' versions, "" when there is none. `accent` is a hex colour, `language` the web interface's.
 * @typedef {object} Profile
 * @property {string} name
 * @property {string} bio
 * @property {string} avatar
 * @property {string} banner
 * @property {string} theme
 * @property {string} accent
 * @property {("en"|"ro")} language
 */
/**
 * @typedef {object} ReadingBook
 * @property {string} uid
 * @property {string} title
 * @property {string} type
 * @property {number} seconds
 */
/**
 * @typedef {object} ReadingDay
 * @property {string} day
 * @property {number} seconds
 * @property {number} progress
 */
/**
 * @typedef {object} ReadingFinished
 * @property {number} total
 * @property {Record<string, number>} by_kind
 */
/** `fraction` is 0 to 1.
 * @typedef {object} ReadingPlace
 * @property {string} cfi
 * @property {(number)} fraction a number, whole or not
 * @property {string} updated_at
 */
/** `saved` is false when a newer place was stored already; `position` is the one stored.
 * @typedef {object} ReadingPlaceSaved
 * @property {boolean} saved
 * @property {ReadingPlace} position
 */
/**
 * @typedef {object} ReadingStats
 * @property {string} from
 * @property {string} to
 * @property {number} seconds
 * @property {number} progress
 * @property {number} days_read
 * @property {number} books_read
 * @property {number} average_seconds_per_day_read
 * @property {ReadingFinished} finished
 * @property {number} started
 * @property {Array<ReadingBook>} top_books
 * @property {Array<ReadingDay>} per_day
 * @property {ReadingStreak} streak
 */
/**
 * @typedef {object} ReadingStreak
 * @property {number} current
 * @property {number} longest
 */
/** The seconds read on that day in all.
 * @typedef {object} ReadingTime
 * @property {string} day
 * @property {number} seconds
 */
/** How the web is set to remind. Quiet hours are HH:MM, or "" when there are none; `handover`: phone apps make the reminders.
 * @typedef {object} ReminderSettings
 * @property {Array<string>} types
 * @property {string} digest_time
 * @property {string} quiet_start
 * @property {string} quiet_end
 * @property {boolean} handover
 */
/**
 * @typedef {object} ReminderTypesBody
 * @property {Array<string>} types
 */
/**
 * @typedef {object} ReviewPickBody
 * @property {string} uid
 * @property {(Array<string>|null)} [fields]
 * @property {(ReviewValuesBody|null)} [values]
 */
/**
 * @typedef {object} ReviewPicksBody
 * @property {(Array<ReviewPickBody>|null)} [picks]
 */
/** What the owner typed over a found detail before saying yes.
 * @typedef {object} ReviewValuesBody
 * @property {(Array<string>|null)} [authors]
 * @property {(string|null)} [year]
 * @property {(string|null)} [publisher]
 * @property {(string|null)} [isbn]
 * @property {(string|null)} [summary]
 * @property {(Array<string>|null)} [genres]
 */
/** `status` and `date` are what the kind has: a task's status and due date, an entry's kind, a source's type and year, a file's type.
 * @typedef {object} SearchHit
 * @property {("note"|"entry"|"citation"|"task"|"event"|"contact"|"file"|"song"|"article"|"link"|"transaction"|"picture"|"photo")} kind
 * @property {string} uid
 * @property {string} title
 * @property {string} snippet
 * @property {(string|null)} status
 * @property {(string|null)} date
 * @property {(string|null)} updated_at
 * @property {string} url
 */
/**
 * @typedef {object} SearchResults
 * @property {Array<SearchHit>} results
 */
/** `features` are what this server's API can do beyond version 1; `modules` the parts switched on.
 * @typedef {object} ServerInfo
 * @property {string} name
 * @property {string} version
 * @property {string} title
 * @property {number} api
 * @property {Array<string>} modules
 * @property {Array<string>} features
 */
/** A phone signing in to an account local to an app beside the hub (src/apps/kit).
 * @typedef {object} SignInBody
 * @property {string} username
 * @property {string} password
 * @property {(string|null)} [code] with two-step on
 * @property {(string|null)} [device]
 */
/**
 * @typedef {object} SongAddBody
 * @property {SongTagsBody} tags
 * @property {(Array<string>|null)} [artists]
 * @property {(string|null)} [cover] a picture in base64
 * @property {(string|null)} [playlist]
 */
/**
 * @typedef {object} SongBody
 * @property {(string|null)} [albumartist]
 * @property {(string|null)} [album]
 * @property {(string|number|null)} [date]
 * @property {(string|null)} [genre]
 * @property {(string|number|null)} [discnumber]
 * @property {(string|null)} [releasecountry]
 * @property {(string|null)} [language]
 * @property {(string|null)} [title]
 * @property {(string|null)} [artist]
 * @property {(string|number|null)} [tracknumber]
 * @property {(Array<string>|null)} [artists]
 * @property {(string|null)} [lyrics]
 * @property {(string|null)} [cover] a picture in base64; empty takes it off
 */
/**
 * @typedef {object} SongMatchBody
 * @property {SongMatchRowBody} row
 */
/** A row as musicCareFindLoose gave it.
 * @typedef {object} SongMatchRowBody
 * @property {string} release
 * @property {string} title
 * @property {(string|null)} [artist]
 * @property {(Array<string>|null)} [artists]
 * @property {(string|null)} [albumartist]
 * @property {(string|null)} [albumartist_id]
 * @property {(string|null)} [album]
 * @property {(string|number|null)} [tracknumber]
 * @property {(string|number|null)} [discnumber]
 * @property {(string|null)} [date]
 * @property {(string|null)} [country]
 * @property {(string|null)} [recording]
 * @property {(string|null)} [group]
 */
/**
 * @typedef {object} SongSharedBody
 * @property {(string|null)} [albumartist]
 * @property {(string|null)} [album]
 * @property {(string|number|null)} [date]
 * @property {(string|null)} [genre]
 * @property {(string|number|null)} [discnumber]
 * @property {(string|null)} [releasecountry]
 * @property {(string|null)} [language]
 */
/**
 * @typedef {object} SongTagsBody
 * @property {(string|null)} [albumartist]
 * @property {(string|null)} [album]
 * @property {(string|number|null)} [date]
 * @property {(string|null)} [genre]
 * @property {(string|number|null)} [discnumber]
 * @property {(string|null)} [releasecountry]
 * @property {(string|null)} [language]
 * @property {(string|null)} [title]
 * @property {(string|null)} [artist]
 * @property {(string|number|null)} [tracknumber]
 */
/**
 * @typedef {object} SongsBody
 * @property {Array<(string|number)>} ids
 */
/**
 * @typedef {object} SongsChangeBody
 * @property {Array<(string|number)>} ids
 * @property {SongSharedBody} changes
 * @property {(Array<string>|null)} [artists]
 * @property {(string|null)} [cover] a picture in base64
 */
/**
 * @typedef {object} SongsLanguageBody
 * @property {Array<(string|number)>} ids
 * @property {string} language
 */
/**
 * @typedef {object} SongsMatchBody
 * @property {(Array<(string|number)>|null)} [ids] every loose song when left out
 */
/**
 * @typedef {object} SongsNamesBody
 * @property {Array<(string|number)>} ids
 * @property {string} folder
 * @property {string} file
 */
/**
 * @typedef {object} SongsOwnBody
 * @property {Array<(string|number)>} ids
 * @property {(boolean|null)} [own]
 */
/**
 * @typedef {object} SongsPutBackBody
 * @property {Array<number>} changes
 */
/**
 * @typedef {object} SongsReleaseBody
 * @property {Array<(string|number)>} ids
 * @property {string} release a MusicBrainz release id
 */
/**
 * @typedef {object} SongsTrashBody
 * @property {Array<(string|number)>} ids
 * @property {(string|number|null)} [keep] the song that takes over their plays and playlists
 */
/** A Notebook source (5.9.0): `ref` names it (`uid`, or `uid@edition`), `handle` is what a note cites it by ([@handle, page]). `plack_uid` is the owned Plack book it opens, "" when there is none.
 * @typedef {object} Source
 * @property {string} ref
 * @property {string} handle
 * @property {string} type
 * @property {string} title
 * @property {string} subtitle
 * @property {Array<CitationAuthor>} authors
 * @property {string} editors
 * @property {string} year
 * @property {string} container_title
 * @property {string} edition
 * @property {string} series
 * @property {string} volume
 * @property {string} issue
 * @property {string} pages
 * @property {string} publisher
 * @property {string} place
 * @property {string} isbn
 * @property {string} issn
 * @property {string} doi
 * @property {string} url
 * @property {string} accessed
 * @property {string} institution
 * @property {string} degree
 * @property {string} note
 * @property {string} language
 * @property {Array<string>} keywords
 * @property {string} display
 * @property {string} plack_uid
 * @property {string} url_in_app
 */
/**
 * @typedef {object} SourceBody
 * @property {SourceFieldsBody} fields
 * @property {(boolean|null)} [allow_duplicate]
 */
/**
 * @typedef {object} SourceDetail
 * @property {string} ref
 * @property {string} handle
 * @property {string} type
 * @property {string} title
 * @property {string} subtitle
 * @property {Array<CitationAuthor>} authors
 * @property {string} editors
 * @property {string} year
 * @property {string} container_title
 * @property {string} edition
 * @property {string} series
 * @property {string} volume
 * @property {string} issue
 * @property {string} pages
 * @property {string} publisher
 * @property {string} place
 * @property {string} isbn
 * @property {string} issn
 * @property {string} doi
 * @property {string} url
 * @property {string} accessed
 * @property {string} institution
 * @property {string} degree
 * @property {string} note
 * @property {string} language
 * @property {Array<string>} keywords
 * @property {string} display
 * @property {string} plack_uid
 * @property {string} url_in_app
 * @property {Array<NoteLink>} notes
 */
/**
 * @typedef {object} SourceFieldsBody
 * @property {(string|null)} [title] a new source needs one
 * @property {(string|null)} [type]
 * @property {(string|null)} [subtitle]
 * @property {(Array<(string|AuthorBody)>|null)} [authors]
 * @property {(string|number|null)} [year]
 * @property {(string|null)} [container_title]
 * @property {(string|null)} [publisher]
 * @property {(string|null)} [place]
 * @property {(string|number|null)} [edition]
 * @property {(string|null)} [series]
 * @property {(string|number|null)} [volume]
 * @property {(string|number|null)} [issue]
 * @property {(string|number|null)} [pages]
 * @property {(string|null)} [doi]
 * @property {(string|null)} [isbn]
 * @property {(string|null)} [issn]
 * @property {(string|null)} [url]
 * @property {(string|null)} [accessed]
 * @property {(string|null)} [institution]
 * @property {(string|null)} [degree]
 * @property {(string|null)} [editors]
 * @property {(string|null)} [note]
 * @property {(string|null)} [summary]
 * @property {(Array<string>|null)} [keywords]
 */
/**
 * @typedef {object} SourcePage
 * @property {Array<Source>} items
 * @property {number} total
 */
/**
 * @typedef {object} Space
 * @property {string} name
 * @property {string} icon
 * @property {string} color
 */
/**
 * @typedef {object} Spaces
 * @property {Array<Space>} items
 */
/**
 * @typedef {object} SyncAnswered
 * @property {string} said
 */
/**
 * @typedef {object} SyncBin
 * @property {Array<SyncBinItem>} items
 */
/**
 * @typedef {object} SyncBinItem
 * @property {string} path
 * @property {string} kept
 * @property {number} size
 * @property {number} at
 */
/**
 * @typedef {object} SyncChallenge
 * @property {string} challenge
 */
/** `computer_id` signs every later call; the desktop pairs its Syncthing with `server_syncthing_id` on `sync_port`.
 * @typedef {object} SyncComputerPaired
 * @property {string} computer_id
 * @property {string} server_syncthing_id
 * @property {number} sync_port
 * @property {string} [token]
 */
/**
 * @typedef {object} SyncDeviceBody
 * @property {string} device_id
 * @property {(string|null)} [name]
 */
/**
 * @typedef {object} SyncExpectBody
 * @property {(string|null)} [folder_id]
 * @property {(Array<string>|null)} [deleted]
 * @property {(Array<string>|null)} [rewritten]
 */
/**
 * @typedef {object} SyncExpected
 * @property {number} expected
 */
/**
 * @typedef {object} SyncFolder
 * @property {string} folder_id
 * @property {string} name
 */
/** A folder the device offers: `kind` takes it as a library folder, `volume` as a volume of that name.
 * @typedef {object} SyncFolderBody
 * @property {string} folder_id
 * @property {string} device_id
 * @property {(string|null)} [kind]
 * @property {(string|null)} [volume]
 */
/**
 * @typedef {object} SyncKind
 * @property {string} kind
 * @property {string} name
 */
/**
 * @typedef {object} SyncLeft
 * @property {boolean} left
 */
/**
 * @typedef {object} SyncPairBody
 * @property {(string|null)} [code]
 * @property {(string|null)} [password]
 * @property {(string|null)} [name]
 * @property {(string|null)} [public_key]
 * @property {(string|null)} [syncthing_id]
 * @property {(Array<string>|null)} [folders]
 */
/**
 * @typedef {object} SyncPaired
 * @property {string} paired
 */
/**
 * @typedef {object} SyncRestoreBody
 * @property {(string|null)} [folder_id]
 * @property {(number|null)} [since]
 */
/**
 * @typedef {object} SyncRestored
 * @property {number} restored
 */
/**
 * @typedef {object} SyncRunning
 * @property {boolean} running
 */
/**
 * @typedef {object} SyncShareBody
 * @property {string} kind music, videos, notes, calibre, pineart, photos, or home for α
 * @property {string} device_id
 */
/**
 * @typedef {object} SyncShared
 * @property {string} folder_id
 * @property {string} label
 * @property {boolean} receive_only
 */
/**
 * @typedef {object} SyncStatus
 * @property {boolean} running
 * @property {boolean} installed
 * @property {string} device_id
 * @property {number} sync_port
 * @property {Array<Record<string, any>>} devices
 * @property {Array<Record<string, any>>} folders
 * @property {boolean} home_shared
 * @property {string} error
 * @property {Array<SyncKind>} kinds
 */
/** A folder the server's fuse paused: why, and how many files a device deleted or rewrote.
 * @typedef {object} SyncTrip
 * @property {string} folder_id
 * @property {string} label
 * @property {string} reason
 * @property {number} deleted_count
 * @property {number} rewritten
 * @property {number} at
 */
/**
 * @typedef {object} SyncTrips
 * @property {Array<SyncTrip>} items
 */
/**
 * @typedef {object} Tag
 * @property {string} name
 * @property {string} space the space it belongs to, "" for an old tag that has none
 * @property {string} color
 * @property {string} icon
 * @property {boolean} archived
 */
/**
 * @typedef {object} Tags
 * @property {Array<Tag>} items
 */
/** Dates are YYYY-MM-DD, with a time when one was set. `progress` is 0 to 100. `recurrence` is the repeat rule (an RRULE), null when the task does not repeat; `reminders` are minutes before it is due (feature calendar.repeats).
 * @typedef {object} Task
 * @property {string} uid
 * @property {string} title
 * @property {string} description
 * @property {string} status
 * @property {(string|null)} start_at
 * @property {(string|null)} due_at
 * @property {(string|null)} completed_at
 * @property {((number)|null)} progress
 * @property {boolean} recurring
 * @property {Array<string>} tags
 * @property {(string|null)} space
 * @property {(string|null)} updated_at
 * @property {string} url
 * @property {(string|null)} [recurrence]
 * @property {Array<number>} [reminders]
 */
/**
 * @typedef {object} TaskBody
 * @property {(string|null)} [title] a new task needs one
 * @property {(string|null)} [description]
 * @property {(("active"|"in_progress"|"waiting"|"done"|"archived")|null)} [status]
 * @property {(string|null)} [start_at] a date or a moment
 * @property {(string|null)} [due_at] a date or a moment
 * @property {(Array<string>|null)} [tags] names of tags that exist
 * @property {(string|null)} [recurrence] the repeat rule, an RRULE such as FREQ=WEEKLY;BYDAY=MO,WE; "" for none (calendar.repeats)
 * @property {(Array<number>|null)} [reminders] minutes before the task is due, [] for none (calendar.repeats)
 * @property {(string|null)} [expected_updated] the task's updated_at as it was read, when If-Match does not say it: a 409 with the task as it is now when it changed since. Only on a change
 */
/** `current` is the task as it is now; null for another reason (`message` says which).
 * @typedef {object} TaskChanged
 * @property {string} error
 * @property {string} message
 * @property {(Task|null)} [current]
 */
/** The 409 of a change made from an older copy.
 * @typedef {object} TaskConflict
 * @property {TaskChanged} detail
 */
/** `next` is the cursor of the page after this one, "" at the end.
 * @typedef {object} TaskPage
 * @property {Array<Task>} items
 * @property {string} next
 */
/** A lesson or an examination of the month; `end` and `number` come with a lesson only.
 * @typedef {object} TeachingCalendarRow
 * @property {string} uid
 * @property {("class"|"exam")} kind
 * @property {string} date
 * @property {string} start
 * @property {string} [end]
 * @property {string} room
 * @property {number} [number]
 * @property {string} label
 * @property {(TeachingSession|null)} session
 * @property {Array<TeachingPlanLink>} plan_items
 */
/** `planned` is how many of the `lessons` have a plan.
 * @typedef {object} TeachingCard
 * @property {string} uid
 * @property {string} title
 * @property {string} class_name
 * @property {string} track
 * @property {string} tag
 * @property {number} students
 * @property {number} lessons
 * @property {number} planned
 * @property {(TeachingLesson|null)} next_lesson
 * @property {(TeachingEvaluation|null)} next_exam
 */
/** A class; `year` and `programme` are uids.
 * @typedef {object} TeachingCourse
 * @property {string} uid
 * @property {string} [module]
 * @property {string} kind
 * @property {string} parent
 * @property {string} title
 * @property {string} stage
 * @property {number} position
 * @property {string} created_at
 * @property {string} updated_at
 * @property {Record<string, Array<string>>} terms
 * @property {string} class_name
 * @property {string} track
 * @property {string} summary
 * @property {string} tag
 * @property {string} space
 * @property {string} year
 * @property {string} programme
 */
/** `lessons` are those of `month` (YYYY-MM), examinations among them.
 * @typedef {object} TeachingCourseDetail
 * @property {TeachingCourse} course
 * @property {TeachingYear} year
 * @property {string} month
 * @property {Array<TeachingSlot>} timetable
 * @property {Array<TeachingUnit>} units
 * @property {Array<TeachingEvaluation>} evaluations
 * @property {Array<TeachingReading>} readings
 * @property {Array<TeachingStudent>} students
 * @property {Array<TeachingCalendarRow>} lessons
 */
/** An examination; `exam` is a worksheet's uid, `plans` are the uids of notes. `weight` is a percent.
 * @typedef {object} TeachingEvaluation
 * @property {string} uid
 * @property {string} [module]
 * @property {string} kind
 * @property {string} parent
 * @property {string} title
 * @property {string} stage
 * @property {number} position
 * @property {string} created_at
 * @property {string} updated_at
 * @property {Record<string, Array<string>>} terms
 * @property {string} form
 * @property {((number)|null)} weight
 * @property {boolean} elimination
 * @property {string} date
 * @property {string} start
 * @property {string} description
 * @property {string} exam
 * @property {Array<string>} plans
 */
/**
 * @typedef {object} TeachingLesson
 * @property {string} uid
 * @property {"class"} kind
 * @property {string} date
 * @property {string} start
 * @property {string} end
 * @property {string} room
 * @property {number} number
 * @property {string} label
 */
/**
 * @typedef {object} TeachingNextExam
 * @property {string} course
 * @property {TeachingEvaluation} row
 * @property {boolean} worksheet
 */
/** `plans` are titles.
 * @typedef {object} TeachingNextLesson
 * @property {string} course
 * @property {TeachingLesson} row
 * @property {Array<string>} plans
 */
/** `plans` is how many notes the lessons link.
 * @typedef {object} TeachingOverview
 * @property {TeachingYear} year
 * @property {Array<TeachingCard>} classes
 * @property {(TeachingNextLesson|null)} next_lesson
 * @property {(TeachingNextExam|null)} next_exam
 * @property {number} plans
 */
/** `linked` is how many lessons and examinations link the note.
 * @typedef {object} TeachingPlan
 * @property {string} uid
 * @property {string} title
 * @property {(string|null)} updated_at
 * @property {Array<string>} tags
 * @property {number} linked
 */
/**
 * @typedef {object} TeachingPlanLink
 * @property {string} uid
 * @property {string} title
 */
/**
 * @typedef {object} TeachingPlans
 * @property {Array<TeachingPlan>} items
 */
/**
 * @typedef {object} TeachingReading
 * @property {string} uid
 * @property {string} [module]
 * @property {string} kind
 * @property {string} parent
 * @property {string} title
 * @property {string} stage
 * @property {number} position
 * @property {string} created_at
 * @property {string} updated_at
 * @property {Record<string, Array<string>>} terms
 * @property {string} author
 * @property {string} locator
 * @property {string} category
 */
/** What is written on one lesson or examination, `event_uid`.
 * @typedef {object} TeachingSession
 * @property {string} uid
 * @property {string} [module]
 * @property {string} kind
 * @property {string} parent
 * @property {string} title
 * @property {string} stage
 * @property {number} position
 * @property {string} created_at
 * @property {string} updated_at
 * @property {Record<string, Array<string>>} terms
 * @property {string} event_uid
 * @property {string} date
 * @property {Array<string>} plans
 * @property {string} exam
 * @property {string} note
 * @property {string} unit
 */
/**
 * @typedef {object} TeachingSlot
 * @property {string} uid
 * @property {string} [module]
 * @property {string} kind
 * @property {string} parent
 * @property {string} title
 * @property {string} stage
 * @property {number} position
 * @property {string} created_at
 * @property {string} updated_at
 * @property {Record<string, Array<string>>} terms
 * @property {string} weekday
 * @property {string} start
 * @property {string} end
 * @property {string} room
 * @property {string} weeks
 * @property {string} series_uid
 */
/**
 * @typedef {object} TeachingStudent
 * @property {string} uid
 * @property {string} [module]
 * @property {string} kind
 * @property {string} parent
 * @property {string} title
 * @property {string} stage
 * @property {number} position
 * @property {string} created_at
 * @property {string} updated_at
 * @property {Record<string, Array<string>>} terms
 * @property {string} name
 * @property {string} class_name
 * @property {string} school
 * @property {string} phone
 * @property {string} email
 * @property {string} notes
 */
/**
 * @typedef {object} TeachingUnit
 * @property {string} uid
 * @property {string} [module]
 * @property {string} kind
 * @property {string} parent
 * @property {string} title
 * @property {string} stage
 * @property {number} position
 * @property {string} created_at
 * @property {string} updated_at
 * @property {Record<string, Array<string>>} terms
 * @property {string} description
 * @property {((number)|null)} hours
 * @property {Array<string>} competences
 * @property {string} contents
 */
/** `variants` is how many exams it prints, `total` the points of one.
 * @typedef {object} TeachingWorksheet
 * @property {string} uid
 * @property {string} [module]
 * @property {string} kind
 * @property {string} parent
 * @property {string} title
 * @property {string} stage
 * @property {number} position
 * @property {string} created_at
 * @property {string} updated_at
 * @property {Record<string, Array<string>>} terms
 * @property {string} subtitle
 * @property {((number)|null)} variants
 * @property {string} overlap
 * @property {boolean} shuffle
 * @property {string} instructions
 * @property {((number)|null)} minutes
 * @property {((number)|null)} total
 * @property {boolean} single
 * @property {boolean} duplex
 * @property {boolean} answers
 * @property {boolean} scores
 * @property {boolean} fields
 * @property {boolean} show_points
 * @property {string} document
 */
/**
 * @typedef {object} TeachingWorksheets
 * @property {Array<TeachingWorksheet>} items
 */
/** `holidays` is the name of the holiday calendar the lessons skip.
 * @typedef {object} TeachingYear
 * @property {string} uid
 * @property {string} [module]
 * @property {string} kind
 * @property {string} parent
 * @property {string} title
 * @property {string} stage
 * @property {number} position
 * @property {string} created_at
 * @property {string} updated_at
 * @property {Record<string, Array<string>>} terms
 * @property {string} start
 * @property {string} end
 * @property {string} holidays
 */
/** Time set aside for Work, Leisure, Sleep or Transport: not an event, not a task. `from_rule` is true for time from a weekly rule (Settings > Calendar > Time allocations); `uid` is null for a rule's day that was never changed. Hours are HH:MM.
 * @typedef {object} TimeAllocation
 * @property {boolean} from_rule
 * @property {(string|null)} rule_uid
 * @property {(string|null)} uid
 * @property {string} day
 * @property {("work"|"leisure"|"sleep"|"transport")} kind
 * @property {string} label
 * @property {string} aim
 * @property {string} start
 * @property {string} end
 * @property {Array<AllocationTask>} tasks
 */
/**
 * @typedef {object} TimeAllocationBody
 * @property {("work"|"leisure"|"sleep"|"transport")} kind
 * @property {string} day YYYY-MM-DD
 * @property {string} start HH:MM
 * @property {string} end HH:MM, after start
 * @property {(string|null)} [aim] Work and Leisure only
 * @property {(Array<string>|null)} [tasks] uids of tasks; Work and Leisure only
 */
/**
 * @typedef {object} TimeAllocations
 * @property {Array<TimeAllocation>} items
 */
/** Sleep or leisure time; `days` are weekday names in English.
 * @typedef {object} TimeBlock
 * @property {string} uid
 * @property {string} kind
 * @property {string} label
 * @property {string} start_time
 * @property {string} end_time
 * @property {Array<string>} days
 */
/**
 * @typedef {object} TimeBlocks
 * @property {Array<TimeBlock>} items
 */
/**
 * @typedef {object} TokenInfo
 * @property {Array<string>} scopes
 * @property {string} kind
 * @property {string} name
 */
/** A library entry. `cited_work`: there is no file behind it. `url` is its own link, `url_in_app` its page in Curodav.
 * @typedef {object} TrackedCitation
 * @property {string} uid
 * @property {string} type
 * @property {string} title
 * @property {string} subtitle
 * @property {Array<CitationAuthor>} authors
 * @property {string} editors
 * @property {string} year
 * @property {string} container_title
 * @property {string} publisher
 * @property {string} place
 * @property {string} edition
 * @property {string} volume
 * @property {string} issue
 * @property {string} pages
 * @property {string} doi
 * @property {string} isbn
 * @property {string} issn
 * @property {string} url
 * @property {string} accessed
 * @property {string} institution
 * @property {string} degree
 * @property {Array<string>} keywords
 * @property {string} note
 * @property {(string|null)} created_at
 * @property {(string|null)} updated_at
 * @property {string} display
 * @property {string} url_in_app
 * @property {boolean} cited_work
 * @property {CitationTracking} media
 */
/** `amount` is above zero but for a balance correction (type adjustment), which keeps its sign. `to_amount` is what a transfer between two currencies arrives as, in the other account's currency; null for everything else.
 * @typedef {object} Transaction
 * @property {string} uid
 * @property {string} date
 * @property {string} description
 * @property {string} account_uid
 * @property {(string|null)} to_account_uid
 * @property {string} type
 * @property {number} amount
 * @property {(number|null)} to_amount
 * @property {Array<string>} tags
 * @property {(string|null)} created_at
 */
/**
 * @typedef {object} Transactions
 * @property {Array<Transaction>} items
 * @property {(number|null)} next
 */
/**
 * @typedef {object} TrashBody
 * @property {string} id
 */
/**
 * @typedef {object} Uid
 * @property {string} uid
 */
/**
 * @typedef {object} UidsBody
 * @property {Array<string>} uids
 */
/** The classes of one kind. `limit` is how many may be missed and `left` how many still may, null without a limit.
 * @typedef {object} UniversityAttendance
 * @property {("lecture"|"seminar"|"lab")} kind
 * @property {string} label
 * @property {number} total
 * @property {number} held
 * @property {number} missed
 * @property {(number|null)} limit
 * @property {(number|null)} left
 * @property {boolean} over
 * @property {boolean} at_risk
 */
/** One class; `number` counts those of its kind.
 * @typedef {object} UniversityClass
 * @property {string} date
 * @property {string} start
 * @property {string} kind
 * @property {number} number
 * @property {string} status
 * @property {string} content
 */
/** `met` is null while it cannot be known yet.
 * @typedef {object} UniversityCondition
 * @property {string} label
 * @property {(boolean|null)} met
 */
/** `grade` is the final one, null until every part has its grade; `grade_so_far` comes before it.
 * @typedef {object} UniversityDiscipline
 * @property {string} name
 * @property {Array<string>} teachers
 * @property {Array<UniversityAttendance>} attendance
 * @property {((number)|null)} grade
 * @property {((number)|null)} grade_so_far
 * @property {(boolean|null)} passed
 * @property {string} url
 */
/** `course_sheet` holds every field of the sheet by its key.
 * @typedef {object} UniversityDisciplineDetail
 * @property {string} name
 * @property {UniversitySemester} semester
 * @property {Array<string>} teachers
 * @property {Record<string, string>} course_sheet
 * @property {Array<UniversitySlot>} timetable
 * @property {Array<UniversityEvaluation>} evaluation
 * @property {((number)|null)} grade
 * @property {((number)|null)} grade_so_far
 * @property {(number)} passing_grade a number, whole or not
 * @property {(boolean|null)} passed
 * @property {Array<UniversityExam>} exams
 * @property {Array<UniversityReading>} readings
 * @property {Array<UniversityAttendance>} attendance
 * @property {Array<UniversityClass>} classes
 * @property {string} url
 */
/** A way of evaluating. `weight` is a percent of the grade, null for one that only has to be passed; `eligible` says whether its conditions are met.
 * @typedef {object} UniversityEvaluation
 * @property {string} id
 * @property {string} name
 * @property {((number)|null)} weight
 * @property {((number)|null)} min_grade
 * @property {((number)|null)} grade
 * @property {(boolean|null)} passed
 * @property {(boolean|null)} eligible
 * @property {Array<UniversityCondition>} conditions
 */
/** An exam or another graded milestone. `date` is its day, or else its deadline `due`; `weight` is a percent of the grade. `status` is its task's, null without one.
 * @typedef {object} UniversityExam
 * @property {string} uid
 * @property {string} discipline
 * @property {string} title
 * @property {(string|null)} way
 * @property {((number)|null)} weight
 * @property {(string|null)} date
 * @property {(string|null)} start
 * @property {(string|null)} end_day
 * @property {(string|null)} end
 * @property {(string|null)} location
 * @property {(string|null)} due
 * @property {(string|null)} notes
 * @property {(string|null)} status
 * @property {(string|null)} event_uid
 * @property {(string|null)} task_uid
 * @property {(number|null)} days_left
 */
/**
 * @typedef {object} UniversityExams
 * @property {Array<UniversityExam>} items
 */
/** Times are the server's own, YYYY-MM-DDTHH:MM for a class; `start` and `end` of an exam are HH:MM or empty.
 * @typedef {object} UniversityNext
 * @property {(string|null)} semester
 * @property {(NextClass|null)} next_class
 * @property {(NextDue|null)} next_due
 */
/**
 * @typedef {object} UniversityOverview
 * @property {(UniversitySemester|null)} semester
 * @property {Array<UniversitySemester>} semesters
 * @property {Array<UniversityDiscipline>} disciplines
 */
/** `citation_id` is the uid of its library entry, or "".
 * @typedef {object} UniversityReading
 * @property {string} task_uid
 * @property {string} title
 * @property {string} author
 * @property {string} locator
 * @property {string} category_label
 * @property {string} due
 * @property {string} status
 * @property {string} citation_id
 */
/**
 * @typedef {object} UniversitySemester
 * @property {string} uid
 * @property {string} name
 * @property {(string|null)} start_date
 * @property {(string|null)} end_date
 * @property {(string|null)} class_end_date
 * @property {(string|null)} exam_start
 * @property {(string|null)} exam_end
 */
/** A weekly class; `weeks` says which weeks, `first` and `last` are dates.
 * @typedef {object} UniversitySlot
 * @property {string} series_uid
 * @property {string} kind
 * @property {string} weekday
 * @property {string} start
 * @property {string} end
 * @property {string} room
 * @property {string} weeks
 * @property {string} first
 * @property {string} last
 */
/**
 * @typedef {object} ValidationError
 * @property {Array<(string|number)>} loc
 * @property {string} msg
 * @property {string} type
 * @property {any} [input]
 * @property {Record<string, any>} [ctx]
 */
/** A film or an episode in the Videos folder; `year` is a film's, `show`, `season` and `episode` an episode's ("" and 0 otherwise). `play`: direct opens as it is, repack once prepared, unsupported not at all. `reading`: its length and codecs are not known yet. `version` changes with the file. `entry` is the uid of its Library entry, or "".
 * @typedef {object} Video
 * @property {number} id
 * @property {string} uid
 * @property {("film"|"episode")} kind
 * @property {string} title
 * @property {string} show
 * @property {number} season
 * @property {number} episode
 * @property {string} year
 * @property {string} path
 * @property {string} added_at
 * @property {number} version
 * @property {(number)} duration a number, whole or not
 * @property {("direct"|"repack"|"unsupported")} play
 * @property {boolean} hevc
 * @property {boolean} reading
 * @property {Array<VideoSubtitle>} subtitles
 * @property {(number)} position a number, whole or not
 * @property {boolean} watched
 * @property {string} played_at
 * @property {string} entry
 */
/** `state`: "ready", "running", or why the video cannot be prepared.
 * @typedef {object} VideoDetail
 * @property {number} id
 * @property {string} uid
 * @property {("film"|"episode")} kind
 * @property {string} title
 * @property {string} show
 * @property {number} season
 * @property {number} episode
 * @property {string} year
 * @property {string} path
 * @property {string} added_at
 * @property {number} version
 * @property {(number)} duration a number, whole or not
 * @property {("direct"|"repack"|"unsupported")} play
 * @property {boolean} hevc
 * @property {boolean} reading
 * @property {Array<VideoSubtitle>} subtitles
 * @property {(number)} position a number, whole or not
 * @property {boolean} watched
 * @property {string} played_at
 * @property {string} entry
 * @property {string} state
 */
/**
 * @typedef {object} VideoList
 * @property {Array<Video>} items
 */
/**
 * @typedef {object} VideoPlaceBody
 * @property {((number)|null)} [position] seconds
 * @property {((number)|null)} [duration] seconds
 * @property {(boolean|null)} [watched] instead of a place: marks the whole video
 */
/** `state`: "ready", "running", or why the video cannot be prepared.
 * @typedef {object} VideoState
 * @property {string} state
 */
/**
 * @typedef {object} VideoSubtitle
 * @property {string} id
 * @property {string} label
 */
/** A dictionary gives `entries`, Wikipedia a `summary`; both are empty when nothing was found.
 * @typedef {object} WordDefinition
 * @property {string} title
 * @property {string} source
 * @property {string} url
 * @property {Array<WordMeaning>} entries
 * @property {string} summary
 */
/** `pos` is the part of speech.
 * @typedef {object} WordMeaning
 * @property {string} pos
 * @property {Array<string>} defs
 */
/**
 * @typedef {object} WorksBody
 * @property {(Array<string>|null)} [uids]
 */
/**
 * @typedef {object} Written
 * @property {number} written
 */

export {};
