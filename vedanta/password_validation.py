"""Shared requirements for newly chosen account passwords."""
import unicodedata
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

PASSWORD_RULE='Password must contain at least 8 characters, one uppercase letter, and one special character.'

class PasswordComplexityValidator:
    def validate(self,password,user=None):
        if len(password)<8 or not any(c.isupper() for c in password) or not any(unicodedata.category(c).startswith(('P','S')) for c in password):
            raise ValidationError(_(PASSWORD_RULE),code='password_complexity')
    def get_help_text(self):
        return _(PASSWORD_RULE)
