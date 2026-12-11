# AFH website

https://agentflowharness.com — plain HTML/CSS/JS, no build step. Three.js draws the 3D sea, GSAP (and on the
home page ScrollTrigger and Lenis) drives the motion. All from CDNs.

## The look: AFH One

The site wears the same look as the Windows app and the phone app, and `one.css` is where that is said. It is
loaded last on every page:

- **Soft cards:** a quiet fill and no frame. Only keys and pills float, on a soft shadow.
- **The key:** the main action is an ink (or white) pill, never a colour.
- **The accent** only says "this needs you" or "this is selected".
- **The strand:** the logo's three colours as one thin line, never as a wash.
- **One face:** Geist (IBM Plex Sans Arabic for Arabic), Geist Mono for code and clocks.
- Pictures of the app keep a thin edge, so a dark window still reads on a dark page.

The 3D place is a calm sea at night with the AFH mark standing in it (`js/world.js`, `world.css`). It is night
in both themes, so what floats over it is dark glass. It is drawn in one plain pass: no post-processing.

## Pages

Clean addresses: nginx serves `/features` from `features.html`.

- `index.html` — home: the flight around the mark, then the app, models, features, modes, Rafiq, the phone,
  the film and the download (`home.css`, `js/home.js`, `js/promo.js`)
- `features.html`, `download.html`, `changelog.html`, `plugins.html`, `cli.html`, `privacy.html`, `404.html` —
  `pages.css` (the store adds `store.css`, `js/store.js`)
- `rafiq.html` — Rafiq's own page (`rafiq.css`, `js/rafiq3d.js`, `js/rafiq-cast.js`)
- `docs.html` (the guide) and `api.html` (API reference) — `docs.css`, `js/docs.js`
- `account.html`, `computers.html`, `dashboard.html`, `chat.html`, `admin.html` — the signed-in pages

Shared by every page:

- `site.css` — tokens, header, footer, buttons; then the page's own file, then `world.css`, then `one.css`
- `js/layout.js` — the header, phone menu and footer (pages hold `<header data-nav>` and
  `<footer data-footer>`), entrance animations (`data-reveal`), and the current release read from
  `downloads/latest.yml` (fills `data-version`, `data-size`, `data-date`, `data-file` and the
  `data-download` links). It also sizes the footer's big name to its box, so the whole name always shows.
- `js/theme.js` — light and dark

## Pictures

Everything in `assets/` is a picture of the real app in the AFH One look, in English:

- `win-*.webp` — the Windows app in each interface, dark and light; `crop-*.webp` are parts of it
- `ph-*.webp` — the phone app (made by `app/test/shots_test.dart` with `AFH_SHOT_LANG=en`)
- `tui-*.png` — the terminal app
- `promo-poster-*.webp` — the film's first frame, per language; the film itself lives in `downloads/video/`
- `social.png` — the share picture (1200×630)

When the app's look changes, retake them; never keep a picture of an older design.

## Data

- `data/providers.json` — the provider directory (the relay and the site's chat read it). Rebuild it when the
  provider catalogue or the bundled models.dev snapshot changes: `python scripts/website-data.py`
- `sdk/` — copies of `sdk/python/afh_sdk.py` and `sdk/js/afh.mjs`; copy them again when they change
- `changelog.html` — `python scripts/site-changelog.py` writes it from `CHANGELOG.md`

## Preview and publish

    python scripts/preview-website.py        # http://127.0.0.1:5520/, same clean URLs as nginx

Publishing a release: copy `desktop/dist/AFH-Setup-<version>.exe` and `latest.yml` into
`downloads/` (not committed), then `powershell -ExecutionPolicy Bypass -File scripts/deploy-website.ps1`.
The app's updater reads `downloads/latest.yml`, so every installed copy picks the release up.
