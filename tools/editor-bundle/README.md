# Editor bundle

Builds `webapp/src/static/notebook/vendor/tiptap.bundle.js`, the Notebook's editor (Tiptap), and
`vendor/codemirror.bundle.js`, the raw Markdown view (CodeMirror 6, `src/raw.js`), which the page loads the first time the
raw view opens. The app itself has no build step: both bundles are built here and the output is committed.

```
npm install
npm test          # round trip of every supported block through the new editor
npm run build
```

The note is still stored as the Editor.js block list; `src/convert.js` maps it to and from the Tiptap document. A note
with content the new editor cannot hold yet opens read-only. Tiptap is the only editor since 5.0.15; Editor.js was removed.

`src/mdformat.js` and `src/mdinline.js` write the editor's document as Curodav Markdown and read it back, rule for rule like
`webapp/src/notebook_markdown.py`; `test/markdown-cases.json` holds the cases both sides must write identically.

`node check-library.mjs /path/to/copy-of-curodav.sqlite` copies the database, brings the copy to the current schema and checks
every note: the editor and the server each write it as Markdown and read it back, and the note must come back the same, with
both writing the same text. Notes that do not are listed with where they differ. It never writes to the given file.

`npm run build:mobile` builds the editor page of the Curodav Notes Android app (`mobile/`) into the app's assets in the
`curodav-android` repository. Run it again after changing the editor or its styles.
