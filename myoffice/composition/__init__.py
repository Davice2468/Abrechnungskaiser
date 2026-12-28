"""Shared HTML composition primitives for rich editors."""
import re
from html import unescape

import bleach
from bleach.css_sanitizer import CSSSanitizer

TAGS = 'p div br b strong i em u s strike h1 h2 h3 blockquote ul ol li a table tbody thead tr td th hr pre code span'.split()
CSS = CSSSanitizer(allowed_css_properties=[
    'color', 'background-color', 'font-family', 'font-size', 'font-weight',
    'text-align', 'text-decoration', 'width', 'height', 'border', 'padding',
])

def clean_html(value, images=False):
    return bleach.clean(
        value, tags=TAGS + (['img'] if images else []),
        attributes={'*': ['style'], 'a': ['href'], 'img': ['src', 'alt', 'width', 'height'],
                    'td': ['colspan', 'rowspan'], 'th': ['colspan', 'rowspan']},
        protocols=['https', 'http', 'mailto'] + (['cid', 'data'] if images else []),
        css_sanitizer=CSS, strip=True,
    )

def plain_text(value):
    value = re.sub(r'<li(?:\s[^>]*)?>', '\n• ', value, flags=re.I)
    value = re.sub(r'</(?:p|div|h[1-3]|tr|blockquote)>|<br\s*/?>', '\n', value, flags=re.I)
    return unescape(re.sub(r'<[^>]*>', '', value)).strip()
