/* The questions people ask about e-Ducation. English text is the translation key, so each answer is one sentence-sized string. */
import { t } from "../i18n.js";
import { credits, mzn, state } from "../state.js";

export function faqs() {
  const c = state.config;
  return [
    { q: "How does one account work for learning and teaching?",
      a: "You sign up once. To learn, join a course and reserve seats. To teach, subscribe, then create a course for each subject with your experience and syllabus." },
    { q: "How do I pay for lessons?",
      a: "Students buy credits in the Wallet and spend them on lessons. A seat holds the credits when you reserve it, and nothing is taken until you actually attend." },
    { q: "When am I charged for a lesson?",
      a: t("You are charged at the end of the lesson only if you were present for at least {pct}% of its length. Otherwise the held credits return to your wallet.", { pct: c.billable_percent }) },
    { q: "What does teaching cost?",
      a: t("A teacher subscription is {price} for 30 days. Teachers keep {share}% of each lesson fee and the school keeps the rest.", { price: mzn(c.subscription_price), share: c.teacher_share }) },
    { q: "How many classes can I have in a day?",
      a: t("Up to {n} a day in total, counting the lessons you teach and the lessons you attend.", { n: c.max_classes }) },
    { q: "My internet is slow. Will I still be able to learn?",
      a: "Yes. Sound always comes first. When the connection gets weak the picture drops to slides or stills, and it comes back when the connection recovers. Recordings are kept for you to watch later." },
    { q: "What do I need to join a class?",
      a: "A recent browser on a phone or computer, permission to use the microphone, and ideally headphones. A camera is optional for students." },
    { q: "Who can watch a lesson recording?",
      a: "Students who attended can watch it. Students who did not attend can unlock it for the lesson price." },
    { q: "How does the Library work?",
      a: "The Library keeps original student work together with books and papers, arranged by year, category, subject and author. The works people open most appear first." },
    { q: "How do teachers tell students what comes next?",
      a: "On each course page a teacher writes a plan for the next lesson, with goals, agenda, preparation and homework, and picks a time. Students are notified when the plan is published and reminded before the class." },
    { q: "How do I reset my password?",
      a: "Choose Forgot your password on the sign-in page. Enter the email and phone on your account, then type the code we send to each one." },
    { q: "My code did not arrive.",
      a: "Wait a minute, check spam, and make sure the phone has signal. Then ask for a new code. Codes last 10 minutes and each one can be tried 5 times." },
    { q: "How do I reach a person?",
      a: "Open Live chat in the Help centre. If nobody is online, leave your message there and we reply by email, or send a ticket after you sign in." },
  ];
}
