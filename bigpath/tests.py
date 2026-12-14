import io
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .content import CATEGORIES
from .models import AccountSetup, Application, Counter, PasswordResetCode

User = get_user_model()
PASSWORD = "Private-test-account#four"
TEMPORARY = "Temporary-member#eighty"
REPLACEMENT = "Replacement-private#forty"


class PortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("owner", email="owner@example.com", password=PASSWORD)
        cls.member = User.objects.create_user("worker", email="worker@example.com", password=PASSWORD)
        cls.other = User.objects.create_user("other", email="other@example.com", password=PASSWORD)

    def test_private_routes_and_real_login(self):
        client = Client(enforce_csrf_checks=True)
        pages = ["/", "/workforce/", "/apply/", "/manage/", "/media/office/", "/applications/1/photo/"]
        for url in pages:
            with self.subTest(url=url):
                self.assertRedirects(client.get(url), "/sign-in/", fetch_redirect_response=False)
        self.assertEqual(client.post("/sign-in/", {"username": "worker", "password": PASSWORD}).status_code, 403)
        sign_in = client.get("/sign-in/?lang=ta")
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', sign_in.content.decode())[1]
        reply = client.post("/sign-in/", {"username": "worker", "password": PASSWORD, "csrfmiddlewaretoken": token})
        self.assertRedirects(reply, "/", fetch_redirect_response=False)
        self.assertTrue(client.cookies["bigpath_session"]["httponly"])
        self.assertEqual(client.get("/")["Cache-Control"], "private, no-store")
        self.assertEqual(client.get("/")["Content-Language"], "ta")
        self.assertEqual(client.get("/manage/").status_code, 403)
        self.assertEqual(client.get("/sign-out/").status_code, 405)

    def test_password_minimum_is_eight_characters(self):
        with self.assertRaises(ValidationError):
            validate_password("A7!q2Zp", self.member)
        validate_password("A7!q2Zp9", self.member)

    def test_admin_can_provision_revoke_and_set_counters(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post("/manage/", {
            "action": "self_email", "email": "owner-new@example.com",
        }).status_code, 302)
        self.assertEqual(self.client.post("/manage/", {
            "action": "create", "username": "new-member", "email": "new-member@example.com",
            "password1": TEMPORARY, "password2": TEMPORARY,
        }).status_code, 302)
        account = User.objects.get(username="new-member")
        self.assertEqual(account.email, "new-member@example.com")
        self.assertEqual(self.client.post("/manage/", {
            "action": "member_email", "account": account.pk, "email": "updated-member@example.com",
        }).status_code, 302)
        account.refresh_from_db()
        self.assertEqual(account.email, "updated-member@example.com")
        member = Client()
        self.assertRedirects(member.post("/sign-in/", {"username": account.username, "password": TEMPORARY}),
                             "/password/", fetch_redirect_response=False)
        self.assertRedirects(member.get("/workforce/"), "/password/", fetch_redirect_response=False)
        self.assertRedirects(member.post("/password/", {"old_password": TEMPORARY, "new_password1": REPLACEMENT,
                                                        "new_password2": REPLACEMENT}), "/")
        self.assertEqual(member.get("/workforce/").status_code, 200)
        for enabled in ("0", "1"):
            self.assertEqual(self.client.post("/manage/", {"action": "toggle", "account": account.pk,
                                                           "enabled": enabled}).status_code, 302)
        self.assertRedirects(member.get("/workforce/"), "/sign-in/", fetch_redirect_response=False)
        self.assertEqual(AccountSetup.objects.get(account=account).session_version, 2)
        self.assertEqual(self.client.post("/manage/", {"action": "counters", "labour": "0", "processing": "12"}).status_code, 302)
        self.assertEqual(Counter.objects.get(pk="labour").value, 0)
        self.assertIsNone(Counter.objects.get(pk="handover").value)
        self.assertContains(self.client.get("/"), '>12</span>')
        self.assertEqual(self.client.post("/manage/", {
            "action": "financials", "tax_vat_amount": "125000.50", "tax_vat_period": "FY 2026",
            "company_profit_amount": "750000", "company_profit_period": "FY 2026",
            "company_assets_amount": "2000000", "company_assets_period": "As of Dec 2026",
            "labour_share_amount": "150000", "labour_share_period": "FY 2026",
            "owners_profit_amount": "600000", "owners_profit_period": "FY 2026",
        }).status_code, 302)
        self.assertContains(self.client.get("/"), "LKR 125000.50")
        self.client.force_login(self.member)
        self.assertContains(self.client.get("/"), "LKR 125000.50")
        self.assertEqual(self.client.post("/manage/", {"action": "financials"}).status_code, 403)

    def test_application_and_photo_are_visible_only_to_admin(self):
        self.client.force_login(self.member)
        data = {
            "category": "engineering", "role": "engineering.civil-engineers", "full_name": "Sample Worker",
            "address": "Sample address", "city": "Jaffna", "phone1": "0771234567", "previous": "no",
            "licence": "no", "declaration": "on", "signature": "Sample Worker", "signed_date": "2026-12-11",
        }
        self.assertContains(self.client.post("/apply/", {**data, "role": "technicians.electrical-technicians"}),
                            "Select a role from the chosen category.")
        self.assertFalse(Application.objects.exists())
        picture = io.BytesIO()
        Image.new("RGB", (20, 16), "orange").save(picture, "PNG")
        data["photo"] = SimpleUploadedFile("photo.png", picture.getvalue(), "image/png")
        submitted = self.client.post("/apply/?lang=ta", data)
        self.assertRedirects(submitted, "/application-submitted/", fetch_redirect_response=False)
        record = Application.objects.get()
        self.assertEqual(record.details["declaration_language"], "ta")
        url = reverse("application", args=[record.pk])
        photo_url = reverse("application_photo", args=[record.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(photo_url).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(photo_url).status_code, 404)
        self.assertNotContains(self.client.get("/workforce/engineering/"), "Sample Worker")
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(url), "Sample Worker")
        self.assertEqual(self.client.get(photo_url).status_code, 200)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_email_recovery_uses_single_use_expiring_code_without_account_enumeration(self):
        client = Client()
        known = client.post("/forgot-password/", {"email": "worker@example.com"})
        unknown = Client().post("/forgot-password/", {"email": "unknown@example.com"})
        self.assertEqual(known.content, unknown.content)
        self.assertEqual(len(mail.outbox), 1)
        code = re.search(r"\b([0-9]{8})\b", mail.outbox[0].body)[1]
        saved_code = PasswordResetCode.objects.get(account=self.member)
        self.assertNotEqual(saved_code.code_hash, code)
        response = client.post("/reset-password/", {
            "code": code, "new_password1": REPLACEMENT, "new_password2": REPLACEMENT,
        })
        self.assertRedirects(response, "/sign-in/", fetch_redirect_response=False)
        self.member.refresh_from_db()
        self.assertTrue(self.member.check_password(REPLACEMENT))
        self.assertFalse(PasswordResetCode.objects.filter(account=self.member).exists())

    def test_all_localized_routes_render_and_login_is_throttled(self):
        self.client.force_login(self.admin)
        for lang in ("en", "ta", "si"):
            for url in ["/", "/workforce/", "/apply/", "/manage/", *[f"/workforce/{slug}/" for slug in CATEGORIES]]:
                response = self.client.get(url, {"lang": lang})
                self.assertContains(response, f'<html lang="{lang}">')
        self.client.logout()
        for _ in range(12):
            self.assertEqual(self.client.post("/sign-in/", {"username": "worker", "password": ""}).status_code, 401)
        self.assertEqual(self.client.post("/sign-in/", {"username": "worker", "password": PASSWORD}).status_code, 429)
