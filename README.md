# netbox-theme

This plugin gives NetBox your organization's look: its colors, logos and
fonts, for every user, in light and dark mode. It is for NetBox admins who
want the site to match their brand without editing files or templates. You
design the theme on a page in NetBox and see the result as you work.

![The theme editor with the Ocean preset](docs/images/editor.png)

## What it does

- **Colors**: start from a preset or set each color, for light and dark mode.
- **Logos and favicon**: your own in the sidebar, on the login page and in
  the browser tab.
- **Fonts**: a system font or your own files for text, headings and code.
- **Custom colors**: named colors for dashboard widgets and statuses, also
  read from a brand color pack (.ase).
- **Status colors**: one badge color per status, on every object type.
- **Texts**: your own browser tab title, login page message and label under
  the logo.
- **Live preview**: the editor shows changes at once; others see them after
  *Save*.
- **Export and load**: the whole theme as one file, for backup or another
  NetBox.
- **Restore**: go back to NetBox's own look with one button.

The theme is the same for everyone; users keep their own light/dark switch.
See [docs/usage.md](docs/usage.md) for the details.

## Requirements

- NetBox 4.7 (tested on 4.7.0 and 4.7.7). On an older or newer NetBox, such as
  4.8, the plugin is skipped with a warning and NetBox starts without it.
- No other plugins.

## Installation

```bash
pip install git+https://github.com/mattivaisanen/netbox-theme.git@v0.3.0
```

Add it to `configuration.py`:

```python
PLUGINS = ['netbox_theme']
```

Create its tables, then restart NetBox:

```bash
python manage.py migrate
```

Superusers find the editor under **Plugins → Theme**. Steps for
netbox-docker are in [docs/installation.md](docs/installation.md).

## Upgrading

Read the [changelog](CHANGELOG.md), install the new version, run the
migrations and restart NetBox:

```bash
pip install --upgrade git+https://github.com/mattivaisanen/netbox-theme.git@v0.3.0
python manage.py migrate
```

## Uninstalling

This deletes the saved theme; *Export* it first if you may want it back.

```bash
python manage.py migrate netbox_theme zero
pip uninstall netbox-theme
```

Then remove it from `PLUGINS` and restart NetBox.

## Documentation

- [Installation](docs/installation.md)
- [Configuration, permissions and theme files](docs/configuration.md)
- [Using the editor](docs/usage.md)
- [Developer guide](DEVELOPER.md)
- [Changelog](CHANGELOG.md)

## License

Apache License 2.0, see [LICENSE](LICENSE).
