(() => {
  "use strict";
  const form = document.getElementById("smart-guide-form");
  const field = document.getElementById("smart-guide-question");
  const answer = document.getElementById("smart-guide-answer");
  if (!form || !field || !answer) return;

  async function respond(question) {
    const value = String(question || "").trim();
    if (!value) return "لطفاً موضوع موردنظر را بنویسید یا یکی از گزینه‌ها را انتخاب کنید.";
    if (/(\d{10,}|09[۰-۹0-9]{9}|کد ملی|شماره ملی)/.test(value)) {
      return "برای حفظ حریم خصوصی، شماره تماس، کد ملی یا شناسه نوبت را در این راهنما وارد نکنید. از پیوند خصوصی مدیریت نوبت استفاده کنید.";
    }
    const url = new URL("/api/guide/", window.location.origin);
    url.searchParams.set("q", value.slice(0, 180));
    try {
      const response = await fetch(url.toString(), {
        method: "GET",
        credentials: "same-origin",
        headers: { "Accept": "application/json" },
        cache: "no-store"
      });
      if (!response.ok) throw new Error("guide_unavailable");
      const data = await response.json();
      if (!data || typeof data.answer !== "string") throw new Error("invalid_guide_response");
      return data.answer;
    } catch (_) {
      return "راهنمای آنلاین موقتاً در دسترس نیست. می‌توانید از بخش پرسش‌های رایج استفاده کنید یا با پذیرش هماهنگ شوید.";
    }
  }

  async function submit(question) {
    answer.setAttribute("aria-busy", "true");
    answer.textContent = "در حال بررسی اطلاعات راهنما…";
    try {
      answer.textContent = await respond(question);
    } finally {
      answer.removeAttribute("aria-busy");
    }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    submit(field.value);
  });
  document.querySelectorAll("[data-guide-question]").forEach(button => {
    button.addEventListener("click", () => {
      field.value = button.getAttribute("data-guide-question") || "";
      submit(field.value);
    });
  });
})();