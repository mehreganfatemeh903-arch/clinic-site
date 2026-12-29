from django.test import SimpleTestCase, override_settings

from booking.management.commands.araman_readiness import configuration_checks


class AramanReadinessConfigurationTests(SimpleTestCase):
    @override_settings(
        DEBUG=False,
        DEPLOYMENT_ENV="production",
        SECRET_KEY="x" * 64,
        ALLOWED_HOSTS=["clinic.example.test"],
        CSRF_TRUSTED_ORIGINS=["https://clinic.example.test"],
        PAYMENT_TEST_MODE=False,
        ZARINPAL_SANDBOX=False,
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST="smtp.example.test",
        DEFAULT_FROM_EMAIL="no-reply@clinic.example.test",
        EMAIL_USE_TLS=True,
        EMAIL_USE_SSL=False,
        EMAIL_HOST_USER="",
        EMAIL_HOST_PASSWORD="",
        ZARINPAL_MERCHANT_ID="",
        KAVENEGAR_API_KEY="",
        KAVENEGAR_SENDER="",
        KAVENEGAR_VERIFY_TEMPLATE="",
        JITSI_ENABLED=False,
        AI_ASSISTANT_ENABLED=False,
        AI_ASSISTANT_API_KEY="",
        AI_ASSISTANT_MODEL="",
    )
    def test_secure_core_configuration_passes_and_optional_services_are_not_blockers(self):
        checks = configuration_checks()
        required = [item for item in checks if item["required"]]
        optional = [item for item in checks if not item["required"]]
        self.assertTrue(all(item["status"] == "ok" for item in required))
        self.assertTrue(all(item["status"] == "not_configured" for item in optional))
        self.assertNotIn("x" * 64, str(checks))

    @override_settings(
        DEBUG=True,
        DEPLOYMENT_ENV="development",
        SECRET_KEY="short",
        ALLOWED_HOSTS=["*"],
        CSRF_TRUSTED_ORIGINS=["http://localhost"],
        PAYMENT_TEST_MODE=True,
        ZARINPAL_SANDBOX=True,
        EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend",
        EMAIL_HOST="",
        DEFAULT_FROM_EMAIL="no-reply@example.invalid",
        EMAIL_USE_TLS=False,
        EMAIL_USE_SSL=False,
        EMAIL_HOST_USER="",
        EMAIL_HOST_PASSWORD="",
    )
    def test_insecure_configuration_is_reported_as_blockers(self):
        checks = configuration_checks()
        blocked = {item["key"] for item in checks if item["status"] == "blocked"}
        self.assertTrue({
            "debug", "deployment_env", "secret_key", "allowed_hosts",
            "csrf_origins", "payment_test_mode", "smtp",
        }.issubset(blocked))

    def test_command_emits_json_and_strict_mode_fails_closed_without_production_runtime(self):
        import json
        from io import StringIO
        from django.core.management import call_command, CommandError

        output = StringIO()
        call_command("araman_readiness", as_json=True, stdout=output)
        report = json.loads(output.getvalue())
        self.assertFalse(report["ready"])
        self.assertGreater(report["required_blockers"], 0)
        self.assertIn("database", {item["key"] for item in report["checks"]})

        with self.assertRaises(CommandError):
            call_command("araman_readiness", strict=True, stdout=StringIO())
