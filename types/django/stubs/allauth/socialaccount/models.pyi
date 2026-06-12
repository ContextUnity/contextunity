from allauth.account.models import EmailAddress

class SocialAccount:
    extra_data: dict[str, object]

class SocialToken: ...

class SocialLogin:
    account: SocialAccount
    token: SocialToken | None
    email_addresses: list[EmailAddress]
    state: dict[str, object]
