import logging

from django.template.context_processors import csp
from django.urls import reverse
from django.utils.safestring import mark_safe

from netbox.plugins import PluginTemplateExtension

from . import colors, css, custom_colors, fonts, logos
from .models import FontFile, Theme

logger = logging.getLogger('netbox_theme')


class ThemeHead(PluginTemplateExtension):
    """
    The saved theme's CSS on every page (models=None: head() is only offered
    for every page). Nothing at all without a saved theme, so NetBox then
    looks exactly as shipped.
    """
    def head(self):
        try:
            if self.on_editor():
                return ''  # The editor draws the colors being edited instead.
            theme = Theme.current()
            if theme is None:
                return ''
            return self.render('netbox_theme/inc/head.html', extra_context={
                'csp_nonce': self.csp_nonce(),
                # Values are validated #rrggbb colors (colors.complete), safe in CSS.
                'light_variables': mark_safe(colors.css_variables(theme.colors('light'))),
                'dark_variables': mark_safe(colors.css_variables(theme.colors('dark'))),
                **self.logo_urls(theme),
                'favicon': self.favicon_url(theme),
                'edition_css': css.edition(theme.edition, theme.edition_text),
                'login_css': css.login_message(theme.login_message),
                'site_title': theme.site_title,
                'logo_size_css': css.logo_size(theme.logo_height, theme.logo_margin_top, theme.logo_margin_bottom),
                **self.font_context(theme.typography),
                'netbox_palette_text': css.netbox_palette_text(),
                'custom_color_css': mark_safe(custom_colors.css(custom_colors.stored(theme))),
            })
        except Exception:
            # A page never breaks over colors.
            logger.exception('netbox_theme: could not apply the theme')
            return ''

    def on_editor(self):
        match = getattr(self.context.get('request'), 'resolver_match', None)
        return bool(match) and match.view_name == 'plugins:netbox_theme:theme'

    def csp_nonce(self):
        """Lets the inline script and styles run under a Content Security Policy (NetBox 4.8 and later)."""
        nonce = csp(self.context['request'])['csp_nonce']
        return '' if nonce is None else nonce

    @staticmethod
    def logo_url(theme, slot):
        if not theme.logo_field(slot):
            return ''
        return f"{reverse('plugins:netbox_theme:logo', args=[slot])}?v={theme.version}"

    @staticmethod
    def favicon_url(theme):
        if not theme or not theme.has_image('favicon'):
            return ''
        return f"{reverse('plugins:netbox_theme:favicon')}?v={theme.version}"

    @staticmethod
    def font_url(font):
        return f"{reverse('plugins:netbox_theme:font', args=[font.pk])}?v={font.version}"

    @classmethod
    def font_context(cls, typography):
        """@font-face rules and `--nbt-*` font variables for inc/head.html."""
        variables = fonts.css_variables(typography or {}, FontFile.uploaded_roles())
        return {
            'font_faces': mark_safe(fonts.font_faces(FontFile.listed(), cls.font_url)),
            'font_variables': mark_safe(' '.join(f'{name}: {value};' for name, value in variables.items())),
        }

    @classmethod
    def logo_urls(cls, theme):
        """{'logo_<slot>': url or ''} for inc/head.html."""
        return {f'logo_{slot}': cls.logo_url(theme, slot) if theme else '' for slot in logos.SLOTS}


template_extensions = [ThemeHead]
