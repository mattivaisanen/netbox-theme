import logging

from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _
from django.views import View

from . import colors, css, custom_colors, fonts, logos, statuses, transfer
from .forms import ThemeForm, ThemeImportForm, field_name
from .models import FontFile, Theme
from .template_content import ThemeHead

# The weight each font slot's sample is drawn in (fonts.SLOTS).
SAMPLE_WEIGHTS = {'regular': 400, 'medium': 500, 'bold': 600, 'italic': 400}
HOME = 'plugins:netbox_theme:theme'

logger = logging.getLogger('netbox_theme')


def log_change(request, action, name=''):
    """Who changed the theme: it is not in NetBox's changelog, being a setting and not an object."""
    logger.info('Theme %s%s by %s', f'{name!r} ' if name else '', action, request.user.get_username())


class ThemeAdminMixin(UserPassesTestMixin):
    """
    The theme changes NetBox for everyone, so only superusers edit it; no
    permission can grant it. Others get 403, anonymous users the login page.
    """
    def test_func(self):
        return self.request.user.is_superuser


class ThemeView(ThemeAdminMixin, View):
    """The editor: presets, a color input per token and mode, logos."""
    template_name = 'netbox_theme/theme.html'

    def get(self, request):
        theme = Theme.saved()
        return self.render(request, ThemeForm(initial=ThemeForm.initial_for(theme)), theme)

    def post(self, request):
        theme = Theme.saved()
        form = ThemeForm(request.POST, request.FILES)
        if not form.is_valid():
            return self.render(request, form, theme)
        with transaction.atomic():
            form.apply(theme or Theme()).save()
            form.save_fonts()
        log_change(request, 'saved', form.cleaned_data['name'])
        messages.success(request, _('The theme was saved.'))
        for role in form.fonts_put_in_use:
            messages.info(request, _('{role}: the uploaded font is now used.').format(role=role))
        return redirect(HOME)

    def render(self, request, form, theme):
        current = {mode: self.form_colors(form, mode) for mode in colors.MODES}
        return render(request, self.template_name, {
            'form': form,
            'theme': theme,
            'columns': [(mode, form.groups(mode)) for mode in colors.MODES],
            'logos': [
                (slot, form[f'logo_{slot}'], form[f'clear_logo_{slot}'],
                 ThemeHead.logo_url(theme, slot) if theme and getattr(theme, f'logo_{slot}') else '')
                for slot in logos.SLOTS
            ],
            'presets': [(slug, label) for slug, label, _colors in colors.PRESETS],
            # For the editor's script.
            'preset_colors': {slug: values for slug, _label, values in colors.PRESETS},
            'editor_config': {
                'darkText': colors.DARK_TEXT, 'lightText': colors.LIGHT_TEXT, 'aspect': fonts.NETBOX_ASPECT,
            },
            # A new custom color starts as NetBox's brand color.
            'new_color': {mode: colors.NETBOX[mode]['primary'] for mode in colors.MODES},
            'import_form': ThemeImportForm(),
            'custom_colors': form.custom_color_rows(),
            'max_custom_colors': custom_colors.MAX_COLORS,
            'status_colors': ('primary', 'secondary', 'success', 'info', 'warning', 'danger'),
            'status_rows': self.status_rows(form),
            # The sample table's badges, drawn in the colors being edited.
            'sample_statuses': [
                (value, label, chosen or default) for value, label, chosen, default in self.status_rows(form)
                if value in ('active', 'planned', 'offline', 'failed')
            ],
            'netbox_colors': statuses.NETBOX_COLORS,
            'custom_color_options': self.valid_custom_colors(form),
            'favicon_upload': (form['favicon'], form['clear_favicon'], ThemeHead.favicon_url(theme)),
            'logo_size': [form[f] for f in ('logo_height', 'logo_margin_top', 'logo_margin_bottom')],
            # The page itself is drawn in the colors being edited.
            'light_variables': mark_safe(colors.css_variables(current['light'])),
            'dark_variables': mark_safe(colors.css_variables(current['dark'])),
            **ThemeHead.logo_urls(theme),
            'favicon': ThemeHead.favicon_url(theme),
            'netbox_palette_text': css.netbox_palette_text(),
            'edition_css': css.edition(form['edition'].value(), form['edition_text'].value() or ''),
            'site_title': (form['site_title'].value() or '').strip(),
            'logo_size_css': self.logo_size_css(form),
            'custom_color_css': mark_safe(custom_colors.css(self.valid_custom_colors(form))),
            # Fonts: saved files, the settings as edited, and what each family select offers.
            'font_weights': fonts.WEIGHTS,
            'font_roles': self.font_roles(form),
            'typography': fonts.with_defaults(form.typography_values()),
            **ThemeHead.font_context(self.typography_values(form)),
        })

    @staticmethod
    def font_roles(form):
        """
        [(role, label, chosen source, [(source, label, CSS stack)],
          [(slot, label, file or None, sample weight, sample style)])]
        for the Fonts card.
        """
        chosen = fonts.with_defaults(form.typography_values())
        files = {(font.role, font.slot): font for font in FontFile.listed()}
        uploaded = FontFile.uploaded_roles() | {'body', 'headings', 'mono'}  # Preview the choice before files exist.
        return [
            (role, label, chosen[f'{role}_family'],
             [(source, source_label, fonts.stack(source, role, uploaded))
              for source, source_label in fonts.SOURCES[role]],
             [(slot, slot_label, files.get((role, slot)), SAMPLE_WEIGHTS[slot], style)
              for slot, slot_label, _weights, style in fonts.SLOTS[role]])
            for role, label in fonts.ROLES
        ]

    @staticmethod
    def typography_values(form):
        """The settings as edited, or the defaults where they do not validate (yet)."""
        try:
            return fonts.clean_typography(form.typography_values())
        except ValidationError:
            return fonts.with_defaults({})

    @staticmethod
    def logo_size_css(form):
        try:
            fields = ('logo_height', 'logo_margin_top', 'logo_margin_bottom')
            return css.logo_size(*(int(form[f].value()) for f in fields))
        except (TypeError, ValueError):
            return ''

    @staticmethod
    def status_rows(form):
        """[(value, label, chosen color or '', NetBox's color), ...] for the template."""
        chosen, defaults = form.status_color_values(), statuses.netbox_defaults()
        return [(value, label, chosen.get(value, ''), defaults.get(value, 'secondary'))
                for value, label in statuses.statuses()]

    @staticmethod
    def valid_custom_colors(form):
        try:
            return custom_colors.clean(form.custom_color_rows())
        except ValidationError:
            return []

    @staticmethod
    def form_colors(form, mode):
        return colors.complete({token: form[field_name(mode, token)].value() for token in colors.TOKENS}, mode)


class ThemeResetView(ThemeAdminMixin, View):
    """Restore NetBox defaults: forget the saved theme and logos."""
    def post(self, request):
        Theme.reset()
        log_change(request, 'deleted (NetBox defaults restored)')
        messages.success(request, _('The NetBox default colors, logos and fonts were restored.'))
        return redirect(HOME)


class ThemeExportView(ThemeAdminMixin, View):
    def get(self, request):
        theme = Theme.saved() or Theme()
        response = JsonResponse(transfer.dump(theme), json_dumps_params={'indent': 2})
        response['Content-Disposition'] = 'attachment; filename="netbox-theme.json"'
        return response


class ThemeImportView(ThemeAdminMixin, View):
    """Replace the saved theme with a theme file; logos the file has none for stay."""
    def post(self, request):
        form = ThemeImportForm(request.POST, request.FILES)
        if not form.is_valid():
            for errors in form.errors.values():
                for error in errors:
                    messages.error(request, _('The import failed: {error}').format(error=error))
            return redirect(HOME)
        values = dict(form.cleaned_data['file'])
        font_files = values.pop('fonts', None)
        theme = Theme.saved() or Theme()
        with transaction.atomic():
            for field, value in values.items():
                setattr(theme, field, value)
            theme.save()
            if font_files is not None:
                FontFile.clear()
                for (role, slot), (info, raw, filename) in font_files.items():
                    FontFile.put(role, slot, info, raw, filename)
        log_change(request, 'imported', theme.name)
        messages.success(request, _('The theme "{name}" was imported.').format(name=theme.name))
        return redirect(HOME)


class LogoView(View):
    """
    The saved logo for a slot (logos.SLOTS). Open to everyone who can see NetBox's sidebar.
    Cached for a year: the page asks for it with `?v=<theme version>`.
    """
    def image(self, theme, slot):
        return theme.logo(slot)

    def get(self, request, slot=None):
        theme = Theme.current()
        try:
            logo = self.image(theme, slot) if theme else ''
        except Theme.DoesNotExist:  # Deleted since the cached theme was read.
            logo = ''
        if not logo:
            raise Http404
        try:
            content_type, data = logos.from_data_uri(logo)
        except ValidationError:
            raise Http404
        response = HttpResponse(data, content_type=content_type)
        response['Cache-Control'] = 'public, max-age=31536000, immutable'
        response['X-Content-Type-Options'] = 'nosniff'
        # An SVG opened directly must not run scripts (in <img> it never does).
        response['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
        return response


class FaviconView(LogoView):
    """The saved favicon, served like logos; open to everyone, the login page uses it too."""
    def image(self, theme, slot):
        return theme.favicon


class FontView(View):
    """An uploaded font file, cached like logos (`?v=<file version>`)."""
    def get(self, request, pk):
        font = FontFile.objects.filter(pk=pk).first()
        if font is None:
            raise Http404
        response = HttpResponse(bytes(font.data), content_type=fonts.FORMATS[font.format][0])
        response['Cache-Control'] = 'public, max-age=31536000, immutable'
        response['X-Content-Type-Options'] = 'nosniff'
        # Like logos: nothing in this response may run or load anything.
        response['Content-Security-Policy'] = "default-src 'none'; sandbox"
        return response
