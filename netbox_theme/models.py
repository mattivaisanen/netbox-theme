"""
Theme: the one color scheme and logo NetBox is drawn with.

A single row (pk 1). No row means NetBox's own look: "Restore NetBox
defaults" deletes it. A plain Django model rather than a NetBoxModel: it is
a setting, not inventory, so it has no list, tags or REST API, and an
approval plugin does not gate it.
"""
from dataclasses import dataclass
from datetime import datetime

from django.core.cache import cache
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from utilities.choices import ChoiceSet

from . import colors, logos

__all__ = ('EditionChoices', 'FontFile', 'Theme')

# Bump CACHE_VERSION whenever a model or its caching changes, so no process reads objects
# another version cached.
CACHE_VERSION = 6
CACHE_KEY = f'netbox_theme:v{CACHE_VERSION}:current'
FONTS_CACHE_KEY = f'netbox_theme:v{CACHE_VERSION}:fonts'
# Seconds. A safety net: a page that read the old row just before a save was
# committed can still cache it just after, and a database restore clears nothing.
CACHE_TIMEOUT = 300


def clear_cache_on_commit(key):
    """
    Clear a cached value once the current transaction is committed (at once
    outside one). Any earlier, another request could read the old row and
    cache it again.
    """
    transaction.on_commit(lambda: cache.delete(key))


# The Theme fields that hold images (data: URIs).
IMAGE_FIELDS = (*(f'logo_{slot}' for slot in logos.SLOTS), 'favicon')
_MISSING = object()


class EditionChoices(ChoiceSet):
    """What the edition label ("Community") under the logo shows."""
    NETBOX = 'netbox'
    HIDDEN = 'hidden'
    CUSTOM = 'custom'

    CHOICES = (
        (NETBOX, _('NetBox default')),
        (HIDDEN, _('Hidden')),
        (CUSTOM, _('Custom text')),
    )


class Theme(models.Model):
    name = models.CharField(verbose_name=_('name'), max_length=100, default='Custom')
    light = models.JSONField(verbose_name=_('light mode colors'), default=dict)
    dark = models.JSONField(verbose_name=_('dark mode colors'), default=dict)
    # data: URIs (logos.py). A blank dark logo falls back to the light one.
    # The login page has its own; without them it shows NetBox's.
    logo_light = models.TextField(verbose_name=_('logo (light mode)'), blank=True)
    logo_dark = models.TextField(verbose_name=_('logo (dark mode)'), blank=True)
    logo_login_light = models.TextField(verbose_name=_('login page logo (light mode)'), blank=True)
    logo_login_dark = models.TextField(verbose_name=_('login page logo (dark mode)'), blank=True)
    # The browser tab icon, a data: URI like the logos. Blank is NetBox's.
    favicon = models.TextField(verbose_name=_('favicon'), blank=True)
    # Sidebar logo size and spacing, in pixels. NetBox's own: 32 high, 12
    # above, 0 below; even spacing reads better, so 12 / 12.
    logo_height = models.PositiveSmallIntegerField(
        verbose_name=_('logo height'), default=32, validators=[MinValueValidator(16), MaxValueValidator(120)],
    )
    logo_margin_top = models.PositiveSmallIntegerField(
        verbose_name=_('space above logo'), default=12, validators=[MaxValueValidator(80)],
    )
    logo_margin_bottom = models.PositiveSmallIntegerField(
        verbose_name=_('space below logo'), default=12, validators=[MaxValueValidator(80)],
    )
    edition = models.CharField(
        verbose_name=_('edition label'), max_length=10, choices=EditionChoices, default=EditionChoices.NETBOX,
    )
    edition_text = models.CharField(verbose_name=_('edition label text'), max_length=50, blank=True)
    # Replaces "NetBox" at the end of every browser tab title. Blank is NetBox's.
    site_title = models.CharField(verbose_name=_('site title'), max_length=50, blank=True)
    # Text shown under the logo on the login page (plain text, line breaks kept).
    login_message = models.TextField(verbose_name=_('login page message'), max_length=500, blank=True)
    # Named colors for widgets and statuses (custom_colors.py).
    custom_colors = models.JSONField(verbose_name=_('custom colors'), default=list, blank=True)
    # {status value: color name or nbt-<slug>} (statuses.py).
    status_colors = models.JSONField(verbose_name=_('status colors'), default=dict, blank=True)
    # Font roles and settings (fonts.SETTINGS); {} is NetBox's own.
    typography = models.JSONField(verbose_name=_('typography'), default=dict, blank=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('theme')
        verbose_name_plural = _('themes')

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        clear_cache_on_commit(CACHE_KEY)

    def delete(self, *args, **kwargs):
        result = super().delete(*args, **kwargs)
        clear_cache_on_commit(CACHE_KEY)
        return result

    @classmethod
    def reset(cls):
        """Back to NetBox's own colors and logo."""
        cls.objects.all().delete()
        clear_cache_on_commit(CACHE_KEY)
        FontFile.clear()

    @classmethod
    def current(cls):
        """
        The saved theme or None, cached until it changes (at most
        CACHE_TIMEOUT). Every page reads it, so the images are left out: it
        only knows which ones exist (has_image()), and loads one from the
        database if it is used.
        """
        theme = cache.get(CACHE_KEY, _MISSING)
        if theme is _MISSING:
            theme = cls.objects.filter(pk=1).defer(*IMAGE_FIELDS).annotate(
                **{f'has_{field}': ~models.Q(**{field: ''}) for field in IMAGE_FIELDS},
            ).first()
            cache.set(CACHE_KEY, theme, CACHE_TIMEOUT)
        return theme

    @classmethod
    def saved(cls):
        """The saved theme or None, straight from the database with its images: for editing and export."""
        return cls.objects.filter(pk=1).first()

    def colors(self, mode):
        """Every color for `mode`; anything missing or invalid is NetBox's."""
        return colors.complete(getattr(self, mode), mode)

    def has_image(self, field):
        """Whether an image field (IMAGE_FIELDS) is filled, without loading the image."""
        if field in self.get_deferred_fields():
            return getattr(self, f'has_{field}')  # Read by current().
        return bool(getattr(self, field))

    def logo_field(self, slot):
        """The field with the logo for a slot (logos.SLOTS), or ''; a dark slot falls back to its light one."""
        if slot not in logos.SLOTS:
            return ''
        fields = [f'logo_{slot}']
        if slot.endswith('dark'):
            fields.append(f"logo_{slot.removesuffix('dark')}light")
        return next((field for field in fields if self.has_image(field)), '')

    def logo(self, slot):
        """The logo for a slot as a data: URI, or ''."""
        field = self.logo_field(slot)
        return getattr(self, field) if field else ''

    @property
    def version(self):
        """Changes with every save; added to logo URLs so browsers can cache them."""
        return int(self.updated.timestamp()) if self.updated else 0


class FontFile(models.Model):
    """
    The font file in one slot of a role (fonts.SLOTS): body text Regular,
    Medium, Bold, Italic; the heading font; the code font. Stored in the
    database like logos.
    """
    role = models.CharField(verbose_name=_('role'), max_length=10)
    slot = models.CharField(verbose_name=_('slot'), max_length=10)
    # What the file says it is ("Inter SemiBold Italic"), shown to users.
    detected = models.CharField(verbose_name=_('detected'), max_length=100, blank=True)
    variable = models.BooleanField(verbose_name=_('variable weight'), default=False)
    format = models.CharField(verbose_name=_('format'), max_length=10)
    filename = models.CharField(verbose_name=_('file name'), max_length=200, blank=True)
    data = models.BinaryField()
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('role', 'slot')
        constraints = [models.UniqueConstraint(fields=('role', 'slot'), name='netbox_theme_fontfile_role_slot')]
        verbose_name = _('font file')
        verbose_name_plural = _('font files')

    def __str__(self):
        return f'{self.role} {self.slot}: {self.filename}'

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        clear_cache_on_commit(FONTS_CACHE_KEY)

    def delete(self, *args, **kwargs):
        result = super().delete(*args, **kwargs)
        clear_cache_on_commit(FONTS_CACHE_KEY)
        return result

    @classmethod
    def clear(cls):
        cls.objects.all().delete()
        clear_cache_on_commit(FONTS_CACHE_KEY)

    @classmethod
    def put(cls, role, slot, info, raw, filename):
        """Store a font file in a slot, replacing what was there."""
        cls.objects.filter(role=role, slot=slot).delete()
        weight_names = {100: 'Thin', 200: 'ExtraLight', 300: 'Light', 400: 'Regular', 500: 'Medium',
                        600: 'SemiBold', 700: 'Bold', 800: 'ExtraBold', 900: 'Black'}
        detected = f"{info['family']} {'Variable' if info['variable'] else weight_names[info['weight']]}"
        if info['style'] == 'italic':
            detected += ' Italic'
        cls(role=role, slot=slot, detected=detected[:100], variable=info['variable'], format=info['format'],
            filename=filename[:200], data=raw).save()

    @classmethod
    def listed(cls):
        """
        Every font file as a plain record (no data), cached like the theme.
        Plain values, not model instances: a cached instance with a deferred
        field reloads it from the database, and fails if the row is gone.
        """
        records = cache.get(FONTS_CACHE_KEY)
        if records is None:
            records = list(cls.objects.values('pk', 'role', 'slot', 'detected', 'variable', 'format', 'filename',
                                              'updated'))
            cache.set(FONTS_CACHE_KEY, records, CACHE_TIMEOUT)
        return [FontRecord(**record) for record in records]

    @classmethod
    def uploaded_roles(cls):
        return {font.role for font in cls.listed()}

    @property
    def version(self):
        return int(self.updated.timestamp()) if self.updated else 0


@dataclass(frozen=True)
class FontRecord:
    """A FontFile without its data (FontFile.listed())."""
    pk: int
    role: str
    slot: str
    detected: str
    variable: bool
    format: str
    filename: str
    updated: datetime

    @property
    def version(self):
        return int(self.updated.timestamp())
