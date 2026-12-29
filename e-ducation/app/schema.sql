CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  password_hash TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0,
  teacher_until INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires_at INTEGER NOT NULL);

-- Double-entry ledger: the entries of each transaction sum to zero per unit.
CREATE TABLE IF NOT EXISTS ledger_tx (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref TEXT UNIQUE, memo TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS ledger_entries (
  id INTEGER PRIMARY KEY, tx_id INTEGER NOT NULL REFERENCES ledger_tx(id),
  account TEXT NOT NULL, unit TEXT NOT NULL CHECK (unit IN ('CR','MZN')), amount INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_entries_account ON ledger_entries(account, unit);
CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  purpose TEXT NOT NULL CHECK (purpose IN ('credits','subscription')),
  credits_cents INTEGER NOT NULL DEFAULT 0, mzn_cents INTEGER NOT NULL,
  reference TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT 'pending', created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS payouts (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  credits_cents INTEGER NOT NULL, mzn_cents INTEGER NOT NULL, destination TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', created_at INTEGER NOT NULL);

CREATE TABLE IF NOT EXISTS courses (
  id INTEGER PRIMARY KEY, teacher_id INTEGER NOT NULL REFERENCES users(id),
  title TEXT NOT NULL, subject TEXT NOT NULL, category TEXT NOT NULL, level TEXT NOT NULL,
  language TEXT NOT NULL, description TEXT NOT NULL, experience TEXT NOT NULL, syllabus TEXT NOT NULL,
  price_cents INTEGER NOT NULL, capacity INTEGER NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS enrollments (
  course_id INTEGER NOT NULL REFERENCES courses(id), user_id INTEGER NOT NULL REFERENCES users(id),
  created_at INTEGER NOT NULL, PRIMARY KEY (course_id, user_id));
CREATE TABLE IF NOT EXISTS lessons (
  id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL REFERENCES courses(id),
  teacher_id INTEGER NOT NULL REFERENCES users(id), title TEXT NOT NULL,
  starts_at INTEGER NOT NULL, duration_min INTEGER NOT NULL, price_cents INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'scheduled', started_at INTEGER, ended_at INTEGER);
CREATE TABLE IF NOT EXISTS bookings (
  lesson_id INTEGER NOT NULL REFERENCES lessons(id), user_id INTEGER NOT NULL REFERENCES users(id),
  status TEXT NOT NULL, price_cents INTEGER NOT NULL, seconds INTEGER NOT NULL DEFAULT 0,
  attendance TEXT, attempt INTEGER NOT NULL DEFAULT 1, PRIMARY KEY (lesson_id, user_id));
CREATE TABLE IF NOT EXISTS chat (
  id INTEGER PRIMARY KEY, lesson_id INTEGER NOT NULL REFERENCES lessons(id),
  user_id INTEGER NOT NULL REFERENCES users(id), body TEXT NOT NULL, created_at INTEGER NOT NULL, nonce TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS ix_chat_nonce ON chat(lesson_id, user_id, nonce);
CREATE TABLE IF NOT EXISTS recordings (
  id INTEGER PRIMARY KEY, lesson_id INTEGER NOT NULL REFERENCES lessons(id),
  stored TEXT NOT NULL, size INTEGER NOT NULL DEFAULT 0, next_seq INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'recording', created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS recording_unlocks (
  recording_id INTEGER NOT NULL REFERENCES recordings(id), user_id INTEGER NOT NULL REFERENCES users(id),
  PRIMARY KEY (recording_id, user_id));

CREATE TABLE IF NOT EXISTS assessments (
  id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL REFERENCES courses(id),
  kind TEXT NOT NULL CHECK (kind IN ('test','exam','assignment')), title TEXT NOT NULL,
  instructions TEXT NOT NULL, opens_at INTEGER NOT NULL, closes_at INTEGER NOT NULL,
  duration_min INTEGER NOT NULL, weight INTEGER NOT NULL, released INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY, assessment_id INTEGER NOT NULL REFERENCES assessments(id),
  position INTEGER NOT NULL, type TEXT NOT NULL, prompt TEXT NOT NULL,
  options TEXT NOT NULL DEFAULT '[]', answer TEXT NOT NULL DEFAULT '', points INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY, assessment_id INTEGER NOT NULL REFERENCES assessments(id),
  user_id INTEGER NOT NULL REFERENCES users(id), started_at INTEGER NOT NULL, deadline INTEGER NOT NULL,
  submitted_at INTEGER, status TEXT NOT NULL DEFAULT 'in_progress', UNIQUE (assessment_id, user_id));
CREATE TABLE IF NOT EXISTS answers (
  attempt_id INTEGER NOT NULL REFERENCES attempts(id), question_id INTEGER NOT NULL REFERENCES questions(id),
  value TEXT NOT NULL DEFAULT '', file_id INTEGER REFERENCES files(id), consent INTEGER NOT NULL DEFAULT 0,
  points REAL, feedback TEXT NOT NULL DEFAULT '', PRIMARY KEY (attempt_id, question_id));

CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id), stored TEXT NOT NULL,
  original TEXT NOT NULL, ext TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS library_items (
  id INTEGER PRIMARY KEY, file_id INTEGER NOT NULL UNIQUE REFERENCES files(id),
  uploader_id INTEGER NOT NULL REFERENCES users(id),
  collection TEXT NOT NULL CHECK (collection IN ('original','publication')),
  title TEXT NOT NULL, author TEXT NOT NULL, year INTEGER NOT NULL, category TEXT NOT NULL,
  subject TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', rights TEXT NOT NULL,
  removed INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL);
-- One row per person, per work, per day, per kind: repeat clicks cannot inflate relevance.
CREATE TABLE IF NOT EXISTS library_demand (
  item_id INTEGER NOT NULL REFERENCES library_items(id), user_id INTEGER NOT NULL REFERENCES users(id),
  day TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY (item_id, user_id, day, kind));
CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES library_items(id),
  user_id INTEGER NOT NULL REFERENCES users(id), reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open', created_at INTEGER NOT NULL);

CREATE TABLE IF NOT EXISTS quality_samples (
  id INTEGER PRIMARY KEY, lesson_id INTEGER NOT NULL REFERENCES lessons(id),
  user_id INTEGER NOT NULL REFERENCES users(id), tier INTEGER NOT NULL,
  loss REAL, rtt REAL, kbps REAL, created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_quality_time ON quality_samples(created_at);

-- Staff console: separate accounts, departments, audit trail, help desk, incidents, Board loop.
CREATE TABLE IF NOT EXISTS staff (
  id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  department TEXT NOT NULL CHECK (department IN ('board','management','tech','support')),
  password_hash TEXT NOT NULL, totp_secret TEXT, totp_on INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1, created_by INTEGER, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS staff_sessions (
  token_hash TEXT PRIMARY KEY, staff_id INTEGER NOT NULL REFERENCES staff(id),
  verified INTEGER NOT NULL, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY, staff_id INTEGER, actor TEXT NOT NULL, action TEXT NOT NULL,
  target TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS subscription_log (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  starts_at INTEGER NOT NULL, ends_at INTEGER NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  subject TEXT NOT NULL, category TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'normal',
  status TEXT NOT NULL DEFAULT 'open', assigned_to INTEGER REFERENCES staff(id),
  lesson_id INTEGER, rating INTEGER, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
  first_response_at INTEGER, resolved_at INTEGER);
CREATE TABLE IF NOT EXISTS ticket_messages (
  id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL REFERENCES tickets(id),
  from_staff INTEGER REFERENCES staff(id), body TEXT NOT NULL, internal INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS refunds (
  id INTEGER PRIMARY KEY, lesson_id INTEGER NOT NULL REFERENCES lessons(id),
  user_id INTEGER NOT NULL REFERENCES users(id), ticket_id INTEGER, amount_cents INTEGER NOT NULL,
  reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', requested_by INTEGER NOT NULL,
  decided_by INTEGER, note TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, decided_at INTEGER,
  UNIQUE (lesson_id, user_id, status));
CREATE TABLE IF NOT EXISTS incidents (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, severity TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open',
  impact TEXT NOT NULL, opened_by INTEGER NOT NULL, created_at INTEGER NOT NULL, resolved_at INTEGER);
CREATE TABLE IF NOT EXISTS incident_updates (
  id INTEGER PRIMARY KEY, incident_id INTEGER NOT NULL REFERENCES incidents(id),
  staff_id INTEGER NOT NULL, body TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS directives (
  id INTEGER PRIMARY KEY, department TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
  priority TEXT NOT NULL DEFAULT 'normal', due_at INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'open',
  issued_by INTEGER NOT NULL, created_at INTEGER NOT NULL, closed_at INTEGER);
CREATE TABLE IF NOT EXISTS directive_replies (
  id INTEGER PRIMARY KEY, directive_id INTEGER NOT NULL REFERENCES directives(id),
  staff_id INTEGER NOT NULL, body TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dept_reports (
  id INTEGER PRIMARY KEY, department TEXT NOT NULL, week TEXT NOT NULL, status TEXT NOT NULL,
  summary TEXT NOT NULL, risks TEXT NOT NULL DEFAULT '', next_steps TEXT NOT NULL DEFAULT '',
  staff_id INTEGER NOT NULL, created_at INTEGER NOT NULL, UNIQUE (department, week));
CREATE TABLE IF NOT EXISTS error_log (
  id INTEGER PRIMARY KEY, path TEXT NOT NULL, message TEXT NOT NULL, created_at INTEGER NOT NULL);

-- v3: account portal, notifications, announcements, forum, live support, lesson plans.
CREATE TABLE IF NOT EXISTS otp_codes (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), purpose TEXT NOT NULL,
  channel TEXT NOT NULL CHECK (channel IN ('email','phone')), code_hash TEXT NOT NULL,
  expires_at INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, used INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_otp ON otp_codes(user_id, purpose, channel, id);
CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), kind TEXT NOT NULL,
  params TEXT NOT NULL DEFAULT '{}', link TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, read_at INTEGER);
CREATE INDEX IF NOT EXISTS ix_notes ON notifications(user_id, read_at, id);
CREATE TABLE IF NOT EXISTS announcements (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, language TEXT NOT NULL DEFAULT 'all',
  pinned INTEGER NOT NULL DEFAULT 0, published INTEGER NOT NULL DEFAULT 1, staff_id INTEGER NOT NULL,
  created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS forum_categories (
  id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, position INTEGER NOT NULL);
INSERT OR IGNORE INTO forum_categories(slug, position) VALUES
  ('general',1),('study',2),('teaching',3),('tech',4),('careers',5),('ideas',6);
CREATE TABLE IF NOT EXISTS forum_threads (
  id INTEGER PRIMARY KEY, category_id INTEGER NOT NULL REFERENCES forum_categories(id),
  user_id INTEGER NOT NULL REFERENCES users(id), title TEXT NOT NULL, created_at INTEGER NOT NULL,
  last_post_at INTEGER NOT NULL, pinned INTEGER NOT NULL DEFAULT 0, locked INTEGER NOT NULL DEFAULT 0,
  hidden INTEGER NOT NULL DEFAULT 0, post_count INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_threads ON forum_threads(category_id, pinned, last_post_at);
CREATE TABLE IF NOT EXISTS forum_posts (
  id INTEGER PRIMARY KEY, thread_id INTEGER NOT NULL REFERENCES forum_threads(id),
  user_id INTEGER NOT NULL REFERENCES users(id), body TEXT NOT NULL, quote_post_id INTEGER,
  quote_text TEXT, created_at INTEGER NOT NULL, edited_at INTEGER, hidden INTEGER NOT NULL DEFAULT 0,
  nonce TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS ix_post_nonce ON forum_posts(user_id, nonce);
CREATE INDEX IF NOT EXISTS ix_posts ON forum_posts(thread_id, id);
CREATE TABLE IF NOT EXISTS forum_citations (
  id INTEGER PRIMARY KEY, post_id INTEGER NOT NULL REFERENCES forum_posts(id),
  kind TEXT NOT NULL CHECK (kind IN ('member','external')), user_id INTEGER REFERENCES users(id),
  name TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', quote TEXT NOT NULL DEFAULT '', source_url TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS forum_reports (
  id INTEGER PRIMARY KEY, post_id INTEGER NOT NULL REFERENCES forum_posts(id),
  user_id INTEGER NOT NULL REFERENCES users(id), reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open', created_at INTEGER NOT NULL, UNIQUE (post_id, user_id));
CREATE TABLE IF NOT EXISTS chats (
  id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), guest_name TEXT, guest_contact TEXT,
  token TEXT NOT NULL UNIQUE, topic TEXT NOT NULL, language TEXT NOT NULL DEFAULT 'en',
  status TEXT NOT NULL DEFAULT 'waiting', assigned_to INTEGER REFERENCES staff(id),
  created_at INTEGER NOT NULL, last_message_at INTEGER NOT NULL, first_reply_at INTEGER,
  closed_at INTEGER, rating INTEGER, ticket_id INTEGER);
CREATE TABLE IF NOT EXISTS chat_messages (
  id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL REFERENCES chats(id),
  sender TEXT NOT NULL CHECK (sender IN ('user','staff','system')), staff_id INTEGER, body TEXT NOT NULL,
  nonce TEXT, created_at INTEGER NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS ix_chat_msg_nonce ON chat_messages(chat_id, sender, nonce);
CREATE TABLE IF NOT EXISTS lesson_plans (
  lesson_id INTEGER PRIMARY KEY REFERENCES lessons(id), objectives TEXT NOT NULL DEFAULT '',
  agenda TEXT NOT NULL DEFAULT '[]', prepare TEXT NOT NULL DEFAULT '', materials TEXT NOT NULL DEFAULT '',
  homework TEXT NOT NULL DEFAULT '', library_ids TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'draft', published_at INTEGER, updated_at INTEGER NOT NULL,
  version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS reminders_sent (
  lesson_id INTEGER NOT NULL, user_id INTEGER NOT NULL, kind TEXT NOT NULL, PRIMARY KEY (lesson_id, user_id, kind));

-- v4: payment gateway, withdrawals, paid library with rights
CREATE TABLE IF NOT EXISTS webhook_events (
  provider TEXT NOT NULL, event_id TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL,
  outcome TEXT NOT NULL DEFAULT 'received', received_at INTEGER NOT NULL, PRIMARY KEY (provider, event_id));
CREATE TABLE IF NOT EXISTS rights_holders (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('author','publisher','estate','agency')),
  contact TEXT NOT NULL, country TEXT NOT NULL DEFAULT '', agreement TEXT NOT NULL,
  destination TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
  created_by INTEGER NOT NULL REFERENCES staff(id), created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS holder_payouts (
  id INTEGER PRIMARY KEY, holder_id INTEGER NOT NULL REFERENCES rights_holders(id),
  credits_cents INTEGER NOT NULL, mzn_cents INTEGER NOT NULL, destination TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', requested_by INTEGER NOT NULL REFERENCES staff(id),
  note TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, paid_at INTEGER);
CREATE TABLE IF NOT EXISTS library_sales (
  id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES library_items(id),
  buyer_id INTEGER NOT NULL REFERENCES users(id), price_cents INTEGER NOT NULL, fee_cents INTEGER NOT NULL,
  author_id INTEGER, author_cents INTEGER NOT NULL DEFAULT 0, holder_id INTEGER, holder_cents INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_sales_item ON library_sales(item_id);
CREATE TABLE IF NOT EXISTS library_access (
  item_id INTEGER NOT NULL REFERENCES library_items(id), user_id INTEGER NOT NULL REFERENCES users(id),
  sale_id INTEGER REFERENCES library_sales(id), created_at INTEGER NOT NULL, PRIMARY KEY (item_id, user_id));
-- Rights reviews: a price on an original work, a claim of authentic translation, or a rights holder's claim.
CREATE TABLE IF NOT EXISTS rights_reviews (
  id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES library_items(id),
  kind TEXT NOT NULL CHECK (kind IN ('price','translation')), requested_by INTEGER NOT NULL REFERENCES users(id),
  price_cents INTEGER NOT NULL DEFAULT 0, source_work TEXT NOT NULL DEFAULT '', source_language TEXT NOT NULL DEFAULT '',
  evidence TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', decided_by INTEGER REFERENCES staff(id),
  decided_at INTEGER, note TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_reviews_status ON rights_reviews(status);

-- Schools (v5). Entity > Board > Location > Director > Vice-director > Clerk > Subject director > Class director > Teacher > Student.
CREATE TABLE IF NOT EXISTS schools (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT '', country TEXT NOT NULL DEFAULT '',
  registration_no TEXT NOT NULL, authority TEXT NOT NULL, contact_email TEXT NOT NULL, contact_phone TEXT NOT NULL,
  notes TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','certified','rejected','suspended')),
  decided_by INTEGER REFERENCES staff(id), decided_at INTEGER, decision_note TEXT NOT NULL DEFAULT '',
  library_pays INTEGER NOT NULL DEFAULT 0, created_by INTEGER NOT NULL REFERENCES users(id), created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS school_locations (
  id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL REFERENCES schools(id), name TEXT NOT NULL,
  address TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1, UNIQUE (school_id, name));
CREATE TABLE IF NOT EXISTS school_subjects (
  id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL REFERENCES schools(id), name TEXT NOT NULL,
  director_id INTEGER, UNIQUE (school_id, name));
CREATE TABLE IF NOT EXISTS school_classes (
  id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL REFERENCES schools(id), location_id INTEGER NOT NULL REFERENCES school_locations(id),
  name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, UNIQUE (school_id, location_id, name));
CREATE TABLE IF NOT EXISTS school_members (
  id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL REFERENCES schools(id), user_id INTEGER NOT NULL REFERENCES users(id),
  role TEXT NOT NULL CHECK (role IN ('board','director','vice_director','clerk','subject_director','class_director','teacher','student')),
  location_id INTEGER REFERENCES school_locations(id), supervisor_id INTEGER, class_id INTEGER REFERENCES school_classes(id),
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','active','left','rejected')),
  requested_by INTEGER NOT NULL REFERENCES users(id), decided_by INTEGER, decided_at INTEGER, created_at INTEGER NOT NULL,
  UNIQUE (school_id, user_id));
CREATE TABLE IF NOT EXISTS school_class_directors (
  class_id INTEGER NOT NULL REFERENCES school_classes(id), member_id INTEGER NOT NULL REFERENCES school_members(id), PRIMARY KEY (class_id, member_id));
CREATE TABLE IF NOT EXISTS school_teaching (
  id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL REFERENCES schools(id), member_id INTEGER NOT NULL REFERENCES school_members(id),
  subject_id INTEGER NOT NULL REFERENCES school_subjects(id), class_id INTEGER NOT NULL REFERENCES school_classes(id),
  course_id INTEGER REFERENCES courses(id), UNIQUE (member_id, subject_id, class_id));
CREATE TABLE IF NOT EXISTS school_payouts (
  id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL REFERENCES schools(id), credits_cents INTEGER NOT NULL, mzn_cents INTEGER NOT NULL,
  destination TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', requested_by INTEGER NOT NULL REFERENCES users(id),
  note TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, paid_at INTEGER);
CREATE INDEX IF NOT EXISTS ix_school_members_user ON school_members(user_id, status);

-- v6: terms and report cards, guardians, certificates, record-access log.
CREATE TABLE IF NOT EXISTS school_terms (
  id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL REFERENCES schools(id), name TEXT NOT NULL,
  starts_at INTEGER NOT NULL, ends_at INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
  closed_at INTEGER, UNIQUE (school_id, name));
CREATE TABLE IF NOT EXISTS school_results (
  id INTEGER PRIMARY KEY, term_id INTEGER NOT NULL REFERENCES school_terms(id), member_id INTEGER NOT NULL REFERENCES school_members(id),
  course_id INTEGER NOT NULL, subject TEXT NOT NULL, final REAL, attendance INTEGER, UNIQUE (term_id, member_id, course_id));
CREATE TABLE IF NOT EXISTS school_remarks (
  term_id INTEGER NOT NULL REFERENCES school_terms(id), member_id INTEGER NOT NULL REFERENCES school_members(id),
  author_id INTEGER NOT NULL REFERENCES users(id), note TEXT NOT NULL, created_at INTEGER NOT NULL, PRIMARY KEY (term_id, member_id, author_id));
CREATE TABLE IF NOT EXISTS guardianships (
  id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL REFERENCES schools(id), student_member_id INTEGER NOT NULL REFERENCES school_members(id),
  guardian_id INTEGER NOT NULL REFERENCES users(id), relation TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','active','ended')), requested_by INTEGER NOT NULL, created_at INTEGER NOT NULL,
  UNIQUE (student_member_id, guardian_id));
CREATE TABLE IF NOT EXISTS certificates (
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, user_id INTEGER NOT NULL REFERENCES users(id), course_id INTEGER NOT NULL REFERENCES courses(id),
  final REAL NOT NULL, issued_at INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0, UNIQUE (user_id, course_id));
CREATE TABLE IF NOT EXISTS record_access (
  id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL, viewer_id INTEGER NOT NULL, student_member_id INTEGER NOT NULL, what TEXT NOT NULL, at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_record_access ON record_access(school_id, student_member_id, at);
