# دوا — منبه أدوية بيتكلم

برنامج ويندوز بسيط بيفكرك بمواعيد أدويتك **بالصوت**، ويتكلم معاك بالمصري.
متعمل مخصوص للي بيستخدموا قارئ شاشة (NVDA)، وشغال بالكيبورد بس — مفيش ماوس، مفيش ألوان، مفيش صور محتاجة تشوفها.

- بيقولك بصوت عالي: «وقت دوا: ميتفورمين ٥٠٠، قرص واحد. الساعة تمانية ونص الصبح.»
- بيفتح نافذة ويندوز عادية فيها: **نعم = أخدت الدوا**، **لا = فكرني تاني بعد شوية**. NVDA بيقراها لوحده.
- بيسجل كل دوا أخدته، وبيعرفك العلبة خلصت امتى قبل ما تخلص بخمس أيام.
- بيوريك الأدوية المكررة والأدوية اللي لسه مستنية جرعة من الدكتور — من غير ما ينبه عليها.

> **مهم:** الريبو ده فيه `schedule.example.json` — **بيانات وهمية للمثال بس**، مش أدوية حد.
> عشان تشغله بجد: انسخه لـ `data/schedule.json` واكتب فيه أدويتك الحقيقية (أو استخدم القايمة من جوه البرنامج).
> بياناتك بتفضل على جهازك في فولدر `data`، ومش بتتبعت لأي مكان.

## التشغيل السريع

1. حمّل المشروع (Code ← Download ZIP) وفك الضغط في أي مكان، مثلاً `C:\Dawa`.
2. اتأكد إن **Python 3.8 أو أحدث** متثبت. لو مش متثبت، نزّله من python.org وعلّم على **Add Python to PATH**.
3. أول تشغيل هيعمل `data/schedule.json` من ملف المثال. عدّله بأدويتك، أو شغّل البرنامج وسجّل من القايمة.
4. دبل كليك على `install.bat`. ده بيثبت المنبه إنه يشتغل لوحده مع بداية ويندوز، وبيقولهالك بالصوت. (لو بتحب PowerShell: `install.ps1` بالزر اليمين ← Run with PowerShell، نفس الحاجة.)
5. خلاص. المنبه هيشتغل مع كل تشغيل للجهاز.

### التشغيل اليدوي

أسهل طريقة: دبل كليك على `run.bat`. بيفتح البرنامج على طول، ومش محتاج تكتب أي حاجة. لو بايثون مش متثبت، هيقولك بالعربي تنزله منين.

أو افتح PowerShell أو CMD في فولدر المشروع واكتب:

```
python dawa.py
```

هتفتح قايمة أرقام:

```
1) أدوية النهاردة
2) الدوا الجاي
3) سجل إني أخدت دوا
4) المخزون وامتى العلبة تخلص
5) الأدوية المكررة والمستنية الدكتور
6) أعدل مواعيد الوجبات
7) شغل المنبه في الخلفية
0) خروج
```

اكتب الرقم واضغط Enter. كل حاجة بتتقال بالصوت كمان، فمش محتاج تقرا الشاشة.

### أوامر مباشرة

| الأمر | بيعمل إيه |
|---|---|
| `python dawa.py --today` | أدوية النهاردة وحالة كل واحدة |
| `python dawa.py --next` | الدوا الجاي وبعد كام دقيقة |
| `python dawa.py --stock` | المخزون وتاريخ خلاص كل علبة |
| `python dawa.py --doctor` | المكرر والمستني جرعة الدكتور |
| `python dawa.py --daemon` | المنبه في الخلفية (اللي install.ps1 بيشغله) |
| `python dawa.py --taken <id>` | سجل إنك أخدت دوا بالاسم |
| `python dawa.py --speak "أي كلام"` | يجرب الصوت |

## تعديل المواعيد والأدوية

كل حاجة في ملف واحد: `data/schedule.json` (أول تشغيل بيتعمل أوتوماتيك من `schedule.example.json`).

- `slots` فيه مواعيد الوجبات: `breakfast` (بعد الفطار)، `morning` (الصبح)، `lunch` (بعد الغدا)، `dinner` (بعد العشا). غيّر الوقت هناك، وكل الأدوية اللي مربوطة بالوجبة بتتغير معاه.
- كل دوا ليه `slot` (وجبة) أو `times` (مواعيد بالساعة زي `["09:00", "21:00"]`).
- `pills_left` عدد الأقراص اللي فاضلة في العلبة. البرنامج بينقصها لوحده كل مرة تسجل إنك أخدت الدوا.
- `refill_alert_days` قبل كام يوم تحذرك إن العلبة هتخلص.
- `patient` اسمك زي ما تحب البرنامج ينادي عليك (سيبه فاضي لو مش عايز).
- `status`:
  - `active` — بيتنبه عليه.
  - `substitute` — مكرر أو بديل، بيظهر في القايمة بس مش بيتنبه عليه.
  - `needs_doctor` — لسه مستني جرعة أو ميعاد من الدكتور، مش بيتنبه عليه.

أي تعديل في الملف بيتقرا في ثانية، ومش محتاج تعيد تشغيل حاجة.

## الخصوصية

كل بياناتك (الأدوية، اللي أخدته، السجل) بتتخزن على جهازك بس، في فولدر `data`. البرنامج مش بيبعت حاجة على الإنترنت خالص، ومفيش أي مكتبات خارجية — كله من مكتبة بايثون الأساسية.

## ملفات المشروع

```
dawa.py                 البرنامج كله
schedule.example.json   مثال ببيانات وهمية — انسخه لـ data/schedule.json
run.bat                 تشغيل البرنامج بدبل كليك
install.bat             تثبيت التشغيل التلقائي (بديل install.ps1)
install.ps1             تثبيت التشغيل التلقائي مع ويندوز (PowerShell)
uninstall.ps1           إزالة التشغيل التلقائي
tests/                  اختبارات (python -m unittest discover -s tests)
.github/workflows/      تشغيل الاختبارات على ويندوز ولينكس مع كل تعديل
```

## المتطلبات

- ويندوز 10 أو 11
- Python 3.8+ (من غير أي مكتبات إضافية)
- صوت عربي في ويندوز (Microsoft Nahed أو Hoda موجودين عادة في ويندوز العربي). لو مفيش صوت عربي، البرنامج بيشتغل بأي صوت تاني متاح.

## الترخيص

MIT — استخدمه وعدّله زي ما تحب.

---

# Dawa — a talking medicine reminder for Windows

A small Windows program that reminds you of your medicine times **out loud**, in Egyptian Arabic.
Built for screen-reader users (NVDA) and keyboard-only use: no mouse, no colors, nothing you need to see.

- Speaks each dose: time, medicine, how many tablets.
- Shows a native Windows dialog: **Yes = taken**, **No = remind me later**. NVDA reads it.
- Logs every dose, counts tablets left, and warns 5 days before a box runs out.
- Lists duplicates and medicines still waiting for the doctor's dose, without reminding you about them.

**This repository ships `schedule.example.json`, which contains placeholder data only.** Copy it to `data/schedule.json` and put your own medicines there; your file stays on your machine.

### Install

1. Download the ZIP and unpack it, e.g. `C:\Dawa`.
2. Install Python 3.8+ (tick **Add Python to PATH**).
3. Double-click `install.bat`. It registers the reminder to start with Windows and says so out loud. (`install.ps1` still works if you prefer PowerShell.)
4. Done.

Manual run: double-click `run.bat`, or `python dawa.py` (menu), `python dawa.py --today`, `--next`, `--stock`, `--daemon`.

MIT licensed.
