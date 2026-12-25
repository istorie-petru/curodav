"""The file tree: notes as their own files, links to real files, and sync removing only what it wrote."""

from fastapi.testclient import TestClient

from src import db, files_tree, main


def _client(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    return TestClient(main.create_app())


def test_sync_writes_read_only_copies_and_removes_only_its_own(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            root = files_tree.root_for(conn)
            assert root == tmp_path / "files"
            first = files_tree.sync(conn)
            assert sorted(p.name for p in root.iterdir()) == sorted(n for n, _ in files_tree.TOP)
            mine = root / "Collections" / "Notes" / "Documents" / "mine.txt"
            mine.write_text("kept")
            loose = root / "Collections" / "Notes" / "loose.txt"
            loose.write_text("was put straight into α")
            stray = root / "Collections" / "Notes" / "not-from-sync.md"
            stray.write_text("kept too")
            again = files_tree.sync(conn)
            assert again["written"] == 0 and again["kept"] == first["written"]
            assert mine.read_text() == "kept" and stray.read_text() == "kept too"
            assert loose.read_text() == "was put straight into α"  # α is the user's: whatever they put in it stays
        assert client.get("/settings/data-maintenance").status_code == 200
        assert client.post("/settings/data-health/file-tree", follow_redirects=False).status_code == 303


def test_notes_become_markdown_and_follow_renames(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path):
        with db.connect(tmp_path / "c.sqlite") as conn:
            db.upsert_notebook_document(conn, {"uid": "n1", "title": "First idea", "blocks": [{"type": "paragraph", "data": {"text": "Hello"}}],
                                             "document_type": "note", "note_type": "note", "created_at": "2026-11-28T00:00:00", "updated_at": "2026-11-28T00:00:00"})
            files_tree.sync(conn)
            path = tmp_path / "files" / "Collections" / "Notes" / "Unfiled" / "First idea.md"
            assert "Hello" in path.read_text() and path.stat().st_mode & 0o200  # the note's own file, not a read-only copy
            db.set_notebook_title(conn, "n1", "Better idea")
            files_tree.sync(conn)
            assert not path.exists() and (path.parent / "Better idea.md").is_file()


def test_notes_and_books_group_by_space_and_tag(monkeypatch, tmp_path):
    from src import tags

    with _client(monkeypatch, tmp_path):
        with db.connect(tmp_path / "c.sqlite") as conn:
            for uid, title in (("n1", "Thesis plan"), ("n2", "Loose note")):
                db.upsert_notebook_document(conn, {"uid": uid, "title": title, "blocks": [], "document_type": "note", "note_type": "note",
                                                 "created_at": "2026-11-28T00:00:00", "updated_at": "2026-11-28T00:00:00"})
            tags.add_tag(conn, "Dissertation", space="Work")
            tags.set_object_tags(conn, "notebook", "n1", ["Dissertation"])
            conn.commit()
            files_tree.sync(conn)
            notes = tmp_path / "files" / "Collections" / "Notes"
            assert (notes / "Work" / "Dissertation" / "Thesis plan.md").is_file() and not (notes / "Work" / "Thesis plan.md").exists()  # only in the folder it belongs to
            assert (notes / "Unfiled" / "Loose note.md").is_file() and not (notes / "Unfiled" / "Thesis plan.md").exists()
            tags.set_object_tags(conn, "notebook", "n1", [])
            conn.commit()
            files_tree.sync(conn)
            assert (notes / "Work" / "Dissertation" / "Thesis plan.md").is_file()  # a note's file stays where it is (α, 2026-12-17)


def test_real_files_are_linked_locally_and_copied_on_a_server(monkeypatch, tmp_path):
    music_dir = tmp_path.parent / (tmp_path.name + "-Music")  # outside the data folder: what lives inside it is always linked
    music_dir.mkdir()
    (music_dir / "a.flac").write_bytes(b"fLaC")
    monkeypatch.setenv("CC_MUSIC_DIR", str(music_dir))
    monkeypatch.setenv("CC_MODULES", "notebook,library,finance,pineart")
    with _client(monkeypatch, tmp_path):
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
            assert (tmp_path / "files" / "Collections" / "Music").is_symlink()
            monkeypatch.setenv("CC_DEPLOY_MODE", "production")
            monkeypatch.setenv("CC_FILES_DIR", str(tmp_path / "server-files"))
            files_tree.sync(conn)
            copied = tmp_path / "server-files" / "Collections" / "Music"
            assert not copied.is_symlink() and (copied / "a.flac").read_bytes() == b"fLaC"
            assert (music_dir / "a.flac").exists()


def test_paths_cannot_leave_the_root(tmp_path):
    assert files_tree.safe_join(tmp_path, "../etc/passwd") is None
    assert files_tree.safe_join(tmp_path, "Collections/Notes/a/../../..") is None
    assert files_tree.safe_join(tmp_path, "Collections/Notes/x.txt") == tmp_path / "Collections" / "Notes" / "x.txt"
    assert files_tree.kind_of("System/Vault/a") == files_tree.PROTECTED and files_tree.kind_of("Collections/Notes/b") == files_tree.OWN


def test_the_explorer_shows_the_tree_and_own_folders_take_files(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        root = tmp_path / "files"
        page = client.get("/explorer?folder=files").text
        assert "α" in page and "Applications" not in page and not (root / "Applications").exists()
        for where in ("Collections", "Collections/Library"):  # only the arranged collections take folders
            refused_here = client.post("/explorer/files/new-folder", data={"path": where, "name": "Nope"}, follow_redirects=False)
            assert "error" in refused_here.headers["location"] and not (root / where / "Nope").exists()
        assert client.post("/explorer/files/new-folder", data={"path": "Collections/Notes/Documents", "name": "Work"}, follow_redirects=False).status_code == 303
        assert client.post("/explorer/files/new-folder", data={"path": "Collections/Notes/Documents/Work", "name": "Drafts"}, follow_redirects=False).status_code == 303
        assert (root / "Collections" / "Notes" / "Documents" / "Work" / "Drafts").is_dir()
        client.post("/explorer/files/upload", data={"path": "Collections/Notes/Documents/Work/Drafts"}, files={"files": ("plan.txt", b"step one", "text/plain")})
        assert (root / "Collections" / "Notes" / "Documents" / "Work" / "Drafts" / "plan.txt").read_bytes() == b"step one"
        listing = client.get("/explorer?folder=files:Collections/Notes/Documents/Work/Drafts").text
        assert "plan.txt" in listing and "Upload files" in listing
        opened = client.get("/explorer/files/open", params={"path": "Collections/Notes/Documents/Work/Drafts/plan.txt"})
        assert opened.text == "step one" and opened.headers["x-content-type-options"] == "nosniff" and opened.headers["content-security-policy"].startswith("sandbox")
        client.post("/explorer/files/rename", data={"path": "Collections/Notes/Documents/Work/Drafts/plan.txt", "name": "plan v2.txt"})
        assert (root / "Collections" / "Notes" / "Documents" / "Work" / "Drafts" / "plan v2.txt").is_file()
        assert client.post("/explorer/delete", json={"items": [{"type": "file", "uid": "Collections/Notes/Documents/Work/Drafts/plan v2.txt"}]}).json()["deleted"] == 1
        assert not (root / "Collections" / "Notes" / "Documents" / "Work" / "Drafts" / "plan v2.txt").exists() and any((root / "System" / "Bin").rglob("plan v2.txt"))
        refused = client.post("/explorer/files/new-folder", data={"path": "System", "name": "x"}, follow_redirects=False)
        assert "error" in refused.headers["location"] and not (root / "System" / "x").exists()
        assert client.get("/explorer/files/open", params={"path": "../c.sqlite"}).status_code == 404
        stamp = next((root / "System" / "Bin").iterdir()).name
        assert client.get("/explorer/files/open", params={"path": f"System/Bin/{stamp}/plan v2.txt"}).status_code == 404


def test_the_tree_has_the_disk_root_and_home_takes_dropped_files(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            conn.execute("INSERT INTO label_groups (name) VALUES ('Work')")
            conn.commit()
            files_tree.sync(conn)
        page = client.get("/explorer?folder=files").text
        assert "data-tree-nodes" in page and "folder=files%3AApplications" not in page and "folder=spaces" not in page
        assert "folder=files%3ACollections%2FNotes%2FDocuments" in page  # α is a volume: its folders are filled in
        assert "data-upload-path" not in client.get("/explorer?space=Work").text  # spaces show data by space and tag; files live in α
        home = client.get("/explorer?folder=files:Collections/Notes").text
        assert 'data-upload-path="Collections/Notes"' in home and "explorer-dropzone" in home
        done = client.post("/explorer/files/upload", data={"path": "Collections/Notes"}, files=[("files", ("a.txt", b"A", "text/plain")), ("files", ("b.txt", b"B", "text/plain"))],
                           headers={"X-Requested-With": "fetch"})
        assert done.json() == {"ok": True, "saved": ["Collections/Notes/a.txt", "Collections/Notes/b.txt"]}
        client.post("/explorer/files/new-folder", data={"path": "Collections/Notes/Documents", "name": "Old"})
        assert 'data-upload="Collections/Notes/Documents/Old"' in client.get("/explorer?folder=files:Collections/Notes/Documents").text
        moved = client.post("/explorer/files/move", json={"paths": ["Collections/Notes/a.txt"], "to": "Collections/Notes/Documents/Old"}).json()
        assert moved["moved"] == 1 and (tmp_path / "files" / "Collections" / "Notes" / "Documents" / "Old" / "a.txt").is_file()
        assert client.post("/explorer/files/move", json={"paths": ["Collections/Notes/b.txt"], "to": "Applications"}).status_code == 400
        assert client.post("/explorer/delete", json={"items": [{"type": "file", "uid": "Collections/Notes"}]}).json()["deleted"] == 0  # α itself stays


def test_viewers_open_by_kind_and_save_only_own_files(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        own = tmp_path / "files" / "Collections" / "Notes" / "Documents" / "Work"
        own.mkdir(parents=True, exist_ok=True)
        (own / "a.md").write_text("# Title\n")
        (own / "p.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
        (own / "v.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
        (own / "t.tex").write_text("\\section{A}\n")
        (tmp_path / "files" / "System" / "x.txt").write_text("locked")
        text = client.get("/explorer/files/view", params={"path": "Collections/Notes/Documents/Work/a.md"}).text
        assert "data-md-file" in text and 'data-md="file"' in text and "data-ce-save" in text and "data-code-editor" not in text
        code = client.get("/explorer/files/view", params={"path": "Collections/Notes/Documents/Work/t.tex"}).text
        assert "data-code-editor" in code and 'data-lang="latex"' in code and "codemirror.bundle.js" in code
        assert "data-image-viewer" in client.get("/explorer/files/view", params={"path": "Collections/Notes/Documents/Work/p.png"}).text
        assert "data-video-viewer" in client.get("/explorer/files/view", params={"path": "Collections/Notes/Documents/Work/v.mp4"}).text
        locked = client.get("/explorer/files/view", params={"path": "System/x.txt"}).text
        assert "data-readonly" in locked and "data-ce-save" not in locked
        assert client.post("/explorer/files/save-text", json={"path": "Collections/Notes/Documents/Work/a.md", "text": "# New\n"}).json() == {"ok": True}
        assert (own / "a.md").read_text() == "# New\n"
        assert client.post("/explorer/files/save-text", json={"path": "System/x.txt", "text": "no"}).status_code == 400
        png = b"\x89PNG\r\n\x1a\n" + b"\x01" * 30
        saved = client.post("/explorer/files/save-image", data={"path": "Collections/Notes/Documents/Work/p.png", "mode": "copy"}, files={"file": ("picture", png, "image/png")}).json()
        assert saved["path"] == "Collections/Notes/Documents/Work/p (edited).png" and (own / "p (edited).png").read_bytes() == png
        assert client.post("/explorer/files/save-image", data={"path": "Collections/Notes/Documents/Work/p.png", "mode": "replace"}, files={"file": ("picture", b"<svg/>", "image/svg+xml")}).status_code == 400
        listing = client.get("/explorer?folder=files:Collections/Notes/Documents/Work").text
        assert 'data-viewer="text"' in listing and 'data-viewer="image"' in listing


def test_books_and_pdfs_open_in_the_one_reader_inside_the_explorer(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        own = tmp_path / "files" / "Collections" / "Notes" / "Documents" / "Work"
        own.mkdir(parents=True, exist_ok=True)
        (own / "b.epub").write_bytes(b"PK\x03\x04")
        (own / "d.pdf").write_bytes(b"%PDF-1.4")
        moved = client.get("/explorer/files/view", params={"path": "Collections/Notes/Documents/Work/b.epub"}, follow_redirects=False)
        assert moved.status_code == 303 and moved.headers["location"] == "/explorer/open/Collections/Notes/Documents/Work/b.epub"
        assert client.get("/explorer/files/read", params={"path": "Collections/Notes/Documents/Work/d.pdf"}, follow_redirects=False).headers["location"] == "/explorer/open/Collections/Notes/Documents/Work/d.pdf"
        page = client.get("/explorer/open/Collections/Notes/Documents/Work/d.pdf")
        assert "data-book-reader" in page.text and "data-file-only" in page.text and 'data-kind="pdf"' in page.text
        assert "data-explorer-frame" in page.text and 'aria-current="page">d.pdf' in page.text and "sidebar-explorer-tree" in page.text
        assert "blob:" in page.headers["content-security-policy"] and page.headers["x-frame-options"] == "DENY"
        assert "data-reader-bookmark title" not in page.text and "reader-pop-colors" not in page.text
        assert client.get("/explorer").headers["x-frame-options"] == "DENY"
        assert client.get("/explorer/files/read", params={"path": "Collections/Notes/Documents/Work/../../../c.sqlite"}).status_code == 404
        assert client.get("/explorer/open/Collections/Notes/Documents/Work/nothing.pdf").status_code == 404


def test_pictures_and_text_open_in_their_viewer_over_the_folder(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        own = tmp_path / "files" / "Collections" / "Notes" / "Documents" / "Work"
        own.mkdir(parents=True, exist_ok=True)
        (own / "t.txt").write_text("hi")
        (own / "x.bin").write_bytes(b"\x00")
        page = client.get("/explorer/open/Collections/Notes/Documents/Work/t.txt").text
        assert 'data-opened="Collections/Notes/Documents/Work/t.txt"' in page and 'id="explorer"' in page and "folder=files%3ACollections%2FNotes%2FDocuments%2FWork" in page
        other = client.get("/explorer/open/Collections/Notes/Documents/Work/x.bin", follow_redirects=False)
        assert other.status_code == 303 and "download=1" in other.headers["location"]


def test_the_bin_folder_restores_and_deletes_for_good(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        root = tmp_path / "files"
        (root / "Collections" / "Notes" / "Documents" / "Work").mkdir(exist_ok=True)
        for name in ("keep.txt", "gone.txt"):
            client.post("/explorer/files/upload", data={"path": "Collections/Notes/Documents/Work"}, files={"files": (name, b"x", "text/plain")})
            client.post("/explorer/delete", json={"items": [{"type": "file", "uid": f"Collections/Notes/Documents/Work/{name}"}]})
        # The Bin is reached from the folder tree only (no second Bin button since the 2026-12-11 layout audit).
        assert 'data-title="Bin"' in client.get("/explorer?folder=files:System").text
        window = client.get("/explorer/files/bin").text
        assert "keep.txt" in window and "gone.txt" in window and "Collections/Notes/Documents/Work" in window
        ids = {p.name: p.parent.name for p in (root / "System" / "Bin").rglob("*.txt")}
        assert "Restored" in client.post(f"/explorer/files/bin/{ids['keep.txt']}/restore", follow_redirects=False).headers["location"]
        assert (root / "Collections" / "Notes" / "Documents" / "Work" / "keep.txt").is_file()
        client.post(f"/explorer/files/bin/{ids['gone.txt']}/purge")
        assert not any((root / "System" / "Bin").rglob("gone.txt")) and 'data-type="binned"' not in client.get("/explorer/files/bin").text
        assert "error" in client.post("/explorer/files/bin/.x/purge", follow_redirects=False).headers["location"]


def test_pictures_show_as_small_thumbnails_in_the_list(monkeypatch, tmp_path):
    import io

    from PIL import Image

    png = io.BytesIO()
    Image.new("RGB", (900, 600), "red").save(png, format="PNG")
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        (tmp_path / "files" / "Collections" / "Notes" / "Documents" / "Work").mkdir(exist_ok=True)
        client.post("/explorer/files/upload", data={"path": "Collections/Notes/Documents/Work"}, files={"files": ("red.png", png.getvalue(), "image/png")})
        listing = client.get("/explorer?folder=files:Collections/Notes/Documents/Work").text
        assert "/explorer/files/thumbnail?path=Collections%2FNotes%2FDocuments%2FWork%2Fred.png" in listing
        small = client.get("/explorer/files/thumbnail", params={"path": "Collections/Notes/Documents/Work/red.png", "size": 128})
        assert small.status_code == 200 and max(Image.open(io.BytesIO(small.content)).size) == 128
        assert client.get("/explorer/files/thumbnail", params={"path": "../c.sqlite"}).status_code == 404


def test_the_upload_window_lists_files_and_sends_nothing_by_itself(monkeypatch, tmp_path):
    """István 2026-12-21: files are listed first; Upload sends them."""
    with _client(monkeypatch, tmp_path) as client:
        html = client.get("/explorer/files/upload", params={"path": "Collections/Notes"}, headers={"X-Requested-With": "fetch"}).text
        assert 'kind="upload"' in html and "<cd-uploads" in html and 'max="' in html
        assert 'name="path" value="Collections/Notes"' in html


def test_a_link_is_not_made_again_when_its_folder_changes_and_passes_together_do_not_fail(monkeypatch, tmp_path):
    """A backup made in System/Backups changed the link's digest, so the next pass removed the link and made it again; two passes
    doing that at once failed, and the second pass of the test above wrote it again when the start backup landed in between."""
    import threading

    with _client(monkeypatch, tmp_path):
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
            link = files_tree.root_for(conn) / "System" / "Backups"
            assert link.is_symlink()
            (tmp_path / "bk" / "new-backup.gz").write_bytes(b"x")
            assert files_tree.sync(conn)["written"] == 0
        problems = []

        def one():
            try:
                with db.connect(tmp_path / "c.sqlite") as c:
                    files_tree.sync(c)
            except Exception as exc:  # noqa: BLE001
                problems.append(exc)

        passes = [threading.Thread(target=one) for _ in range(4)]
        for p in passes:
            p.start()
        for p in passes:
            p.join(30)
        assert problems == [] and link.is_symlink()
