# e-Ducation v7 — Website interface and implementation specification

**Design revision:** Teacher workspace separation, 29 December 2026  
**Companion:** `e-Ducation-v7.html` (standalone, browser-local interactive prototype)

## 1. Design direction

The first educational website reference provides the visual direction: deep forest green and teal, warm gold accents, light content surfaces, rounded sections, a welcoming educator image, simple typography and consistent outline icons. The second organic reference informs the natural palette only. The interface is an original design.

The application header is sticky and compact. It contains the brand, four primary learning/navigation destinations, a separate gold Teach action, the credit balance, and Settings. A sliding underline identifies the selected primary destination; the teacher button has its own selected state. The header compresses on scroll; dropdowns and content use lightweight CSS transitions. Reduced-motion preferences disable nonessential movement. On small screens the teacher action stays available as a clearly labelled icon button.

Icons use the locally embedded Lucide outline set, similar in purpose to Font Awesome. The HTML includes the icon license. No icon CDN or font runtime is required.

## 2. Navigation and information architecture

| Surface | Destination | Purpose |
|---|---|---|
| Primary | Today | Personal daily overview, booked lessons, upcoming sessions, quick links |
| Primary | Courses | Student-facing discovery, filtering, enrollment, booking, class access and assessments |
| Primary | Library | Independent reading materials and downloads, not course enrollment |
| Primary | Schools | School directory, school administration and academic records |
| Dedicated gold action | Teach | Independent teacher workspace: lesson planner, marking and subscription access |
| Header utility | Credit badge | Wallet, ledger, payment and withdrawal preview |
| Settings menu | All settings | Account, privacy, language, notifications, wallet, community, help, FAQ and demo staff entry |
| Separate console | Staff | Board, Management, Tech and Support preview |

Courses must not contain teacher administrative controls. Teach must not be a course-search catalog. A single personal account may have both learning and teaching permissions; the server must independently authorize teacher actions. The design prototype exposes the teacher workspace for review regardless of sample role.

### Why the library exists

The approved PRD includes a digital library as a distinct feature. Courses represent structured instruction, scheduled lessons, attendance and assessments. Library items represent independent educational resources: books, worksheets, lesson notes and reading material that can be discovered, acquired and downloaded. The PRD also anticipates rights-holder classification, payouts and offline use. Keeping this module separate supports learners who need resources without enrolling in a course.

This revision retains the library because removal was not explicitly requested. If the platform should offer only scheduled classes, Library can be moved into a Resources area or removed after the corresponding PRD, financial, storage and rights-management requirements are revised.

## 3. UI modules

- Public landing: platform overview, sample course discovery, classroom illustration, audience paths and calls to action.
- Authentication: sign-in, registration, recovery and illustrative OTP verification.
- Today: booking schedule, class countdown and shortcuts.
- Courses and lessons: searchable catalog, course detail, sample booking/cancellation, lesson detail and joining a classroom.
- Teach: planner form, saved lesson plans, scheduled items, marking interface and subscription link.
- Classroom: audio-first classroom preview with mic, camera, low-bandwidth mode, hand raise, chat, screen sharing and recording controls; media controls are simulated.
- Assessments: sample quiz submission, score and teacher review.
- Library: filter by title, year and subject; sample acquisition, reading, saving and downloading.
- Forum: discussion and replies stored locally.
- Schools: directory, registration workflow, records and guardian preview.
- Wallet: demonstration credits, ledger, subscription and withdrawal requests.
- Account: profile, role preview, data export and local reset.
- Notifications, help, FAQ and local support ticket preview.
- Staff: separate overview, board oversight, finance, certification, library rights, support, moderation, people, operations and logs. The standalone export includes the staff console at the hash route `#/staff/overview`; this is not a security boundary.

## 4. Production stack and code organization

| Layer | Approved direction |
|---|---|
| Frontend | Vanilla JavaScript, native DOM and HTML templates, CSS; no frontend framework or build step |
| Navigation | Hash routing used in this prototype; final production routing decision remains open |
| Backend | Python + FastAPI, modular monolith, REST API and Pydantic validation |
| Database | SQLite with raw parameterized SQL; connection per request, SQL migrations |
| Execution | Async networking with synchronous SQLite operations safely off the event loop |
| Background work | Persistent SQLite queue and lightweight worker |
| Configuration | Environment variables and TOML |
| Storage | Local filesystem initially, with authorized file access and backups |
| Communication | Direct service calls and lightweight internal events; WebSocket classroom signalling |
| Classroom | Phased audio-first WebRTC design; adaptive levels and recordings |
| Performance | Lowest practical CPU, RAM and bandwidth; native browser features, lazy feature loading, modest images and minimal dependencies |

Production structure remains `static/index.html`, shared shell and styles, `static/js/views/`, shared routing/state/UI, `static/js/rtc/`, `static/js/net/`, PWA service worker/manifest and separate `static/staff.html` plus staff modules. The hosted source prototype uses native ES modules; the standalone HTML packages the modules into scoped closures and embeds styles, illustration and icons solely for exporting one independent file. No bundler is required for application development.

## 5. Running the prototype

1. Download the companion HTML file.
2. Open it in a modern desktop or mobile browser.
3. Use the public landing or open the learning workspace, e.g. add `#/today` to the file URL.
4. Select Courses for learning or the separate Teach button for teacher tools.
5. Open Settings to reach the staff preview and supporting areas.

The file needs no server, external assets, network calls or installation. Local storage persistence depends on browser support for file URLs; the UI works with in-memory state when storage is unavailable. The service worker is not enabled for the standalone file. The original hosted site may use its own PWA cache.

## 6. Implementation status and limits

This is an interactive design prototype, **not a production implementation**. Sample data and financial values are illustrative. There is no FastAPI or SQLite server in this HTML, no real authentication, no live WebRTC, no payment processing, no server-side roles, and no real school or guardian records. Recording, staff controls, support, and OTP are demonstrations; navigation translations are partial and do not imply complete multilingual/RTL localization. All production security, identity, financial audit, rights handling, classroom media and synchronization must be implemented and tested separately.

The original v7 PRD remains authoritative for business rules and approved architecture; this design specification adds navigation and presentation decisions without replacing the functional baseline. The standalone script passed a JavaScript syntax check, but the latest visual layout has not been verified through a live browser session.
