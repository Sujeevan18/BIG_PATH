import ipaddress
import json
import time
import unicodedata
from functools import wraps

from django import forms
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core.paginator import Paginator
from django.core.validators import MaxLengthValidator
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .content import CATEGORIES, COUNTERS, LANGUAGES, ROOT, categories, company, strings
from .forms import ApplicationForm, MemberForm
from .models import AccountSetup, Application, Counter, LoginAttempt

User = get_user_model()
IMAGE_NAMES = {"office", "identity", "quality", "safety", "innovation", "dedication", "form-reference", "construction", "civil",
               "training", "engineering", "technicians", "machinery", "handover"}


def private_headers(get_response):
    def middleware(request):
        lang = request.GET.get("lang", request.COOKIES.get("bigpath_lang", "en"))
        request.lang = lang if lang in LANGUAGES else "en"
        request.t = strings(request.lang)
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
    direct_address = request.META.get("REMOTE_ADDR", "")
    proxy_address = request.META.get("HTTP_X_REAL_IP") if settings.TRUST_HTTPS_PROXY else None
    try:
        address = str(ipaddress.ip_address(proxy_address or direct_address))
    except ValueError:
        address = "unknown"
    window = int(time.time()) // 900
    limits = [(f"ip:{address}", 50), (f"user:{username.lower()}", 12)]
    with transaction.atomic():
        for subject, limit in limits:
            key = salted_hmac("bigpath-login", subject, algorithm="sha256").hexdigest()
            item, _ = LoginAttempt.objects.get_or_create(key=key, window=window)
            if not LoginAttempt.objects.filter(pk=item.pk, attempts__lt=limit).update(attempts=F("attempts") + 1):
                return False
        LoginAttempt.objects.filter(window__lt=window - 1).delete()
    return True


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
    return screen(request, "dashboard.html", title=request.t["home"], company=company(request.lang),
                  metrics=[{"label": request.t[key], "value": saved.get(key), "image": image}
                           for key, image in COUNTERS.items()],
                  services=[{"label": request.t[key], "description": request.t[key + "_desc"], "image": key}
                            for key in ("construction", "civil", "training")],
                  categories=categories(request.lang),
                  values=[(key, request.t[key]) for key in ("quality", "safety", "innovation", "dedication")])


@require_GET
@member
def workforce(request):
    return screen(request, "workforce.html", title=request.t["workforce"], categories=categories(request.lang))


def visible_applications(user):
    records = Application.objects.all().defer("photo")
    return records if user.is_superuser else records.filter(applicant=user)


@require_GET
@member
def category(request, slug):
    group = next((item for item in categories(request.lang) if item["slug"] == slug), None)
    if group is None:
        raise Http404
    page = Paginator(visible_applications(request.user).filter(category=slug), 24).get_page(request.GET.get("page"))
    return screen(request, "category.html", title=group["label"], group=group, page=page)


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
        record = Application.objects.create(applicant=request.user, category=slug, full_name=full_name,
                                            city=city, photo=photo, details=json.loads(json.dumps(details, cls=DjangoJSONEncoder)))
        return redirect("application", pk=record.pk)
    return screen(request, "apply.html", title=request.t["apply"], form=form)


@require_GET
@member
def application(request, pk):
    record = get_object_or_404(visible_applications(request.user), pk=pk)
    t = request.t
    details = record.details
    rows = [(t[key], details[key]) for key in ("address", "email", "phone1", "phone2") if details.get(key)]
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


@require_http_methods(["GET", "POST"])
@member
def manage(request):
    if not request.user.is_superuser:
        return screen(request, "message.html", 403, heading=request.t["forbidden"])
    t = request.t
    action = request.POST.get("action") if request.method == "POST" else None
    if request.method == "POST" and action not in {"counters", "create", "toggle"}:
        return HttpResponse(status=400)
    counts = CountersForm(request.POST if action == "counters" else None, t=t,
                          initial=dict(Counter.objects.values_list("slug", "value")))
    account = MemberForm(request.POST if action == "create" else None)
    error = False
    if action == "counters" and counts.is_valid():
        with transaction.atomic():
            for key, value in counts.cleaned_data.items():
                Counter.objects.update_or_create(slug=key, defaults={"value": value})
        return redirect("/manage/?saved=1")
    if action == "create" and account.is_valid():
        try:
            with transaction.atomic():
                AccountSetup.objects.create(account=account.save())
        except IntegrityError:
            error = True
        else:
            return redirect("/manage/?saved=1")
    if action == "toggle":
        raw_id = request.POST.get("account", "")
        if not raw_id.isascii() or not raw_id.isdecimal() or len(raw_id) > 16:
            return HttpResponse(status=400)
        with transaction.atomic():
            target = get_object_or_404(User, pk=int(raw_id), is_superuser=False, is_staff=False, accountsetup__isnull=False)
            target.is_active = request.POST.get("enabled") == "1"
            target.save(update_fields=["is_active"])
            AccountSetup.objects.filter(account=target).update(session_version=F("session_version") + 1)
        return redirect("/manage/?saved=1")
    for key, label in (("username", "username"), ("password1", "temporary_password"), ("password2", "new_password2")):
        account.fields[key].label = t[label]
        account.fields[key].help_text = ""
    page = Paginator(User.objects.filter(accountsetup__isnull=False).order_by("username"), 24).get_page(request.GET.get("page"))
    return screen(request, "manage.html", title=t["manage"], counts=counts, account=account, page=page,
                  saved=request.GET.get("saved") == "1", error=error)
