import { type Answer, type Source, type Status, date } from "./api";
import { Cite, Icon } from "./shared";
import tea from "./assets/teacup.svg";
type AskProps = {
  status: Status;
  count: number;
  saved: number;
  input: string;
  type: (s: string) => void;
  ask: (q: string) => void;
  visit: () => void;
  open: (s?: Source) => void;
  busy: boolean;
  stop: () => void;
};
export function Ask({
  status,
  count,
  saved,
  input,
  type,
  ask,
  visit,
  open,
  busy,
  stop,
}: AskProps) {
  const ready = status.model === "ready";
  const suggestions = status.demo
    ? [
        "What changed in the paper colour?",
        "What did I write down?",
        "Where are my pencils?",
      ]
    : [
        "What changed in my medicines?",
        "How have my blood sugar results changed?",
        "What should I remember for my next visit?",
      ];
  return (
    <div className="grid">
      <section>
        <p className="muted">{date(status.case)}</p>
        <h1>Hello, Maya.</h1>
        <p className="purpose">
          Check your records and save questions for your doctor.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            ask(input);
          }}
        >
          <label htmlFor="ask">What would you like to check?</label>
          <div className="composer">
            <textarea
              id="ask"
              readOnly={busy}
              value={input}
              onChange={(e) => type(e.target.value)}
              required
              maxLength={350}
              placeholder="Ask about a record or something you wrote…"
              rows={2}
            />
            <div className="bar">
              <small>Uses your records and notes</small>
              <button className="pana-action" disabled={busy || !ready}>
                {busy ? "Checking…" : "Ask my records"}
                <Icon name="arrow" />
              </button>
            </div>
          </div>
        </form>
        {!ready && (
          <p className="pana-unknown" role="status">
            {status.model === "warming"
              ? "Local AI is starting."
              : "AI answers are unavailable. You can still read documents, write notes and save questions."}
          </p>
        )}
        {busy ? (
          <div className="bar waiting">
            <span className="progress" role="status">
              Checking your records and notes on this laptop…
            </span>
            <button className="link" onClick={stop}>
              Stop waiting
            </button>
          </div>
        ) : (
          <>
            <p className="hint">Or try a question</p>
            {suggestions.map((q, i) => (
              <button
                disabled={!ready}
                key={q}
                onClick={() => ask(q)}
                className="row"
              >
                <span className="bubble">
                  <Icon name={["pill", "file", "edit"][i]} />
                </span>
                {q}
                <Icon name="right" />
              </button>
            ))}
          </>
        )}
      </section>
      <aside>
        <div className="pana-note visit">
          <img src={tea} alt="" />
          <strong className="eyebrow">Visit list</strong>
          <h2>
            {status.appointment
              ? date(status.appointment.date)
              : "For your next visit"}
          </h2>
          {status.appointment && (
            <button
              className="subtle"
              onClick={() => open(status.appointment!.source)}
            >
              From {date(status.appointment.source.date)} <Icon name="file" />
            </button>
          )}
          <p>
            {saved
              ? "You have " +
                saved +
                " question" +
                (saved === 1 ? "" : "s") +
                " saved for your visit."
              : "Save questions here to take to your doctor."}
          </p>
          <button className="link" onClick={visit}>
            View my questions <Icon name="arrow" />
          </button>
        </div>
        <button className="row folder" onClick={() => open()}>
          <Icon name="folder" />
          <span>
            My documents
            <small>
              {count
                ? count + " records on this laptop"
                : "No records imported yet"}
            </small>
          </span>
          <Icon name="right" />
        </button>
      </aside>
    </div>
  );
}
function DocumentEntry({
  s,
  open,
  continuation,
}: {
  s: Source;
  open: (s: Source) => void;
  continuation: boolean;
}) {
  const label: Record<string, string> = {
    "Hospital · limited course": "Hospital · medicine for a limited time",
    "General leaflet": "General information · leaflet",
    "Vaccination record · given": "Vaccination recorded as given",
    "Vaccination discussion": "Vaccination note · check what was given",
    "Laboratory report": "Lab report",
  };
  const quote = (
    <>
      {s.context && <small>{s.context}</small>}
      <p className="lines">“{s.excerpt}”</p>
    </>
  );
  return (
    <article className={continuation ? "continuation" : undefined}>
      {!continuation && (
        <time dateTime={s.date || undefined}>{date(s.date)}</time>
      )}
      <strong>{label[s.label] || s.label}</strong>
      {s.excerpt.length > 145 ? (
        <details className="wording">
          <summary
            aria-label={`Read the full wording · ${s.title} · ${date(s.date)} · Page ${s.page}`}
          >
            Read the full wording
          </summary>
          {quote}
        </details>
      ) : (
        quote
      )}
      <Cite s={s} open={open} />
    </article>
  );
}

export function Result({
  answer,
  q,
  open,
  edit,
  another,
  draft,
  setDraft,
  save,
  saving,
  saved,
  visit,
  review,
}: {
  answer: Answer;
  q: string;
  open: (s: Source) => void;
  edit: (id: number) => void;
  another: () => void;
  draft: string;
  setDraft: (v: string) => void;
  save: () => void;
  saving: boolean;
  saved: boolean;
  visit: () => void;
  review: boolean;
}) {
  const records = answer.sources.filter((s) => s.doc);
  const guidance =
    answer.state === "ask_doctor"
      ? "What I can check"
      : answer.state === "unavailable"
        ? "What you can do"
        : answer.state === "unclear"
          ? answer.partial
            ? "What I couldn’t confirm"
            : "What you can check"
          : "What’s still unclear";
  const values = answer.trend.map((t) => Number(t.value));
  const max = Math.max(...values),
    min = Math.min(...values);
  return (
    <>
      <button onClick={another}>
        <Icon name="back" /> Ask another question
      </button>
      <h1 className="question">{q}</h1>
      <div className="grid result">
        <section>
          <h2 role="status">{answer.heading}</h2>
          {answer.explanation && <p className="lead">{answer.explanation}</p>}
          <div className="pana-unknown limit">
            <strong>{guidance}</strong>
            <p>{answer.uncertainty}</p>
          </div>
          {values.length > 1 && (
            <figure className="pana-evidence">
              <figcaption>
                HbA1c ·{" "}
                {values.at(-1)! < values[0]
                  ? "Lower"
                  : values.at(-1)! > values[0]
                    ? "Higher"
                    : "The same"}{" "}
                at the last reading compared with the first
              </figcaption>
              <svg viewBox="0 0 300 64" aria-hidden="true">
                <polyline
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="3"
                  points={values
                    .map((v, i) =>
                      [
                        10 + (280 * i) / (values.length - 1),
                        52 - (40 * (v - min)) / (max - min || 1),
                      ].join(","),
                    )
                    .join(" ")}
                />
                {values.map((v, i) => (
                  <circle
                    key={i}
                    cx={10 + (280 * i) / (values.length - 1)}
                    cy={52 - (40 * (v - min)) / (max - min || 1)}
                    r="5"
                    fill="currentColor"
                  />
                ))}
              </svg>
              <div className="bar">
                {answer.trend.map((t) => (
                  <span key={t.source}>
                    <strong>
                      {t.value}
                      {t.unit}
                    </strong>
                    <small>{date(t.date)}</small>
                  </span>
                ))}
              </div>
            </figure>
          )}
          {answer.guide && (
            <details className="guide">
              <summary>What does HbA1c mean?</summary>
              <strong>General information from the leaflet</strong>
              <p>“{answer.guide.excerpt}”</p>
              <Cite s={answer.guide} open={open} />
            </details>
          )}
          {records.length > 0 && (
            <div className="timeline">
              {records.map((s, i) => (
                <DocumentEntry
                  key={s.id}
                  s={s}
                  open={open}
                  continuation={
                    records[i - 1]?.doc === s.doc &&
                    records[i - 1]?.date === s.date
                  }
                />
              ))}
            </div>
          )}
          {answer.sources
            .filter((s) => s.note)
            .map((s) => (
              <article className="pana-note" key={s.id}>
                <div className="bar">
                  <strong>You wrote</strong>
                  <button onClick={() => edit(s.note!)}>
                    <Icon name="edit" />
                    Edit
                  </button>
                </div>
                <p className="lines">{s.excerpt}</p>
                <small>
                  {s.title} · {date(s.date)}
                </small>
              </article>
            ))}
        </section>
        <aside className="stack">
          {answer.state !== "unavailable" && (
            <form
              className="stack pana-evidence"
              onSubmit={(e) => {
                e.preventDefault();
                save();
              }}
            >
              <label htmlFor="suggest">A question for your doctor</label>
              <small>
                {saved
                  ? "Saved. Further edits here update the same question."
                  : review
                    ? "Your saved wording is here. Check the sources before updating."
                    : "Edit this in your own words."}
              </small>
              <textarea
                id="suggest"
                readOnly={review && !answer.sources.length}
                rows={3}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                required
                maxLength={1000}
              />
              {review && !answer.sources.length ? (
                <p role="status">
                  I couldn’t find sources to review. Your saved question is
                  unchanged.
                </p>
              ) : saved ? (
                <button type="button" onClick={visit}>
                  Saved · View visit list <Icon name="arrow" />
                </button>
              ) : (
                <button
                  disabled={saving || !draft.trim()}
                  className="pana-action"
                >
                  {review ? "Update reviewed question" : "Save for my visit"}{" "}
                  <Icon name="list" />
                </button>
              )}
            </form>
          )}
        </aside>
      </div>
    </>
  );
}
