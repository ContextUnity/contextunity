from django.db import models

class EmailAddress(models.Model):
    email: str
    verified: bool
    primary: bool
