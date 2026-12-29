# e-Ducation visual assets and source package

## Open the prototype
Open index.html directly in a modern browser. No external dependencies or build step.
Alternatively serve the folder with Python: python -m http.server 8000.

## Assets
- assets/hero.webp — exact compressed website hero, 1000 × 750 pixels.
- assets/hero-original.png — original generated educator artwork, 1448 × 1086 pixels.
- assets/icons.svg — complete embedded Lucide sprite.
- assets/icons/ — 51 individual reusable SVG icons, with the associated license.
- styles.css — complete styles including colors, layout, responsive breakpoints, animation.
- app.js — complete browser-local demo behavior, including separate Teach and staff workspaces.
- design-spec.md — design / architecture notes.

Typography uses system-ui and Georgia, serif; there are no external font files.
Course graphics and classroom diagrams are primarily CSS and HTML rather than separate photos.
The icon sprite remains inline in index.html to preserve compatibility with file URLs;
the extracted sprite and individual SVGs are supplied as reusable resources.
This is the previous v7 prototype's asset pack, not a backend or a new set of educational content.
The only photographic artwork used in the exported website is the educator hero.
