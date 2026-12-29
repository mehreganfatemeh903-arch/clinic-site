(() => {
  "use strict";
  const form = document.getElementById("smart-guide-form");
  const field = document.getElementById("smart-guide-question");
  const answer = document.getElementById("smart-guide-answer");
  const status = document.getElementById("guide-status");
  const aiConsent = document.getElementById("smart-guide-ai-consent");
  if (!form || !field || !answer) return;

  function csrfToken() {
    const item = document.cookie.split("; ").find(part => part.startsWith("csrftoken="));
    return item ? decodeURIComponent(item.slice("csrftoken=".length)) : "";
  }

  async function respond(question) {
    const value = String(question || "").trim();
    if (!value) return {answer: "لطفاً موضوع موردنظر را بنویسید یا یکی از گزینه‌ها را انتخاب کنید.", generative_ai: false};
    if (/(\d{7,}|[۰-۹]{7,}|[٠-٩]{7,}|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,})/.test(value)) {
      return {answer: "برای حفظ حریم خصوصی، شماره تماس، کد ملی، ایمیل یا شناسه نوبت را وارد نکنید.", generative_ai: false};
    }
    const endpoint = form.dataset.apiUrl || "/api/guide/";
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Accept": "application/json",
          "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
          "X-CSRFToken": csrfToken()
        },
        body: new URLSearchParams({
          q: value.slice(0, 180),
          ai_consent: aiConsent && aiConsent.checked ? "yes" : "no"
        }).toString(),
        cache: "no-store"
      });
      if (!response.ok) throw new Error("guide_unavailable");
      const data = await response.json();
      if (!data || typeof data.answer !== "string") throw new Error("invalid_guide_response");
      return data;
    } catch (_) {
      return {answer: "راهنمای آنلاین موقتاً در دسترس نیست. می‌توانید از بخش پرسش‌های رایج استفاده کنید یا با پذیرش هماهنگ شوید.", generative_ai: false};
    }
  }

  async function submit(question) {
    answer.setAttribute("aria-busy", "true");
    answer.textContent = "در حال بررسی اطلاعات راهنما…";
    try {
      const result = await respond(question);
      answer.textContent = result.answer;
      if (status) status.textContent = result.generative_ai ? "پاسخ AI" : "راهنمای محلی";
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