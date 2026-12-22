# Configuration

Settings go in NetBox's `configuration.py`:

```python
PLUGINS_CONFIG = {
    'netbox_theme': {
        'max_logo_kb': 512,
        'max_font_kb': 2048,
    },
}
```

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `max_logo_kb` | int | `512` | Largest logo or favicon file accepted, in kilobytes (uploads and imports). |
| `max_font_kb` | int | `2048` | Largest font file accepted, in kilobytes (uploads and imports). |

A value that is not a whole number above 0 gives a warning when you run
`manage.py` commands, and the default is used instead.

Everything else is set under **Plugins → Theme**.

## Who changed the theme

Saving, importing and restoring write one line with the username to the
`netbox_theme` logger, at the `INFO` level. NetBox shows only warnings by
default; to keep these lines, add the logger to `LOGGING` in
`configuration.py`:

```python
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {'netbox_theme': {'handlers': ['console'], 'level': 'INFO'}},
}
```

## Permissions

Only superusers open the theme editor, save, restore defaults, export and
import: the theme changes NetBox for everyone, so no permission grants it.
Everyone sees the saved theme and logo; that needs no permission.

## Theme files

*Export* downloads `netbox-theme.json`:

```json
{
  "netbox_theme": 1,
  "name": "Ocean",
  "light": {"primary": "#0b63c5", "...": "..."},
  "dark": {"primary": "#5aa9ff", "...": "..."},
  "logo_light": "data:image/svg+xml;base64,...",
  "logo_dark": "",
  "logo_login_light": "",
  "logo_login_dark": "",
  "favicon": "",
  "logo_height": 32,
  "logo_margin_top": 12,
  "logo_margin_bottom": 12,
  "edition": "netbox",
  "edition_text": "",
  "site_title": "",
  "login_message": "",
  "custom_colors": [{"slug": "brand", "name": "Brand", "light": "#0b63c5", "dark": "#5aa9ff"}],
  "status_colors": {"active": "nbt-brand", "planned": "purple"},
  "typography": {"body_family": "uploaded", "headings_family": "", "mono_family": "system-mono",
                 "base_size": 14, "line_height": 1.43, "headings_weight": 600,
                 "letter_spacing": 0, "headings_letter_spacing": 0, "headings_case": "none",
                 "tabular_numbers": false, "match_size": true},
  "fonts": [{"role": "body", "slot": "regular", "filename": "ExampleSans-Regular.woff2", "data": "<base64>"}]
}
```

*Load theme file* replaces the saved theme:

- **Colors** must be `#rrggbb`; unknown names are ignored. Missing ones follow
  the color they were split from in older versions (the top bar follows the
  card background, buttons follow the status colors), or else get NetBox's.
  The names are in `netbox_theme/colors.py` (`GROUPS`).
- **Logos and the favicon** are checked like uploads. One that is missing or
  empty keeps the saved one.
- **`edition`** is `netbox`, `hidden` or `custom`.
- **Custom colors** keep their `slug`, because dashboard widgets store
  `nbt-<slug>`. A missing slug is made from the name.
- **`status_colors`** gives a status one of NetBox's color names or
  `nbt-<slug>`. Statuses this NetBox does not have are skipped.
- **Font sources** in `typography` are `""` (NetBox's; for headings the body
  font), `uploaded`, `system`, `serif` (body and headings) or `system-mono`
  (code).
- **Font slots** are `regular`, `medium`, `bold` and `italic` for `body`,
  `bold` for `headings` and `regular` for `mono`. A file without a `fonts`
  list keeps the saved font files; a list replaces them.
