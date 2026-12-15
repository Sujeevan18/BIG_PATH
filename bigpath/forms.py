import io

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator
from PIL import Image, ImageOps, UnidentifiedImageError

from .content import SKILLS, categories

DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class MemberForm(UserCreationForm):
    email = forms.EmailField(max_length=254)

    class Meta(UserCreationForm.Meta):
        fields = ("username", "email")

    username = forms.RegexField(
        regex=r"^[a-z0-9][a-z0-9_.-]{2,59}$", max_length=60,
        widget=forms.TextInput(attrs={"autocomplete": "off", "autocapitalize": "off"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key in ("password1", "password2"):
            field = self.fields[key]
            field.validators.append(MaxLengthValidator(256))
            field.widget.attrs["maxlength"] = 256

    def clean_email(self):
        email = self.cleaned_data["email"].strip().casefold()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise ValidationError("This email address is already assigned to an account.")
        return email


class RecoveryEmailForm(forms.Form):
    email = forms.EmailField(max_length=254)

    def __init__(self, *args, account=None, check_unique=True, **kwargs):
        self.account = account
        self.check_unique = check_unique
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().casefold()
        matches = get_user_model().objects.filter(email__iexact=email)
        if self.account:
            matches = matches.exclude(pk=self.account.pk)
        if self.check_unique and matches.exists():
            raise ValidationError("This email address is already assigned to another account.")
        return email


class RecoveryCodeForm(forms.Form):
    code = forms.RegexField(regex=r"^[0-9]{8}$", max_length=8, min_length=8)


class WorkforceSearchForm(forms.Form):
    district = forms.CharField(max_length=100, required=False)
    area = forms.CharField(max_length=100, required=False)
    place = forms.CharField(max_length=100, required=False)

    def __init__(self, *args, t, **kwargs):
        super().__init__(*args, **kwargs)
        for key in ("district", "area", "place"):
            self.fields[key].label = t[key]
            self.fields[key].widget.attrs.update({"autocomplete": "off", "maxlength": 100})


class ApplicationForm(forms.Form):
    full_name = forms.CharField(max_length=160)
    address = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 2}))
    city = forms.CharField(max_length=100)
    district = forms.CharField(max_length=100, required=False)
    area = forms.CharField(max_length=100, required=False)
    place = forms.CharField(max_length=100, required=False)
    email = forms.EmailField(required=False)
    phone1 = forms.RegexField(r"^\+?[0-9 ()-]{7,24}$", widget=forms.TextInput(attrs={"type": "tel"}))
    phone2 = forms.RegexField(r"^\+?[0-9 ()-]{7,24}$", required=False, widget=forms.TextInput(attrs={"type": "tel"}))
    category = forms.ChoiceField()
    role = forms.ChoiceField()
    photo = forms.FileField(required=False, widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}))
    other_skills = forms.MultipleChoiceField(required=False, widget=forms.CheckboxSelectMultiple)
    other = forms.CharField(max_length=160, required=False)
    qualifications = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 3}))
    period_from = forms.DateField(widget=DATE, required=False)
    period_to = forms.DateField(widget=DATE, required=False)
    period_total = forms.CharField(max_length=100, required=False)
    previous = forms.ChoiceField()
    years = forms.DecimalField(min_value=0, max_value=80, decimal_places=1, required=False)
    licence = forms.ChoiceField()
    licence_type = forms.CharField(max_length=80, required=False)
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 3}))
    declaration = forms.BooleanField()
    signature = forms.CharField(max_length=160)
    signed_date = forms.DateField(widget=DATE)

    def __init__(self, *args, lang, t, selected="", **kwargs):
        super().__init__(*args, **kwargs)
        self.groups = categories(lang)
        self.fields["category"].choices = [("", t["choose"])] + [(group["slug"], group["label"]) for group in self.groups]
        self.initial["category"] = selected
        self.fields["role"].choices = [("", t["choose"])] + [
            (group["label"], [(f"{group['slug']}.{key}", role) for key, role in group["roles"].items()])
            for group in self.groups
        ]
        self.fields["other_skills"].choices = [(key, t[key]) for key in SKILLS]
        for key in ("previous", "licence"):
            self.fields[key].choices = [("", t["choose"]), ("yes", t["yes"]), ("no", t["no"])]
        self.skill_rows = []
        for number in range(1, 6):
            row = []
            for key in ("skill", "experience", "remarks"):
                name = f"{key}_{number}"
                self.fields[name] = forms.CharField(max_length=180, required=False, label=t[key])
                row.append(self[name])
            self.skill_rows.append(row)
        for key, field in self.fields.items():
            field.label = t.get(key, field.label)
            field.error_messages.update(dict.fromkeys(
                ("invalid", "invalid_choice", "max_length", "min_value", "max_value", "max_digits", "max_decimal_places"),
                t["invalid"],
            ))
            field.error_messages["required"] = t["required"]
            if key not in {"other_skills", "declaration"}:
                field.widget.attrs.setdefault("autocomplete", "off")
        self.t = t

    def clean_phone1(self):
        return self.validate_phone(self.cleaned_data["phone1"])

    def clean_phone2(self):
        phone = self.cleaned_data["phone2"]
        return self.validate_phone(phone) if phone else ""

    def validate_phone(self, phone):
        digits = sum(character.isdecimal() for character in phone)
        if not 7 <= digits <= 15:
            raise ValidationError(self.t["invalid"])
        return phone

    def clean_photo(self):
        photo = self.cleaned_data["photo"]
        if not photo:
            return None
        if photo.size > 2 * 1024 * 1024:
            raise ValidationError(self.t["photo_help"])
        try:
            with Image.open(photo, formats=["JPEG", "PNG", "WEBP"]) as image:
                if image.width * image.height > 16_000_000:
                    raise ValueError("Image exceeds pixel limit")
                image.thumbnail((960, 960))
                output = io.BytesIO()
                ImageOps.exif_transpose(image).convert("RGB").save(output, "JPEG", quality=86)
                return output.getvalue()
        except (OSError, UnidentifiedImageError, ValueError, Image.DecompressionBombError) as error:
            raise ValidationError(self.t["photo_help"]) from error

    def clean(self):
        data = super().clean()
        role = data.get("role", "")
        if role and role.split(".")[0] != data.get("category"):
            self.add_error("role", self.t["error_role"])
        start, end = data.get("period_from"), data.get("period_to")
        if start and end and end < start:
            self.add_error("period_to", self.t["date_range"])
        for answer, dependent in (("previous", "years"), ("licence", "licence_type")):
            if data.get(answer) == "yes" and data.get(dependent) in (None, ""):
                self.add_error(dependent, self.t["required"])
            if data.get(answer) == "no":
                data[dependent] = None
        return data
