from django import forms
from django.conf import settings
from django.utils import timezone

from .product_models import ContactInquiry


class ContactInquiryForm(forms.ModelForm):
    consent = forms.BooleanField(
        required=True,
        label="با ذخیره و پیگیری پیام خود موافقم.",
    )
    website = forms.CharField(
        required=False,
        label="",
        widget=forms.TextInput(attrs={
            "tabindex": "-1",
            "autocomplete": "off",
            "aria-hidden": "true",
        }),
    )

    class Meta:
        model = ContactInquiry
        fields = ("full_name", "email", "phone", "message")
        widgets = {
            "full_name": forms.TextInput(attrs={"autocomplete": "name", "maxlength": "100"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email", "inputmode": "email", "maxlength": "254"}),
            "phone": forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel", "maxlength": "11"}),
            "message": forms.Textarea(attrs={"rows": 5, "maxlength": "2000"}),
        }

    def clean_full_name(self):
        return self.cleaned_data["full_name"].strip()

    def clean_phone(self):
        phone = self.cleaned_data.get("phone", "").strip()
        if phone and (len(phone) != 11 or not phone.startswith("09") or not phone.isdigit()):
            raise forms.ValidationError("شماره همراه باید به شکل ۱۱ رقمی و با 09 وارد شود.")
        return phone

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("email") and not cleaned.get("phone"):
            raise forms.ValidationError("برای پیگیری پیام، شماره همراه یا ایمیل را وارد کنید.")
        return cleaned

    def save(self, commit=True):
        inquiry = super().save(commit=False)
        inquiry.consent_at = timezone.now()
        inquiry.consent_policy_version = settings.PRIVACY_POLICY_VERSION
        if commit:
            inquiry.save()
        return inquiry


class PatientRegistrationForm(forms.Form):
    full_name = forms.CharField(
        max_length=100,
        min_length=3,
        label="نام و نام خانوادگی",
        widget=forms.TextInput(attrs={"autocomplete": "name", "maxlength": "100"}),
    )
    phone = forms.CharField(
        max_length=11,
        min_length=11,
        label="شماره همراه",
        widget=forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel", "dir": "ltr", "maxlength": "11"}),
    )
    email = forms.EmailField(
        max_length=254,
        label="ایمیل برای بازیابی گذرواژه",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "inputmode": "email", "dir": "ltr"}),
    )
    password1 = forms.CharField(
        min_length=12,
        label="گذرواژه",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        min_length=12,
        label="تکرار گذرواژه",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    consent = forms.BooleanField(
        required=True,
        label="سیاست حریم خصوصی و شرایط استفاده را خوانده‌ام و با ایجاد حساب موافقم.",
    )

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip().translate(
            str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        )
        if len(phone) != 11 or not phone.startswith("09") or not phone.isdigit():
            raise forms.ValidationError("شماره همراه باید ۱۱ رقم و با 09 آغاز شود.")
        return phone

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        from django.contrib.auth import get_user_model
        from .product_models import PatientProfile
        if (
            get_user_model().objects.filter(email__iexact=email).exists()
            or PatientProfile.objects.filter(email__iexact=email).exists()
        ):
            raise forms.ValidationError("این ایمیل قبلاً برای حسابی ثبت شده است.")
        return email

    def clean_password1(self):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.password_validation import validate_password
        password = self.cleaned_data["password1"]
        candidate = get_user_model()(
            username=self.cleaned_data.get("phone", ""),
            email=self.cleaned_data.get("email", ""),
            first_name=self.cleaned_data.get("full_name", ""),
        )
        validate_password(password, user=candidate)
        return password

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("password1") and cleaned.get("password2") and cleaned["password1"] != cleaned["password2"]:
            self.add_error("password2", "تکرار گذرواژه با گذرواژه یکسان نیست.")
        phone = cleaned.get("phone")
        if phone:
            from .product_models import PatientProfile
            if PatientProfile.objects.filter(phone=phone).exists():
                self.add_error(None, "برای این شماره احتمالاً حسابی وجود دارد؛ وارد شوید یا با پذیرش مرکز تماس بگیرید.")
        return cleaned
