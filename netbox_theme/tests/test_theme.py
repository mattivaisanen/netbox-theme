"""Colors, logos, theme files and the theme pages."""
import base64
import json
import struct
import zlib

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .. import colors, css, custom_colors, fonts, logos, transfer
from ..forms import ThemeForm
from ..models import CACHE_KEY, FONTS_CACHE_KEY, FontFile, Theme
from ..settings import check_settings, get_setting

URL = 'plugins:netbox_theme:'
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
SVG = b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
# The theme is cached under a fixed key. Tests keep it in memory, so a test
# run inside a live NetBox never leaves its theme (or "no theme") in the
# shared cache, where live NetBox would read it.
LOCAL_CACHE = override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
# Page tests go without a cache: each runs in a transaction that is never
# committed, so the cached theme would not be cleared between requests.
NO_CACHE = override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}})


class ColorTests(SimpleTestCase):
    def test_complete_fills_missing_and_invalid_with_netbox(self):
        result = colors.complete({'primary': '#ABCDEF', 'link': 'red', 'nope': '#000000'}, 'dark')
        self.assertEqual(result['primary'], '#abcdef')
        self.assertEqual(result['link'], colors.NETBOX['dark']['link'])
        self.assertEqual(set(result), set(colors.TOKENS))

    def test_newer_colors_follow_older_ones(self):
        # A theme saved before Top bar / Table header existed keeps its look.
        dark = colors.complete({'surface': '#123456', 'body_bg': '#000000'}, 'dark')
        self.assertEqual((dark['header'], dark['table_header'], dark['input_bg']), ('#123456', '#123456', '#000000'))
        self.assertEqual(colors.complete({}, 'light'), colors.NETBOX['light'])

    def test_buttons_follow_status_colors(self):
        # A theme saved before the button colors existed recolors its buttons too.
        status = {'success': '#00aa00', 'warning': '#ffee00', 'danger': '#aa0000', 'info': '#0000aa'}
        light = colors.complete(status, 'light')
        self.assertEqual(
            (light['button_clone'], light['button_edit'], light['button_delete'], light['button_import']),
            ('#00aa00', '#ffee00', '#aa0000', '#0000aa'),
        )
        self.assertEqual(light['button_export'], colors.NETBOX['light']['button_export'])

    def test_validate_rejects_bad_colors(self):
        with self.assertRaises(ValidationError):
            colors.validate({'primary': 'url(x);}'}, 'light')

    def test_css_variables(self):
        css = colors.css_variables(colors.NETBOX['light'])
        self.assertIn('--nbt-primary: #00857d; --nbt-primary-rgb: 0, 133, 125;', css)
        self.assertIn('--nbt-sidebar-text:', css)

    def test_readable_text(self):
        self.assertEqual(colors.readable_text('#ffeb3b'), colors.DARK_TEXT)
        self.assertEqual(colors.readable_text('#1e40af'), colors.LIGHT_TEXT)
        self.assertIn('--nbt-warning-on: #111827;', colors.css_variables(colors.NETBOX['light']))

    def test_presets_are_complete(self):
        for slug, _label, values in colors.PRESETS:
            for mode in colors.MODES:
                self.assertEqual(colors.validate(values[mode], mode), values[mode], slug)


class CustomColorTests(SimpleTestCase):
    def test_clean(self):
        cleaned = custom_colors.clean([{'name': ' Brand Blue ', 'light': '#0B63C5', 'dark': '#5aa9ff'}])
        self.assertEqual(cleaned, [{'slug': 'brand-blue', 'name': 'Brand Blue', 'light': '#0b63c5', 'dark': '#5aa9ff'}])
        # A renamed color keeps its slug, so widgets using it keep it.
        renamed = custom_colors.clean(
            [{'slug': 'brand-blue', 'name': 'Corporate', 'light': '#000000', 'dark': '#ffffff'}],
        )
        self.assertEqual(renamed[0]['slug'], 'brand-blue')

    def test_rejects(self):
        for entries in (
            [{'name': '', 'light': '#000000', 'dark': '#000000'}],
            [{'name': 'x', 'light': 'red', 'dark': '#000000'}],
            [{'name': 'Same', 'light': '#000000', 'dark': '#000000'}] * 2,
            'nope',
        ):
            with self.assertRaises(ValidationError, msg=entries):
                custom_colors.clean(entries)


def sfnt(family, weight, italic=False):
    """A minimal TrueType file with just `name` and `OS/2` tables."""
    name_text = family.encode('utf-16-be')
    name = struct.pack('>HHH', 0, 1, 18) + struct.pack('>HHHHHH', 3, 1, 0x409, 1, len(name_text), 0) + name_text
    os2 = bytearray(64)
    struct.pack_into('>H', os2, 4, weight)
    struct.pack_into('>H', os2, 62, 1 if italic else 0)
    tables = [(b'OS/2', bytes(os2)), (b'name', name)]
    offset = 12 + 16 * len(tables)
    header, body = struct.pack('>IHHHH', 0x00010000, len(tables), 0, 0, 0), b''
    for tag, data in tables:
        header += struct.pack('>4sIII', tag, 0, offset + len(body), len(data))
        body += data
    return header + body


def woff(family, weight, italic=False):
    """The same font as a WOFF file, with its tables compressed."""
    ttf = sfnt(family, weight, italic)
    count = struct.unpack_from('>H', ttf, 4)[0]
    entries, body = b'', b''
    for i in range(count):
        tag, checksum, offset, length = struct.unpack_from('>4sIII', ttf, 12 + 16 * i)
        packed = zlib.compress(ttf[offset:offset + length])
        entries += struct.pack('>4sIIII', tag, 44 + 20 * count + len(body), len(packed), length, checksum)
        body += packed
    return b'wOFF' + b'\x00' * 8 + struct.pack('>H', count) + b'\x00' * 30 + entries + body


class FontFileTests(SimpleTestCase):
    def test_reads_family_weight_and_style(self):
        self.assertEqual(fonts.read(sfnt('Acme Sans', 700, italic=True), 'whatever.ttf'), {
            'family': 'Acme Sans', 'weight': 700, 'style': 'italic', 'variable': False, 'format': 'ttf',
        })
        info = fonts.read(woff('Acme Sans with a long family name', 300, italic=True), 'renamed.woff')
        self.assertEqual(
            (info['family'], info['weight'], info['style']), ('Acme Sans with a long family name', 300, 'italic'),
        )

    def test_woff2_is_guessed_from_the_file_name(self):
        info = fonts.read(b'wOF2' + b'\x00' * 40, 'OpenSans-SemiBoldItalic.woff2')
        self.assertEqual((info['family'], info['weight'], info['style']), ('Open Sans', 600, 'italic'))
        self.assertTrue(fonts.read(b'wOF2' + b'\x00' * 40, 'Inter[wght].woff2')['variable'])

    def test_rejects_other_files(self):
        with self.assertRaises(ValidationError):
            fonts.read(PNG, 'logo.ttf')

    def test_woff_table_that_inflates_too_far_is_not_read(self):
        # A 'name' table that claims 10 KB but inflates to 5 MB: reading stops
        # at the cap and the file name guess stands.
        bomb = zlib.compress(b'\x00' * 5 * 1024 * 1024)
        header = b'wOFF' + b'\x00' * 8 + struct.pack('>H', 1) + b'\x00' * 30
        entry = struct.pack('>4sIIII', b'name', 64, len(bomb), 10_000, 0)
        info = fonts.read(header + entry + bomb, 'AcmeSans-Bold.woff')
        self.assertEqual((info['family'], info['weight'], info['format']), ('Acme Sans', 700, 'woff'))

    def test_typography(self):
        with self.assertRaises(ValidationError):
            fonts.clean_typography({'body_family': 'font:Missing'})
        for values in ({'base_size': 40}, {'body_family': ['serif']}, {'headings_weight': float('inf')}):
            with self.assertRaises(ValidationError, msg=values):
                fonts.clean_typography(values)
        settings_ = fonts.clean_typography({'body_family': 'uploaded', 'mono_family': 'system-mono',
                                            'base_size': 16, 'tabular_numbers': 'on'})
        variables = fonts.css_variables(settings_, {'body'})
        self.assertEqual(variables['--nbt-font-body'], '"nbt-body", sans-serif')
        self.assertTrue(variables['--nbt-font-mono'].startswith('ui-monospace'))
        self.assertEqual((variables['--nbt-font-size'], variables['--nbt-numbers']), ('1.0000rem', 'tabular-nums'))
        # Other fonts are scaled to NetBox's letter height unless switched off.
        self.assertEqual((variables['--nbt-body-size-adjust'], variables['--nbt-mono-size-adjust']), ('0.545', '0.528'))
        unscaled = fonts.css_variables({**settings_, 'match_size': False}, {'body'})
        self.assertNotIn('--nbt-body-size-adjust', unscaled)
        # "Uploaded" with no files keeps NetBox's font.
        self.assertNotIn('--nbt-font-body', fonts.css_variables(settings_, set()))
        self.assertEqual(fonts.css_variables(fonts.clean_typography({}), set()), {})


class LogoTests(SimpleTestCase):
    def test_types_come_from_content(self):
        self.assertEqual(logos.sniff(PNG), 'image/png')
        self.assertEqual(logos.sniff(SVG), 'image/svg+xml')
        self.assertIsNone(logos.sniff(b'<html><script>alert(1)</script></html>'))

    def test_round_trip(self):
        uri = logos.to_data_uri(SVG)
        self.assertEqual(logos.from_data_uri(uri), ('image/svg+xml', SVG))

    def test_too_large(self):
        with self.assertRaises(ValidationError):
            logos.to_data_uri(PNG + b'\x00' * 600 * 1024)

    def test_too_large_upload_is_not_read(self):
        class Huge:
            size = 600 * 1024

            def read(self):
                raise AssertionError('read before the size check')

        with self.assertRaises(ValidationError):
            logos.from_upload(Huge())
        with self.assertRaises(ValidationError):
            fonts.check_size(3 * 1024 * 1024, 'big.ttf')

    def test_import_rechecks_content(self):
        disguised = 'data:image/png;base64,' + base64.b64encode(b'<html></html>').decode()
        with self.assertRaises(ValidationError):
            logos.check_data_uri(disguised)


@LOCAL_CACHE
class ThemeFileTests(TestCase):
    def test_round_trip(self):
        theme = Theme(name='Ocean', light={'primary': '#112233'}, logo_light=logos.to_data_uri(PNG),
                      edition='custom', edition_text='Acme', logo_height=48, site_title='Acme IPAM',
                      login_message='Authorized use only',
                      custom_colors=[{'slug': 'brand', 'name': 'Brand', 'light': '#000000', 'dark': '#ffffff'}],
                      status_colors={'active': 'nbt-brand', 'gone': 'nbt-gone'})
        loaded = transfer.load(json.dumps(transfer.dump(theme)).encode())
        self.assertEqual(loaded['name'], 'Ocean')
        self.assertEqual(loaded['light']['primary'], '#112233')
        self.assertEqual(loaded['dark'], colors.NETBOX['dark'])
        self.assertEqual(loaded['logo_light'], theme.logo_light)
        self.assertEqual((loaded['edition'], loaded['edition_text']), ('custom', 'Acme'))
        self.assertEqual((loaded['site_title'], loaded['login_message']), ('Acme IPAM', 'Authorized use only'))
        self.assertEqual((loaded['logo_height'], loaded['logo_margin_top']), (48, 12))
        self.assertEqual(loaded['custom_colors'][0]['name'], 'Brand')
        self.assertEqual(loaded['status_colors'], {'active': 'nbt-brand'})

    def test_rejects_other_files(self):
        for raw in (
            b'not json', b'[]', b'{"name": "x"}', b'{"netbox_theme": 1, "light": {"primary": "x"}}',
            b'[' * 200_000,
            b'{"netbox_theme": 1, "name": "a\\u0000b"}',
            b'{"netbox_theme": 1, "status_colors": {"active": ["green"]}}',
            b'{"netbox_theme": 1, "fonts": [{"role": "body", "slot": ["bold"], "data": ""}]}',
        ):
            with self.assertRaises(ValidationError, msg=raw):
                transfer.load(raw)


@LOCAL_CACHE
class CacheTests(TestCase):
    """A page loaded while a save is under way must not keep the old theme or fonts cached."""
    def setUp(self):
        cache.clear()

    def test_theme_cache_is_cleared_after_commit(self):
        for change in (Theme(name='New').save, lambda: Theme.objects.get().delete(), Theme.reset):
            cache.set(CACHE_KEY, None)
            with self.captureOnCommitCallbacks(execute=True):
                change()
                # Another request reads the row before the commit and caches it.
                cache.set(CACHE_KEY, Theme(name='Old'))
            self.assertNotIn(CACHE_KEY, cache)

    def test_font_cache_is_cleared_after_commit(self):
        info = {'family': 'Acme', 'variable': False, 'weight': 400, 'style': 'normal', 'format': 'ttf'}
        removal = ThemeForm()
        removal.cleaned_data = {'font_removals': {('body', 'regular')}, 'font_uploads': {}}
        for change in (
            lambda: FontFile.put('body', 'regular', info, b'font', 'acme.ttf'),
            removal.save_fonts,
            FontFile.clear,
        ):
            with self.captureOnCommitCallbacks(execute=True):
                change()
                cache.set(FONTS_CACHE_KEY, [])
            self.assertNotIn(FONTS_CACHE_KEY, cache)


    def test_cached_theme_leaves_images_out(self):
        Theme(logo_light=logos.to_data_uri(PNG)).save()
        Theme.current()
        theme = Theme.current()  # From the cache.
        self.assertIn('logo_light', theme.get_deferred_fields())
        self.assertEqual((theme.logo_field('dark'), theme.has_image('favicon')), ('logo_light', False))
        self.assertEqual(theme.logo('dark'), logos.to_data_uri(PNG))


@NO_CACHE
class PageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create(username='admin', is_superuser=True)
        cls.user = User.objects.create(username='user')

    def setUp(self):
        cache.clear()
        self.client.force_login(self.admin)

    def form_data(self, **changes):
        data = {'name': 'Mine', 'edition': 'netbox', 'logo_height': 32, 'logo_margin_top': 12, 'logo_margin_bottom': 12}
        for mode in colors.MODES:
            data.update({f'{mode}_{token}': value for token, value in colors.NETBOX[mode].items()})
        data.update(changes)
        return data

    def test_no_theme_leaves_netbox_alone(self):
        page = self.client.get(reverse('home'))
        self.assertNotContains(page, 'id="nbt-theme"')

    def test_superusers_only(self):
        # Even a user granted change_theme cannot edit the global theme.
        from django.contrib.contenttypes.models import ContentType

        from users.models import ObjectPermission

        permission = ObjectPermission.objects.create(name='theme', actions=['view', 'change'])
        permission.object_types.add(ContentType.objects.get_for_model(Theme))
        permission.users.add(self.user)
        self.client.force_login(self.user)
        for name in ('theme', 'theme_export'):
            self.assertEqual(self.client.get(reverse(URL + name)).status_code, 403, name)
        for name in ('theme', 'theme_reset', 'theme_import'):
            self.assertEqual(self.client.post(reverse(URL + name)).status_code, 403, name)
        self.client.logout()
        self.assertEqual(self.client.get(reverse(URL + 'theme')).status_code, 302)

    def test_save_applies_everywhere(self):
        self.assertEqual(self.client.get(reverse(URL + 'theme')).status_code, 200)
        response = self.client.post(reverse(URL + 'theme'), self.form_data(
            light_primary='#123456', logo_light=SimpleUploadedFile('logo.svg', SVG),
        ))
        self.assertEqual(response.status_code, 302)
        page = self.client.get(reverse('home'))
        self.assertContains(page, '--nbt-primary: #123456; --nbt-primary-rgb: 18, 52, 86;')
        # Text on light colors is dark: status colors through -fg, NetBox's named colors directly.
        self.assertContains(page, '--tblr-warning-fg: var(--nbt-warning-on);')
        self.assertContains(page, css.netbox_palette_text())
        # Action buttons (btn-green, btn-red...) take the theme's button colors.
        self.assertContains(page, '--nbt-button-delete: #d63939;')
        self.assertContains(page, '--tblr-red-fg: var(--nbt-button-delete-on);')
        self.assertContains(page, reverse(URL + 'logo', args=['light']))
        # Focused fields and link buttons lose NetBox's fixed teal.
        self.assertContains(page, 'html[data-bs-theme] .form-select:focus,')
        self.assertContains(page, 'html[data-bs-theme] .btn-link:hover')

        self.assertNotContains(page, 'img.logo')  # The login page keeps NetBox's logo.
        # Dark mode falls back to the light logo; scripts in an opened SVG are sandboxed.
        logo = self.client.get(reverse(URL + 'logo', args=['dark']))
        self.assertEqual((logo.status_code, logo['Content-Type']), (200, 'image/svg+xml'))
        self.assertIn('sandbox', logo['Content-Security-Policy'])

    def test_custom_colors_join_netbox_choices(self):
        self.client.post(reverse(URL + 'theme'), self.form_data(
            custom_color_slug=[''], custom_color_name=['Brand'], custom_color_light=['#112233'],
            custom_color_dark=['#ddeeff'],
        ))
        self.assertEqual(Theme.objects.get().custom_colors[0]['slug'], 'brand')
        page = self.client.get(reverse('home'))
        self.assertContains(page, '.text-bg-nbt-brand { background-color: var(--nbt-w-brand) !important;')
        self.assertContains(page, '--nbt-w-brand: #112233;')

        from extras.dashboard.forms import DashboardWidgetAddForm, DashboardWidgetForm

        for form_class in (DashboardWidgetForm, DashboardWidgetAddForm):
            form = form_class()
            self.assertIn('nbt-brand', [value for _group, options in form.fields['color'].choices[-1:]
                                        for value, _label in options])
            self.assertIn('blue', [value for value, _label in form.fields['color'].choices[:-1]])
            self.assertEqual(sum(1 for _value, options in form.fields['color'].choices if isinstance(options, list)), 1)
        self.assertTrue(DashboardWidgetForm({'color': 'nbt-brand'}).is_valid())

    def test_change_action_colors(self):
        from core.choices import ObjectChangeActionChoices

        self.assertEqual(ObjectChangeActionChoices.colors.get('create'), 'green')  # No theme: NetBox's.
        self.client.post(reverse(URL + 'theme'), self.form_data(light_action_create='#7c3aed'))
        self.assertEqual(ObjectChangeActionChoices.colors.get('create'), 'nbta-create')
        self.assertEqual(ObjectChangeActionChoices.colors['delete'], 'nbta-delete')
        page = self.client.get(reverse('home'))
        self.assertContains(page, '--nbt-action-create: #7c3aed;')
        self.assertContains(page, '.text-bg-nbta-create')
        self.client.post(reverse(URL + 'theme_reset'))
        self.assertEqual(ObjectChangeActionChoices.colors.get('create'), 'green')

    def test_status_colors(self):
        from dcim.choices import DeviceStatusChoices
        from ipam.choices import PrefixStatusChoices

        self.assertEqual(DeviceStatusChoices.colors.get('active'), 'green')
        self.client.post(reverse(URL + 'theme'), self.form_data(
            custom_color_slug=[''], custom_color_name=['Live'], custom_color_light=['#00aa00'],
            custom_color_dark=['#00ff00'], status_color_active='nbt-live', status_color_planned='purple',
        ))
        self.assertEqual(Theme.objects.get().status_colors, {'active': 'nbt-live', 'planned': 'purple'})
        cache.clear()
        # Every type's "active" follows the theme; statuses it does not set keep NetBox's color.
        self.assertEqual(DeviceStatusChoices.colors.get('active'), 'nbt-live')
        self.assertEqual(PrefixStatusChoices.colors.get('active'), 'nbt-live')
        self.assertEqual(DeviceStatusChoices.colors['planned'], 'purple')
        self.assertEqual(DeviceStatusChoices.colors.get('offline'), 'gray')

        response = self.client.post(reverse(URL + 'theme'), self.form_data(status_color_active='nbt-missing'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(self.client.get(reverse(URL + 'theme')), 'name="status_color_active"')

    def test_logo_size(self):
        with self.assertLogs('netbox_theme', 'INFO') as log:
            self.client.post(reverse(URL + 'theme'), self.form_data(logo_height=40, logo_margin_bottom=20))
        self.assertIn("Theme 'Mine' saved by admin", log.output[0])
        page = self.client.get(reverse('home'))
        self.assertContains(page, '.navbar-brand-image { height: 40px; }')
        self.assertContains(page, 'padding-top: 12px !important; padding-bottom: 20px !important;')
        response = self.client.post(reverse(URL + 'theme'), self.form_data(logo_height=500))
        self.assertEqual(response.status_code, 200)

    def test_edition_label(self):
        self.client.post(reverse(URL + 'theme'), self.form_data(edition='custom', edition_text='Acme "IPAM" </style>'))
        page = self.client.get(reverse('home'))
        self.assertContains(page, 'content: "Acme\\000020\\000022IPAM\\000022\\000020\\00003c\\00002fstyle\\00003e"')
        self.client.post(reverse(URL + 'theme'), self.form_data(edition='hidden'))
        self.assertContains(self.client.get(reverse('home')), '.netbox-edition { display: none !important; }')
        response = self.client.post(reverse(URL + 'theme'), self.form_data(edition='custom'))
        self.assertContains(response, 'Enter the text to show.')

    def test_login_logo(self):
        self.client.post(reverse(URL + 'theme'), self.form_data(logo_login_light=SimpleUploadedFile('l.png', PNG)))
        self.client.logout()
        page = self.client.get(reverse('login'))
        # The images on the login page must load without signing in.
        login_logo = reverse(URL + 'logo', args=['login_light'])
        self.assertContains(page, 'img.logo.hide-theme-dark { content: url("' + login_logo)
        self.assertNotContains(page, '.navbar-brand-image.hide-theme-dark { content')
        self.assertEqual(self.client.get(reverse(URL + 'logo', args=['login_dark']))['Content-Type'], 'image/png')
        self.assertEqual(self.client.get(reverse(URL + 'logo', args=['nope'])).status_code, 404)

    def test_site_title_and_login_message(self):
        self.client.post(reverse(URL + 'theme'), self.form_data(
            site_title='Acme </script> IPAM', login_message='Line one\nLine "two"',
        ))
        self.client.logout()
        page = self.client.get(reverse('login'))
        # Title text goes through json_script, so it cannot close the script.
        self.assertContains(page, '"Acme \\u003C/script\\u003E IPAM"')
        self.assertNotContains(page, 'Acme </script>')
        self.assertContains(page, 'content: "Line\\000020one\\00000aLine')
        self.client.force_login(self.admin)
        response = self.client.post(reverse(URL + 'theme'), self.form_data(site_title='x' * 51))
        self.assertEqual(response.status_code, 200)  # Too long: shown again, not saved.
        self.assertEqual(Theme.objects.get().site_title, 'Acme </script> IPAM')

    def test_favicon(self):
        ico = b'\x00\x00\x01\x00' + b'\x00' * 32
        self.client.post(reverse(URL + 'theme'), self.form_data(favicon=SimpleUploadedFile('f.ico', ico)))
        self.client.logout()
        self.assertContains(self.client.get(reverse('login')), '<link rel="icon" href="' + reverse(URL + 'favicon'))
        icon = self.client.get(reverse(URL + 'favicon'))
        self.assertEqual((icon.content, icon['Content-Type']), (ico, 'image/x-icon'))
        self.assertEqual(transfer.dump(Theme.objects.get())['favicon'], logos.to_data_uri(ico, icon=True))
        with self.assertRaises(ValidationError):
            logos.to_data_uri(ico)  # Logos stay images a sidebar can draw.

    def test_fonts(self):
        regular = SimpleUploadedFile('acme.ttf', sfnt('Acme Sans', 400))
        self.client.post(reverse(URL + 'theme'), self.form_data(font_body_regular=regular))
        font = FontFile.objects.get()
        self.assertEqual(
            (font.role, font.slot, font.detected, font.format), ('body', 'regular', 'Acme Sans Regular', 'ttf'),
        )
        # A font is put to use as soon as it is uploaded, while body text still had NetBox's.
        self.assertEqual(Theme.objects.get().typography['body_family'], 'uploaded')
        page = self.client.get(reverse('home'))
        self.assertContains(page, 'font-family: "nbt-body"; src: url("' + reverse(URL + 'font', args=[font.pk]))
        self.assertContains(page, 'font-weight: 100 449; font-style: normal;')
        self.assertContains(page, '--nbt-font-body: "nbt-body", sans-serif;')
        served = self.client.get(reverse(URL + 'font', args=[font.pk]))
        self.assertEqual((served['Content-Type'], served.content[:4]), ('font/ttf', b'\x00\x01\x00\x00'))
        self.assertContains(self.client.get(reverse(URL + 'theme')), 'Acme Sans Regular')

        # A second upload to the same slot replaces the first; Remove empties a slot.
        bold = SimpleUploadedFile('acme-bold.ttf', sfnt('Acme Sans', 700))
        self.client.post(reverse(URL + 'theme'), self.form_data(
            typography_body_family='uploaded', font_body_bold=bold, font_body_regular_remove='on'))
        self.assertEqual([(f.slot, f.detected) for f in FontFile.objects.all()], [('bold', 'Acme Sans Bold')])

        # Export and import carry fonts; restoring defaults removes them.
        exported = self.client.get(reverse(URL + 'theme_export')).content
        self.client.post(reverse(URL + 'theme_reset'))
        self.assertFalse(FontFile.objects.exists())
        self.client.post(reverse(URL + 'theme_import'), {'file': SimpleUploadedFile('t.json', exported)})
        self.assertEqual(FontFile.objects.get().slot, 'bold')
        self.assertEqual(Theme.objects.get().typography['body_family'], 'uploaded')

    def test_bad_input_is_not_saved(self):
        response = self.client.post(reverse(URL + 'theme'), self.form_data(
            dark_text='white', logo_dark=SimpleUploadedFile('logo.png', b'<script>'),
        ))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Theme.objects.exists())

    @override_settings(PLUGINS_CONFIG={'netbox_theme': {'max_logo_kb': '512', 'max_font_kb': 2048}})
    def test_wrong_setting_gives_a_warning_and_the_default(self):
        self.assertEqual([warning.id for warning in check_settings(None)], ['netbox_theme.W001'])
        self.assertEqual(get_setting('max_logo_kb'), 512)

    def test_restore_defaults(self):
        Theme(light={'primary': '#123456'}).save()
        self.assertContains(self.client.get(reverse('home')), 'id="nbt-theme"')
        self.client.post(reverse(URL + 'theme_reset'))
        self.assertFalse(Theme.objects.exists())
        self.assertNotContains(self.client.get(reverse('home')), 'id="nbt-theme"')

    def test_export_and_import(self):
        Theme(name='Exported', dark={'primary': '#abcdef'}).save()
        exported = self.client.get(reverse(URL + 'theme_export'))
        self.assertIn('attachment', exported['Content-Disposition'])
        Theme.reset()
        Theme(logo_light=logos.to_data_uri(SVG)).save()  # A file without logos keeps this one.
        upload = SimpleUploadedFile('theme.json', exported.content, content_type='application/json')
        self.client.post(reverse(URL + 'theme_import'), {'file': upload})
        theme = Theme.objects.get()
        self.assertEqual((theme.name, theme.dark['primary']), ('Exported', '#abcdef'))
        self.assertEqual(logos.from_data_uri(theme.logo_light)[1], SVG)
