# راهنمای استقرار استاندارد آرامان با Docker

این راهنما مسیر استقرار تکرارپذیر را برای یک کلینیک در هر سرور مستقل تعریف می‌کند. کد، PostgreSQL، Redis، worker اعلان و HTTPS در بسته آماده شده‌اند؛ دامنه، سرور، ایمیل، پیامک و درگاه واقعی را خریدار/کلینیک تهیه و به نرم‌افزار متصل می‌کند.

## پیش‌نیازهای زیرساخت مشتری

- سرور Linux پشتیبانی‌شده با Docker Engine و Docker Compose v2.
- دامنه‌ای که رکورد DNS آن به IP سرور اشاره کند.
- دسترسی ورودی TCP روی پورت‌های 80 و 443؛ Caddy گواهی TLS را خودکار دریافت و تمدید می‌کند.
- یک حساب SMTP و در صورت نیاز، اعتبارنامه Kavenegar و زرین‌پال.
- فضای ذخیره‌سازی پایدار برای volume پایگاه داده و مقصد پشتیبان‌گیری جداگانه.

## ۱. آماده‌سازی فایل اسرار

برای محیط عملیاتی فایل نمونه را کپی کنید و فقط روی سرور آن را ویرایش کنید:

```sh
cp .env.production.example .env.production
chmod 600 .env.production
openssl rand -hex 32
```

خروجی تصادفی اول را برای `DJANGO_SECRET_KEY` و خروجی جداگانه را برای `POSTGRES_PASSWORD` قرار دهید. گذرواژه PostgreSQL را به‌صورت hex نگه دارید تا در URL اتصال نیاز به escape نداشته باشد.

مقادیر زیر باید با اطلاعات واقعی خریدار جایگزین شوند:

- `DOMAIN`، `DJANGO_ALLOWED_HOSTS` و `DJANGO_CSRF_TRUSTED_ORIGINS`.
- `ACME_EMAIL` برای اطلاع‌رسانی گواهی TLS.
- `EMAIL_HOST`، `DEFAULT_FROM_EMAIL` و در صورت نیاز نام کاربری/گذرواژه SMTP.
- نام رسمی، رنگ، لوگو، تلفن، ایمیل، نشانی، ساعات و پیوندهای واقعی کلینیک.
- `ZARINPAL_MERCHANT_ID` و اطلاعات Kavenegar فقط اگر کلینیک آن سرویس‌ها را خریداری و فعال می‌کند.

در Production حتماً:
- `DEPLOYMENT_ENV=production`
- `DJANGO_DEBUG=False`
- `PAYMENT_TEST_MODE=False`
- `ZARINPAL_SANDBOX=False`
- `AI_ASSISTANT_ENABLED=False` مگر اینکه مالک کلینیک ارائه‌دهنده و سیاست پردازش AI را جداگانه تأیید کرده باشد.

هیچ فایل `.env.production` یا secret را به Git، ایمیل عمومی یا مخزن پشتیبانی اضافه نکنید.

## ۲. اجرای اولیه Production

ابتدا پیکربندی Compose را اعتبارسنجی و تصویر را بسازید:

```sh
ENV_FILE_PATH=.env.production docker compose --env-file .env.production config --quiet
docker compose --env-file .env.production build
docker compose --env-file .env.production up -d db redis
```

پس از سالم‌شدن PostgreSQL و Redis، migrationها را آگاهانه اجرا کنید؛ migration به‌صورت خودکار و پنهانی در زمان شروع وب‌سرور اجرا نمی‌شود:

```sh
docker compose --env-file .env.production run --rm --no-deps --entrypoint python web manage.py migrate --noinput
docker compose --env-file .env.production run --rm --no-deps --entrypoint python web manage.py setup_clinic_roles
docker compose --env-file .env.production run --rm --no-deps --entrypoint python web manage.py createsuperuser
```

سپس سرویس‌ها را بالا بیاورید:

```sh
ENV_FILE_PATH=.env.production docker compose --env-file .env.production up -d
docker compose --env-file .env.production ps
docker compose --env-file .env.production logs --tail=100 web worker caddy
docker compose --env-file .env.production exec web python manage.py check --deploy
```

وب‌سرویس هنگام شروع `collectstatic` را اجرا می‌کند. worker اعلان‌ها را به‌طور پیوسته پردازش می‌کند. Caddy فقط پس از سالم‌شدن وب‌سرویس شروع به proxy می‌کند.

آزمون سلامت داخلی:
```sh
curl -fsS https://YOUR_REAL_DOMAIN/healthz/
```

`/healthz/` اتصال پایگاه داده و cache را بررسی می‌کند؛ جایگزین مانیتورینگ کامل یا آزمون تراکنش بانکی نیست.

## ۳. محیط Staging و آزمایش درگاه

پیش از ورود داده واقعی، یک سرور/محیط Staging مستقل با پایگاه داده و volume جداگانه بسازید. از داده ساختگی استفاده کنید و اطلاعات بیمار واقعی را از Production کپی نکنید.

```sh
cp .env.staging.example .env.staging
chmod 600 .env.staging
```

در فایل Staging، دامنه و DNS آزمایشی، کلیدها، گذرواژه پایگاه داده و SMTP آزمایشی را جداگانه تنظیم کنید. این مقادیر باید برقرار باشند:

- `DEPLOYMENT_ENV=staging`
- `DJANGO_DEBUG=False`
- `PAYMENT_TEST_MODE=False`
- `ZARINPAL_SANDBOX=True`
- `ZARINPAL_MERCHANT_ID` با شناسه Sandbox مشتری.

برای جلوگیری از برخورد نام volumeها، از project name مستقل استفاده کنید:

```sh
ENV_FILE_PATH=.env.staging docker compose --env-file .env.staging -p araman-staging config --quiet
ENV_FILE_PATH=.env.staging docker compose --env-file .env.staging -p araman-staging build
ENV_FILE_PATH=.env.staging docker compose --env-file .env.staging -p araman-staging up -d db redis
ENV_FILE_PATH=.env.staging docker compose --env-file .env.staging -p araman-staging run --rm --no-deps --entrypoint python web manage.py migrate --noinput
ENV_FILE_PATH=.env.staging docker compose --env-file .env.staging -p araman-staging run --rm --no-deps --entrypoint python web manage.py setup_clinic_roles
ENV_FILE_PATH=.env.staging docker compose --env-file .env.staging -p araman-staging run --rm --no-deps --entrypoint python web manage.py createsuperuser
ENV_FILE_PATH=.env.staging docker compose --env-file .env.staging -p araman-staging up -d
```

پس از آن، درگاه Sandbox، callback و verify سمت سرور را با تراکنش‌های آزمایشی کنترل‌شده بررسی کنید. درگاه Mock فقط برای توسعه و CI است؛ در Staging امن نیز `PAYMENT_TEST_MODE=False` باقی می‌ماند. برای پیامک، فقط شماره‌های آزمایشی تحت کنترل کلینیک را استفاده کنید.

پس از پذیرش Staging، Production باید با دامنه، پایگاه داده، کلیدها و اعتبارنامه‌های جداگانه ساخته شود؛ پایگاه داده Staging را به Production منتقل نکنید.

## ۴. پشتیبان‌گیری و بازیابی

ساخت backup پایگاه داده:

```sh
sh docker/backup.sh
```

فایل dump و checksum در پوشه `backups/` ساخته می‌شوند. فرمان را با cron یا زمان‌بند میزبان به‌صورت روزانه اجرا کنید و نسخه پشتیبان را به مقصد جداگانه، رمزگذاری‌شده و خارج از سرور انتقال دهید. نگهداری backup روی همان دیسک سرور به‌تنهایی کافی نیست.

بررسی checksum و بازیابی آزمایشی به پایگاه داده جداگانه:

```sh
sha256sum -c backups/araman-YYYYMMDDTHHMMSSZ.dump.sha256
sh docker/restore-to-new-db.sh backups/araman-YYYYMMDDTHHMMSSZ.dump
```

اسکریپت بازیابی، پایگاه داده فعال را overwrite نمی‌کند؛ دیتابیس جدیدی با پیشوند `araman_restore_` می‌سازد تا بتوانید محتوا و سلامت آن را بررسی کنید. آزمون بازیابی باید به‌صورت دوره‌ای و مستند انجام شود.

برای توقف سرویس‌ها از `docker compose down` استفاده کنید؛ از `docker compose down -v` استفاده نکنید، چون volumeهای پایدار را حذف می‌کند.

## ۵. راه‌اندازی محتوای کلینیک

پس از ساخت مدیر:
- پزشکان و پروفایل‌های واقعی را در پنل مدیریت وارد کنید.
- حساب پزشک را به پروفایل Doctor متصل و نقش صحیح را اختصاص دهید.
- کاربران پذیرش را به گروه Clinic Reception اضافه کنید.
- خدمات، قیمت‌ها، ساعات، مرخصی و ظرفیت‌های واقعی را تنظیم کنید.
- اطلاعات تماس، لوگو و شبکه‌های اجتماعی را فقط پس از تأیید مالک وارد کنید.

در Production از فرمان‌های seed داده نمایشی استفاده نکنید. حساب مدیر، پزشکان و اطلاعات کلینیک باید واقعی و با تأیید مشتری ایجاد شوند.

## ۶. اتصال سرویس‌های پولی مشتری

| سرویس | پیش‌نیاز فعال‌سازی |
|---|---|
| دامنه و HTTPS | دامنه مشتری، DNS صحیح و دسترسی پورت 80/443؛ TLS توسط Caddy خودکار است |
| PostgreSQL و Redis | در Compose آماده و دارای volume پایدار |
| ایمیل | SMTP واقعی و فرستنده تأییدشده؛ اعلان ایمیل بیمار فقط با رضایت مستقل |
| پیامک و OTP | Kavenegar API key، sender و template تأییدشده |
| پرداخت نوبت/فاکتور راه‌اندازی | Merchant ID مشتری؛ ابتدا آزمون Sandbox در Staging، سپس Production با Sandbox خاموش |
| AI راهنمای سایت | اختیاری و پیش‌فرض خاموش؛ API key/model و تأیید سیاست پردازش داده لازم است |

هیچ کلید یا حساب سرویس از طرف فروشنده تأمین نمی‌شود. فعال‌سازی هر سرویس پس از خرید، به اطلاعات و قرارداد مشتری وابسته است.

## ۷. تماس تصویری امن با Jitsi خودمیزبان

اتاق تصویری در کد آرامان با JWT کوتاه‌عمر و مجوز نوبت پیاده‌سازی شده است؛ اما تا زمانی که سرور Jitsi و مسیر رسانه/TURN روی زیرساخت مشتری نصب و آزمون دوطرفه نشوند، این قابلیت را فعال نکنید. Jitsi باید روی زیر‌دامنه و ترجیحاً سرور/آدرس عمومی جدا از Caddy آرامان اجرا شود؛ سرویس Jitsi به پورت‌های عمومی وب و UDP رسانه نیاز دارد و نباید با پورت‌های 80/443 وب‌سرور آرامان تداخل کند.

راهنمای رسمی Docker Jitsi: https://jitsi.github.io/handbook/docs/devops-guide/devops-guide-docker/

در سرور و دامنه جداگانه:
1. نسخه پایدار رسمی Docker Jitsi را طبق راهنمای رسمی دریافت کنید؛ از imageهای unstable برای Production استفاده نکنید.
2. فایل `.env` رسمی Jitsi را از `env.example` بسازید و `gen-passwords.sh` را اجرا کنید. گذرواژه‌های داخلی Jitsi را با secretهای آرامان یکی نکنید.
3. `PUBLIC_URL=https://meet.YOUR_DOMAIN` و `XMPP_DOMAIN=meet.YOUR_DOMAIN` را یکسان تنظیم کنید؛ مقدار `JITSI_DOMAIN` در آرامان نیز باید دقیقاً همین hostname باشد، چون claim `sub` توکن باید با XMPP domain سرور برابر باشد. سپس `ENABLE_AUTH=1`، `AUTH_TYPE=jwt`، `ENABLE_GUESTS=0`، `JWT_ALLOW_EMPTY=0` و `ENABLE_AUTO_OWNER=1` را تنظیم کنید.
4. `JWT_APP_ID` و `JWT_APP_SECRET` را دقیقاً با `JITSI_APP_ID` و `JITSI_APP_SECRET` در فایل محیطی آرامان یکسان کنید. secret باید تصادفی و حداقل ۳۲ کاراکتر باشد. در Jitsi، `JWT_ACCEPTED_ISSUERS` را شامل app id، `JWT_ACCEPTED_AUDIENCES=jitsi`، `JWT_ALLOW_EMPTY=0` و `ENABLE_AUTO_OWNER=1` را تنظیم کنید تا توکن معتبر و نقش moderator مطابق claim پردازش شود.
5. `JITSI_DOMAIN` آرامان فقط hostname است؛ scheme، مسیر و port در آن وارد نکنید.
6. در صورت قرار داشتن JVB پشت NAT، IP عمومی صحیح را در `JVB_ADVERTISE_IPS` تنظیم کنید.
7. پورت‌های لازم Jitsi را در firewall باز کنید: TCP 80/443 برای وب/TLS و UDP 10000 برای رسانه. برای شبکه‌هایی که UDP را مسدود می‌کنند، coturn/TURN با TLS و پورت‌های مناسب (معمولاً UDP 3478 و TCP/TLS 5349) نیز پیکربندی شود. TURN باید با credentialهای موقت و قابل انقضا تنظیم شود؛ قراردادن رمز ثابت TURN در مرورگر روش امن Production نیست.
8. پس از تأیید TLS، JWT، JVB و TURN، در آرامان `JITSI_ENABLED=True` را فعال کنید. در غیر این صورت آن را False نگه دارید.

در آرامان، فقط بیمار دارای حساب احرازشده با شماره همان نوبت و پزشک فعالِ تخصیص‌یافته می‌توانند اتاق نوبت تصویری را باز کنند. پذیرش دسترسی ورود به اتاق ندارد. توکن محدود به اتاق همان نوبت، دارای انقضا و غیرقابل cache است. بازشدن صفحه به معنی موفقیت تماس نیست.

**آزمون پذیرش اجباری:** دو کاربر واقعی آزمایشی (بیمار و پزشک) از دو شبکه متفاوت، ورود هم‌زمان، مجوز دوربین/میکروفن، صدای دوطرفه، تصویر دوطرفه، قطع و اتصال مجدد، مرورگر موبایل و دسکتاپ، مسیر UDP و fallback از TURN را بررسی و نتیجه را ثبت کنند. اگر اتصال فقط روی یک شبکه برقرار شد، قابلیت برای Production پذیرفته نیست.

## ۸. فعال‌سازی دستیار راهنمای AI

کد راهنمای غیرپزشکی موجود است و فقط برای پرسش‌های عمومی سامانه طراحی شده؛ تشخیص یا توصیه درمانی نمی‌دهد. برای فعال‌سازی، کلینیک باید endpoint سازگار با API چت، کلید اختصاصی و نام مدل را تأمین کند. در فایل محیطی محدودشده سرور، `AI_ASSISTANT_ENABLED=True`، `AI_ASSISTANT_API_KEY`، `AI_ASSISTANT_MODEL` و در صورت نیاز `AI_ASSISTANT_API_URL` را تنظیم کنید. endpoint باید HTTPS باشد. هر درخواست AI علاوه بر فعال بودن تنظیمات به رضایت صریح همان درخواست نیاز دارد؛ پرسش دارای شماره/ایمیل/شناسه یا محتوای پزشکی به provider ارسال نمی‌شود. ابتدا با داده ساختگی، خروجی‌های ناامن و قطع سرویس provider را در Staging آزمایش کنید.

## ۹. بازپرداخت و اتصال بانکی

در این نسخه درخواست بیمار، تأیید/رد مدیر، ثبت رسید بازپرداختی که واقعاً خارج از سامانه انجام شده و ثبت Audit وجود دارد. کد پرداخت فعلی زرین‌پال از درخواست/تأیید پرداخت و Authority استفاده می‌کند. API بازپرداخت GraphQL زرین‌پال به access token و شناسه session تراکنش نیاز دارد؛ این شناسه در جریان فعلی ذخیره نمی‌شود. بنابراین هیچ بازپرداخت خودکاری اجرا نمی‌شود و دکمه/وضعیت «مسترد شد» فقط پس از انتقال واقعی وجه و تأیید مدیر قابل ثبت است. برای توسعه این اتصال باید دسترسی API مربوط، شناسه session قابل اتکا و روش تطبیق تراکنش را از خود زرین‌پال/مشتری دریافت و در Staging آزمایش کرد؛ Authority یا ref_id را بدون سند معادل sessionId فرض نکنید.

## ۱۰. به‌روزرسانی نسخه

قبل از به‌روزرسانی، backup معتبر بگیرید. سپس نسخه کد را دریافت، image را بسازید، migration را جداگانه اجرا و سرویس‌ها را restart کنید. پس از هر به‌روزرسانی، health check، ورود نقش‌ها، رزرو، worker و callback پرداخت را در Staging بررسی کنید.

## مرز تحویل

این بسته، مسیر نصب تکرارپذیر و اجزای عملیاتی را آماده می‌کند؛ اما اجرای موفق روی سرور مشتری، صدور گواهی، پذیرش SMTP، تحویل پیامک، تراکنش بانکی، بازیابی واقعی backup و تأیید امنیتی فقط پس از اجرای آزمون روی زیرساخت و اعتبارنامه‌های همان مشتری قابل امضاست. محصول EHR یا سامانه تشخیص پزشکی نیست. اتاق تصویری داخل نرم‌افزار به Jitsi خودمیزبان، JWT، TLS و آزمون واقعی TURN/JVB روی زیرساخت مشتری وابسته است.
