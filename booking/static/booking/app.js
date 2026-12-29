(() => {
"use strict";
const $ = (i) => document.getElementById(i);
const S = {}; let step = 0, filter = "ALL", docs = [], slots = [], slotRequest = 0;
const TITLES = ["\u0627\u0646\u062a\u062e\u0627\u0628 \u067e\u0632\u0634\u06a9", "\u0627\u0646\u062a\u062e\u0627\u0628 \u0634\u06cc\u0648\u0647 \u0648\u06cc\u0632\u06cc\u062a", "\u0627\u0646\u062a\u062e\u0627\u0628 \u0631\u0648\u0632 \u0648 \u0633\u0627\u0639\u062a", "\u0645\u0634\u062e\u0635\u0627\u062a \u0628\u06cc\u0645\u0627\u0631"];
const TYPES = [["inperson", "\u0648\u06cc\u0632\u06cc\u062a \u062d\u0636\u0648\u0631\u06cc"], ["video", "\u062f\u0631\u062e\u0648\u0627\u0633\u062a \u0645\u0634\u0627\u0648\u0631\u0647 \u062a\u0635\u0648\u06cc\u0631\u06cc"], ["text", "\u062f\u0631\u062e\u0648\u0627\u0633\u062a \u0645\u0634\u0627\u0648\u0631\u0647 \u0645\u062a\u0646\u06cc"]];
const initials = (name) => String(name || "").trim().slice(0, 1) || "پ";
const el = (t, x, c) => { const e = document.createElement(t); e.textContent = x || ""; e.className = c || ""; return e; };
const opt = (x, on, fn, c) => { const b = el("button", x, (c || "") + (on ? " on" : "")); b.type = "button"; b.setAttribute("aria-pressed", String(!!on)); b.onclick = fn; return b; };
const fa = (s) => String(s).replace(/\d/g, (d) => "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9"[d]);
const en = (s) => String(s).replace(/[\u06f0-\u06f9]/g, (c) => "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9".indexOf(c)).replace(/[\u0660-\u0669]/g, (c) => "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669".indexOf(c));
const dayLabel = (d) => { const p = d.split("-"); return new Date(+p[0], +p[1] - 1, +p[2]).toLocaleDateString("fa-IR", { weekday: "long", day: "numeric", month: "long" }); };
const getJSON = (u) => fetch(u, { credentials: "same-origin", cache: "no-store" }).then(async (r) => {
  let data;
  try { data = await r.json(); } catch (_) { throw new Error("invalid_json"); }
  if (!r.ok) { const error = new Error(data?.error || "request_failed"); error.status = r.status; error.data = data; throw error; }
  return data;
});
const cookie = (n) => { const m = document.cookie.match(new RegExp("(?:^|; )" + n + "=([^;]*)")); return m ? decodeURIComponent(m[1]) : ""; };
const msg = (t) => { $("msg").textContent = t || ""; };
const docById = (id) => docs.find((d) => d.id === id);
const loadSlots = () => {
  if (!S.doc) { slots = []; return Promise.resolve(); }
  const request = ++slotRequest;
  return getJSON("/api/slots/?doctor=" + encodeURIComponent(S.doc)).then((r) => {
    if (!Array.isArray(r.slots)) throw new Error("invalid_slots_response");
    if (request === slotRequest) slots = r.slots;
  });
};
const pick = (k, v) => { S[k] = v; msg(""); draw(); };
const pickDoc = (id) => {
  S.doc = id; delete S.day; delete S.slot; delete S.time; slots = []; msg("");
  draw();
  loadSlots().then(draw).catch(() => {
    slots = []; draw();
    msg("دریافت زمان‌های این پزشک انجام نشد؛ اتصال را بررسی و دوباره تلاش کنید.");
  });
};
const days = () => [...new Set(slots.map((s) => s.day))];
function renderDoctorShowcase() {
  const host = $("doctor-showcase");
  if (!host) return;
  const query = ($("doctor-search")?.value || "").trim().toLocaleLowerCase("fa");
  const visible = docs.filter((d) => (filter === "ALL" || d.specialty === filter) &&
    (!query || (d.name + " " + d.specialty).toLocaleLowerCase("fa").includes(query)));
  host.replaceChildren();
  if (!visible.length) {
    const empty = el("p", "\u067e\u0632\u0634\u06a9\u06cc \u0628\u0627 \u0627\u06cc\u0646 \u0645\u0634\u062e\u0635\u0627\u062a \u067e\u06cc\u062f\u0627 \u0646\u0634\u062f.");
    empty.className = "empty-state"; host.append(empty); return;
  }
  visible.forEach((d, i) => {
    const card = el("article", "", "doctor-card");
    const profile = el("a", "", "doctor-profile-link");
    profile.href = "/doctors/" + encodeURIComponent(d.id) + "/";
    profile.setAttribute("aria-label", "مشاهده صفحه " + d.name);
    const avatar = el("div", initials(d.name), "doctor-avatar");
    avatar.setAttribute("aria-hidden", "true");
    const meta = el("div", "", "doctor-meta");
    meta.append(el("span", "\u067e\u0632\u0634\u06a9"), el("h3", d.name), el("p", d.specialty));
    profile.append(avatar, meta);
    const action = opt("\u0631\u0632\u0631\u0648 \u0646\u0648\u0628\u062a \u0628\u0627 \u0627\u06cc\u0646 \u067e\u0632\u0634\u06a9", false, () => {
      pickDoc(d.id); step = 1; draw(); $("book").scrollIntoView({behavior:"smooth",block:"start"});
    }, "doctor-action");
    card.append(profile, action); host.append(card);
  });
}
function draw() {
  const specs = ["ALL", ...new Set(docs.map((d) => d.specialty))];
  $("spec").replaceChildren(...specs.map((v) => opt(v === "ALL" ? "\u0647\u0645\u0647 \u062a\u062e\u0635\u0635\u200c\u0647\u0627" : v, filter === v, () => {
    filter = v; const cur = docById(S.doc);
    if (v !== "ALL" && cur && cur.specialty !== v) { delete S.doc; delete S.day; delete S.slot; delete S.time; }
    step = 0; draw(); })));
  renderDoctorShowcase();
  $("bar").setAttribute("role", "progressbar");
  $("bar").setAttribute("aria-valuemin", "1");
  $("bar").setAttribute("aria-valuemax", "4");
  $("bar").setAttribute("aria-valuenow", String(step + 1));
  $("bar").setAttribute("aria-valuetext", "مرحله " + fa(step + 1) + " از ۴: " + TITLES[step]);
  $("bar").replaceChildren(...[0, 1, 2, 3].map((i) => { const part = el("span", "", i <= step ? "done" : ""); part.setAttribute("aria-hidden", "true"); part.title = TITLES[i]; return part; }));
  const st = $("stage"); st.replaceChildren(el("h3", TITLES[step]));
  if (step === 0) {
    if (!docs.length) {
      st.append(el("p", "هنوز پزشک فعالی برای رزرو ثبت نشده است. پس از ثبت پزشک و زمان‌های قابل رزرو، امکان ادامه نوبت‌دهی فعال می‌شود.", "empty-state"));
    } else {
      const g = el("div", "", "grid");
      docs.filter((d) => filter === "ALL" || d.specialty === filter).forEach((d) => {
        const b = opt("", S.doc === d.id, () => pickDoc(d.id), "doc");
        b.setAttribute("aria-pressed", String(S.doc === d.id));
        const avatar = el("div", initials(d.name), "av");
        const copy = el("span", "", "doc-copy");
        copy.append(el("b", d.name), el("small", d.specialty));
        b.append(avatar, copy); g.append(b); });
      st.append(g);
    }
  }
  if (step === 1) {
    const selectedDoctor = docById(S.doc);
    if (selectedDoctor) st.append(el("p", "\u067e\u0632\u0634\u06a9 " + selectedDoctor.name + " \u0627\u0646\u062a\u062e\u0627\u0628 \u0634\u062f\u0647 \u0627\u0633\u062a\u061b \u0628\u0631\u0627\u06cc \u062f\u06cc\u062f\u0646 \u0632\u0645\u0627\u0646\u200c\u0647\u0627\u06cc \u0642\u0627\u0628\u0644 \u0631\u0632\u0631\u0648\u060c \u0634\u06cc\u0648\u0647 \u0648\u06cc\u0632\u06cc\u062a \u0631\u0627 \u0627\u0646\u062a\u062e\u0627\u0628 \u06a9\u0646\u06cc\u062f.", "booking-context-note"));
    const r = el("div", "", "row");
    TYPES.forEach((t) => r.append(opt(t[1], S.type === t[0], () => pick("type", t[0]))));
    st.append(r);
    st.append(el("p", "\u062f\u0631\u062e\u0648\u0627\u0633\u062a\u200c\u0647\u0627\u06cc \u0645\u0634\u0627\u0648\u0631\u0647 \u062a\u0635\u0648\u06cc\u0631\u06cc \u0648 \u0645\u062a\u0646\u06cc \u067e\u0633 \u0627\u0632 \u062b\u0628\u062a \u062a\u0648\u0633\u0637 \u067e\u0630\u06cc\u0631\u0634 \u0647\u0645\u0627\u0647\u0646\u06af \u0645\u06cc\u200c\u0634\u0648\u0646\u062f\u061b \u062a\u0645\u0627\u0633 \u06cc\u0627 \u06af\u0641\u062a\u200c\u0648\u06af\u0648 \u062f\u0631 \u062e\u0648\u062f \u0633\u0627\u06cc\u062a \u0627\u0646\u062c\u0627\u0645 \u0646\u0645\u06cc\u200c\u0634\u0648\u062f.", "booking-service-note"));
  }
  if (step === 2) {
    if (!slots.length) st.append(el("p", "\u0641\u0639\u0644\u0627\u064b \u0632\u0645\u0627\u0646 \u0622\u0632\u0627\u062f\u06cc \u0628\u0631\u0627\u06cc \u0627\u06cc\u0646 \u067e\u0632\u0634\u06a9 \u0646\u06cc\u0633\u062a."));
    const r = el("div", "", "row");
    days().forEach((d) => r.append(opt(dayLabel(d), S.day === d, () => { S.day = d; delete S.slot; delete S.time; msg(""); draw(); })));
    st.append(r);
    if (S.day) {
      const t = el("div", "", "row");
      slots.filter((s) => s.day === S.day).forEach((s) => t.append(opt(fa(s.time), S.slot === s.id, () => { S.slot = s.id; S.time = s.time; msg(""); draw(); })));
      st.append(el("h3", "\u0633\u0627\u0639\u062a\u200c\u0647\u0627\u06cc \u0622\u0632\u0627\u062f"), t);
    }
  }
  if (step === 3) [["name", "نام و نام خانوادگی"], ["tel", "شماره موبایل"], ["email", "ایمیل (اختیاری)"]].forEach(([k, p]) => {
    const field = el("label", "", "booking-field");
    field.append(el("span", p));
    const i = el("input"); i.placeholder = p; i.value = S[k] || "";
    i.autocomplete = k === "name" ? "name" : k === "tel" ? "tel" : "email";
    if (k === "tel") { i.type = "tel"; i.inputMode = "tel"; }
    if (k === "email") { i.type = "email"; i.inputMode = "email"; }
    i.setAttribute("aria-label", p); i.oninput = () => { S[k] = i.value; };
    field.append(i); st.append(field);
  });
  if (step === 3) {
    const emailConsent = el("label", "", "booking-consent");
    const emailCheckbox = el("input");
    emailCheckbox.type = "checkbox";
    emailCheckbox.id = "email-notifications-consent";
    emailCheckbox.checked = S.emailNotifications === true;
    emailCheckbox.setAttribute("aria-label", "رضایت برای دریافت اعلان‌های نوبت از طریق ایمیل");
    emailCheckbox.onchange = () => { S.emailNotifications = emailCheckbox.checked; };
    emailConsent.append(emailCheckbox, el("span", "می‌خواهم اعلان‌های مربوط به نوبت را به ایمیل واردشده دریافت کنم."));
    st.append(emailConsent);
  }
  if (step === 3) {
    const bookingCard = document.querySelector(".booking-card");
    const testMode = bookingCard?.dataset.paymentTestMode === "true";
    const gatewayEnabled = bookingCard?.dataset.paymentGatewayEnabled === "true";
    if (testMode) {
      const label = el("label", "روش پرداخت آزمایشی", "payment-label");
      const select = el("select", "", "payment-mode"); select.id = "payment-mode"; label.htmlFor = "payment-mode";
      [["deposit", "شبیه‌سازی بیعانه"], ["full", "شبیه‌سازی پرداخت کامل"]].forEach(([v, t]) => { const o = el("option", t); o.value = v; select.append(o); });
      select.value = S.payment_mode || "full"; select.onchange = () => { S.payment_mode = select.value; };
      st.append(label, select);
      st.append(el("p", "این محیط فقط پرداخت را شبیه‌سازی می‌کند؛ هیچ وجهی دریافت یا منتقل نمی‌شود.", "payment-test-note"));
    } else if (gatewayEnabled) {
      S.payment_mode = "full";
      st.append(el("p", "پس از ثبت درخواست، به درگاه امن زرین‌پال هدایت می‌شوید. وضعیت پرداخت فقط پس از تأیید سمت سرور ثبت خواهد شد.", "payment-gateway-note"));
    } else {
      S.payment_mode = "full";
      st.append(el("p", "درگاه بانکی هنوز پیکربندی نشده است. ثبت درخواست، پرداخت انجام نمی‌دهد؛ وضعیت مالی تا بررسی رسید خارج از سامانه و تأیید دستی کارکنان در حالت انتظار می‌ماند.", "payment-offline-note"));
    }
  }
  if (step === 3) {
    const consent = el("label", "", "booking-consent");
    const checkbox = el("input");
    checkbox.type = "checkbox";
    checkbox.id = "privacy-consent";
    checkbox.required = true;
    checkbox.checked = Boolean(S.privacyConsent);
    checkbox.setAttribute("aria-label", "پذیرش سیاست حریم خصوصی و شرایط استفاده");
    checkbox.onchange = () => { S.privacyConsent = checkbox.checked; };
    consent.append(checkbox, el("span", "با ثبت درخواست، با سیاست حریم خصوصی و شرایط استفاده موافقم."));
    const links = el("p", "", "booking-consent-links");
    const privacyLink = document.createElement("a");
    privacyLink.href = "/privacy/";
    privacyLink.textContent = "سیاست حریم خصوصی";
    const termsLink = document.createElement("a");
    termsLink.href = "/terms/";
    termsLink.textContent = "شرایط استفاده";
    links.append(privacyLink, document.createTextNode(" و "), termsLink);
    st.append(consent, links);
  }
  const d = docById(S.doc), ty = TYPES.find((t) => t[0] === S.type);
  $("sum").replaceChildren(...[["\u067e\u0632\u0634\u06a9", d && d.name], ["\u0646\u0648\u0639", ty && ty[1]], ["\u0631\u0648\u0632", S.day && dayLabel(S.day)], ["\u0633\u0627\u0639\u062a", S.time && fa(S.time)]]
    .map(([n, v]) => { const line = el("p"); line.append(el("span", n), el("strong", v || "\u2014")); return line; }));
  $("back").disabled = step === 0; $("next").textContent = step === 3 ? "\u062b\u0628\u062a \u0646\u0648\u0628\u062a" : "\u0627\u062f\u0627\u0645\u0647";
  $("next").disabled = docs.length === 0;
  $("fast").disabled = docs.length === 0;
}
function submit() {
  if (!S.privacyConsent) { msg("برای ثبت نوبت، پذیرش سیاست حریم خصوصی و شرایط استفاده الزامی است."); return; }
  const tel = en(S.tel || "").trim();
  const email = (S.email || "").trim().toLowerCase();
  if (!S.slot || !(S.name || "").trim() || !/^09\\d{9}$/.test(tel)) { msg("نام، موبایل ۱۱ رقمی و ساعت را بررسی کنید."); return; }
  if (email && !/^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(email)) { msg("نشانی ایمیل واردشده معتبر نیست."); return; }
  if (S.emailNotifications === true && !email) { msg("برای دریافت اعلان ایمیلی، ابتدا نشانی ایمیل را وارد کنید."); return; }
  $("next").disabled = true;
  fetch("/api/book/", { method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-CSRFToken": cookie("csrftoken") },
    body: JSON.stringify({ slot: S.slot, name: S.name.trim(), phone: tel, email, email_notifications_consent: S.emailNotifications === true, visit: S.type, payment_mode: S.payment_mode || "full", privacy_consent: S.privacyConsent === true }) })
    .then((r) => r.json().then((j) => ({ ok: r.ok, j })))
    .then(({ ok, j }) => {
if (!ok) { msg(j.error === "taken" ? "این ساعت همین حالا رزرو شد؛ ساعت دیگری انتخاب کنید." : j.error === "consent_required" ? "برای ثبت نوبت، پذیرش سیاست حریم خصوصی و شرایط استفاده الزامی است." : j.error === "gateway_unavailable" ? "اتصال به درگاه پرداخت برقرار نشد؛ نوبت ثبت نشد. کمی بعد دوباره تلاش کنید." : "اطلاعات واردشده درست نیست.");
        if (j.error === "taken") { delete S.slot; delete S.time; step = 2; return loadSlots().then(draw); } return; }
      if (!j.checkout_url) {
        msg("نوبت شما ثبت شد. پرداخت آنلاین در این نسخه فعال نیست؛ وضعیت نوبت از صفحه پیگیری قابل مشاهده است.");
        if (j.manage_url) window.location.assign(j.manage_url);
        return;
      }
      window.location.assign(j.checkout_url);
    })
    .catch(() => msg("\u0627\u0631\u062a\u0628\u0627\u0637 \u0628\u0627 \u0633\u0631\u0648\u0631 \u0628\u0631\u0642\u0631\u0627\u0631 \u0646\u0634\u062f\u061b \u062f\u0648\u0628\u0627\u0631\u0647 \u062a\u0644\u0627\u0634 \u06a9\u0646\u06cc\u062f."))
    .finally(() => { $("next").disabled = false; });
}

$("back").onclick = () => { step--; msg(""); draw(); };
$("next").onclick = () => {
  if (!docs.length) { msg("تا زمانی که پزشک فعالی ثبت نشده باشد، امکان ادامه رزرو وجود ندارد."); return; }
  if (step === 3) { submit(); return; }
  const ok = [S.doc, S.type, S.slot][step];
  if (!ok) { msg("\u0644\u0637\u0641\u0627\u064b \u0627\u06cc\u0646 \u0645\u0631\u062d\u0644\u0647 \u0631\u0627 \u06a9\u0627\u0645\u0644 \u06a9\u0646\u06cc\u062f."); return; }
  step++; msg(""); draw();
};
$("fast").onclick = () => {
  if (!docs.length) { msg("در حال حاضر پزشک فعالی برای بررسی زمان آزاد وجود ندارد."); return; }
  const list = docs.filter((d) => filter === "ALL" || d.specialty === filter);
  Promise.all(list.map((d) => getJSON("/api/slots/?doctor=" + d.id).then((r) => ({ d, s: r.slots[0] })))).then((res) => {
    let best = null;
    res.forEach((x) => { if (x.s && (!best || x.s.day + x.s.time < best.s.day + best.s.time)) best = x; });
    if (!best) { msg("\u0641\u0639\u0644\u0627\u064b \u0632\u0645\u0627\u0646 \u0622\u0632\u0627\u062f\u06cc \u067e\u06cc\u062f\u0627 \u0646\u0634\u062f."); return; }
    Object.assign(S, { doc: best.d.id, day: best.s.day, slot: best.s.id, time: best.s.time });
    loadSlots().then(() => { step = S.type ? 3 : 1; draw(); $("book").scrollIntoView({ behavior: "smooth", block: "start" }); });
  }).catch(() => msg("دریافت زمان‌های آزاد انجام نشد؛ دوباره تلاش کنید."));
};
function loadDoctors() {
  const host = $("doctor-showcase");
  if (host) host.replaceChildren(el("p", "در حال دریافت فهرست پزشکان…", "loading-state"));
  getJSON("/api/doctors/").then((r) => {
    if (!Array.isArray(r.doctors)) throw new Error("invalid_doctors_response");
    docs = r.doctors;
    const requestedDoctor = Number(new URLSearchParams(window.location.search).get("doctor"));
    if (Number.isInteger(requestedDoctor) && requestedDoctor > 0 && docById(requestedDoctor)) {
      S.doc = requestedDoctor;
      step = 1;
      loadSlots().then(draw).catch(() => { slots = []; draw(); msg("دریافت زمان‌های این پزشک انجام نشد؛ اتصال را بررسی و دوباره تلاش کنید."); });
    }
    draw(); renderDoctorShowcase();
  }).catch(() => {
    docs = []; draw();
    if (!host) return;
    host.replaceChildren(el("p", "دریافت فهرست پزشکان موفق نشد. دوباره تلاش کنید.", "empty-state"));
    const retry = el("button", "تلاش دوباره", "button button-quiet");
    retry.type = "button"; retry.addEventListener("click", loadDoctors); host.append(retry);
    msg("دریافت فهرست پزشکان موفق نشد.");
  });
}
loadDoctors();
$("doctor-search")?.addEventListener("input", renderDoctorShowcase);
$("mobile-menu-toggle")?.addEventListener("click", () => {
  const nav = $("primary-nav"); const open = nav.classList.toggle("is-open");
  $("mobile-menu-toggle").setAttribute("aria-expanded", String(open));
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && $("primary-nav")?.classList.contains("is-open")) {
    $("primary-nav").classList.remove("is-open");
    $("mobile-menu-toggle").setAttribute("aria-expanded", "false");
    $("mobile-menu-toggle").focus();
  }
});
document.querySelectorAll('a[href^="#"]').forEach((link) => link.addEventListener("click", () => {
  $("primary-nav")?.classList.remove("is-open"); $("mobile-menu-toggle")?.setAttribute("aria-expanded","false");
}));
// Reveal animations are initialized by motion.js.
})();
