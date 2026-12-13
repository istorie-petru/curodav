# Fonts a document's look can choose

Texign's own faces stay IBM Plex (from TeX Live). These are extra choices in a document's look (2026-12-12): Literata
with Noto Sans, and Inter. They are static instances (Regular, Italic, SemiBold, SemiBold Italic) cut from the variable
fonts in google/fonts with fontTools' instancer (Literata at opsz 12, Inter at opsz 14, Noto Sans at width 100). All under
the SIL Open Font License 1.1 (the OFL-*.txt files). tools/texign-build puts this folder on TTFONTS, so LuaLaTeX finds
them by file name.
