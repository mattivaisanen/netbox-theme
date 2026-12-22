"""
Logos are stored in the database as `data:` URIs, so they need no media
storage, work the same in every NetBox container and travel inside exported
theme files. The type is decided from the file's content, never its name.
"""
import base64
import binascii
import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from .settings import get_setting

# Where logos go: the sidebar and the login page, each per mode. Model fields
# are `logo_<slot>`.
SLOTS = ('light', 'dark', 'login_light', 'login_dark')

DATA_URI = re.compile(r'^data:(?P<type>image/[a-z0-9.+-]+);base64,(?P<data>[A-Za-z0-9+/=\s]*)$')


def sniff(data, icon=False):
    """The image type of `data`, or None if it is not a logo we accept. `icon` also accepts ICO (favicons)."""
    if icon and data[:4] == b'\x00\x00\x01\x00':
        return 'image/x-icon'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return 'image/gif'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    head = data[:2048].lstrip(b'\xef\xbb\xbf \t\r\n').lower()
    if head.startswith((b'<svg', b'<?xml', b'<!--', b'<!doctype svg')) and b'<svg' in data[:65536].lower():
        return 'image/svg+xml'
    return None


def too_large(size):
    """The error for a logo or favicon of `size` bytes over `max_logo_kb`, else None."""
    if size > get_setting('max_logo_kb') * 1024:
        return ValidationError(_('The logo is larger than {kb} KB.').format(kb=get_setting('max_logo_kb')))
    return None


def from_upload(upload, icon=False):
    """
    An uploaded logo (or with `icon`, favicon) as a `data:` URI. The size is
    checked before the file is read, so a huge upload never lands in memory.
    """
    if error := too_large(upload.size):
        raise error
    return to_data_uri(upload.read(), icon)


def to_data_uri(data, icon=False):
    """A logo (or with `icon`, favicon) file's bytes as a `data:` URI. Raises ValidationError."""
    if error := too_large(len(data)):
        raise error
    content_type = sniff(data, icon)
    if content_type is None:
        if icon:
            raise ValidationError(_('The favicon must be an ICO, SVG, PNG, JPEG, GIF or WebP image.'))
        raise ValidationError(_('The logo must be an SVG, PNG, JPEG, GIF or WebP image.'))
    return f'data:{content_type};base64,{base64.b64encode(data).decode()}'


def check_data_uri(uri, icon=False):
    """An imported logo or favicon: re-checked as if it were uploaded. '' stays ''."""
    if not uri:
        return ''
    if not isinstance(uri, str):
        raise ValidationError(_('The logo is not a base64 data: URI.'))
    _content_type, data = from_data_uri(uri)
    return to_data_uri(data, icon)


def from_data_uri(uri):
    """(content type, bytes) of a stored logo. Raises ValidationError."""
    match = DATA_URI.match(uri or '')
    if not match:
        raise ValidationError(_('The logo is not a base64 data: URI.'))
    try:
        data = base64.b64decode(match['data'], validate=False)
    except (binascii.Error, ValueError):
        raise ValidationError(_('The logo is not valid base64.'))
    return match['type'], data
