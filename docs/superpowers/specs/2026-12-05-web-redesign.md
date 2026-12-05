# Web redesign — "Tide chart"

Goal: replace the default-looking v1.0 UI with a distinctive identity rooted in the demo's world: a coastal Florida agency. Same features, same routes, same accessible names (tests query by role and text). Andrés asked for something riskier, modern, with real transitions.

## Tokens

Color (CSS custom properties in `web/src/styles/tokens.css`):

| Token | Hex | Use |
|---|---|---|
| `--gulf` | `#0B3D45` | ink, rail background, AI panel surface |
| `--gulf-2` | `#13525C` | hover/pressed on gulf surfaces, borders on dark |
| `--shallows` | `#8FE0D3` | drop-target fill, selection, text on gulf |
| `--fog` | `#E8EEEC` | app background |
| `--sand` | `#F6EEDC` | deal tiles, form fields |
| `--signal` | `#FFB21A` | won outcome, focus ring, primary button |
| `--reef` | `#E0503A` | lost outcome, errors, revoked consent |

Text is `--gulf` on light surfaces, `#F3FBF9` on gulf. Never pure black or `#111`.

Type (self-hosted, already installed in `web/node_modules`):
- Display: `@fontsource-variable/big-shoulders-display` ("Big Shoulders Display Variable"). Page titles, stage names, contact name, money amounts on tiles, score. Weights 700–900, tight tracking (-0.01em), never all caps.
- Text/UI: `@fontsource-variable/hanken-grotesk` ("Hanken Grotesk Variable"). Everything else, 15px base, line-height 1.5; `font-variant-numeric: tabular-nums` for money and dates.
- Scale: 13 / 15 / 18 / 24 / 36 / 56 / 96 px. Page title 96px on desktop (56px under 720px).

Radius hierarchy: lanes and panels 20px, tiles 10px, inputs 8px, buttons fully round. No uniform grey card shadow: tiles use a 1px `--gulf` at 12% border; the dragged tile gets a deep teal shadow `0 18px 40px rgba(11,61,69,.28)`.

## Layout

```
+------+-----------------------------------------------------------+
| N    |  [tide image band, 140px, masked fade to fog]              |
| E    |  Oportunidades            (96px Big Shoulders)             |
| X    |  ES/EN toggle, sign out — top right, small                 |
| O    | +---------+ +---------+ +---------+ +---------+           |
|      | |Nuevo    | |Contact. | |Cotizado | |Emitido  |  lanes    |
| Pipe | |▮ level  | |▮        | |▮        | |▮        |           |
| Cont | | tile    | | tile    | | tile    | | tile    |           |
+------+-----------------------------------------------------------+
```

- Rail (88px, `--gulf`): wordmark "Nexo" set vertically (writing-mode: vertical-rl, Big Shoulders 900, 44px, `--shallows`), nav links below with clear active state (signal bar on the left edge). Under 720px the rail becomes a top bar.
- Header band: `web/src/assets/tide-band.webp` as a background, `mask-image` linear fade into `--fog`, title overlaps its lower edge.
- Content left-aligned, max width none for the board (horizontal scroll with scroll-snap per lane), 1100px for contacts pages.

### Pipeline
- Lane: `--fog` slightly darker (`color-mix(in srgb, var(--gulf) 5%, var(--fog))`), 20px radius, 300px wide, header = stage name (Big Shoulders 36px), deal count and total in Hanken 13px. No middle dots: count and total on separate lines.
- Tide gauge: a 6px vertical bar along the lane's left edge, filled from the bottom with `--shallows` in proportion to the lane total / max lane total (`aria-hidden`, information already in text). Animates height when totals change.
- Tile: `--sand`, 10px radius, title in Hanken 600, amount Big Shoulders 28px, expected close small; won tile gets a `--signal` left edge 4px, lost a `--reef` edge and the title struck through at 40% opacity. Drag handle is the whole tile header area (cursor grab), the stage `<select>` stays (keyboard path) styled as a small pill.
- Drop target lane: fill animates to `--shallows` at 35%.

### Contact page
- Two columns ≥ 1000px: left 380px identity (name 56px Big Shoulders, details list, deals, consent), right timeline + AI.
- Timeline: vertical line (2px `--gulf` 20%) with markers per activity type; newest first.
- Consent: one row per channel with a status chip: granted (`--shallows` bg), revoked (`--reef` text, outline), none (outline only).
- AI panel: inverted surface `--gulf`, 20px radius, text light, buttons outlined in `--shallows`; the panel says clearly it is AI. Each new suggestion card reveals with one clip-path wipe (left to right, 420ms). Follow-up textarea on `--gulf-2`.

### Sign-in
- Full-bleed `web/src/assets/shallows-hero.webp` (object-fit cover) on the left 60%; "Nexo" in Big Shoulders 900 at clamp(120px, 18vw, 260px) in `#F3FBF9`, overlapping the image's right edge into the form panel. Right 40% `--fog` with the form. Under 820px: image becomes a 40vh top band.
- On load (once): the image scales from 1.06 to 1 over 1.6s and the wordmark reveals with a clip-path from bottom over 700ms. This is the only non-user-triggered motion in the app.

## Motion (user-triggered)
- Route changes: View Transitions API (`document.startViewTransition`) wrapping navigation where supported; page title crossfades and slides 12px. Fallback: none.
- Moving a deal (select or drag): each tile has `view-transition-name: deal-<id>`; the optimistic update runs inside `startViewTransition` so the tile glides to its new lane (320ms, ease-out). With dnd-kit, use `DragOverlay` for the lifted tile (rotate 2deg, shadow above).
- Language toggle: crossfade of `main` (200ms) via view transition.
- `prefers-reduced-motion: reduce` disables all of the above (instant changes).

## Scrolling (Andrés asked explicitly for great scrolling)
- Board: horizontal `scroll-snap-type: x proximity`, lanes snap at their start; `overscroll-behavior-x: contain`; edge fades (mask-image) on the left/right of the board that appear only when there is more content that way (CSS scroll-driven animation on the board's own `scroll()` timeline, with a static fallback). Lane bodies scroll vertically on their own with sticky lane headers (`position: sticky`, blurred `backdrop-filter` background).
- Header band: scroll-driven parallax (`animation-timeline: scroll(root)`): the tide image moves at ~40% of scroll speed and the 96px page title shrinks to a 36px sticky compact header as the page scrolls (CSS only, `@supports (animation-timeline: scroll())`; fallback is a static header).
- Contact page: timeline items fade/slide in as they enter the viewport with `animation-timeline: view()` (CSS only, subtle: 16px, opacity), and the left identity column is sticky on desktop.
- `scroll-behavior: smooth` for in-page jumps; `scrollbar-gutter: stable`; thin styled scrollbars (`scrollbar-color: var(--gulf-2) transparent`).
- All scroll-driven effects off under `prefers-reduced-motion`.

## Wow, in one place each
The app must stand out, not only work. The memorable moments, in order of importance: (1) the deal tile gliding between lanes with the tide gauges re-leveling; (2) the sign-in hero with the oversized wordmark crossing the photo edge; (3) the header that collapses on scroll over the moving ripples; (4) the AI suggestion wipe-in on the dark panel. Keep everything else quiet.

## Quality floor
Visible focus everywhere (3px `--signal` outline, 2px offset). Contrast AA for all text. Responsive to 360px. No new runtime dependencies beyond the two font packages. CSP unchanged (fonts and images are bundled, same origin).

## Copy
Keep existing i18n keys and visible texts (tests depend on them). Remove " · " separators from rendered text.
