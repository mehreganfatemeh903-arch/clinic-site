(() => {
  "use strict";

  document.querySelectorAll(".payment-action-form").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = event.submitter || form.querySelector("button[type=submit]");
      const csrf = form.querySelector('input[name="csrfmiddlewaretoken"]')?.value;
      const status = document.getElementById("payment-submit-status");

      if (!csrf || !button || !status) {
        form.submit();
        return;
      }

      button.disabled = true;
      status.hidden = false;
      status.textContent = "در حال ثبت نتیجه پرداخت آزمایشی…";

      try {
        const response = await fetch(form.action, {
          method: "POST",
          credentials: "same-origin",
          mode: "same-origin",
          headers: {
            "X-CSRFToken": csrf,
            "X-Requested-With": "XMLHttpRequest"
          },
          body: new FormData(form)
        });

        if (!response.ok) {
          const responseBody = (await response.clone().text()).slice(0, 500);
          console.error("Mock payment POST rejected:", response.status, response.url, responseBody);
          throw new Error(`ثبت نتیجه پرداخت انجام نشد (HTTP ${response.status}). صفحه را تازه‌سازی و دوباره تلاش کنید.`);
        }

        window.location.assign(response.url);
      } catch (error) {
        status.textContent = error.message || "ارتباط با سرور برقرار نشد؛ دوباره تلاش کنید.";
        button.disabled = false;
      }
    });
  });
})();
