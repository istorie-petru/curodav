"""What the calls of /api/v1/media take: the library and Plack, videos, music and Sound's library care, Pineart. bodies.py says how
these are read. canon: 23. Spheres and the ecosystem"""

from pydantic import Field

from ..api_contract import Body, Number, NumberOrText, WholeOrText
from .bodies import Authors, Flag, Text, Texts, Whole

Year = WholeOrText | None


# ---------------------------------------------------------------- an entry: details, place, marks

class MediaDetailsBody(Body):
    title: Text = None
    authors: Authors = None
    year: Year = None
    series: Text = None
    volume: str | int | None = None
    publisher: Text = None
    isbn: Text = None
    summary: Text = None
    keywords: Texts = None
    genres: Texts = None
    started_on: Text = Field(None, description="YYYY-MM-DD, empty for none")
    finished_on: Text = Field(None, description="YYYY-MM-DD, empty for none")


Rating = NumberOrText | None


class MediaMarkBody(Body):
    status: Text = None
    rating: Rating = Field(None, description="in the library's own scale")
    criteria: dict[str, Rating] | None = None


class MediaTrackingBody(MediaMarkBody):
    progress: Whole = None
    progress_total: Whole = None
    season: Whole = None
    started_on: Text = None
    finished_on: Text = None


class MediaFoundBody(Body):
    """A search or browse result as the API gave it, or at least a title."""

    title: Text = None
    type: Text = None
    provider: Text = None
    id: str | int | None = None
    authors: Authors = None
    year: Year = None
    publisher: Text = None
    isbn: Text = None
    url: Text = None
    summary: Text = None
    genres: Texts = None
    total: WholeOrText | None = None
    cover_url: Text = None
    subtitle: Text = None
    doi: Text = None
    container_title: Text = None
    volume: Text = None
    issue: Text = None
    pages: Text = None
    in_library: Text = None


class MediaNewBody(MediaFoundBody):
    status: Text = None
    stars: Number | None = Field(None, description="1 to 5")
    rating: Rating = Field(None, description="in the library's own scale, instead of stars")


class MangaChapterBody(Body):
    token: str
    folders: Texts = None


class MangaFolderBody(Body):
    chapters: list[MangaChapterBody]
    details: Text = Field(None, description="token of its details.json")
    cover: Text = Field(None, description="token of its cover")
    into: Text = Field(None, description="uid of the manga to add the chapters to")


class MediaAddBody(Body):
    chosen: MediaFoundBody | None = None
    kind: Text = None
    status: Text = None
    token: Text = Field(None, description="the file sent to /media/incoming before")
    folder: MangaFolderBody | None = None


class MediaPositionBody(Body):
    at: Text = Field(None, description="when it was read, now when left out; an older place than the stored one is not kept")
    fraction: Number | None = None
    cfi: Text = None


class MediaTimeBody(Body):
    seconds: Number | None = None
    day: Text = None


class HighlightBody(Body):
    section: Number | None = None
    quote: str
    note: Text = None
    cfi: Text = None
    color: Text = None
    uid: Text = Field(None, description="made by the phone, so sending twice makes one")


class HighlightChangeBody(Body):
    note: Text = None
    color: Text = None


class BookmarkBody(Body):
    section: Number | None = None
    fraction: Number | None = None
    cfi: Text = None
    label: Text = None
    uid: Text = Field(None, description="made by the phone, so sending twice makes one")


class VideoPlaceBody(Body):
    position: Number | None = Field(None, description="seconds")
    duration: Number | None = Field(None, description="seconds")
    watched: Flag = Field(None, description="instead of a place: marks the whole video")


# ---------------------------------------------------------------- Plack: collections, care, settings

class MediaRulesBody(Body):
    view: Text = None
    genre: Text = None
    status: Text = None
    author: Text = None
    year_from: Year = None
    year_to: Year = None
    order: Text = None
    limit: WholeOrText | None = None


class MediaCollectionBody(Body):
    name: Text = Field(None, description="a new collection needs one")
    description: Text = None
    icon: Text = None
    rules: MediaRulesBody | None = Field(None, description="makes one that fills itself; {} makes it hand-picked again")
    entries: Texts = Field(None, description="a hand-picked one's whole list, in order")


class WorksBody(Body):
    uids: Texts = None


class EntriesBody(Body):
    entries: Texts = None


class ReviewValuesBody(Body):
    """What the owner typed over a found detail before saying yes."""

    authors: Texts = None
    year: Text = None
    publisher: Text = None
    isbn: Text = None
    summary: Text = None
    genres: Texts = None


class ReviewPickBody(Body):
    uid: str
    fields: Texts = None
    values: ReviewValuesBody | None = None


class MergeDoublesBody(Body):
    keep: str
    others: Texts = None


class DoublesRuleBody(Body):
    kind: Flag = None
    author: Flag = None
    volume: Flag = None


class OwnDetailsBody(Body):
    uids: Texts = None
    own: Flag = True


class ReviewPicksBody(Body):
    picks: list[ReviewPickBody] | None = None


class CareRunBody(Body):
    uids: Texts = Field(None, description="the entries to look up; left out: the whole library")


class CareSkipBody(Body):
    keys: Texts = None
    skip: Flag = True


class MergeAuthorsBody(Body):
    names: Texts = None
    into: str


class BooksBody(Body):
    books: Texts = None


class EditionsBody(Body):
    editions: Texts = None


class MediaSourceBody(Body):
    key: str
    on: bool


class MediaSettingsBody(Body):
    genres: Texts = Field(None, description="null goes back to the built-in list")
    scale: Text = None
    source: MediaSourceBody | None = None


# ---------------------------------------------------------------- music

Songs = list[str | int]  # uids; numbers until 6.0


class MusicSwitchBody(Body):
    on: bool


class MusicGenresBody(Body):
    genres: list[str] | None = Field(description="null goes back to the built-in list")


class MusicPlayBody(Body):
    uid: str = Field(description="made by the device, so sending twice counts once")
    path: str
    at: Text = Field(None, description="when it was played, now when left out")
    day: Text = None
    seconds: Number | None = None


class MusicPlaysBody(Body):
    plays: list[MusicPlayBody] = Field(description="at most 1000")


class MusicFavouriteBody(Body):
    path: str
    on: Flag = None


class MusicRulesBody(Body):
    artist: Text = None
    genre: Text = None
    year_from: Year = None
    year_to: Year = None
    favourite: Flag = None
    min_plays: WholeOrText | None = None
    added_days: WholeOrText | None = None
    order: Text = Field(None, description="recently_added, most_played, title, year or random")
    limit: WholeOrText | None = None


class PlaylistBody(Body):
    name: Text = Field(None, description="a new playlist needs one")
    description: Text = None
    rules: MusicRulesBody | None = Field(None, description="makes one that fills itself")
    tracks: Texts = Field(None, description="the paths of its songs, in order")
    uid: Text = Field(None, description="only for a new one: made by the phone, so sending twice makes one")


class SongsBody(Body):
    ids: Songs


class SongsTrashBody(SongsBody):
    keep: str | int | None = Field(None, description="the song that takes over their plays and playlists")


class SongsOwnBody(SongsBody):
    own: Flag = None


class SongsMatchBody(Body):
    ids: Songs | None = Field(None, description="every loose song when left out")


class SongsReleaseBody(SongsBody):
    release: str = Field(description="a MusicBrainz release id")


class SongsLanguageBody(SongsBody):
    language: str


class SongsNamesBody(SongsBody):
    folder: str
    file: str


class MusicNamesBody(Body):
    from_: list[str] = Field(alias="from")
    to: Text = Field(None, description="empty takes the name off")


class MusicArtistNamesBody(MusicNamesBody):
    kind: str


class ArtistCountryBody(Body):
    name: str
    country: str


class SongSharedBody(Body):
    albumartist: Text = None
    album: Text = None
    date: str | int | None = None
    genre: Text = None
    discnumber: str | int | None = None
    releasecountry: Text = None
    language: Text = None


class SongTagsBody(SongSharedBody):
    title: Text = None
    artist: Text = None
    tracknumber: str | int | None = None


class SongBody(SongTagsBody):
    artists: Texts = None
    lyrics: Text = None
    cover: Text = Field(None, description="a picture in base64; empty takes it off")


class SongAddBody(Body):
    tags: SongTagsBody
    artists: Texts = None
    cover: Text = Field(None, description="a picture in base64")
    playlist: Text = None


class SongsChangeBody(SongsBody):
    changes: SongSharedBody
    artists: Texts = None
    cover: Text = Field(None, description="a picture in base64")


class LyricsBody(Body):
    text: Text = Field(None, description="empty takes the words off")


class AlbumsBody(Body):
    albums: list[list[str]] | None = Field(None, description="[artist, album] pairs; every album when left out")


class AlbumsOwnBody(Body):
    albums: list[list[str]] = Field(description="[artist, album] pairs")
    own: Flag = None


class SongMatchRowBody(Body):
    """A row as musicCareFindLoose gave it."""

    release: str
    title: str
    artist: Text = None
    artists: Texts = None
    albumartist: Text = None
    albumartist_id: Text = None
    album: Text = None
    tracknumber: str | int | None = None
    discnumber: str | int | None = None
    date: Text = None
    country: Text = None
    recording: Text = None
    group: Text = None


class SongMatchBody(Body):
    row: SongMatchRowBody


class SongsPutBackBody(Body):
    changes: list[int]


# ---------------------------------------------------------------- Pineart

class ArtItemBody(Body):
    title: Text = None
    description: Text = None
    source_url: Text = None
    variant_label: Text = None
    tags: Texts = None


class ArtBulkBody(Body):
    uids: Texts = None
    add: Texts = Field(None, description="keywords")
    remove: Texts = Field(None, description="keywords")
    board: Text = None
    delete: Flag = None


class ArtShownBody(Body):
    version: Text = None


class ArtCropBody(Body):
    box: list[Number]
    target: Text = Field(None, description="new, or version for another version of this one")
    board: Text = None
    width: Whole = None
    show: Flag = None


class ArtKeywordBody(Body):
    name: Text = None
    color: Text = None
    category: Text = None
    link_url: Text = None
    icon: Text = None
    sensitive: bool | int | None = None


class ArtMergeBody(Body):
    into: str


class ArtCategoryBody(Body):
    name: Text = None
    color: Text = None
    icon: Text = None
    links_enabled: bool | int | None = None


class ArtRuleBody(Body):
    from_category: str
    to_category: str
    via_category: str
    name: Text = None


class ArtBoardBody(Body):
    name: Text = Field(None, description="a new board needs one")
    description: Text = None
    dynamic: bool | int | None = Field(None, description="only for a new one: a saved search")
    match_mode: Text = Field(None, description="any or all")
    cover: Text = None
    query: Texts = None
    sub_tags: Texts = None


class ArtBoardItemsBody(Body):
    add: Texts = None
    remove: Texts = None
    order: Texts = None


class ArtLinkBody(Body):
    url: Text = Field(None, description="a new link needs one")
    title: Text = None
    description: Text = None
    group_name: Text = None
    icon: Text = Field(None, description="passed over; the page still sends it")


class ArtProfileBody(Body):
    display_name: Text = None
    description: Text = None
