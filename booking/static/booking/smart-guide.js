(() => {
  "use strict";
  const form = document.getElementById("smart-guide-form");
  const field = document.getElementById("smart-guide-question");
  const answer = document.getElementById("smart-guide-answer");
  if (!form || !field || !answer) return;

  const responses = [
    { keys: ["رزرو", "نوبت", "وقت"], text: "برای رزرو، به بخش «دریافت نوبت» بروید؛ پزشک، نوع ویزیت و زمان آزاد را انتخاب کنید، سپس اطلاعات ضروری را وارد و درخواست را ثبت کنید. زمان‌ها از ظرفیت ثبت‌شده سامانه خوانده می‌شوند." },
    { keys: ["لغو", "تغییر", "جابجا", "عوض"], text: "از پیوند خصوصی مدیریت نوبت که پس از ثبت درخواست نمایش داده می‌شود استفاده کنید. اگر نوبت پرداخت‌شده باشد، برای تغییر یا لغو باید با کلینیک هماهنگ کنید." },
    { keys: ["پرداخت", "پول", "درگاه", "هزینه"], text: "ثبت درخواست نوبت و پرداخت موفق دو وضعیت جدا هستند. تا زمانی که درگاه بانکی واقعی به سامانه متصل و تأیید نشده باشد، پرداخت آنلاین واقعی فعال محسوب نمی‌شود." },
    { keys: ["پزشک", "دکتر", "تخصص"], text: "در بخش پزشکان می‌توانید نام یا تخصص را جست‌وجو کنید. فهرست از اطلاعات ثبت‌شده کلینیک دریافت می‌شود." },
    { keys: ["آنلاین", "تصویری", "متنی"], text: "نوع ویزیت را در مرحله دوم رزرو انتخاب کنید. امکان انتخاب هر نوع ویزیت به فعال بودن آن برای پزشک و ظرفیت موجود وابسته است." },
    { keys: ["پیگیری", "وضعیت", "کد"], text: "پس از ثبت درخواست، پیوند اختصاصی پیگیری نمایش داده می‌شود. آن پیوند محرمانه است؛ آن را فقط در اختیار خودتان نگه دارید." }
  ];

  function respond(question) {
    const normalized = String(question || "").trim().toLocaleLowerCase("fa");
    if (!normalized) return "لطفاً موضوع موردنظر را بنویسید یا یکی از گزینه‌ها را انتخاب کنید.";
    const match = responses.find(item => item.keys.some(key => normalized.includes(key)));
    if (match) return match.text;
    if (/(درد|علائم|دارو|درمان|تشخیص|نسخه|اورژانس)/.test(normalized)) {
      return "این راهنما امکان ارزیابی علائم، تشخیص یا پیشنهاد دارو ندارد. برای تصمیم پزشکی با پزشک دارای صلاحیت تماس بگیرید؛ در وضعیت اورژانسی از خدمات فوریت‌های پزشکی محل خود کمک بگیرید.";
    }
    return "برای راهنمایی دقیق‌تر، درباره یکی از این موضوع‌ها بپرسید: رزرو نوبت، پزشکان، نوع ویزیت، پیگیری، لغو یا وضعیت پرداخت. این راهنما فقط از اطلاعات ثابت سامانه استفاده می‌کند.";
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    answer.textContent = respond(field.value);
  });
  document.querySelectorAll("[data-guide-question]").forEach(button => {
    button.addEventListener("click", () => {
      field.value = button.getAttribute("data-guide-question") || "";
      answer.textContent = respond(field.value);
    });
  });
})();