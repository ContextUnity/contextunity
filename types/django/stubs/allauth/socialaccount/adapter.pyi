from allauth.socialaccount.models import SocialLogin
from django.http import HttpRequest

class DefaultSocialAccountAdapter:
    def is_open_for_signup(self, request: HttpRequest, sociallogin: SocialLogin) -> bool: ...
