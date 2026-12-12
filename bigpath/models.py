from django.conf import settings
from django.db import models
from django.utils import timezone


class AccountSetup(models.Model):
    account = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    must_change_password = models.BooleanField(default=True)
    session_version = models.PositiveIntegerField(default=0)


class LoginAttempt(models.Model):
    key = models.CharField(max_length=64)
    window = models.PositiveBigIntegerField(db_index=True)
    attempts = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("key", "window"), name="unique_login_window")]


class PasswordResetCode(models.Model):
    account = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)
    attempts = models.PositiveSmallIntegerField(default=0)


class Counter(models.Model):
    slug = models.SlugField(primary_key=True)
    value = models.PositiveIntegerField(null=True)


class Application(models.Model):
    applicant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    category = models.SlugField()
    full_name = models.CharField(max_length=160)
    city = models.CharField(max_length=100)
    details = models.JSONField()
    photo = models.BinaryField(null=True, editable=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created", "-pk")
        indexes = [models.Index(fields=("category", "-created"), name="application_category_date")]
