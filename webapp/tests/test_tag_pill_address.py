"""A tag pill links /labels/<space>?tag=<tag>: it opens the space's page filtered by that tag (it used to drop the tag)."""

from src import db
from src.routers import label_pages


def test_a_space_address_keeps_the_picked_tag(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as conn:
        db.ensure_group(conn, "Work")
        moved = label_pages.label_page("Work", tag="Client A", conn=conn)
        assert moved.headers["location"] == "/groups/Work?tag=Client%20A"
        assert label_pages.label_page("Work", conn=conn).headers["location"] == "/groups/Work"
