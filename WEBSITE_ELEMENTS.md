# e-Ducation v7 — Website Elements & Interface Specification

**Design revision:** Teacher workspace separation (29 December 2026)  
**Visual direction:** Deep forest green (`#174540`), teal, warm gold accents (`#edb65f`), light cream/paper surfaces (`#f7faf9` / `#fff`), rounded sections, and locally embedded Lucide outline icons (no icon CDN).

---

## 1. Navigation & Information Architecture

The application header (`.app-header`) is sticky, compact, and compresses on scroll:

| Surface | Element | Purpose |
|---|---|---|
| **Brand** | `e-Ducation.` | Returns to the public landing page (`#top`) |
| **Primary Nav** | `Today` | Personal daily overview, booked lessons, upcoming sessions, quick links |
| **Primary Nav** | `Courses` | Student-facing discovery, filtering, enrollment, booking, class access, and assessments |
| **Primary Nav** | `Library` | Independent reading materials, worksheets, and offline downloads (not course enrollment) |
| **Primary Nav** | `Schools` | School directory, school administration, and academic records |
| **Dedicated Gold Action** | `Teach` | Independent teacher workspace: lesson planner, marking, and subscription access |
| **Header Utility** | Credit badge (`12 CR`) | Quick link to Wallet, ledger, credit purchases, and withdrawal requests |
| **Settings Menu** | `Settings` dropdown | Account & privacy, wallet, notifications, language, community forum, help, FAQ, staff console, and sign out |
| **Separate Console** | `#/staff/overview` | Staff console preview (`Board`, `Management`, `Tech`, `Support`) |

> **Separation rule:** `Courses` contains no teacher administrative controls, and `Teach` is not a course-search catalog.

---

## 2. UI Modules & Pages

- **Public Landing (`#landing`)**: Hero with educator illustration, platform benefits (`Learn live`, `Stay connected`, `Build confidence`), interactive course catalog preview, live classroom mockup, audience role cards (`Students`, `Teachers`, `Schools`, `Guardians`), announcements, forum preview, and footer.
- **Authentication (`#/signin`, `#/register`, `#/recovery`, `#/otp`)**: Sign-in, registration, password recovery, and OTP verification.
- **Today (`#/today`)**: Welcome banner, key metrics (booked lessons, credit balance, saved materials, completed assessments), upcoming lessons, and quick-access cards.
- **Courses & Lessons (`#/courses`, `#/course/:id`, `#/lesson/:id`)**: Searchable/filterable catalog (subject, level, language), syllabus, seat capacity, booking/cancellation, and joining a classroom.
- **Teach (`#/teach`, `#/marking`)**: Dedicated teacher workspace with sub-navigation (`Lesson planner`, `Marking`, `Subscription & payments`), lesson plan form, scheduled lessons, and submission review.
- **Classroom (`#/classroom/:id`)**: Audio-first classroom with mic, camera, hand raise, audio-only mode, screen sharing, recording controls, participants list, and class chat.
- **Assessments (`#/assessments`, `#/assessment/:id`)**: Practice quizzes, auto-marking, and score history.
- **Library (`#/library`, `#/reader/:id`)**: Filter by title, year, and subject; acquire, read sample, save for offline, and download notes.
- **Forum (`#/forum`, `#/thread/:id`)**: Discussion threads, categories, replies, and optional citations.
- **Schools (`#/schools`, `#/school/:id`, `#/school-enlist`, `#/records`, `#/guardian`)**: School directory, enlistment form, staff/role overview, term report cards, and read-only guardian access.
- **Wallet (`#/wallet`)**: Credit balance, simulated credit purchase (Sandbox/Manual/Gateway/M-Pesa), teacher subscription toggle, withdrawal requests, and credit ledger.
- **Account & Settings (`#/account`, `#/settings`)**: Display name, preview role, 7-language switcher (`en`, `pt`, `es`, `fr`, `ar`, `zh`, `sw`), JSON data export, and local reset.
- **Notifications, Help & FAQ (`#/notices`, `#/help`, `#/faq`)**: In-app notices, support ticket creation, live support chat, and FAQ accordion.
- **Staff Console (`#/staff/*`)**: Separate sidebar layout with `Overview`, `Board oversight`, `Finance & ledger`, `Schools`, `Library rights`, `Support desk`, `Forum moderation`, `People`, `Operations`, `System logs`, and `Staff sign in`.

---

## 3. Production Stack

- **Frontend:** Vanilla JavaScript, native DOM/HTML templates, CSS, hash routing, no frontend framework or build step.
- **Backend:** Python + FastAPI modular monolith, REST API, Pydantic validation, WebSocket classroom signalling.
- **Database & Jobs:** SQLite (WAL) with raw parameterized SQL, SQL migrations, and persistent SQLite job queue.
