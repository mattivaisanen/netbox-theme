"""
Plugin settings: PLUGINS_CONFIG['netbox_theme'], with defaults from
ThemeConfig.default_settings.
"""
from django.core.checks import Warning, register

from netbox.plugins.utils import get_plugin_config

PLUGIN = 'netbox_theme'
# Every setting is a size limit in kilobytes.
DEFAULTS = {
    'max_logo_kb': 512,
    'max_font_kb': 2048,
}


def _is_valid(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def get_setting(key):
    """The setting, or its default when configuration.py has a wrong value."""
    value = get_plugin_config(PLUGIN, key)
    return value if _is_valid(value) else DEFAULTS[key]


@register()
def check_settings(app_configs, **kwargs):
    """Warns about wrong values. Runs with manage.py commands such as migrate."""
    return [
        Warning(
            f'{PLUGIN}: {key} must be a whole number above 0. The default {default} is used.',
            id=f'{PLUGIN}.W00{number}',
        )
        for number, (key, default) in enumerate(DEFAULTS.items(), start=1)
        if not _is_valid(get_plugin_config(PLUGIN, key))
    ]
