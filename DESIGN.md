# CloudForge design

The interface is near-black with one electric yellow. Large, tight Geist headings do most of the work, borders separate things, and every other colour carries a meaning. The high-contrast direction was informed by ClickHouse's published design reference; the layout, copy, and tokens are CloudForge's own. The tokens live in `:root` in `frontend/src/styles.css`, and `frontend/src/test/theme.test.ts` checks their contrast.

## Colour

| Token | Value | Use |
| --- | --- | --- |
| `--canvas` | `#0a0a0a` | Page background |
| `--surface` | `#131313` | Cards, inputs, raised landing sections |
| `--surface-3` | `#242424` | Hover and selected rows |
| `--ink` | `#f7f7f5` | Headings |
| `--body` | `#c4c4c0` | Paragraphs |
| `--muted` | `#a1a19c` | Hints and labels |
| `--line` | `#2a2a29` | 1px borders |
| `--accent` | `#faff69` | Primary action, current step, selection, links |
| `--on-accent` | `#0a0a0a` | Text on yellow |
| `--ok` | `#4ade80` | Passed, done, live and healthy |
| `--amber` | `#fbb040` | Warnings |
| `--danger` | `#ff8a80` | Errors. Solid destructive buttons use `--danger-fill` |
| `--live` | `#7cc0ff` | Resources that exist in AWS |

Yellow never means success. Simulated data is neutral grey, so it never looks like a live result. There are no gradients and no glow.

## Type

Geist for text and Geist Mono for code, both self-hosted. Page titles are 32 to 44px at weight 700, key numbers 28 to 40px, body 14px, and nothing is smaller than 12px. Landing page headings go up to 104px. Labels are in sentence case, not capitals.

## Shape and layout

- 8px radius on buttons and inputs, 12px on cards. Pills are only for status badges.
- Borders first. Shadows are for panels that float over the page.
- Lists of things, such as projects, are full-width rows rather than card grids.
- The workspace has one top bar. Project pages all start with the same breadcrumb and tabs.
- One primary (yellow) button per section.
- A deployment goes Configure, Review, Deploy. The form only starts dry runs; going live happens from a reviewed plan, after a confirmation.
- Charts use `#3987e5` first and `#d95926` second, with one scale per chart. A failed check leaves a gap.
- Optional settings go in a closed `details.advanced` block.

## Landing page

- The cost calculator uses the deployment estimate's own formula. `frontend/src/app/cost.test.ts` fails if the prices drift apart.
- Example reports, route timings, and the scaling drawing are labelled as examples.

## Words

- Say what happens, in plain English. Keep terms like Holt, EWMA and gate names on the Evidence page.
- Never show a status the app has not checked.
- Label simulated and estimated numbers as such.
- Say when something creates billable AWS resources.
