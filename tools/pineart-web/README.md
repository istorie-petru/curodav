# Pineart's screens

The web frontend of Pineart, ported onto Curodav. `src/api.ts` answers Pineart's calls with Curodav's art data
(`webapp/src/routers/pineart.py`); the rest is Pineart's own code, with its login, setup, backup and discovery screens
removed and its four libraries replaced (`components/force.ts`, `components/sortable.ts`, `components/cropModal.ts`,
the system font). Pineart is MIT licensed, see `LICENSE.pineart`.

Build after a change, from this folder (needs `npm install` once in `../editor-bundle`):

    node build.mjs

The output in `webapp/src/static/pineart/` is committed; never edit it by hand.
