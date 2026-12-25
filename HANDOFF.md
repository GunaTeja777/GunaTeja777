# Handoff: profile README

State as of 2026-12-21. Delete this file when you're done with it.

## What's live

| Section | Files | Built by |
| --- | --- | --- |
| Hero ("Kedhar, tokenized") | `assets/hero-{light,dark}.svg`, `assets/hero-narrow-{light,dark}.svg` | `python scripts/build.py` (local, needs Pillow) |
| Projects | plain markdown list in `README.md` | by hand |
| Activity | `assets/training-{light,dark}.svg`, `assets/training-narrow-{light,dark}.svg`, `assets/training.json` | daily Action, `.github/workflows/activity.yml` |

Phones: every `<picture>` lists `(max-width: 600px)` sources first, so GitHub serves the `-narrow` files on phones. GitHub
keeps those `media` rules when it renders the README; that was checked on the branch. The GitHub mobile app was not tested.

## Commands

```bash
python scripts/build.py                    # hero + project cards (needs Pillow)
python scripts/build.py training --cached  # redraw activity cards from assets/training.json, no network
python scripts/test_build.py               # streak + summary tests
node scripts/shots.cjs [slug ...]          # re-take project screenshots into assets/shots/ (needs Playwright + Pillow)
```

`python scripts/build.py training` (needs `GITHUB_TOKEN`) is what the Action runs.

## Project cards: unfinished, yours to take over

- **Not in the README yet.** The README still shows the list.
- **Generator:** `PROJECTS`, `card()` and `cards()` in `scripts/build.py`.
- **Output:** `assets/projects-{light,dark}.svg` (3×2 set) and `assets/projects-narrow-{light,dark}.svg` (2-column binder for phones).
- **Current look:** foil frame, a category word, an art window, a stat badge, a name plate, effect text, chips, a barcode and a sheen animation.
- **Card art:** project screenshots from `assets/shots/<slug>.jpg`, embedded as base64.

**Screenshots** (`assets/shots/`) still need work:
- `21st.jpg` shows broken library icons, because its image hosts were blocked where it was captured.
- `quantumpdf.jpg` has the app's welcome tooltip open.
- `brain.jpg` is the access-key gate.
- Re-take them locally with `node scripts/shots.cjs 21st quantumpdf`.

**Card backgrounds from images (your plan).** Put the images in `assets/cards/` and lay the text over them in the SVG.

**Things to know:**
- **No external images.** GitHub shows README SVGs through `<img>`, which won't load any outside file. Every image has to be embedded as a `data:` URI, so keep the images small (JPEG, about 60 KB each).
- **Don't reuse the Pinterest images.** They're other people's artwork; use your own or licensed art.
- **Keep animation steps at 0.25 s or longer.** Chrome doesn't repaint an SVG `<img>` for a change that starts and ends between two frames. That's why hero rows used to never appear.
- **Use the same `<picture>` block as the hero** to put the set in the README:

```html
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="./assets/projects-narrow-dark.svg">
  <source media="(max-width: 600px)" srcset="./assets/projects-narrow-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="./assets/projects-dark.svg">
  <img alt="Projects as a set of cards" src="./assets/projects-light.svg" width="100%">
</picture>
```

  One image is one link. To keep every project clickable, add a line of project links under the set.

## Activity refresh

- **Stalled:** the scheduled run stopped firing after 2026-11-05, though GitHub lists the workflow as active.
- **Runs on merge now:** pushing a change to `scripts/**` or the workflow file runs the refresh straight away. Editing the workflow file should also make GitHub register the schedule again.
- **Still stalled?** Check the repo's Actions tab for a "disabled" banner, or use **Run workflow**.
- **Expect lower numbers:** the card says 12,447 commits for Nov 2025 to Nov 2026. GitHub search on 2026-12-21 finds 1,011 public commits for that window, so the next refresh will probably show about 1,000. The cause wasn't found; repos deleted or made private would explain it.

## Loose ends

- **Component count:** the README says 118 components, while the `21stdev-my-components` repo description says 361 components and 80 templates.
- **Unused files:** `Assests/` (misspelled) has five, about 2 MB: `elements3.png`, `elements4.png`, `cta_logo.png`, `primary_logo.png` and `footer-personal.svg`. `me.png` and the résumé are used.
- **Hero alt text** mentions DiligenceVault and research collaborations; the image shows neither.
- **Trophies widget** (`github-trophies.vercel.app`) is a third-party service that's often down, and it repeats the Activity stats.
