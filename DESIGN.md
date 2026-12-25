# CloudForge design

The interface follows the Vercel look: near-white canvas, black ink, hairline borders, Geist type, and colour only where it means something. The tokens live in `:root` in `frontend/src/styles.css`, and `frontend/src/test/theme.test.ts` checks their contrast.

## Colour

| Token | Value | Use |
| --- | --- | --- |
| `--canvas` | `#fafafa` | Page background |
| `--surface` | `#ffffff` | Cards, inputs, bars |
| `--surface-3` | `#f2f2f2` | Hover and selected rows |
| `--ink` | `#171717` | Headings, primary buttons |
| `--body` | `#4d4d4d` | Paragraphs |
| `--muted` | `#666666` | Hints and labels. Vercel's `#8f8f8f` is too faint for small text |
| `--line` | `#ebebeb` | 1px borders |
| `--link` | `#0761d1` | Links, success, done |
| `--amber` | `#8f4700` | Warnings |
| `--danger` | `#c50000` | Errors and destructive actions |
| `--live` | `#6a21b8` | Resources that exist in AWS |

Simulated data is always neutral grey, so it never looks like a live result. The gradient appears once, behind the landing page example.

## Type

Geist for text and Geist Mono for code, both self-hosted. Page titles are 32px, card titles 18 to 20px, body 14px, and nothing is smaller than 12px. Weights are 400, 500 and 600. Headings use tight tracking.

## Shape and layout

- 6px radius on buttons and inputs, 12px on cards. Full pills are only for landing page buttons and badges.
- Borders first. Shadows are for panels that float over the page.
- The workspace has one top bar. Project pages all start with the same breadcrumb and tabs.
- One primary (black) button per section.
- A deployment goes Configure, Review, Deploy. The form only starts dry runs; going live happens from a reviewed plan, after a confirmation.
- Charts use `#0761d1` first and `#eb6834` second, with one scale per chart. A failed check leaves a gap.
- Optional settings go in a closed `details.advanced` block.

## Words

- Say what happens, in plain English. Keep terms like Holt, EWMA and gate names on the Evidence page.
- Never show a status the app has not checked.
- Label simulated and estimated numbers as such.
- Say when something creates billable AWS resources.
