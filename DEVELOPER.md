# Developer guide

How the plugin works and why, for anyone changing it.

## Data

`models.Theme` is one row (pk 1): a name, `light` and `dark` (token →
`#rrggbb`), a logo per mode and a favicon, stored as `data:` URIs. No row means
NetBox's own look; *Restore NetBox defaults* deletes it (`Theme.reset()`).
`Theme.current()` caches the row (or its absence) in NetBox's cache until
it is saved or deleted, for at most five minutes (`CACHE_TIMEOUT`). The cache
is cleared after the transaction commits (`clear_cache_on_commit()`), so a
page loaded during a save cannot put the old theme back. The cached theme has
its images deferred and only knows which exist (`has_image()`), so large logos
do not slow every page down; the editor and export read `Theme.saved()`.

It is a plain Django model, not a NetBoxModel: a setting, with no list, REST
API or change approval. The views log who saved, imported or restored it
(`views.log_change()`).

Logos live in the database rather than `MEDIA_ROOT` so every NetBox
container serves them without shared storage and exports carry them.
`logos.sniff()` decides the type from the content, never the file name.
The favicon (`Theme.favicon`) is stored the same way; `sniff(icon=True)`
also accepts ICO. `inc/head.html` adds a `<link rel="icon">` after NetBox's
own (the last one wins) and `views.FaviconView` serves it like a logo.
`views.LogoView` serves logos with a year-long cache (URLs carry
`?v=<save time>`) and a `sandbox` Content-Security-Policy, so an SVG opened
directly cannot run scripts (in `<img>` it never can).

## Colors

`colors.GROUPS` lists the tokens the editor shows; `colors.NETBOX` holds
NetBox 4.7's own values for them (read from `netbox.css`), and
`colors.PRESETS` the presets. Tokens added later (top bar, card header,
table header and text, form fields) are derived in `colors.complete()` from
the token they used to share (`_DERIVED`) when a saved theme or import lacks
them, so older themes keep their look; the button colors follow the nearest
status color (`_BUTTONS_DERIVED`); presets list only what they change
and go through the same function. Every value is validated as `#rrggbb` before
it reaches CSS (`colors.complete()` on output, `colors.validate()` on
import, a regex on the form).

`template_content.ThemeHead.head()` adds `inc/head.html` to every page's
`<head>` when a theme is saved:

1. `--nbt-<token>`, `--nbt-<token>-rgb` and `--nbt-<token>-on` (dark or
   white text for that color as a background, `colors.readable_text()`),
   for light mode on `:root` and for dark mode on `html[data-bs-theme=dark]`.
2. `inc/theme.css`, which maps those onto NetBox's (Tabler's) variables
   under `html[data-bs-theme]`, so the current mode's values apply. Shades
   (`*-text-emphasis`, `*-bg-subtle`, link hover...) are `color-mix()`es
   with the page background and text, so they suit either mode.
3. The logos, swapped with `content: url(...)`: the sidebar's
   `.navbar-brand-image` and the login page's `img.logo` (`hide-theme-dark`
   is the light mode image, `hide-theme-light` the dark one). Slots are
   `logos.SLOTS`; a dark slot falls back to its light one (`Theme.logo()`).
4. The edition label (`css.edition()`): hidden with
   `display: none`, or replaced by shrinking NetBox's text to `font-size: 0`
   and adding the custom text with `::after`. The text goes through
   `css_string()`, which escapes everything but letters and digits.

   The login message (`css.login_message()`) is added the same way, with
   `::after` on the login page's logo block, `white-space: pre-line` keeping
   line breaks.
   The site title goes out with `json_script`; a small script replaces the
   ` | NetBox` end of `document.title` and watches `<title>` for HTMX swaps.

5. Logo height and spacing (`css.logo_size()`).
6. Custom colors (`custom_colors.css()`): `--nbt-w-<slug>` per mode and a
   `.text-bg-nbt-<slug>` rule each.

Inline styles and scripts carry NetBox 4.8's Content Security Policy nonce
(`csp_nonce`), which is empty on 4.7.

`head()` never raises: on any error the page is drawn without the theme.

## Fonts

Fonts are chosen per role (body text, headings, code), each from a source:
NetBox's, a system stack, or the role's uploaded files (`fonts.SOURCES`).
Uploads go into fixed slots (`fonts.SLOTS`): body text Regular, Medium,
Bold, Italic (the weights NetBox's CSS uses: 400, 500, 600 and rare italic),
one file for headings and one for code. Every file of a role is declared
under one family, `nbt-<role>`, with a weight range per slot
(Regular 100-449, Medium 450-549, Bold 550-900), so the browser draws a
missing slot from the nearest file; a variable font covers 100-900. What a
file calls its own family does not matter.

`models.FontFile` (database, like logos; one per role and slot) is served
by `views.FontView` with a year-long cache. `fonts.read()` checks the format
by its magic bytes and reads family, weight, style and `fvar` from TTF, OTF
and WOFF tables (WOFF2 needs Brotli, so its values come from the file name);
they are only shown to the user (`detected`). Only the `name`, `OS/2` and
`head` tables are read (`fonts.READ_TABLES`); in a WOFF they are inflated
with a 1 MB cap (`MAX_TABLE_BYTES`), so a small upload cannot expand into a
large one in memory. Any other table is only checked for presence.
`FontFile.listed()` caches plain `FontRecord`s, not model instances, under a versioned key
(`CACHE_VERSION`, bump it when a model changes).

A role that gets its first upload while it still has NetBox's font switches
to the upload (`ThemeForm.with_new_fonts_in_use()`). `Theme.typography`
holds `fonts.SETTINGS`; `fonts.css_variables()` emits a `--nbt-*` variable
only for settings that differ from NetBox's, and the font section of
`inc/theme.css` maps them onto Tabler's variables and heading rules, falling
back to NetBox's values. With `match_size` (on by default) a custom font gets
CSS `font-size-adjust` set to the x-height ratio of the NetBox font it
replaces (`fonts.NETBOX_ASPECT`: Inter 0.545, Roboto Mono 0.528, read from
their `OS/2.sxHeight`), so its lower case letters are as tall as NetBox's;
Material Design Icons are excluded. The editor's script sets the same
variables inline.

## Custom colors and status colors

`custom_colors.py`: named colors, used by widgets and statuses as
`nbt-<slug>`. Color packs (Adobe Swatch Exchange, .ase) are read in the
editor's script (`aseSwatches()`): RGB, CMYK (simple conversion, no color
profile), Gray and Lab swatches become rows like *Add Color* makes, so the
server only ever sees the usual form fields.

A dashboard widget's color is a name NetBox puts in a class:
`card-header text-bg-{{ widget.color }}`. `custom_colors.install()` (from
`ready()`) replaces the `color` field's choices on
`extras.dashboard.forms.DashboardWidgetForm` (the add form shares the same
field object) with a callable: NetBox's own list plus a *Theme* group of
`nbt-<slug>` values, read from the saved theme each time a form is built or
validated. A widget whose color was deleted keeps `nbt-<slug>` and draws an
uncolored header. Slugs never change after a color is added, so renaming
keeps widgets' colors.

A status badge's color comes from its ChoiceSet's `colors` map
(`get_status_color()` returns `DeviceStatusChoices.colors.get(status)`;
tables and object pages use it). `statuses.install()` (from `ready()`)
replaces the map of every loaded `*StatusChoices` with `ThemedColors`, a dict
whose `get()` and `[]` return the theme's color for that status value
first. The theme's map is read once per request (kept on the request).
Every app's models (and so their choice sets) are imported before any
`ready()` runs, so plugins' statuses are covered whatever their order.

## Change action colors

The changelog's Create / Update / Delete badges are `text-bg-<color>` with
the color from `ObjectChangeActionChoices.colors` (`ObjectChange.get_action_color()`;
netbox-change-approval reads the same map). `actions.install()` (from
`ready()`) wraps it in `ThemedActionColors`, which returns `nbta-<action>`
while a theme is saved (checked once per request) and NetBox's color
otherwise. `inc/theme.css` draws `.text-bg-nbta-<action>` from the
`action_*` tokens. The `nbta-` prefix never clashes with custom colors
(`nbt-<slug>`).

## NetBox internals this depends on

`ThemeConfig.max_version` stops the plugin loading on an untested NetBox
minor release. On an upgrade, check this table and the CSS below, add the
release to the CI matrix, then raise `max_version` and `min_version` as
needed.

| NetBox internal | Why |
| --- | --- |
| `extras.dashboard.forms.DashboardWidgetForm.base_fields['color']` (a `ChoiceField`) | Widget colors. Missing field: logged, nothing added. |
| `templates/extras/dashboard/widget.html` draws `text-bg-<color>` | Widget colors. |
| `core.choices.ObjectChangeActionChoices.colors` read with `.get()` by `ObjectChange.get_action_color()` | Change action colors. |
| `settings.RELEASE.version` | NetBox 4.8 picks readable text on its named colors itself, so `css.netbox_palette_text()` adds nothing there. |
| Login needed for plugin pages unless marked `login_not_required` (4.8) | Logo, favicon and font URLs, which the login page uses. |
| `utilities.choices.ChoiceSet.colors` read with `.get()` / `[]` by `get_<field>_color()` | Status colors. |

## NetBox CSS this depends on

Check these on every NetBox upgrade; `colors.NETBOX` should match too.

| NetBox CSS | Why |
| --- | --- |
| Tabler `--tblr-*` color variables on `:root` / `[data-bs-theme=dark]` | Overridden by `inc/theme.css`. |
| Colors `netbox.css` writes directly: `.page` and the active page tab (the page background, `!important`), `html` itself, `.btn-primary` text, `.text-secondary` in dark mode, `.card`, `.table thead th` (background and text), `.card-header` in `.page-body`, `.navbar`/`.page-header`, `.text-bg-primary`, `.page-link.active`, `.footer .text-primary`, `.list-group-item.active`, `.status-primary`, `.toast-primary`, tom-select's `.ts-control > div.active`, `tr[data-virtual]`, `.text-bg-<color>` text (always near-white in NetBox; for NetBox's named colors `css.netbox_palette_text()`), button `--tblr-<status>-fg` and icons in colored buttons, focused field borders (`.form-control`, `.form-select`, `.form-check-input`, `.input-group-flat`, tom-select `.focus`), `.btn-link:hover` | Each has a rule in `inc/theme.css`. |
| Action buttons in `utilities/templates/buttons/` drawn as `btn-green` (clone), `btn-yellow` (edit, bulk edit/rename), `btn-red` (delete, bulk delete), `btn-cyan` (import, bookmark, subscribe), `btn-purple` (export); Tabler's `.btn-<color>` built from `--tblr-<color>`, `-fg`, `-darken` | Button tokens, redefined on those buttons only (`inc/theme.css`). |
| Sidebar `.navbar-vertical.navbar-expand-lg` background gradient, `.nav-link-title`, `.nav-link-icon`, `.dropdown-item > a`, `.text-secondary` | Sidebar tokens. |
| Rack elevation SVG variables `--nbx-rack-*` (`static/rack_elevation.css`, inlined into the SVG, which `templates/dcim/inc/rack_elevation.html` loads into `.rack_elevation` with HTMX) | Rack colors follow page background, text, link and muted. |
| Tabler `--tblr-font-sans-serif`, `--tblr-body-font-family`, `--tblr-font-monospace`, `--tblr-body-font-size`, `--tblr-body-line-height`, `--tblr-body-font-weight`, `--tblr-font-weight-bold`, `--tblr-font-weight-headings` | Fonts; fallbacks in `inc/theme.css` are NetBox 4.7's values. |
| `templates/base/layout.html` logo `<img class="navbar-brand-image hide-theme-dark|light">`, `login.html` `<img class="logo hide-theme-dark|light">` | Logo swap. |
| `templates/base/base.html` `<link rel="icon">` before `{% plugin_head %}` | Favicon. |
| `.navbar-vertical.navbar-expand-lg .navbar-brand` padding, `.navbar-brand-image` height | Logo size and spacing. |
| `base/base.html` `<title>... \| NetBox</title>`, `data-netbox-url-name` on `<html>` | Site title; login message only on `login`. |
| `login.html` logo block `.page-center .container-tight > .text-center.mb-4` | Login message. |
| `.netbox-edition` (`base/layout.html`, `login.html`), sidebar `.fs-5` (.75rem) and login (.875rem) sizes | Edition label. |
| `setmode.js` sets `data-bs-theme` on `<html>` | Mode selectors; the editor watches it to re-preview. |

## Editor

`views.ThemeView` with `templates/netbox_theme/theme.html`. The saved
theme's `head()` is skipped there; the page is drawn in the colors being edited (the form's values go through the same
`inc/head.html`). Its script sets `--nbt-*` inline on `<html>` for the
current mode on every change and when the mode switches; preset buttons only
fill the inputs. Nothing is saved until *Save*.

## Tests

`netbox_theme/tests/`, run from a NetBox checkout:

```bash
python manage.py test netbox_theme
```

CI (`.github/workflows/test.yml`) lints and tests pull requests on the newest
supported NetBox. Run it by hand before a release to test NetBox 4.7.0 too.
Docs-only changes skip it, and a new push cancels the run in progress.

## Lint

`ruff check .` with the settings in `pyproject.toml`.
