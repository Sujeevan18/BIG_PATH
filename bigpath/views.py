import ipaddress
import json
import secrets
import smtplib
import time
import unicodedata
from functools import wraps

from django import forms
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.core.validators import MaxLengthValidator
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .content import CATEGORIES, COUNTERS, FINANCIAL_METRICS, LANGUAGES, ROOT, categories, company, strings
from .forms import ApplicationForm, MemberForm, RecoveryCodeForm, RecoveryEmailForm, WorkforceSearchForm
from .models import AccountSetup, Application, Counter, FinancialMetric, LoginAttempt, PasswordResetCode

User = get_user_model()
IMAGE_NAMES = {"office", "identity", "quality", "safety", "innovation", "dedication", "form-reference", "construction", "civil",
               "training", "engineering", "technicians", "machinery", "handover"}


def private_headers(get_response):
    def middleware(request):
        lang = request.GET.get("lang", request.COOKIES.get("bigpath_lang", "en"))
        request.lang = lang if lang in LANGUAGES else "en"
        request.t = strings(request.lang)
        if not settings.DEBUG and not client_ip_allowed(request):
            response = HttpResponse(status=404)
        else:
            try:
                size = int(request.META.get("CONTENT_LENGTH") or 0)
            except ValueError:
                size = -1
            if size < 0 or size > 3 * 1024 * 1024:
                response = screen(request, "message.html", 413, heading=request.t["too_large"])
            else:
                response = get_response(request)
        response["Cache-Control"] = "private, no-store"
        response["Content-Language"] = request.lang
        response["X-Robots-Tag"] = "noindex, nofollow"
        response["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )
        if request.GET.get("lang") in LANGUAGES:
            response.set_cookie("bigpath_lang", request.lang, max_age=31536000,
                                secure=not settings.DEBUG, httponly=True, samesite="Lax")
        return response

    return middleware


def request_ip(request):
    proxy_address = request.META.get("HTTP_X_REAL_IP") if settings.TRUST_HTTPS_PROXY else None
    try:
        return ipaddress.ip_address(proxy_address or request.META.get("REMOTE_ADDR", ""))
    except ValueError:
        return None


def client_ip_allowed(request):
    address = request_ip(request)
    return address is not None and any(address.version == network.version and address in network
                                       for network in settings.ACCESS_CIDRS)


def reserve_recovery_attempt(request, email):
    address = request_ip(request)
    ip = str(address) if address else "unknown"
    window = int(time.time()) // 900
    limits = [(f"ip:{ip}", 8), (f"email:{email.casefold()}", 3)]
    with transaction.atomic():
        for subject, limit in limits:
            key = salted_hmac("bigpath-recovery-limit", subject, algorithm="sha256").hexdigest()
            item, _ = LoginAttempt.objects.get_or_create(key=key, window=window)
            if not LoginAttempt.objects.filter(pk=item.pk, attempts__lt=limit).update(attempts=F("attempts") + 1):
                return False
        LoginAttempt.objects.filter(window__lt=window - 1).delete()
    return True


def password_reset_digest(user, code):
    return salted_hmac("bigpath-password-reset", f"{user.pk}:{code}", secret=settings.SECRET_KEY,
                       algorithm="sha256").hexdigest()


def screen(request, template, status=200, **context):
    language_links = []
    for code, label in LANGUAGES.items():
        query = request.GET.copy()
        query["lang"] = code
        language_links.append((code, label, f"{request.path}?{query.urlencode()}"))
    return render(request, template, {"t": request.t, "lang": request.lang,
                                     "language_links": language_links, **context}, status=status)


def csrf_failure(request, reason=""):
    return screen(request, "message.html", 403, heading=request.t["error_csrf"])


def not_found(request, exception):
    return screen(request, "message.html", 404, heading=request.t["not_found"])


def member(view):
    @wraps(view)
    def protected(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("sign_in")
        setup = AccountSetup.objects.filter(account=request.user).first()
        if setup and request.session.get("account_version") != setup.session_version:
            logout(request)
            return redirect("sign_in")
        if setup and setup.must_change_password and request.resolver_match.url_name != "password":
            return redirect("password")
        return view(request, *args, **kwargs)
    return protected


def reserve_login_attempt(request, username):
    address = request_ip(request)
    ip = str(address) if address else "unknown"
    window = int(time.time()) // 900
    limits = [(f"ip:{ip}", 50), (f"user:{username.lower()}", 12)]
    with transaction.atomic():
        for subject, limit in limits:
            key = salted_hmac("bigpath-login", subject, algorithm="sha256").hexdigest()
            item, _ = LoginAttempt.objects.get_or_create(key=key, window=window)
            if not LoginAttempt.objects.filter(pk=item.pk, attempts__lt=limit).update(attempts=F("attempts") + 1):
                return False
        LoginAttempt.objects.filter(window__lt=window - 1).delete()
    return True


@require_http_methods(["GET", "POST"])
def forgot_password(request):
    form = RecoveryEmailForm(request.POST if request.method == "POST" else None, check_unique=False)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        request.session.pop("password_reset_account_id", None)
        account_id = None
        if reserve_recovery_attempt(request, email):
            accounts = User.objects.filter(email__iexact=email, is_active=True)[:2]
            matches = list(accounts)
            if len(matches) == 1:
                user = matches[0]
                now = timezone.now()
                current = PasswordResetCode.objects.filter(account=user).first()
                if current and (now - current.created_at).total_seconds() < settings.PASSWORD_RESET_RESEND_SECONDS:
                    if (now - current.created_at).total_seconds() < settings.PASSWORD_RESET_CODE_TTL_SECONDS:
                        account_id = user.pk
                else:
                    code = f"{secrets.randbelow(100_000_000):08d}"
                    try:
                        delivered = send_mail(
                            "BIG PATH password recovery code",
                            f"Your BIG PATH password recovery code is {code}. It expires in 10 minutes. "
                            "If you did not request this, ignore this email.",
                            settings.DEFAULT_FROM_EMAIL,
                            [user.email],
                            fail_silently=False,
                        )
                    except (smtplib.SMTPException, OSError):
                        delivered = 0
                    if delivered == 1:
                        PasswordResetCode.objects.update_or_create(
                            account=user,
                            defaults={"code_hash": password_reset_digest(user, code), "created_at": now, "attempts": 0},
                        )
                        account_id = user.pk
        request.session["password_reset_account_id"] = account_id
        request.session.set_expiry(settings.PASSWORD_RESET_CODE_TTL_SECONDS)
        return screen(request, "password_reset_sent.html", title=request.t["forgot_password"])
    return screen(request, "forgot_password.html", title=request.t["forgot_password"], form=form)


@require_http_methods(["GET", "POST"])
def reset_password(request):
    user_id = request.session.get("password_reset_account_id")
    user = User.objects.filter(pk=user_id, is_active=True).first() if user_id else None
    form_data = request.POST if request.method == "POST" else None
    code_form = RecoveryCodeForm(form_data)
    password_form = SetPasswordForm(user or User(), form_data)
    for field in password_form.fields.values():
        field.validators.append(MaxLengthValidator(256))
        field.widget.attrs["maxlength"] = 256
    error = False
    if request.method == "POST":
        code_valid = code_form.is_valid()
        password_valid = password_form.is_valid()
        completed = False
        if user:
            with transaction.atomic():
                reset = PasswordResetCode.objects.select_for_update().filter(account=user).first()
                if (not reset or (timezone.now() - reset.created_at).total_seconds() >= settings.PASSWORD_RESET_CODE_TTL_SECONDS
                        or reset.attempts >= settings.PASSWORD_RESET_CODE_MAX_ATTEMPTS):
                    error = True
                elif not code_valid or not constant_time_compare(
                    reset.code_hash, password_reset_digest(user, code_form.cleaned_data["code"])
                ):
                    reset.attempts += 1
                    reset.save(update_fields=["attempts"])
                    error = True
                elif password_valid:
                    password_form.save()
                    AccountSetup.objects.filter(account=user).update(
                        must_change_password=False, session_version=F("session_version") + 1,
                    )
                    reset.delete()
                    completed = True
        else:
            error = True
        if completed:
            request.session.flush()
            return redirect("sign_in")
    for key, field in password_form.fields.items():
        if key in request.t:
            field.label = request.t[key]
        field.help_text = ""
    code_form.fields["code"].label = request.t["recovery_code"]
    if code_form.errors:
        code_form.fields["code"].error_messages["invalid"] = request.t["invalid"]
    return screen(request, "reset_password.html", title=request.t["reset_password"], code_form=code_form,
                  password_form=password_form, error=error)


@require_http_methods(["GET", "POST"])
def sign_in(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    error = False
    status = 200
    if request.method == "POST":
        raw_username = request.POST.get("username", "").strip()
        username = unicodedata.normalize("NFKC", raw_username) if len(raw_username) <= 150 else ""
        secret = request.POST.get("password", "")
        allowed = reserve_login_attempt(request, username)
        if allowed and 0 < len(username) <= 150 and 0 < len(secret) <= 256:
            user = authenticate(request, username=username, password=secret)
            if user:
                login(request, user)
                setup = AccountSetup.objects.filter(account=user).first()
                if setup:
                    request.session["account_version"] = setup.session_version
                return redirect("password" if setup and setup.must_change_password else "dashboard")
        error = True
        status = 401 if allowed else 429
    return screen(request, "login.html", status, title=request.t["sign_in"], error=error)


@require_POST
def sign_out(request):
    logout(request)
    return redirect("sign_in")


@require_http_methods(["GET", "POST"])
@member
def password(request):
    form = PasswordChangeForm(request.user, request.POST if request.method == "POST" else None)
    for field in form.fields.values():
        field.validators.append(MaxLengthValidator(256))
        field.widget.attrs["maxlength"] = 256
    if form.is_valid():
        with transaction.atomic():
            user = form.save()
            AccountSetup.objects.filter(account=user).update(must_change_password=False)
        update_session_auth_hash(request, user)
        return redirect("dashboard")
    for key, field in form.fields.items():
        field.label = request.t[key]
        field.help_text = ""
    return screen(request, "password.html", title=request.t["change_password"], form=form)


@require_GET
@member
def dashboard(request):
    saved = dict(Counter.objects.values_list("slug", "value"))
    financial = {slug: (amount, period) for slug, amount, period in
                 FinancialMetric.objects.values_list("slug", "amount", "period")}
    return screen(request, "dashboard.html", title=request.t["home"], company=company(request.lang),
                  metrics=[{"label": request.t[key], "value": saved.get(key), "image": image}
                           for key, image in COUNTERS.items()],
                  services=[{"label": request.t[key], "description": request.t[key + "_desc"], "image": key}
                            for key in ("construction", "civil", "training")],
                  categories=categories(request.lang),
                  financial_metrics=[{"label": request.t[key], "amount": financial.get(key, (None, ""))[0],
                                      "period": financial.get(key, (None, ""))[1]} for key in FINANCIAL_METRICS],
                  values=[(key, request.t[key]) for key in ("quality", "safety", "innovation", "dedication")])


@require_GET
@member
def workforce(request):
    return screen(request, "workforce.html", title=request.t["workforce"], categories=categories(request.lang))


def visible_applications(user):
    records = Application.objects.all().defer("photo")
    return records if user.is_superuser else Application.objects.none()


@require_GET
@member
def category(request, slug):
    group = next((item for item in categories(request.lang) if item["slug"] == slug), None)
    if group is None:
        raise Http404
    records = Application.objects.filter(category=slug)
    search_form = WorkforceSearchForm(request.GET if request.GET else None, t=request.t)
    filters = {}
    filter_active = False
    search_is_valid = True
    if request.GET:
        search_is_valid = search_form.is_valid()
        if search_is_valid:
            for key in ("district", "area", "place"):
                value = search_form.cleaned_data[key]
                if value:
                    filters[f"{key}__iexact"] = value
                    filter_active = True
        else:
            records = records.none()
    matches = records.filter(**filters)
    matching_count = matches.count()
    visible = visible_applications(request.user).filter(category=slug, **filters)
    if not search_is_valid:
        visible = visible.none()
    page = Paginator(visible, 24).get_page(request.GET.get("page"))
    page_query = request.GET.copy()
    page_query.pop("page", None)
    return screen(request, "category.html", title=group["label"], group=group, page=page,
                  search_form=search_form, matching_count=matching_count, filter_active=filter_active,
                  page_query=page_query.urlencode())


@require_http_methods(["GET", "POST"])
@member
def apply(request):
    selected = request.GET.get("category", "")
    form = ApplicationForm(request.POST if request.method == "POST" else None, request.FILES or None,
                           lang=request.lang, t=request.t, selected=selected if selected in CATEGORIES else "")
    if form.is_valid():
        details = form.cleaned_data.copy()
        photo = details.pop("photo")
        details["declaration_text"] = request.t["declaration"]
        details["declaration_language"] = request.lang
        slug = details.pop("category")
        full_name = details.pop("full_name")
        city = details.pop("city")
        district = details.pop("district")
        area = details.pop("area")
        place = details.pop("place")
        Application.objects.create(applicant=request.user, category=slug, full_name=full_name,
                                   city=city, district=district, area=area, place=place, photo=photo,
                                   details=json.loads(json.dumps(details, cls=DjangoJSONEncoder)))
        return redirect("application_submitted")
    return screen(request, "apply.html", title=request.t["apply"], form=form)


@require_GET
@member
def application_submitted(request):
    return screen(request, "message.html", heading=request.t["application_received"])


@require_GET
@member
def application(request, pk):
    if not request.user.is_superuser:
        raise Http404
    record = get_object_or_404(visible_applications(request.user), pk=pk)
    t = request.t
    details = record.details
    rows = [(t[key], details[key]) for key in ("address", "email", "phone1", "phone2") if details.get(key)]
    rows.extend((t[key], value) for key, value in
                (("district", record.district), ("area", record.area), ("place", record.place)) if value)
    group = next(group for group in categories(request.lang) if group["slug"] == record.category)
    role_key = details["role"].split(".", 1)[1]
    rows.append((t["role"], group["roles"].get(role_key, role_key)))
    for number in range(1, 6):
        for key in ("skill", "experience", "remarks"):
            value = details.get(f"{key}_{number}")
            if value:
                rows.append((f"{number} · {t[key]}", value))
    if details.get("other_skills"):
        rows.append((t["other_skills"], ", ".join(t[key] for key in details["other_skills"])))
    for key in ("other", "qualifications", "period_from", "period_to", "period_total", "previous", "years",
                "licence", "licence_type", "notes", "signature", "signed_date"):
        if details.get(key):
            rows.append((t[key], t[details[key]] if key in ("previous", "licence") else details[key]))
    has_photo = Application.objects.filter(pk=record.pk, photo__isnull=False).exists()
    return screen(request, "application.html", title=record.full_name, record=record, rows=rows,
                  group=group, has_photo=has_photo, declaration=details["declaration_text"],
                  declaration_language=details["declaration_language"])


@require_GET
@member
def application_photo(request, pk):
    if not request.user.is_superuser:
        raise Http404
    record = get_object_or_404(visible_applications(request.user).only("photo"), pk=pk, photo__isnull=False)
    return HttpResponse(bytes(record.photo), content_type="image/jpeg")


@require_GET
@member
def media(request, name):
    if name not in IMAGE_NAMES:
        raise Http404
    return FileResponse((ROOT / "assets" / f"{name}.webp").open("rb"), content_type="image/webp")


class CountersForm(forms.Form):
    def __init__(self, *args, t, **kwargs):
        super().__init__(*args, **kwargs)
        for key in COUNTERS:
            self.fields[key] = forms.IntegerField(
                label=t[key], min_value=0, max_value=999999999, required=False,
                error_messages=dict.fromkeys(("invalid", "min_value", "max_value"), t["invalid"]),
            )


class FinancialMetricsForm(forms.Form):
    def __init__(self, *args, t, **kwargs):
        super().__init__(*args, **kwargs)
        for key in FINANCIAL_METRICS:
            self.fields[f"{key}_amount"] = forms.DecimalField(
                label=t[key], min_value=0, max_digits=16, decimal_places=2, required=False,
                error_messages=dict.fromkeys(("invalid", "min_value", "max_value", "max_digits", "max_decimal_places"), t["invalid"]),
            )
            self.fields[f"{key}_period"] = forms.CharField(label=t["financial_period"], max_length=80, required=False)


@require_http_methods(["GET", "POST"])
@member
def manage(request):
    if not request.user.is_superuser:
        return screen(request, "message.html", 403, heading=request.t["forbidden"])
    t = request.t
    action = request.POST.get("action") if request.method == "POST" else None
    if request.method == "POST" and action not in {"counters", "financials", "create", "toggle", "self_email", "member_email"}:
        return HttpResponse(status=400)
    counts = CountersForm(request.POST if action == "counters" else None, t=t,
                          initial=dict(Counter.objects.values_list("slug", "value")))
    financial_initial = {}
    for slug, amount, period in FinancialMetric.objects.values_list("slug", "amount", "period"):
        financial_initial[f"{slug}_amount"] = amount
        financial_initial[f"{slug}_period"] = period
    financial_form = FinancialMetricsForm(request.POST if action == "financials" else None, t=t, initial=financial_initial)
    account = MemberForm(request.POST if action == "create" else None)
    self_email_form = RecoveryEmailForm(request.POST if action == "self_email" else None,
                                        account=request.user, initial={"email": request.user.email})
    self_email_form.fields["email"].label = t["email"]
    error = False
    if action == "counters" and counts.is_valid():
        with transaction.atomic():
            for key, value in counts.cleaned_data.items():
                Counter.objects.update_or_create(slug=key, defaults={"value": value})
        return redirect("/manage/?saved=1")
    if action == "financials" and financial_form.is_valid():
        with transaction.atomic():
            for key in FINANCIAL_METRICS:
                FinancialMetric.objects.update_or_create(
                    slug=key,
                    defaults={"amount": financial_form.cleaned_data[f"{key}_amount"],
                              "period": financial_form.cleaned_data[f"{key}_period"]},
                )
        return redirect("/manage/?saved=1")
    if action == "create" and account.is_valid():
        try:
            with transaction.atomic():
                AccountSetup.objects.create(account=account.save())
        except IntegrityError:
            error = True
        else:
            return redirect("/manage/?saved=1")
    if action == "self_email":
        if self_email_form.is_valid():
            request.user.email = self_email_form.cleaned_data["email"]
            request.user.save(update_fields=["email"])
            return redirect("/manage/?saved=1")
        error = True
    if action == "member_email":
        raw_id = request.POST.get("account", "")
        if not raw_id.isascii() or not raw_id.isdecimal() or len(raw_id) > 16:
            return HttpResponse(status=400)
        target = get_object_or_404(User, pk=int(raw_id), is_superuser=False, is_staff=False,
                                   accountsetup__isnull=False)
        member_email_form = RecoveryEmailForm(request.POST, account=target)
        member_email_form.fields["email"].label = t["email"]
        if member_email_form.is_valid():
            target.email = member_email_form.cleaned_data["email"]
            target.save(update_fields=["email"])
            return redirect("/manage/?saved=1")
        error = True
    if action == "toggle":
        raw_id = request.POST.get("account", "")
        if not raw_id.isascii() or not raw_id.isdecimal() or len(raw_id) > 16:
            return HttpResponse(status=400)
        with transaction.atomic():
            target = get_object_or_404(User, pk=int(raw_id), is_superuser=False, is_staff=False, accountsetup__isnull=False)
            target.is_active = request.POST.get("enabled") == "1"
            target.save(update_fields=["is_active"])
            AccountSetup.objects.filter(account=target).update(session_version=F("session_version") + 1)
            PasswordResetCode.objects.filter(account=target).delete()
        return redirect("/manage/?saved=1")
    for key, label in (("username", "username"), ("email", "email"),
                       ("password1", "temporary_password"), ("password2", "new_password2")):
        account.fields[key].label = t[label]
        account.fields[key].help_text = ""
    page = Paginator(User.objects.filter(accountsetup__isnull=False).order_by("username"), 24).get_page(request.GET.get("page"))
    return screen(request, "manage.html", title=t["manage"], counts=counts, financial_form=financial_form, account=account,
                  self_email_form=self_email_form, page=page,
                  saved=request.GET.get("saved") == "1", error=error)
