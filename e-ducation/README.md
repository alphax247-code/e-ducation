# e-Ducation

A virtual school for independent instructors. One account both studies and teaches.
Python (Flask + SQLite, plain SQL) and plain JavaScript with no build step.

## Install and start (Windows, macOS, Linux, Android)

You need Python 3.9 or newer; the installer tries to fetch it if it is missing. It creates a private environment, installs the packages,
writes `.env` with fresh secrets, creates your first Board account and can start the server for you.

| System | Command |
|---|---|
| Linux, macOS | `sh install.sh` |
| Windows | double-click `install.bat` (or run it in a terminal) |
| Android | install **Termux** from F-Droid, copy the folder to it, then `sh install.sh` |

Useful options (any system, also `python installer.py`): `--yes` (never ask), `--admin-email`, `--admin-name`, `--admin-password`,
`--mode sandbox|manual|gateway`, `--port 8080`, `--public` (listen on the network), `--service` (start automatically at boot or login:
systemd, launchd, Task Scheduler or Termux:Boot), `--no-start`, `--no-pip`.

After installing, start it again with `./start.sh` (Windows: `start.bat`). The school is at http://localhost:8080 and the staff console at /staff.
Sandbox mode confirms payments instantly; never use it on a public server. Cameras and microphones only work on `localhost` or over HTTPS,
so for other devices on a network put Caddy in front (see Deploy) and set `COOKIE_SECURE=1` and `PUBLIC_URL` in `.env`.
Settings live in `.env`; real environment variables override it. Back up the `data/` folder.

Manual install: `python -m venv .venv`, `pip install -r requirements.txt`, `python manage.py create-staff you@example.com "Your Name" board`, `python serve.py`.

Tests: `pip install pytest && python -m pytest tests && node tests/controller.test.mjs`

## Rules as implemented

| Topic | Rule |
|---|---|
| Accounts | One per person. Teaching needs an active subscription and a course form per subject. |
| Daily limit | 5 classes per person per day, taught and attended combined; clashes are refused. |
| Booking | Reserving a seat puts the lesson price on hold. |
| Charging | Charged at lesson end only if the student was present, with the teacher, for at least 50% of the scheduled length. Otherwise returned. |
| Split | 90% to the teacher, 10% to revenue. Rounding below 0.01 credit goes to revenue. |
| Subscription | 100% to revenue. Payable by mobile money or from teaching earnings. |
| Refunds | Support asks, Management approves. Money goes back with the same 90/10 split reversed. Within 14 days of the lesson; refused if the teacher already spent the earnings. |
| Recordings | Included for students who paid for the lesson; others unlock at the lesson price (same split). |
| Attendance | Measured automatically. A teacher's correction changes the register, not the bill. |
| Assessments | Tests, exams, assignments. Choice, true/false and short answers auto-mark; essays and files are marked by the teacher. |
| Grades | Weighted average of released results; a missed assessment counts as zero. |
| Student work | Uploads need the student's consent and enter the library when results are released. Exact duplicates are skipped. |
| Library | Shelved by year, category, subject, author, then demand (one count per person, per day, per open or download). |

Change prices and limits with environment variables; see `app/config.py`.
Defaults are placeholders: 1 credit = 10 MZN, subscription = 500 MZN per 30 days.

## Payments, credits and withdrawals (v4)

`PAYMENTS_MODE` picks how money comes in and goes out:

| Mode | Buying credits / subscription | Withdrawals |
|---|---|---|
| `sandbox` | confirms instantly, no money moves (development) | staff mark paid by hand |
| `manual` (default) | user sends mobile money and types the transaction ID; management confirms it | staff pay by hand, then mark paid |
| `gateway` | the app asks the provider to collect from the user's phone; credits arrive when the provider confirms | staff approve, the gateway sends (when `GATEWAY_PAYOUTS=1`) |

Every confirmation goes through one function (`services/payments.confirm`), is idempotent, and is recorded in the double-entry ledger.
Safety rules built in: webhooks must be signed and are de-duplicated; a payment whose amount differs from the request is held for review;
unfinished payments are re-checked and expire after `PAYMENT_EXPIRY_MINUTES`; a user may have at most 3 open requests.

**Withdrawals.** Earnings (teaching income and library sales) go to a locked `payout` account first, so they cannot be spent twice.
New earnings wait `PAYOUT_HOLD_DAYS` (3) before they can leave. A destination that is not the account's own verified phone needs staff review.
The gateway sends automatically only up to `PAYOUT_AUTO_MAX_CENTS` (0 = never; a person always approves). A failed payout returns the credits.
If the provider does not answer, the payout stays `processing` for a person to check; it is never resent blindly.

### Payment gateway contract

There is no M-Pesa or e-Mola adapter yet. `gateway` mode speaks one small HTTP contract (`app/gateway/http.py`) that an aggregator
or a small adapter in front of M-Pesa/e-Mola can implement. It has **not been tested against any real provider**.

- Auth: `Authorization: Bearer $GATEWAY_KEY`, base `GATEWAY_URL`.
- `POST /charges` `{reference, amount_mzn_cents, currency:"MZN", msisdn, description, callback_url}` -> `{id, status: succeeded|pending|failed, message}`
- `GET /charges/<id>` -> `{status}`
- `POST /payouts` `{reference:"PAYOUT-<id>", amount_mzn_cents, currency, msisdn}` -> `{id, status}`; `GET /payouts/<id>` -> `{status}`
- Webhook `POST $PUBLIC_URL/api/webhooks/gateway`, header `X-Signature` = hex HMAC-SHA256 of the raw body with `GATEWAY_WEBHOOK_SECRET`;
  body `{event_id, type, reference, amount_mzn_cents, reason}` or `{events:[...]}`; types `charge.succeeded`, `charge.failed`, `payout.succeeded`, `payout.failed`.

Other settings: `GATEWAY_URL`, `GATEWAY_KEY`, `GATEWAY_WEBHOOK_SECRET`, `PUBLIC_URL`, `GATEWAY_PAYOUTS`, `PAYMENT_EXPIRY_MINUTES`, `PAYOUT_HOLD_DAYS`, `PAYOUT_AUTO_MAX_CENTS`.

## Paid library and authors' rights (v4)

Only work the uploader made can earn. Every work has a rights class that only staff can raise:

| Class | Who earns | Price |
|---|---|---|
| `original` | the author gets 90%, the school 10% (`LIBRARY_PLATFORM_PERCENT`) | set by the author; the first 3 prices are reviewed by staff (`LIBRARY_AUTO_APPROVE_AFTER`), then automatic |
| `translation` | the translator, after staff verify it is genuine; if the source is still in copyright, its rights holder takes a share of the net (default 50%, `LIBRARY_TRANSLATION_HOLDER_PERCENT`) | set by the translator, same review |
| `rights_bound` | the rights holder (publisher, estate, agency) with an agreement on file; the uploader earns nothing | set by staff |
| `third_party` (default for every book or manuscript upload) | nobody | always free |

A transcribed Freud book is therefore free until staff verify a translation or bind it to a rights holder. Staff can pause sales on a complaint,
and may move an uploader's earlier earnings from a work to its holder (the "claw back" option). Rights holders are paid out from the Rights desk
(management). Priced works are downloadable only by the author and buyers. Reclassifying a work does not refund earlier buyers.

## Legal note

Holding user balances and paying out to third parties may need a licence or partnership with a licensed provider under Banco de Moçambique's
payment-system rules, and paying rights holders needs real agreements. Get Mozambican legal advice before turning on `gateway` mode with real money.

## Schools (v5)

Certified schools enlist from **Schools** and run their own people, classes and library. Staff certify them in the console (**Schools**, support or
management; the Board can read). Until a school is certified it cannot add classes, subjects or people. Suspending a school pauses all of that.

**Structure.** Entity > Board > Location > Director > Vice-director > Clerk > Subject director > Class director > Teacher > Student.
The person who enlists the school is its first Board member. The Board is school-wide; everyone else belongs to one location.

| Role | Reports to | Sees |
|---|---|---|
| Board | none | every location |
| Director, Vice-director | Board (vice reports to the director) | their location: classes, averages, attendance, people, requests |
| Clerk | director or vice-director | **administrative facts only**: who is in which class, attendance, passing or at risk. No marks, no email |
| Subject director | Director; clerks only for admin facts | their subjects across the whole school: teachers, classes, averages |
| Class director | Director or vice-director | their class (one or several): each student's average, attendance, standing |
| Teacher | subject director (per subject), class director (per class), clerk (general) | their assignments and students |
| Student | class director | their own courses and marks |

**Who may appoint whom.** The Board names Directors and other Board members; Board or Director name vice-directors; Board, Director or Vice-director name
clerks, subject directors and class directors. Teachers and students may be brought in by anyone of higher authority, including clerks.
A person can ask to join (teacher, clerk or student); someone of higher authority at that location approves. An invitation must be accepted by the invited person.
Nobody can approve their own request, and a local leader cannot appoint into another location.

**Teaching.** A director, vice-director or the subject's own director assigns a teacher to a subject and a class. The teacher opens the course for the class;
the class's students are enrolled automatically. School courses are private (not in the catalogue), cost no credits, and school teachers need no personal subscription.

**Library.** A school's own works are free for its members and hidden from outsiders until a director sets a price; outsiders then pay,
the platform keeps `LIBRARY_PLATFORM_PERCENT`, and the rest goes to the **school's credits** (withdrawn by Board or Director, paid by management).
Books by other authors that a school uploads stay internal and free; the v4 rights rules still apply. Access to the central library is charged exactly as in v4
(free where v4 makes it free). Optionally the Board can let the school pay members' central-library purchases from its credits.

Settings: `SCHOOL_PASS_PERCENT` (50) and `SCHOOL_ATTENDANCE_ALERT` (70) drive the standing and attendance flags.

## School fees, report cards, guardians and certificates (v6)

**School plans (tiers by expected students).** When enlisting, the school says how many students it expects. Certification starts a trial
(`SCHOOL_TRIAL_DAYS`, 30). After that the Board or a Director pays monthly for the smallest tier that holds the larger of the expected number and
the real number of students. Tiers are set in `SCHOOL_TIERS` as `Name:max students:monthly price in MZN cents,...`. **The defaults are placeholders: set your own prices.**
Approving a student beyond the paid tier is refused until the school raises its expected number and renews. After `paid_until` plus `SCHOOL_GRACE_DAYS` (7)
the school becomes read-only (changes return 402; reading still works). Management can add days with a reason (audited) in the staff console. Plan payments go through the same
payment providers as everything else and are booked as subscription revenue.

**Terms, report cards, transcripts, promotion.** Leaders open and close terms. Closing freezes every student's subject results (final mark and attendance).
Class directors and teachers add remarks while the term is open. A student, their active guardians, the leaders of their location and their class director can read the report card and transcript; clerks and teachers cannot.
Every read by someone other than the student is written to an access log that the student and leaders can see. "Move class up" promotes students who reached `SCHOOL_PASS_PERCENT` from a closed term (or everyone) into the next class and enrols them in its courses.

**Guardians.** A clerk or leader invites a guardian by email; nothing is shared until the guardian accepts. Guardians have a read-only view of marks, attendance and remarks under **Account**, and can step away at any time.

**Certificates.** A student who finishes a course (ended lessons, released results, final average at or above `SCHOOL_PASS_PERCENT`) can get a certificate with a public code.
`#/verify/<code>` (and `GET /api/verify/<code>`) needs no login and shows only name, course, grade and date. Staff can revoke a certificate with a reason.

### M-Pesa and e-Mola

`PAYMENTS_MODE=mpesa` talks to Vodacom M-Pesa Mozambique (Open API: customer-to-business for payments, business-to-customer for payouts) with `MPESA_API_KEY`,
`MPESA_PUBLIC_KEY`, `MPESA_SERVICE_PROVIDER_CODE`, and `MPESA_BASE_URL` (sandbox by default). Customers get a push request on their phone; the reconcile job checks pending payments.
**This adapter was written from the public API description and tested only against a local imitation. Test it against Vodacom's sandbox with your own credentials before going live.**
There is no e-Mola adapter: no public API is known to me. Reach e-Mola through an aggregator that exposes the generic gateway contract (`PAYMENTS_MODE=gateway`).

## Your data, backups and security (v6)

- **My data:** Account > Download my data (JSON), or Delete my account. Deleting erases name, email and phone and ends sessions; it is refused while credits, earnings or a withdrawal are open, for sole Board members and with upcoming lessons.
- **Backups:** the background job takes a consistent SQLite backup plus uploaded files every `BACKUP_HOURS` (24; 0 turns it off) into `BACKUP_DIR` (`data/backups`), keeps the newest `BACKUP_KEEP` (14) and checks each with SQLite's integrity check.
  Manually: `python manage.py backup`, `python manage.py verify [FILE]`, and (with the app stopped) `python manage.py restore FILE`, which keeps the old database as `education.db.before-restore`.
  Copy backups off the server too; a backup on the same disk does not survive the disk.
- **Hardening in v6:** suspended or expired schools cannot change members; X-Frame-Options, Permissions-Policy and HSTS (over HTTPS) headers; regression tests for cross-school access.

## Offline use (PWA)

The app can be installed from the browser. The shell, scripts and last-opened lists are cached; owned library files and recordings have a **Save for offline** button; forum posts written offline are sent when the connection returns (they carry a nonce so they never post twice).
Nothing that moves money or changes marks is ever queued. Cached private data is cleared on sign-out. Note: the service worker needs HTTPS (or localhost).

## Native review of translations

`python3 tools/i18n_review.py export pt` writes a CSV a native speaker can open in any spreadsheet and edit (column "correction"; "OK" in "status" confirms a line).
`import pt FILE.csv` stores corrections in `tools/reviewed/`, `python3 tools/build_i18n.py` rebuilds the language files with those corrections taking priority, and `status` shows how much each language has been checked by a person. `glossary` exports the key school terms for consistency. Placeholders such as `{n}` must be kept.
Today every language is still machine-translated and unreviewed.

## Live classes on weak connections

Each student has their own link to the teacher, and every link adapts on its own.

* **Five quality levels:** full video, medium, low, slides, sound only. Sound is always protected: it gets
  priority, a fixed small bitrate (12 to 32 kbit/s), loss repair and silence suppression.
* **Fall fast, climb slowly:** two bad readings (or one very bad one) drop a level; climbing back needs several
  clean readings and waits longer after a failed climb, so the picture does not flicker.
* **Slides mode (about 10 kbit/s):** no video. Sound plays and a sharp still picture of the board or screen is
  sent in small parts only when it changes.
* **Students can choose:** Automatic, Save data, Slides and sound, or Sound only.
* **Shared screens keep sharpness and give up frames**; faces keep movement and give up detail.
* **Delivery:** classroom messages are numbered, acknowledged and de-duplicated, retried with back-off; a
  dropped link is repaired in place for a minute before it is rebuilt; short gaps never remove a student from
  class; chat and answers are retried until they get through.
* **Recording** is saved on the teacher's device and uploaded only when the live class is healthy, for up to 48 hours.
  Assessment answers are saved as typed and resent until the server has them.
* The teacher's browser records per-student quality, which feeds the Tech and Management screens.

Measured in a real browser with simulated cameras (sound is a test tone, so absolute numbers are indicative):
automatic start about 157 kbit/s, Save data about 71, Slides and sound about 10, Sound only about 10. A 7-second
network loss left the student in class and video came back.

**Not verified:** behaviour on real 2G/3G mobile networks, and the TURN relay. Test with real phones on
Mozambican mobile data before launch. Class size is still limited by the teacher's upload: practical 5 to 8 students
on a good connection (cap 20). Larger classes need a media server (LiveKit or mediasoup).

* Install coturn (`deploy/turnserver.conf`), open ports 3478 and 49160-49300, and set `TURN_URL` and `TURN_SECRET`.
* Screen sharing needs a desktop browser; most phone browsers do not offer it.
* If the teacher closes the tab, class media stops until they rejoin.

## Staff console (/staff)

Separate accounts, separate sign-in, password plus authenticator-app code (turn off with `STAFF_2FA=0` for testing only).
Create the first Board account with `manage.py`; Management then adds Tech and Customer service staff.

| Department | Can do | Cannot do |
|---|---|---|
| Board | See everything; issue directives; read reports, audit, incidents | Operate (no money, tickets or backups), so oversight stays separate |
| Management | Indicators; confirm payments, pay out, approve refunds; manage staff; weekly report | Add Board members |
| Tech | Health, ledger reconciliation, class quality, incidents, backups; weekly report | Money or ticket replies |
| Customer service | Tickets, user lookup, refund requests, suspensions, library reports; weekly report | Approve refunds, see indicators |

How the Board stays informed: every department sends one status report a week (on track, watch or problem, with
the risk stated when not green); the Board's page shows who has not reported, overdue directives, open incidents,
red indicators and waiting money items. Every staff action and every look at a user's account goes in the audit trail.

**Management indicators** (30-day default, compared with the period before, each with a green, amber or red rating):
Money: revenue, lesson fees, share kept, subscription income, cash received, whether cash covers what the school
owes customers, credits held, payout queue, payment wait time, refund rate. Growth: new accounts, new and active
teachers, active students, subscribers, renewal rate, sign-up to first booking, repeat students.
Marketplace: lessons, seats filled, no-shows, teacher cancellations, income concentration, people in class now.
Learning: attendance, average scores, library size and use, open reports. Class quality: average picture level,
time on slides or sound only, packet loss, delay, stuck recordings. Customer service: tickets, backlog, first reply and
resolution time, late replies, customer rating, tickets per 100 lessons.
Thresholds are first guesses in `app/services/kpi.py`; adjust them to your reality. With few lessons, rates swing
widely and the screens say so.

## Accounts, languages and the public side (v3)

**Sign-up, sign-in, recovery.** Email and phone are both required, and both are confirmed with their own 6-digit code
(10 minutes, 5 tries, resend after 60 s, 6 sends an hour). Sign-in asks for email, phone and password
(`LOGIN_REQUIRES_BOTH=0` relaxes it to email + password). Password recovery needs both codes; unknown accounts get the same
answer as known ones. Phones are stored in international format; numbers without a country code get `DEFAULT_COUNTRY_CODE` (258).
**Codes only reach people once you configure delivery**: `SMTP_HOST/PORT/USER/PASSWORD/FROM` for email and
`SMS_WEBHOOK_URL` (+ `SMS_WEBHOOK_TOKEN`) for SMS, which receives `POST {"to","text"}` as JSON. Without them the codes are
printed in the server log, which is fine for development and means real users cannot sign up yet.
Accounts made before v3 have no phone and cannot sign in under the new rule; add a phone by hand in the database or set `LOGIN_REQUIRES_BOTH=0`.

**Languages.** English, Portuguese, Spanish, French, Arabic (right-to-left), Chinese and Swahili. English text is the key
in `static/i18n/<code>.json`; anything missing shows in English. Edit `tools/tr_*.py` and run `python3 tools/build_i18n.py`.
The translations were written by Claude, not a native reviewer: have a speaker of each language read them before launch,
especially legal wording. Codes and reminders are sent in the user's language (`app/messages.py`). The staff console stays English.
Server error messages are translated only when they match a known sentence; others appear in English.

**Landing page, announcements.** Signed-out visitors see the landing page, the latest announcements (management or support
publish them in the staff console, optionally for one language), forum highlights and FAQ.

**Forum.** Six topics (edit `forum_categories`), each with discussions. Anyone can read; members post. A post can quote an
earlier post (a snapshot is kept) and cite up to 5 people: members found by name (they are notified) or outsiders, with name,
who they are, what they said and an optional http(s) link, shown with `rel="noopener noreferrer nofollow ugc"`.
Limits: 8 posts per 10 minutes, 4 new discussions an hour. Members can report posts; support and management hide posts and
close discussions (all audited).

**Help centre.** Searchable FAQ (`static/js/views/faq.js`), live chat for guests and members, and tickets. Chat is short-polling
with message ids and nonces, so a flaky connection neither loses nor repeats messages. Staff see a queue, take a chat, reply, end it
or convert it to a ticket with the transcript. A support agent counts as online while the staff chat pages are open. Idle chats close
(2 h active, 24 h waiting). The indicators page adds chats started, waiting now, wait for a human, chats nobody answered and chat rating.

**Class plans and scheduler.** On the course page a teacher fills in the next lesson (title, time, length, credits), may repeat it
weekly (all or nothing: if one week breaks the 5-a-day limit, none are created), and writes the plan: goals, timed agenda
(cannot exceed the lesson length), preparation, materials and homework. Publishing tells every enrolled student by notification
(and email); later edits tell them again. Plans stay hidden while drafts. Moving a lesson checks the teacher's and every booked
student's daily limit and notifies everyone. Students get a reminder 24 hours and 1 hour before (SMS only for the 1 hour one, and only with
`SMS_REMINDERS=1`), a "What comes next" card on Today, a calendar file for each lesson, and the teacher is nudged when a lesson is near with no published plan or a course has no upcoming lesson.
The bell in the header opens the notification list. Library items can be attached to a plan through the API (`library_ids`); there is no picker screen yet.

## Deploy (VPS with PM2 and Caddy)

1. Copy the folder, create `.venv`, install requirements.
2. Edit `deploy/ecosystem.config.js`, then `pm2 start deploy/ecosystem.config.js`.
3. Use `deploy/Caddyfile` with your domain.
4. Backups run automatically (see "Your data, backups and security"). Copy `data/backups/` off the server regularly.

## Not built yet

Verified M-Pesa (needs your real sandbox test), an e-Mola adapter, refunds to buyers of reclassified library works, a Library picker inside the plan editor, native review of translations (tooling exists, no reviewers yet),
editing or deleting courses and assessments, SMS or email alerts to staff, a native mobile app, and full-text search inside books.
Recordings and uploads have per-file limits but no per-user storage quota.
Before opening to the public, get local advice on children's accounts, data protection, copyright and
holding user credit balances.

## Layout

    app/routes/     HTTP endpoints, one file per area
    app/routes/staff_*.py  staff console endpoints
    app/services/   ledger, kpi, settlement, limits, grading, files, live room
    static/js/      views/ (school screens), rtc/ (classroom media), net/ (retry and upload), staff/ (console)
    tests/          money, limits, grading, library, classroom, staff, accounts, planner, forum and chat (86) + controller test
    tools/          build_i18n.py and the translation dictionaries
