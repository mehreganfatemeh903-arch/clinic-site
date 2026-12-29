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
