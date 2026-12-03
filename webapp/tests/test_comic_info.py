"""Comic files name their series and volume: from ComicInfo.xml, else from the file name."""

import io
import zipfile

import pytest

from src import comic_info, db, drops, media_books


def _cbz(xml: str = "") -> io.BytesIO:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("001.JPG", b"x")
        if xml:
            z.writestr("ComicInfo.xml", xml)
    out.seek(0)
    return out


@pytest.mark.parametrize("name,series,volume", [
    ("Quiet Harbour v03.cbz", "Quiet Harbour", "3"),
    ("Quiet_Harbour_Vol._12 (2019) [group].cbz", "Quiet Harbour", "12"),
    ("Quiet Harbour - Volume 2.cbr", "Quiet Harbour", "2"),
    ("Quiet Harbour #4.cbz", "Quiet Harbour", "4"),
    ("Quiet Harbour 07.cbz", "Quiet Harbour", "7"),
    ("Quiet Harbour v1.5.cbz", "Quiet Harbour", "1.5"),
])
def test_series_and_volume_from_the_name(name, series, volume):
    assert comic_info.from_name(name) == {"series": series, "volume": volume}


@pytest.mark.parametrize("name", ["Quiet Harbour.cbz", "Summer 1984.cbz", "v03.cbz", "Quiet Harbour c012.cbz"])
def test_a_name_without_a_volume_is_left_alone(name):
    assert comic_info.from_name(name) == {}


def test_comicinfo_wins_and_the_stream_is_not_moved():
    data = _cbz("<ComicInfo><Series>Tide</Series><Volume>2</Volume><Number>9</Number><Writer>Ana Veil, Bo Li</Writer>"
                "<Year>2018</Year><Publisher>Harbour</Publisher><LanguageISO>ja</LanguageISO></ComicInfo>")
    found = comic_info.details(data, "other name v7.cbz")
    assert found == {"series": "Tide", "volume": "2", "writers": "Ana Veil & Bo Li", "year": "2018", "publisher": "Harbour", "language": "ja"}
    assert data.tell() == 0


def test_a_year_as_volume_gives_way_to_the_number():
    assert comic_info.details(_cbz("<ComicInfo><Series>Tide</Series><Volume>2016</Volume><Number>4</Number></ComicInfo>"), "a.cbz")["volume"] == "4"


@pytest.mark.parametrize("xml", ["<ComicInfo><Series>Broken", '<!DOCTYPE a [<!ENTITY b "c">]><ComicInfo><Series>&b;</Series></ComicInfo>'])
def test_unreadable_or_tricky_xml_falls_back_to_the_name(xml):
    assert comic_info.details(_cbz(xml), "Tide v2.cbz") == {"series": "Tide", "volume": "2"}


def test_other_books_are_not_read_as_comics():
    assert comic_info.details(b"%PDF", "Report 2.pdf") == {}


def test_adding_a_comic_files_it_under_its_series(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        assert media_books.set_library_path(c, str(tmp_path / "lib")) is None
        uid, error = drops.add_book(c, _cbz("<ComicInfo><Series>Tide</Series><Number>3</Number><Writer>Ana Veil</Writer></ComicInfo>"), "x.cbz")
        assert error == ""
        work = db.get_citation(c, uid)
        assert (work["title"], work["series"], work["volume"], work["type"]) == ("Tide Vol. 3", "Tide", "3", "manga")
        assert work["authors"][0]["family"] == "Veil"
