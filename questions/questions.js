/*
 * Copyright 2026 Shane Curcuru
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

/**
 * Questions: compares what a PMC reported with the public evidence, and
 * suggests questions a Director may want to ask.
 *
 * Self-contained: pure functions, no network, no files, no imports. It gives
 * no score and no verdict. Each question carries the facts that raised it.
 *
 * Every rule also labels its evidence:
 *
 *   met      the public record shows what the rule looks for
 *   not-met  the public record shows something else
 *   unknown  the data is missing, or does not say
 *   person   public data cannot settle it, so someone has to ask or judge
 *
 * Missing data is always "unknown". It can never look like good or bad news.
 * See README.md for the input.
 */

/**
 * The limits a Director can set, with their defaults. To use other numbers, do not
 * change them here: see settings/README.md. `means` is shown on the "scanning
 * questions" page. A limit is a whole number, unless it has `part`.
 */
export const LIMITS = {
  yearsSameChair: { value: 5, min: 1, max: 20, means: "Years with the same chair before the question comes up" },
  missedReports: { value: 2, min: 1, max: 12, means: "Missed reports in the past 12 months" },
  lateReports: { value: 3, min: 1, max: 24, means: "Late reports in the past 24 months" },
  promisedReports: { value: 3, min: 2, max: 6, means: "How many of the six newest reports plan the same release" },
  recurringReports: { value: 2, min: 2, max: 4, means: "How many of the four newest reports name the same concern" },
  repeatedText: { value: 0.9, min: 0.5, max: 1, part: true, means: "How alike two reports in a row are: 0.9 is 90%" },
  actionMonths: { value: 12, min: 1, max: 36, means: "Months that a Board follow-up stays on the page" },
  pmcShrankBy: { value: 2, min: 1, max: 20, means: "How many fewer PMC members than a year ago" },
  yearsWithoutPmc: { value: 3, min: 1, max: 20, means: "Years since someone joined the PMC" },
  yearsWithoutCommitter: { value: 2, min: 1, max: 20, means: "Years since someone became a committer" },
  yearsWithoutRelease: { value: 2, min: 1, max: 20, means: "Years since the last release" },
  gapTimes: { value: 3, min: 2, max: 20, means: "Time since the last release, as a multiple of the project's usual gap" },
  gapMinDays: { value: 180, min: 2, max: 1825, means: "Days since the last release before that gap can count as long" },
  cancelledVoteDays: { value: 60, min: 2, max: 365, means: "Days that a cancelled release vote may wait for a new one" },
  releaseGapDays: { value: 60, min: 2, max: 730, means: "Days that the release in the report may trail the release catalog" },
  releaseSlackDays: { value: 31, min: 2, max: 180, means: "Days apart that the report and the catalog may date the same release" },
  quietDevMessages: { value: 5, min: 2, max: 1000, means: "Messages to the development list in three months that still count as quiet" },
  mailDrop: { value: 0.7, min: 0.3, max: 0.99, part: true, means: "How far list mail fell below its usual level: 0.7 is 70%" },
  mailDropMessages: { value: 30, min: 5, max: 10000, means: "Usual list messages in three months needed to judge a drop" },
  unansweredShare: { value: 0.5, min: 0.05, max: 1, part: true, means: "Share of user list threads without a reply: 0.5 is half" },
  unansweredThreads: { value: 10, min: 2, max: 1000, means: "User list threads in three months needed to judge replies" },
  concentrationCommits: { value: 20, min: 2, max: 10000, means: "Commits in 12 months needed to judge how many people make them" },
  reviewedPulls: { value: 10, min: 2, max: 10000, means: "Merged pull requests needed to judge how many people review or merge" },
  unreviewedShare: { value: 0.5, min: 0.05, max: 1, part: true, means: "Share of pull requests merged by their own author without a review: 0.5 is half" },
};

/** Set by ASF policy, so not a matter of taste. */
const POLICY = {
  activePmc: 3,                    // the Board asks for at least three active PMC members
  newChecksumsSince: "2019-01-01", // MD5 or SHA-1 alone is fine for releases older than this
};

/** What the checks use when nobody set anything else. */
export const THRESHOLDS = {
  ...Object.fromEntries(Object.entries(LIMITS).map(([name, l]) => [name, l.value])),
  ...POLICY,
};

/** Reports are written up to this many days before the meeting. */
const REPORT_WRITTEN_DAYS = 14;

/** Lists that mostly carry automated mail or one-way news. */
const AUTOMATED_LISTS = /commit|issue|notif|review|build|jira|cvs|svn|github|gitbox|bugs|announce/;
const REPORTING_GUIDE = "https://www.apache.org/foundation/board/reporting";

// --- Helpers ---

const DAY = 86400000;
const time = (d) => Date.parse(`${d}T00:00:00Z`);
const days = (from, to) => Math.round((time(to) - time(from)) / DAY);
export const yearsSince = (d, today) => (time(today) - time(d)) / DAY / 365.25;

export function monthsBefore(today, n) {
  const m = Number(today.slice(0, 4)) * 12 + Number(today.slice(5, 7)) - 1 - n;
  return `${Math.floor(m / 12)}-${String((m % 12) + 1).padStart(2, "0")}`;
}

/** The `n` full months ending `skip` months before the current one, oldest first. */
export const fullMonths = (today, n = 3, skip = 0) =>
  Array.from({ length: n }, (_, i) => monthsBefore(today, n - i + skip));

export const sumMonths = (byMonth, months) => months.reduce((a, m) => a + (byMonth?.[m] ?? 0), 0);

/** Whether data collected on `collected` holds all of these months. A month that was not over yet is not whole. */
export const holds = (collected, months) => Boolean(collected) && collected.slice(0, 7) > months.at(-1);

const daysAgo = (today, months) => `${monthsBefore(today, months)}-${today.slice(8, 10)}`;
const filed = (e) => e.reports.doc.meetings.filter((m) => m.kind === "report");
const list = (e, ...names) => e.lists.lists.filter((l) => names.includes(l.list_name));
const whole = (n) => Math.floor(n);
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
/** "the past year" or "the past 5 years", without "the". */
const pastYears = (n) => (n === 1 ? "past year" : `past ${n} years`);
const agoInYears = (years) => (years < 1 ? "less than a year ago" : `${Math.floor(years)} ${years < 2 ? "year" : "years"} ago`);
const usable = (x) => Boolean(x) && x.status !== "missing";
const NO_MERGES = "Reviews were collected before merges were counted. Run code-reviews again.";
const NO_REPORT = { unknown: "No published report was found." };

/** Best first: the 4 in "Log4j 2.25.0" and in "PLC4X 0.12.0" is part of the name, not the version. */
const VERSIONS = [
  String.raw`(?<![\w.])v?(\d+(?:\.\d+)+STAGE)`, String.raw`(\d+(?:\.\d+)+STAGE)`,
  String.raw`(?<![\w.])v?(\d+STAGE)`, String.raw`(\d+STAGE)`,
].map((p) => new RegExp(p.replace("STAGE", String.raw`(?:[-.]?(?:alpha|beta|rc|m)[-.]?\d*)?`), "i"));
const version = (name) => VERSIONS.map((p) => name.match(p)?.[1]).find(Boolean)?.toLowerCase();

/** Whether a text names this version, and not only a longer one that holds it: "11.2" and "1.2.3" are not "1.2". */
const names = (text, v) => new RegExp(`(?<!\\d|\\d\\.)${v.replaceAll(".", "\\.")}(?!\\d|\\.\\d)`, "i").test(text);

/**
 * Compare the newest release a report names with the release catalog.
 * @returns {{kind: "none"|"agree"|"named"|"near"|"older"|"unlisted", stated?, catalog?}}
 *   named     the catalog had a clearly newer release (`catalog`), and the report names that too
 *   near      the catalog does not have that number, but it has another release (`catalog`) of about that date
 *   older     the catalog had a clearly newer release when the report was written
 *   unlisted  the report names a release that the catalog does not have
 */
export function compareRelease(report, releases, t = THRESHOLDS) {
  const stated = report.stated_release;
  if (!stated || !releases.all.length) return { kind: "none", stated };
  const written = new Date(time(report.date) - REPORT_WRITTEN_DAYS * DAY).toISOString().slice(0, 10);
  const catalog = releases.all.filter((r) => r.date <= written)
    .reduce((a, b) => (!a || b.date > a.date ? b : a), null);
  const v = version(stated.name);
  const plain = (x) => x?.replace(/[-.]?([a-z]+)[-.]?/, "$1").replace(/(?:\.0)+(?=$|[a-z])/, ""); // 5.0.M3 is 5.0-M3, and 0.26 is 0.26.0
  if (catalog && days(stated.date, catalog.date) > t.releaseGapDays) {
    // The report may name the newer one without a date this tool can read.
    const newer = version(catalog.name);
    const named = newer && names(report.text, newer);
    return { kind: !named ? "older" : plain(newer) === plain(v) ? "agree" : "named", stated, catalog };
  }
  if (releases.all.some((r) => plain(version(r.name)) === plain(v))) return { kind: "agree", stated, catalog };
  const apart = (r) => Math.abs(days(r.date, stated.date));
  const near = releases.all.reduce((a, b) => (!a || apart(b) < apart(a) ? b : a), null);
  return apart(near) <= t.releaseSlackDays ? { kind: "near", stated, catalog: near } : { kind: "unlisted", stated, catalog };
}

/** A version may be published this many days after its vote began. */
const VOTE_BEFORE_DAYS = 45;
// --- Rules ---
// `needs` names the evidence a rule reads. An inner list means any one of them.
// `expects` is what "met" stands for.
// `housekeeping` marks a rule that the PMC can settle with the team that looks after it. The page shows
// its questions apart from those for the Board.
// `asks`, `about` and `how` are the text of the "scanning questions" page: the
// questions a rule can raise, why a Director might ask, and what is checked.
// Change them together with `check`. The tests compare `asks` with the code.
// `answeredBy` names what the newest report can say about it: that the project is dormant, and then the
// question is not raised, or a theme from report-history/phrases.toml, which is quoted next to it.
// `check` returns one of:
//   { question, because, sources, person? }  raise it; person: only people can settle it
//   { met: "facts", sources? }
//   { unknown: "why" }
//   null                                     the rule does not apply to this project

export const RULES = [
  {
    id: "missed-reports", area: "Reporting", needs: ["reports"],
    expects: "Reports arrive when they are due",
    asks: ["Does the chair need help, or is it time for a new chair?"],
    about: "Reports are how the Board sees that a PMC is still looking after its project. Several missed ones often mean that the chair is short of time.",
    how: (t) => `Counts the meetings in the past 12 months where the minutes say that no report was submitted. ${t.missedReports} or more raise the question.`,
    check(e, t) {
      const missed = e.reports.doc.meetings.filter(
        (m) => m.kind === "missing" && m.date >= daysAgo(e.today, 12));
      if (missed.length < t.missedReports) {
        return { met: `${missed.length ? plural(missed.length, "meeting") : "No meetings"} without a report in the past 12 months.` };
      }
      return {
        question: "Does the chair need help, or is it time for a new chair?",
        because: `No report at ${plural(missed.length, "meeting")} in the past 12 months: ${missed.map((m) => m.date).join(", ")}.`,
        sources: missed.map((m) => m.source),
      };
    },
  },
  {
    id: "late-reports", area: "Reporting", needs: ["reports"],
    answeredBy: { themes: ["late-report"] },
    expects: "Reports are not often late",
    asks: ["Would a reminder, a helper or a different month make reporting easier?"],
    about: "A PMC that reports, but often late, may only need a small change to how it works.",
    how: (t) => `A report is late if the PMC files it one or two months after the minutes say it was missing. ${t.lateReports} or more in the past 24 months raise the question.`,
    check(e, t) {
      const late = e.reports.doc.meetings.filter((m) => m.late && m.date >= daysAgo(e.today, 24));
      if (late.length < t.lateReports) return { met: `${late.length ? plural(late.length, "late report") : "No late reports"} in the past 24 months.` };
      return {
        question: "Would a reminder, a helper or a different month make reporting easier?",
        because: `${plural(late.length, "report")} came late in the past 24 months: ${late.map((m) => `due ${m.late.due}, filed ${m.date}`).join("; ")}.`,
        sources: late.map((m) => m.source),
      };
    },
  },
  {
    id: "state-changed", area: "Project state", needs: ["reports"],
    expects: "The declared state is the same as last time",
    asks: ["What changed, and what does the PMC plan to do?"],
    about: "A PMC that describes its project differently from last time usually has a reason that is worth hearing.",
    how: () => "Reads the state that the PMC declared in its two newest reports, such as \"Ongoing\" or \"Dormant\", and compares the kind of state. If either report gives no state in the usual place, the answer is unknown.",
    check(e) {
      const [now, before] = filed(e);
      if (!now?.state?.key || !before?.state?.key) return { unknown: "One of the two newest reports does not give a state in the usual place." };
      if (now.state.key === before.state.key) return { met: `"${now.state.words}" on ${now.date}, and the same kind of state on ${before.date}.` };
      return {
        question: "What changed, and what does the PMC plan to do?",
        because: `The declared state went from "${before.state.words}" (${before.date}) to "${now.state.words}" (${now.date}).`,
        sources: [now.source, before.source],
      };
    },
  },
  {
    id: "dormant-oversight", area: "Project state", needs: ["reports"],
    expects: "A dormant project names three available PMC members",
    asks: ["Which three PMC members are ready to step in if needed?"],
    about: "A quiet project is fine, as long as enough PMC members remain to act on a security report or to vote.",
    how: () => "Runs only if the newest report declares the project dormant. Looks for \"three\" or \"3\" near \"PMC\" in the same sentence of that report, leaving out the membership data that the template fills in. Other wording is missed, so read the report before you ask.",
    check(e) {
      const [now] = filed(e);
      if (now?.state?.key !== "dormant") return null;
      const written = now.text.replace(/^#+ *Membership Data.*\n(?:(?!#).*\n?)*/gim, "");
      if (/\b(three|3)\b[^.]{0,60}\bPMC\b|\bPMC\b[^.]{0,60}\b(three|3)\b/i.test(written)) {
        return { met: `The ${now.date} report mentions three PMC members.`, sources: [now.source] };
      }
      return {
        person: true,
        question: "Which three PMC members are ready to step in if needed?",
        because: `The ${now.date} report says "${now.state.words}". The Board asks dormant projects to confirm three available PMC members, and no mention of that was found.`,
        sources: [now.source, REPORTING_GUIDE],
      };
    },
  },
  {
    id: "repeated-text", area: "Reporting", needs: ["reports"],
    expects: "The newest report says something new",
    asks: ["What is new since the last report?"],
    about: "A report that is copied from the last one tells the Board little about the past quarter.",
    how: (t) => `Compares the text of the two newest reports, without the description and the membership data. ${Math.round(t.repeatedText * 100)}% alike or more raises the question.`,
    check(e, t) {
      const [now] = filed(e);
      if (!now) return NO_REPORT;
      if (!now.similar) return { unknown: "There is too little text to compare, or no earlier report." };
      const same = `The ${now.date} report is ${Math.round(now.similar.ratio * 100)}% the same as the one from ${now.similar.to}, leaving out the description and membership data.`;
      if (now.similar.ratio < t.repeatedText) return { met: same, sources: [now.source] };
      return { question: "What is new since the last report?", because: same, sources: [now.source] };
    },
  },
  {
    id: "board-issue", area: "Raised by the PMC", needs: ["reports"],
    expects: "The PMC raised nothing for the Board",
    asks: ["Has the Board answered this?"],
    about: "PMCs use this part of the report to ask the Board for help, and a request can get lost between meetings.",
    how: () => "Reads the text under a heading such as \"Issues for the Board\" in the newest report. Anything other than \"none\" or similar words raises the question, with a count for the four newest reports. The tool cannot tell whether the Board replied.",
    check(e) {
      const reports = filed(e);
      const [now] = reports;
      if (!now) return NO_REPORT;
      if (!now.board_issue) return { unknown: `The ${now.date} report has no "Issues for the Board" heading that this tool can read.` };
      if (!now.board_issue.raised) return { met: `"${now.board_issue.words}" in the ${now.date} report.`, sources: [now.source] };
      const recent = reports.slice(0, 4);
      const n = recent.filter((m) => m.board_issue?.raised).length;
      return {
        person: true,
        question: "Has the Board answered this?",
        because: `Under "Issues for the Board" on ${now.date}: "${now.board_issue.words}"${n > 1 ? ` The PMC raised something in ${n} of its ${recent.length} newest reports.` : ""}`,
        sources: recent.filter((m) => m.board_issue?.raised).map((m) => m.source),
      };
    },
  },
  {
    id: "recurring-issue", area: "Raised by the PMC", needs: ["reports"],
    expects: "No concern comes back from report to report",
    asks: ["What would settle this?"],
    about: "A concern that comes back in report after report may need help from outside the PMC.",
    how: (t) => `Looks for phrases about a few themes, such as too few reviewers or a delayed release, in the four newest reports. The same theme in ${t.recurringReports} or more raises the question. A match means that the words are there, not that there is a problem.`,
    check(e, t) {
      const reports = filed(e);
      if (reports.length < 2) return { unknown: "Fewer than two published reports were found." };
      const again = (e.reports.doc.recurring ?? []).filter((r) => r.reports.length >= t.recurringReports);
      if (!again.length) return { met: `None of the listed phrases came up in ${t.recurringReports} or more of the four newest reports.` };
      return {
        question: "What would settle this?",
        because: again.map((r) => `${r.label}, in ${r.reports.length} of the ${r.of} newest reports. On ${r.reports[0].date}: "${r.reports[0].quote}"`).join(" "),
        sources: [...new Set(again.flatMap((r) => r.reports.map((x) => x.source)))],
      };
    },
  },
  {
    id: "board-action", area: "Past Board action", needs: ["reports"],
    expects: "No Board follow-ups are open",
    asks: ["Were these follow-ups finished?"],
    about: "The Board sometimes asks a Director to follow up with a PMC. Look at what came out of it before you ask the PMC the same thing again.",
    how: (t) => `Reads the outstanding action items in the minutes of the past year, and the follow-ups that the minutes record under this project's reports in the past ${plural(t.actionMonths, "month")}. Any one raises the question, unless its status says that it is done. Many are finished without a word in the minutes.`,
    check(e, t) {
      const { meetings, follow_ups } = e.reports.doc;
      const since = daysAgo(e.today, t.actionMonths);
      const items = (follow_ups ?? []).filter((f) => f.report >= since);
      // The next minutes list what was agreed at a meeting. Until then, the note under the report is all there is.
      const listed = new Set(items.map((f) => f.report));
      const notes = meetings.filter((m) => m.date >= since && m.actions.length && !listed.has(m.date));
      const done = items.filter((f) => /^(?:completed?|done|closed|can be closed|finished|resolved)\b/i.test(f.status));
      const open = items.filter((f) => !done.includes(f));
      const say = (f) => `${f.report}: ${f.owner}: ${f.text.replace(/[.?!]?$/, (end) => end || ".")} ${f.status ? `Status in the ${f.minutes} minutes: ${f.status}` : `No status in the ${f.minutes} minutes.`}`;
      const finished = done.length ? `Finished: ${done.map(say).join(" ")}` : "";
      const sources = [...new Set([...items, ...notes].map((x) => x.source))];
      if (!open.length && !notes.length) return { met: finished || `None in the minutes of the past ${plural(t.actionMonths, "month")}.`, sources };
      return {
        person: true,
        question: "Were these follow-ups finished?",
        because: [...open.map(say), ...notes.flatMap((m) => m.actions.map((a) => `${m.date}: ${a}`)), finished].filter(Boolean).join(" "),
        sources,
      };
    },
  },
  {
    id: "open-decision", area: "Past Board action", needs: ["reports"],
    expects: "No Board decision is waiting",
    asks: ["Should this come back to the Board?"],
    about: "A tabled resolution stays open until someone brings it back.",
    how: () => "Takes the newest decision about the project in the minutes. The question is raised if that decision was tabled, postponed or deferred in the past three years.",
    check(e) {
      const [d] = e.reports.doc.decisions;
      if (!d || !/tabled|postponed|deferred/i.test(d.outcome) || yearsSince(d.date, e.today) > 3) {
        return { met: "The newest decision in the minutes is not a tabled one." };
      }
      return {
        person: true,
        question: "Should this come back to the Board?",
        because: `"${d.decision}" was ${d.outcome} on ${d.date}, and there is no later decision about this project.`,
        sources: [d.source],
      };
    },
  },
  {
    id: "chair-changed", area: "People", needs: ["people"],
    expects: (t) => `The PMC chair changed in the ${pastYears(t.yearsSameChair)}`,
    asks: ["When was the PMC chair last changed, and is it time to talk about a new one?", "Who chairs the PMC now?"],
    about: "Any PMC member can chair, and passing the role on spreads the knowledge and the work. A long-serving chair can be fine, so this is a reason to ask, not a fault.",
    how: (t) => `Reads the appointments and decisions on the project's page of the published Board minutes, including changes approved so recently that their minutes are not published yet. Reappointing the same person is not a change. If the chair never changed, it counts from the day the project was established. ${plural(t.yearsSameChair, "year")} ago or more raises the question. The name is compared with the chair in the public committee roster, and a different name raises "Who chairs the PMC now?" It cannot see changes that are still being discussed.`,
    check(e, t) {
      const c = e.people.doc.chair;
      if (c.answer === "unknown") return { unknown: c.why };
      const sources = [c.source];
      if (c.roster.result === "differ") {
        return {
          person: true, question: "Who chairs the PMC now?",
          because: `The minutes name ${c.name}, appointed on ${c.since}. The public roster of ${c.roster.date} names ${c.roster.names.join(" and ")}. The change may be too new for the minutes.`,
          sources: [...sources, `https://projects.apache.org/committee.html?${e.people.doc.project}`],
        };
      }
      const years = yearsSince(c.since, e.today);
      const facts = c.answer === "never"
        ? `Never. ${c.name} has been chair since the Board established the project on ${c.since}, ${agoInYears(years)}.`
        : `On ${c.since}, ${agoInYears(years)}: ${c.name}${c.previous ? ` took over from ${c.previous.name}` : " was appointed"}.`;
      const says = `${facts}${c.minutes ? "" : " The minutes of that decision are not published yet."}`;
      if (years < t.yearsSameChair) return { met: says, sources };
      return { question: "When was the PMC chair last changed, and is it time to talk about a new one?", because: says, sources };
    },
  },
  {
    id: "pmc-shrank", area: "People", needs: ["people"],
    expects: "The PMC is about as large as a year ago",
    asks: ["Who left the PMC, and can the rest carry the work?"],
    about: "People move on, and that is normal. A PMC that gets smaller may soon be short of votes for a release.",
    how: (t) => `Compares the number of PMC members in the public roster with the number in the project's own report of a year or so ago. ${t.pmcShrankBy} fewer or more raises the question. Someone who left while someone else joined does not show in the numbers. Names appear only if they left after this tool began to compare rosters. Who left before that is recorded in committee-info.txt, which is not public.`,
    check(e, t) {
      const d = e.people.doc;
      const then = d.size.year_ago;
      if (!d.size.pmc) return { unknown: "The public roster was not read." };
      if (!then) return { unknown: "No report from about a year ago gives the size of the PMC." };
      const says = `The PMC has ${d.size.pmc} members in the public roster of ${d.covers.roster}. The report of ${then.date} said ${then.pmc}.`;
      const sources = [d.size.source, then.source];
      if (then.pmc - d.size.pmc < t.pmcShrankBy) return { met: says, sources };
      const left = (d.departures.found ?? []).filter((x) => x.kind === "pmc-left").map((x) => x.name);
      return { question: "Who left the PMC, and can the rest carry the work?", because: `${says}${left.length ? ` Left since ${d.departures.watching_since}: ${left.join(", ")}.` : ""}`, sources };
    },
  },
  {
    id: "no-new-pmc", area: "People", needs: ["roster"],
    answeredBy: { dormant: true, themes: ["few-people"] },
    expects: (t) => `Someone joined the PMC in the ${pastYears(t.yearsWithoutPmc)}`,
    asks: ["Who could join the PMC, and what is holding that back?"],
    about: "PMC members move on over time, so a PMC that adds nobody slowly loses the people who can vote on releases.",
    how: (t) => `Takes the newest join date in the public PMC roster. ${plural(t.yearsWithoutPmc, "year")} ago or more raises the question.`,
    check(e, t) {
      const last = e.roster.last;
      if (!last?.date) return { unknown: "The roster has no dates." };
      const when = `The newest PMC member joined on ${last.date}`;
      if (yearsSince(last.date, e.today) < t.yearsWithoutPmc) return { met: `${when}.`, sources: [e.roster.source] };
      return {
        question: "Who could join the PMC, and what is holding that back?",
        because: `${when}, ${whole(yearsSince(last.date, e.today))} years ago. The PMC lists ${plural(e.roster.size, "member")}.`,
        sources: [e.roster.source],
      };
    },
  },
  {
    id: "stated-addition", area: "People", needs: ["reports", "roster"],
    expects: "The report's newest PMC member agrees with the roster",
    asks: ["Did the report miss a new PMC member?"],
    about: "The Reporter tool fills in these lines. If they are out of date, an old draft may have been sent, and other parts may be old too.",
    how: () => `Compares the last PMC addition in the newest report with the join dates in the public roster. Someone who joined more than ${REPORT_WRITTEN_DAYS} days after the date in the report, and more than ${REPORT_WRITTEN_DAYS} days before the meeting, raises the question. Dates from the day the PMC was set up do not count, and neither does anyone the report names. If the report does not use the usual wording, the answer is unknown.`,
    check(e) {
      const [now] = filed(e);
      if (!now) return NO_REPORT;
      const said = now.last_pmc_addition;
      if (!said || Number.isNaN(time(said.date))) return { unknown: "The newest report does not give a date in the usual wording." };
      const joined = (e.roster.recent ?? []).filter((p) => p.date);
      if (!joined.length) return { unknown: "The roster has no dates." };
      const plain = (s) => (s ?? "").normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/\s+/g, " ");
      const named = plain(`${now.text} ${said.name}`); // the PMC may welcome them in its own words
      const missed = joined.filter((p) => !named.includes(plain(p.name)) && p.date !== joined.at(-1).date && days(said.date, p.date) > REPORT_WRITTEN_DAYS && days(p.date, now.date) > REPORT_WRITTEN_DAYS);
      const says = said.name === "Name not given" // from report-history
        ? `The ${now.date} report gives ${said.date} as the date of the last PMC addition, without a name.`
        : `The ${now.date} report gives ${said.name}, ${said.date}, as the last PMC addition.`;
      const sources = [now.source, e.roster.source];
      if (!missed.length) return { met: says, sources };
      return { question: "Did the report miss a new PMC member?", because: `${says} In the roster, ${missed.map((p) => `${p.name} joined on ${p.date}`).join(" and ")}.`, sources };
    },
  },
  {
    id: "no-new-committer", area: "People", needs: ["reports"],
    answeredBy: { dormant: true, themes: ["few-people"] },
    expects: (t) => `Someone became a committer in the ${pastYears(t.yearsWithoutCommitter)}`,
    asks: ["Are new contributors arriving, and is anyone mentoring them?"],
    about: "New committers are a sign that people can find their way into a project.",
    how: (t) => `Reads the date of the last new committer in the newest report, because there is no public list of those dates. ${plural(t.yearsWithoutCommitter, "year")} ago or more raises the question. If the report does not use the usual wording, or the date cannot be right, the answer is unknown.`,
    check(e, t) {
      const [now] = filed(e);
      const last = now?.last_committer_addition;
      if (!last) return { unknown: "The newest report does not give a date in the usual wording, or the date cannot be right." };
      const says = `The ${now.date} report gives ${last.date} as the date the last committer was added.`;
      if (yearsSince(last.date, e.today) < t.yearsWithoutCommitter) return { met: says, sources: [now.source] };
      return { question: "Are new contributors arriving, and is anyone mentoring them?", because: says, sources: [now.source] };
    },
  },
  {
    id: "few-pmc-seen", area: "People", needs: ["activity"],
    answeredBy: { themes: ["few-people"] },
    expects: "At least three PMC members were seen on public lists lately",
    asks: ["Are at least three PMC members still following the project?"],
    about: "The Board asks every project to have at least three active PMC members, because a release needs three votes in favor.",
    how: (t) => `Matches the PMC roster with the names of people who wrote to the public discussion lists, or who appear in Jira and GitHub notices, in the past six full months and this one. Fewer than ${t.activePmc} raises the question. People who only read, use private lists or write under another name are not seen.`,
    check(e, t) {
      const seen = e.activity.doc.pmc_seen;
      if (!seen) return { unknown: "There is no roster to compare names with." };
      const wrote = seen.wrote.length, tools = seen.tools_only.length;
      const facts = `${wrote} of ${plural(seen.roster, "PMC member")} wrote to a public discussion list from ${seen.from} to ${seen.to}`
        + `${tools ? `, and ${tools} more ${tools === 1 ? "appears" : "appear"} only in Jira or GitHub notices` : ""}.`;
      const sources = [e.activity.doc.source, REPORTING_GUIDE];
      if (wrote + tools >= t.activePmc) return { met: facts, sources };
      return {
        person: true,
        question: "Are at least three PMC members still following the project?",
        because: `${facts} Others may read quietly, use private lists, or write under a name that does not match the roster.`,
        sources,
      };
    },
  },
  {
    id: "stated-release", area: "Releases", needs: ["reports", "releases"],
    expects: "The report and the release catalog name the same newest release",
    asks: ["Is the release section of the report up to date?", "Was this release published through the ASF release process?"],
    about: "The report and the release catalog should tell the same story. A difference can be an old paragraph, or a release that skipped the ASF process.",
    how: (t) => `Compares the newest dated release in the newest report with the catalog as it stood two weeks before the meeting. The first question is raised if the catalog had one more than ${t.releaseGapDays} days newer that the report does not mention. The second is raised if the catalog has neither that version nor any release within ${t.releaseSlackDays} days of its date.`,
    check(e, t) {
      const [now] = filed(e);
      if (!now) return NO_REPORT;
      const { kind, stated, catalog } = compareRelease(now, e.releases, t);
      if (kind === "none") {
        return { unknown: stated ? "The release catalog lists no releases for this project."
          : `The ${now.date} report does not give a release and its date in wording this tool can read.` };
      }
      const says = `The newest dated release in the ${now.date} report is ${stated.name}, ${stated.date}.`;
      const sources = [now.source, e.releases.source];
      if (kind === "agree") return { met: `${says} The catalog agrees.`, sources };
      if (kind === "named") return { met: `${says} It also names the newest one in the catalog then: ${catalog.name}, ${catalog.date}.`, sources };
      if (kind === "near") return { met: `${says} The catalog does not have that number. Nearest in time is ${catalog.name}, ${catalog.date}.`, sources };
      return kind === "older" ? {
        question: "Is the release section of the report up to date?",
        because: `${says} The catalog had a newer one by then: ${catalog.name}, ${catalog.date}.`, sources,
      } : {
        question: "Was this release published through the ASF release process?",
        because: `${says} The catalog has no release with that number or near that date. The catalog can lag, and it lists only what reached the ASF download servers.`, sources,
      };
    },
  },
  {
    id: "repeated-promise", area: "Releases", needs: ["reports", "releases"],
    expects: "No release is planned in report after report",
    asks: ["What is holding this release up?"],
    about: "A release that is always coming next may need help, such as a release manager or more reviewers.",
    how: (t) => `Looks in the six newest reports for sentences that plan a release and name its version. The same version in ${t.promisedReports} or more, the newest included, raises the question, unless the release catalog has it. A plan without a version number is missed.`,
    check(e, t) {
      if (!filed(e).length) return NO_REPORT;
      const { promised } = e.reports.doc;
      if (!promised) return { unknown: "Reports were collected before planned releases were looked for. Run report-history with --rebuild." };
      const short = (v) => v?.replace(/(?:\.0)+$/, "");
      const out = new Set(e.releases.all.map((r) => short(version(r.name))));
      const late = promised.filter((p) => p.reports.length >= t.promisedReports && !out.has(short(p.version)));
      if (!late.length) return { met: `No unreleased version is planned in ${t.promisedReports} or more of the six newest reports.` };
      return {
        question: "What is holding this release up?",
        because: late.map((p) => `${p.version} is planned in ${p.reports.length} of the ${p.of} newest reports, and is not in the release catalog. First of these, ${p.reports.at(-1).date}: "${p.reports.at(-1).quote}" Newest, ${p.reports[0].date}: "${p.reports[0].quote}"`).join(" "),
        sources: [...new Set(late.flatMap((p) => p.reports.map((r) => r.source)))],
      };
    },
  },
  {
    id: "no-release", area: "Releases", needs: ["releases"],
    answeredBy: { dormant: true, themes: ["release-held-up"] },
    expects: (t) => `There was a release in the ${pastYears(t.yearsWithoutRelease)}`,
    asks: ["Can the project still make a release, for example for a security fix?"],
    about: "Even a finished project must be able to ship a security fix, and that takes people who know how to make a release.",
    how: (t) => `Takes the newest entry in the release catalog, as copied by comdev-metrics. ${plural(t.yearsWithoutRelease, "year")} ago or more, or no entry at all, raises the question. Committees that make no releases, such as the Incubator, are left out.`,
    check(e, t) {
      const last = e.releases.last;
      const latest = last && `The latest release in the catalog is ${last.name}, ${last.date}.`;
      if (last && yearsSince(last.date, e.today) < t.yearsWithoutRelease) return { met: latest, sources: [e.releases.source] };
      return {
        question: "Can the project still make a release, for example for a security fix?",
        because: latest ?? "The release catalog lists no releases for this project.",
        sources: [e.releases.source],
      };
    },
  },
  {
    id: "few-votes", area: "Releases", needs: ["releaseChecks"],
    expects: "Three PMC members voted for each release",
    asks: ["Which three PMC members voted for this release?"],
    about: "A release needs at least three votes in favour from PMC members. Fewer can mean that nobody noticed the rule, or that the PMC has too few active people.",
    how: () => "Reads the public thread of every vote of the past 12 months that passed or led to a release, and counts the people who voted +1 and were on the PMC when it ended. It also counts PMC members that the result names. If a release has three only with votes after the end, or with the member who called the vote and did not write +1, it says so but does not ask. If a release has three votes only with people who called their vote binding, or whose names are close to one on the PMC, the answer is unknown. So it is if a mail could not be read. People are matched by Apache ID or by name. So it misses someone who writes from another address under another name, who has left the PMC since, or who voted on a private list. Open the thread before asking.",
    check(e) {
      const { votes } = e.releaseChecks.doc;
      if (votes.status === "missing") return { unknown: `Release votes are not available: ${votes.detail}.` };
      const counted = votes.list.filter((v) => v.plus_ones);
      if (!counted.length) return { unknown: `No votes could be counted for a release since ${votes.from}.` };
      const short = counted.filter((v) => v.plus_ones.members.length < 3);
      const found = ({ members, late, caller }) => members.length + late.length + (caller ? 1 : 0);
      const under = short.filter((v) => found(v.plus_ones) < 3);
      // Someone who calls their vote binding, or has a similar name, may be on the PMC under another name.
      const claims = (v) => v.plus_ones.others.filter((o) => (o.says_binding || o.maybe) && !o.joined);
      const few = under.filter((v) => found(v.plus_ones) + claims(v).length < 3);
      if (!few.length && under.length) return { unknown: `Some votes came from people who may be on the PMC under another name, because they called their vote binding or have a similar name: ${under.slice(0, 5).map((v) => `${claims(v).map((o) => o.name).join(" and ")} on "${v.subject}"`).join(", ")}.` };
      if (!few.length) return { met: `${plural(counted.length, "release vote")} since ${votes.from}, each with votes from at least three PMC members.`
        + (short.length ? ` Some have three only with votes after the end, or with the person who called the vote and did not write +1: ${short.slice(0, 5).map((v) => `"${v.subject}"`).join(", ")}${short.length > 5 ? ` and ${short.length - 5} more` : ""}.` : ""), sources: short.slice(0, 5).map((v) => v.source) };
      const other = (o) => (o.joined ? `${o.name} (joined the PMC on ${o.joined})` : o.name);
      return {
        person: true,
        question: "Which three PMC members voted for this release?",
        because: few.slice(0, 5).map((v) => {
          const { members, late, caller, others } = v.plus_ones;
          return `"${v.subject}", started ${v.started}: ${members.length ? `votes found from ${plural(members.length, "PMC member")}, ${members.join(" and ")}` : "no vote found from a PMC member"}.`
            + (late.length ? ` After it ended: ${late.join(" and ")}.` : "")
            + (caller ? ` ${caller} called the vote and did not write +1.` : "")
            + (others.length ? ` Also +1, but not matched to the PMC as it is today: ${others.map(other).join(", ")}. They may have left since, or use another name.` : "")
            + (v.hours !== null && v.hours < 72 ? ` It closed after ${plural(v.hours, "hour")}.` : "");
        }).join(" ") + (few.length > 5 ? ` And ${few.length - 5} more.` : ""),
        sources: few.slice(0, 5).map((v) => v.source),
      };
    },
  },
  {
    id: "unfinished-votes", area: "Releases", needs: ["releaseChecks"],
    expects: "Release votes end with a result, or a newer candidate follows",
    asks: ["What happened after voting began?"],
    about: "A release vote that stops halfway can explain a gap between releases. There may be too few people to vote, or a problem that nobody has time to fix.",
    how: (t) => `Follows every release vote of the past 12 months on the public lists, by subject line, thread, and what the person who started it wrote. It asks about votes that have no result after 14 days, and about votes that were cancelled or failed and started more than ${t.cancelledVoteDays} days ago. It leaves out a vote if a later vote on the same component, or its release, followed. Before it says that there is no result, it reads the last few mails of the thread in full. It can still miss a result in unusual words, so open the thread before asking. It does not count the votes.`,
    check(e, t) {
      const { votes } = e.releaseChecks.doc;
      if (votes.status === "missing") return { unknown: `Release votes are not available: ${votes.detail}.` };
      if (!votes.list.length) return { unknown: `No release vote was found on the public lists since ${votes.from}.` };
      const stuck = votes.list.filter((v) => !v.followed && (v.state === "no-result"
        || (v.state === "cancelled" && days(v.started, e.today) > t.cancelledVoteDays)));
      if (!stuck.length) return { met: `${plural(votes.list.length, "release vote")} started since ${votes.from}, and none was left unfinished with nothing after it.` };
      return {
        person: true,
        question: "What happened after voting began?",
        because: stuck.slice(0, 5).map((v) => `"${v.subject}", started ${v.started}: ${v.state === "cancelled" ? "cancelled or failed, and no later vote was found" : "no result was found"}.`).join(" ")
          + (stuck.length > 5 ? ` And ${stuck.length - 5} more.` : ""),
        sources: stuck.slice(0, 5).map((v) => v.source),
      };
    },
  },
  {
    id: "release-files", area: "Releases", housekeeping: true, needs: ["releaseChecks"],
    expects: "Every current release file has a signature and a checksum",
    asks: ["Can the missing files be added, or the old release be archived?"],
    about: "Signatures and checksums let users check that a download is the one the PMC approved. ASF policy requires both for every package.",
    how: (t) => `Reads the release catalog, through the API of Apache Trusted Releases, for each current release: one that is not archived. It looks for a signature (.asc) and a checksum next to each package. A release from ${t.newChecksumsSince} or later that has only an MD5 or SHA-1 checksum also raises the question. It does not download the files or verify the signatures, and it does not check the KEYS file. The catalog can miss a file with an unusual name, so look at the release before asking.`,
    check(e, t) {
      const { files } = e.releaseChecks.doc;
      if (files.status === "missing") return { unknown: `Release files are not available: ${files.detail}.` };
      const total = (l) => l.reduce((a, r) => a + r.count, 0);
      const old = files.old_checksum.filter((f) => f.released >= t.newChecksumsSince);
      const found = [[files.no_signature, "no signature"], [files.no_checksum, "no checksum"], [old, "only an MD5 or SHA-1 checksum"]].filter(([l]) => l.length);
      const of = `${plural(files.packages, "package")} in ${plural(files.releases, "current release")}`;
      if (!found.length) {
        if (files.unread) return { unknown: `${plural(files.unread, "release")} could not be read. Nothing is missing in the others.` };
        const older = total(files.old_checksum);
        return { met: `The catalog has a signature and a checksum for all ${of}.${older ? ` ${older} older ${older === 1 ? "one has" : "ones have"} only MD5 or SHA-1.` : ""}`, sources: [files.source] };
      }
      const looked = found.flatMap(([l]) => l.map((f) => f.checked ?? files.checked)).sort()[0];
      return {
        person: true,
        question: "Can the missing files be added, or the old release be archived?",
        because: `Of ${of}, the catalog shows ${found.map(([l, what]) => `${what} for ${total(l)} (such as ${l[0].files[0]})`).join(", and ")}.${looked < files.checked ? ` Some were last looked at on ${looked}, so check the catalog before asking.` : ""}`,
        sources: [...new Set(found.flatMap(([l]) => l.map((f) => f.source)))].slice(0, 5),
      };
    },
  },
  {
    id: "unvoted-versions", area: "Releases", needs: ["channels", "releases", "releaseChecks"],
    expects: "Every published version had a vote",
    asks: ["Was there a vote on these versions?"],
    about: "A release needs a vote by the PMC. A version put on GitHub, PyPI, npm or crates.io reaches users as a release, whatever the project calls it.",
    how: () => `Looks for versions published in the past year on GitHub, PyPI, npm and crates.io that are not in the release catalog, and had no vote on the public lists, or only one that was cancelled. Versions marked as candidates, betas or test builds are left out, and so are the first ${VOTE_BEFORE_DAYS} days, because their votes may be older than the mail that was read. Numbers alone are compared: if another component has the same version, it is missed.`,
    check(e) {
      const { votes } = e.releaseChecks.doc;
      if (!votes?.list || votes.status === "missing") return { unknown: "Votes could not be read." };
      const short = (v) => v?.toLowerCase().replace(/(?:\.0)+$/, "");
      const released = new Set(e.releases.all.map((r) => short(version(r.name))));
      const voteOn = (v) => votes.list.filter((x) => x.versions.map(short).includes(short(v)));
      const seen = e.channels.doc.packages.flatMap((p) => p.versions
        .filter((v) => days(votes.from, v.date) > VOTE_BEFORE_DAYS).map((v) => ({ ...v, name: p.name, channel: p.channel, source: p.source })));
      if (!seen.length) return { unknown: "No versions from the past year were found on GitHub, PyPI, npm or crates.io." };
      const missing = seen.filter((v) => !released.has(short(v.version)));
      // A vote without a clear end is for the check of unfinished votes.
      const odd = missing.filter((v) => voteOn(v.version).every((x) => x.state === "cancelled"));
      if (!odd.length) return { met: `All ${plural(seen.length, "version")} found on these sites are in the release catalog or had a vote.` };
      const what = (v) => `${v.name} ${v.version} on ${v.channel}, ${v.date}${voteOn(v.version).length ? " (its vote was cancelled)" : ""}`;
      return {
        question: "Was there a vote on these versions?",
        because: `Not in the release catalog, and no vote found that could have approved them: ${odd.slice(0, 5).map(what).join("; ")}${odd.length > 5 ? `; and ${odd.length - 5} more` : ""}.`,
        sources: [...new Set(odd.flatMap((v) => [v.source, ...voteOn(v.version).map((x) => x.source)]))],
      };
    },
  },
  {
    id: "missing-download", area: "Releases", needs: ["releaseChecks"],
    expects: "The newest versions that passed a vote are in the ASF download area",
    asks: ["Where can users download these versions from the ASF?"],
    about: "ASF policy says that projects must upload all official releases to downloads.apache.org. GitHub, Maven Central, PyPI or Docker Hub can have copies, but they do not replace it.",
    how: () => `Takes the release votes of the past 12 months that ended with a result more than 14 days ago, if no later vote on the same component followed. If the release catalog does not have the version, it looks for a file with that version in the list of files that downloads.apache.org publishes. It does not look whether the version was published anywhere else, or was given up after the vote. Numbers are compared, not names, so it is missed if another component has a recent file with the same version.`,
    check(e) {
      const { votes } = e.releaseChecks.doc;
      if (!votes?.list || votes.status === "missing") return { unknown: "Votes could not be read." };
      const passed = votes.list.filter((v) => v.state === "result" && (v.published || "download" in v));
      const missing = passed.filter((v) => !v.published && !v.download);
      if (!missing.length && votes.no_downloads !== null) return { unknown: `The download area could not be checked: ${votes.no_downloads ?? "the votes were collected before this check existed"}.` };
      if (!passed.length) return { unknown: `No release vote that ended with a result more than 14 days ago was found since ${votes.from}.` };
      if (!missing.length) return { met: `No version that passed a vote since ${votes.from} is missing, unless a newer vote on the same component followed.` };
      return {
        person: true,
        question: "Where can users download these versions from the ASF?",
        because: `Passed a vote, but not found in the release catalog or the download area: ${missing.slice(0, 5).map((v) => `"${v.subject}", ended ${v.ended ?? v.started}`).join("; ")}${missing.length > 5 ? `; and ${missing.length - 5} more` : ""}.`,
        sources: missing.slice(0, 5).map((v) => v.end_source ?? v.source),
      };
    },
  },
  {
    id: "release-gap", area: "Releases", needs: ["releaseChecks"],
    answeredBy: { dormant: true, themes: ["release-held-up"] },
    expects: "The time since the last release is not unusual for this project",
    asks: ["Is another release planned, or is the project finished for now?"],
    about: "Some projects release every month and others every few years, and both can be fine. A gap says something only when it is long for that project.",
    how: (t) => `Takes the release dates of the past five years from the release catalog, through the API of Apache Trusted Releases, for all components together, and counts releases within a week of each other as one. The usual gap is the median. The question is raised when the time since the last release is more than ${t.gapTimes} times the usual gap, and at least ${t.gapMinDays} days. With fewer than five releases there is no usual gap. If the gap became long only after the dates were collected, the answer is unknown. After ${plural(t.yearsWithoutRelease, "year")} without a release, the question about being able to release takes over. Votes are never counted as releases.`,
    check(e, t) {
      const { cadence: c } = e.releaseChecks.doc;
      if (c.status === "missing") return { unknown: `Release dates are not available: ${c.detail}.` };
      if (c.last && yearsSince(c.last, e.today) >= t.yearsWithoutRelease) return null;
      if (!c.last || c.usual_gap_days === null) return { unknown: "There were too few releases in the past five years to say what is usual." };
      const since = days(c.last, e.today);
      const because = `The last release was ${plural(since, "day")} ago, on ${c.last}. The usual gap is ${plural(c.usual_gap_days, "day")}, over ${c.releases} releases in five years, and the longest was ${plural(c.longest_gap_days, "day")}.`;
      const long = (n) => n >= t.gapMinDays && n > t.gapTimes * c.usual_gap_days;
      if (!long(since)) return { met: because, sources: [c.source] };
      // A release may have come out since the dates were collected.
      if (c.checked && !long(days(c.last, c.checked))) return { unknown: `The release dates are from ${c.checked}, too old to judge the time since then. Run release-checks again.` };
      return { question: "Is another release planned, or is the project finished for now?", because, sources: [c.source] };
    },
  },
  {
    id: "quiet-dev-list", area: "Mailing lists", needs: [["activity", "lists"]],
    answeredBy: { dormant: true },
    expects: "People are talking on the development list",
    asks: ["Where does the project make its decisions now?"],
    about: "Decisions belong on the development list, where everyone can follow them. If it is quiet, they may be made somewhere else, or not at all.",
    how: (t) => `Counts messages written by people on the public discussion lists in the last three full months. ${t.quietDevMessages} or fewer raise the question. If the mail was collected before those months were over, the answer is unknown. If list mail was not collected for the project, it uses the metrics for dev@ instead, or for the other discussion lists if there is no dev@. Those count automated mail too.`,
    check(e, t) {
      const months = fullMonths(e.today);
      const period = `from ${months[0]} to ${months.at(-1)}`;
      const question = "Where does the project make its decisions now?";
      if (usable(e.activity)) {
        const { by_month: by, last_person: last, source, checked } = e.activity.doc;
        if (!holds(checked, months)) return { unknown: `List mail was collected on ${checked}, before ${months.at(-1)} was over. Run list-activity again.` };
        const sum = (k) => months.reduce((a, m) => a + (by[m]?.[k] ?? 0), 0);
        const people = sum("people"), automated = sum("automated");
        const because = `The public discussion lists had ${plural(people, "message")} written by people ${period}, and ${automated} sent by tools. `
          + (last ? `The last one by a person was on ${last.date}.` : "No person has written in the past 12 months.");
        const sources = [last?.source ?? source];
        return people > t.quietDevMessages ? { met: because, sources } : { question, because, sources };
      }
      // Some committees talk elsewhere, such as the Incubator on general@.
      const dev = list(e, "dev").length ? list(e, "dev")
        : e.lists.lists.filter((l) => !AUTOMATED_LISTS.test(l.list_name));
      const names = dev.map((l) => `${l.list_name}@`).join(", ");
      const n = dev.reduce((a, l) => a + sumMonths(l.active_months, months), 0);
      const because = dev.length
        ? `${names} had ${plural(n, "message")} ${period}, counting automated mail.`
        : "The metrics show no discussion list with mail in the past 12 months.";
      return dev.length && n > t.quietDevMessages
        ? { met: because, sources: [e.lists.source] } : { question, because, sources: [e.lists.source] };
    },
  },
  {
    id: "mail-drop", area: "Mailing lists", needs: ["activity"],
    expects: "List mail has not dropped far below its usual level",
    asks: ["What is behind the drop in list mail?"],
    about: "A list can lose most of its mail and still not look quiet. The discussion may have moved somewhere else, or people may have left.",
    how: (t) => `Compares the messages written by people on the public discussion lists in the last three full months with the average for three months over the nine months before. A drop of ${Math.round(t.mailDrop * 100)}% or more raises the question. If the usual level is below ${t.mailDropMessages} messages, the answer is unknown. With ${t.quietDevMessages} messages or fewer, the question about a quiet list takes over. It does not use the metrics when list mail was not collected, because those count automated mail too, and a tool that moved to another list looks like a drop.`,
    check(e, t) {
      const months = fullMonths(e.today), before = fullMonths(e.today, 9, 3);
      const { by_month: by, source, checked } = e.activity.doc;
      if (!holds(checked, months)) return { unknown: `List mail was collected on ${checked}, before ${months.at(-1)} was over. Run list-activity again.` };
      const sum = (span) => span.reduce((a, m) => a + (by[m]?.people ?? 0), 0);
      const now = sum(months), usual = sum(before) / 3, sources = [source];
      if (now <= t.quietDevMessages) return null;
      const because = `The public discussion lists had ${plural(now, "message")} written by people from ${months[0]} to ${months.at(-1)}. `
        + `The average for three months was ${Math.round(usual)} from ${before[0]} to ${before.at(-1)}.`;
      if (usual < t.mailDropMessages) return { unknown: `${because} That is too few to judge a drop.` };
      if (now > usual * (1 - t.mailDrop)) return { met: because, sources };
      return { question: "What is behind the drop in list mail?", because, sources };
    },
  },
  {
    id: "future-threads", area: "Mailing lists", needs: ["activity"],
    expects: "No thread asks about the Attic, a roll call or the state of the project",
    asks: ["What came out of this?"],
    about: "A thread about the Attic or a roll call shows that the project is already discussing its future.",
    how: () => "Looks at the subject lines of list threads from the past 12 months for words about the Attic, a roll call or the state of the project. Any match raises the question. The messages themselves are not read.",
    check(e) {
      const { threads } = e.activity.doc;
      if (!threads.length) return { met: "None found by subject line in the past 12 months." };
      return {
        person: true,
        question: "What came out of this?",
        because: threads.slice(0, 5).map((x) => `${x.label}: "${x.subject}", last message ${x.last}, ${plural(x.messages, "message")} by ${plural(x.people, "person", "people")}.`).join(" "),
        sources: threads.slice(0, 5).map((x) => x.source),
      };
    },
  },
  {
    id: "unanswered-users", area: "Mailing lists", needs: ["activity"],
    expects: "Most user list threads get a reply",
    asks: ["Are users getting answers, here or somewhere else?"],
    about: "Users who get no answer tend to leave, and answering them is a common way for new people to get involved.",
    how: (t) => `Counts the user list threads started by people in the last three full months that nobody else has answered. It leaves out announcements, votes and security advisories, which need no answer. It does not use the metrics when list mail was not collected, because those count them all. ${Math.round(t.unansweredShare * 100)}% or more raises the question. With fewer than ${t.unansweredThreads} threads, the answer is unknown.`,
    check(e, t) {
      const months = fullMonths(e.today);
      const { user_threads: by, checked, source } = e.activity.doc;
      if (!by) return { unknown: "List mail was collected before user threads were counted. Run list-activity again." };
      if (!holds(checked, months)) return { unknown: `List mail was collected on ${checked}, before ${months.at(-1)} was over. Run list-activity again.` };
      const total = { threads: 0, unanswered: 0 };
      for (const m of months) {
        total.threads += by[m]?.threads ?? 0;
        total.unanswered += by[m]?.unanswered ?? 0;
      }
      if (total.threads < t.unansweredThreads) return { unknown: `Only ${plural(total.threads, "user list thread")} in three months, too few to judge.` };
      const because = `${total.unanswered} of ${total.threads} user list threads started from ${months[0]} to ${months.at(-1)} had no reply from anyone else by ${checked}. Announcements, votes and security advisories are left out.`;
      if (total.unanswered / total.threads < t.unansweredShare) return { met: because, sources: [source] };
      return { question: "Are users getting answers, here or somewhere else?", because, sources: [source] };
    },
  },
  {
    id: "few-hands", area: "Code", needs: ["code"],
    answeredBy: { dormant: true, themes: ["few-people"] },
    expects: "More than one person makes most of the commits",
    asks: ["What happens if that person steps away?"],
    about: "A project that depends on one person can stop suddenly.",
    how: (t) => `Works out how few people it takes to reach half of the commits in the past 12 months, without bots. If one person is enough, the question is raised. With fewer than ${t.concentrationCommits} commits, the answer is unknown.`,
    check(e, t) {
      const c = e.code;
      if (!c.absenceFactor || c.commits < t.concentrationCommits) return { unknown: `${plural(c.commits, "commit")} by people in 12 months, too few to judge.` };
      if (c.absenceFactor > 1) return { met: `It takes ${c.absenceFactor} people to reach half of the commits in the past 12 months.`, sources: [c.source] };
      return {
        question: "What happens if that person steps away?",
        because: `One person made at least half of the commits by people in the past 12 months. ${plural(c.committers, "person", "people")} committed in all.`,
        sources: [e.code.source],
      };
    },
  },
  {
    id: "few-mergers", area: "Code", needs: ["reviews"],
    expects: "More than one person merges most changes",
    asks: ["Who else merges changes, and do the people who merge work for different employers?"],
    about: "The people who merge decide what goes into the project. If one person does most of it, or all of them work for one company, the project depends on that person or company.",
    how: (t) => `Works out how few people it takes to make more than half of the merges on GitHub in the last three full months when the data was collected. It leaves out pull requests written or merged by bots. If one person is enough, the question is raised. With fewer than ${t.reviewedPulls} such merges, the answer is unknown. Public data does not say who employs anyone, so that part is always for the PMC to answer.`,
    check(e, t) {
      const { merges: m, covers, source } = e.reviews.doc;
      if (!m) return { unknown: NO_MERGES };
      if (m.by_people < t.reviewedPulls) return { unknown: `${plural(m.by_people, "pull request")} by people merged from ${covers.from} to ${covers.to}, too few to judge.` };
      const because = `${plural(m.mergers, "person", "people")} merged ${plural(m.by_people, "pull request")} from ${covers.from} to ${covers.to}. `;
      if (m.mergers_for_half > 1) return { met: `${because}It takes ${m.mergers_for_half} people to make more than half of them.`, sources: [source] };
      return { question: "Who else merges changes, and do the people who merge work for different employers?", because: `${because}One person made more than half of the merges.`, sources: [source] };
    },
  },
  {
    id: "unreviewed-merges", area: "Code", needs: ["reviews"],
    expects: "Someone other than the author looks at most changes",
    asks: ["Does someone else look at these changes, before or after they are merged?"],
    about: "Projects may commit first and review later, but someone other than the author should look at some point.",
    how: (t) => `Counts the pull requests that their own author merged on GitHub, with no review there by anyone else, in the last three full months when the data was collected. ${Math.round(t.unreviewedShare * 100)}% or more of those written and merged by people raises the question. With fewer than ${t.reviewedPulls}, the answer is unknown. Plain comments, and reviews by mail or in Jira, are not seen.`,
    check(e, t) {
      const { merges: m, covers, source } = e.reviews.doc;
      if (!m) return { unknown: NO_MERGES };
      if (m.by_people < t.reviewedPulls) return { unknown: `${plural(m.by_people, "pull request")} by people merged from ${covers.from} to ${covers.to}, too few to judge.` };
      const because = `Of ${plural(m.by_people, "pull request")} by people merged from ${covers.from} to ${covers.to}, ${m.own_unreviewed} were merged by their own author without a review on GitHub by anyone else.`;
      if (m.own_unreviewed / m.by_people < t.unreviewedShare) return { met: because, sources: [source] };
      return { question: "Does someone else look at these changes, before or after they are merged?", because, sources: [source] };
    },
  },
  {
    id: "few-reviewers", area: "Code", needs: ["reviews"],
    answeredBy: { dormant: true, themes: ["few-people"] },
    expects: "More than one person reviews code",
    asks: ["Who else could review changes?"],
    about: "Review by a second person keeps quality up and spreads knowledge of the code.",
    how: (t) => `Counts the people who reviewed someone else's pull request on GitHub, among those merged in the last three full months when the data was collected. One or none raises the question. With fewer than ${t.reviewedPulls} merged pull requests written by people, the answer is unknown.`,
    check(e, t) {
      const r = e.reviews.doc;
      const pulls = r.by_people ?? r.merged; // older files do not tell people and bots apart
      if (pulls < t.reviewedPulls) return { unknown: `${plural(pulls, "pull request")} ${r.by_people === undefined ? "" : "by people "}merged from ${r.covers.from} to ${r.covers.to}, too few to judge.` };
      const because = `${plural(r.reviewers, "person", "people")} reviewed someone else's pull request from ${r.covers.from} to ${r.covers.to}. ${r.by_people_reviewed ?? r.reviewed} of ${r.by_people ?? r.read} merged pull requests${r.by_people === undefined ? "" : " by people"} had such a review.`;
      if (r.reviewers > 1) return { met: because, sources: [r.source] };
      return { question: "Who else could review changes?", because, sources: [r.source] };
    },
  },
  {
    id: "website-links", area: "Website", housekeeping: true, needs: ["website"],
    expects: "The homepage has the links that ASF policy requires",
    asks: ["Could the PMC add the missing links to its website?", "Should these links go to the pages that ASF policy names?"],
    about: "Every project website must link to a few ASF pages, so that visitors can find the license, report a security problem and see that the project is part of the ASF. Brand Management looks after this policy, at trademarks@, so it seldom needs time at a Board meeting.",
    how: () => "Reads Whimsy's daily scan of project homepages for six required links: the ASF homepage, License, Sponsorship or Donate, Sponsors or Thanks, Security, and Privacy. If the scan lacks one, this tool reads the homepage itself and looks for the address. A link is missing only if both find nothing, and that raises the first question. A link with the right name but another address raises the second. Only the homepage is read. If the homepage cannot be read, the answer is unknown. Whether a project's own security page explains how to report a problem is not checked.",
    check(e) {
      const { links, site, source, policy } = e.website.doc;
      const required = links.filter((x) => x.required);
      const which = (state) => required.filter((x) => x.state === state);
      const missing = which("not_found"), other = which("other"), unread = which("unknown");
      const sources = [site, source, policy];
      const facts = [
        missing.length ? `No link found on the homepage for: ${missing.map((x) => x.label).join(", ")}.` : null,
        other.length ? `These go to an address that the policy does not name: ${other.map((x) => `${x.label} (${x.href})`).join(", ")}.` : null,
        unread.length ? `Could not be checked: ${unread.map((x) => x.label).join(", ")}.` : null,
      ].filter(Boolean).join(" ");
      if (missing.length) return { question: "Could the PMC add the missing links to its website?", because: facts, sources };
      if (other.length) return { question: "Should these links go to the pages that ASF policy names?", because: facts, sources };
      if (unread.length) return { unknown: facts };
      return { met: `All ${required.length} required links are on the homepage.`, sources };
    },
  },
];

/** The names of the evidence a rule cannot do without and does not have. */
function lacking(rule, evidence) {
  return rule.needs.filter((k) => ![k].flat().some((x) => usable(evidence[x]))).map((k) => [k].flat()[0]);
}

/** What a rule looks for: a sentence, or a function of the limits when it names one. */
export const textOf = (expects, thresholds) => (typeof expects === "function" ? expects(thresholds) : expects);

/**
 * What the newest report says about a rule's subject: {words, enough}, or null. Only a project that calls itself
 * dormant is not asked. Phrases are matched loosely, so a quote goes with the question and never replaces it.
 * Nothing counts if a report was missed since: the PMC may be gone.
 */
function alreadySaid(rule, evidence) {
  const now = rule.answeredBy && usable(evidence.reports) ? evidence.reports.doc.meetings[0] : null;
  if (now?.kind !== "report") return null;
  const { dormant, themes = [] } = rule.answeredBy;
  if (dormant && now.state?.key === "dormant") return { enough: true, words: `The ${now.date} report gives the state of the project as "${now.state.words}", so this is not asked.` };
  const theme = now.themes?.find((x) => themes.includes(x.id));
  return theme ? { enough: false, words: `The ${now.date} report says: "${theme.quote}"` } : null;
}

/**
 * Run every rule. `limits` replaces the defaults it names.
 * @returns {{questions: object[], skipped: {id: string, missing: string[]}[], evidence: object[]}}
 *   evidence has one row for each rule that applies:
 *   {id, area, expects, status, found, asOf, partial, sources}
 */
export function ask(evidence, limits = {}) {
  const thresholds = { ...THRESHOLDS, ...limits };
  const questions = [];
  const skipped = [];
  const notAsked = new Set(); // the check stays in the evidence
  const rows = [];
  for (const rule of RULES) {
    const row = { id: rule.id, area: rule.area, expects: textOf(rule.expects, thresholds) };
    const missing = lacking(rule, evidence);
    if (missing.length) {
      skipped.push({ id: rule.id, missing });
      const why = missing.map((k) => evidence[k]?.detail).filter(Boolean).join("; ");
      rows.push({ ...row, status: "unknown", found: `Not available${why ? `: ${why}` : ""}.`, asOf: null, partial: false, sources: [] });
      continue;
    }
    const hit = rule.check(evidence, thresholds);
    if (!hit) continue;
    const said = hit.question ? alreadySaid(rule, evidence) : null;
    if (said) hit.because += ` ${said.words}`;
    if (said?.enough) notAsked.add(rule.id);
    const used = rule.needs.map((k) => evidence[[k].flat().find((x) => usable(evidence[x]))]);
    const partial = used.some((x) => x.status === "degraded");
    // A rule is only as fresh as its oldest source.
    const asOf = used.map((x) => x.asOf).filter(Boolean).sort()[0] ?? null;
    const sources = (hit.sources ?? []).filter(Boolean);
    const status = hit.question ? (hit.person ? "person" : "not-met") : hit.met ? "met" : "unknown";
    rows.push({ ...row, status, found: hit.because ?? hit.met ?? hit.unknown, asOf, partial, sources });
    if (hit.question) {
      questions.push({ id: rule.id, area: rule.area, housekeeping: Boolean(rule.housekeeping), question: hit.question, because: hit.because, sources, partial, status, asOf });
    }
  }
  return { questions: questions.filter((q) => !notAsked.has(q.id)), skipped, evidence: rows };
}
