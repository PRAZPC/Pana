import { useLayoutEffect, useRef, useState } from "react";
import { type Answer, type Source, type Status, date } from "./api";
import { Cite, Icon } from "./shared";
import mark from "./assets/pana-mark.svg";
import "./conversation.css";

export type Turn = { q: string; answer: Answer };
type Conversation = {
  turns: Turn[];
  open: (s: Source) => void;
  edit: (id: number) => void;
};

type AskProps = {
  wholeLibrary?: boolean;
  changeScope?: (enabled: boolean) => void;
  turns?: Turn[];
  edit?: (id: number) => void;
  reset?: () => void;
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
  wholeLibrary,
  changeScope,
  turns = [],
  edit = () => {},
  reset = () => {},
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
  const waiting = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (busy && turns.length)
      waiting.current?.scrollIntoView?.({ block: "end" });
  }, [busy, turns]);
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
    <div className={turns.length ? "chat" : "chat welcome"}>
      {turns.length > 0 ? (
        <ConversationHistory
          turns={turns}
          edit={edit}
          open={open}
          reset={reset}
        />
      ) : (
        <div className="greeting">
          <img src={mark} alt="" />
          <h1>Hello, Maya.</h1>
          <small>Reader 1.2 preview</small>
          <p>What would you like to understand about your health?</p>
        </div>
      )}
      <section className="start-box">
        {changeScope && (
          <label className="library-choice">
            <input type="checkbox" checked={wholeLibrary} disabled={busy}
              onChange={e => changeScope(e.currentTarget.checked)} />
            <span>Use full records instead <small>{wholeLibrary ? "Full context · may take several minutes" : "Semantic search · local Qwen"}</small></span>
          </label>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            ask(input);
          }}
        >
          <label className="visually-hidden" htmlFor="ask">
            What would you like to check?
          </label>
          <div className="composer">
            <textarea
              id="ask"
              readOnly={busy}
              value={input}
              onChange={(e) => type(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing &&
                  !busy &&
                  ready
                ) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
              required
              maxLength={350}
              placeholder="Ask about a record or something you wrote…"
              rows={2}
            />
            <div className="bar">
              <small>
                <Icon name="lock" /> Your records stay on this laptop
              </small>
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
          <div ref={waiting} className="bar waiting">
            <span className="progress" role="status">
              {wholeLibrary ? "Checking your records locally. The first answer can take several minutes…" : "Checking your records and notes on this laptop…"}
            </span>
            <button className="link" onClick={stop}>
              Stop waiting
            </button>
          </div>
        ) : (
          !turns.length && (
            <div className="starters">
              <p className="hint">Try asking Pana</p>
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
            </div>
          )
        )}
      </section>
      {!turns.length && (
        <aside className="resources">
          <button onClick={() => open()}>
            <Icon name="folder" /> My documents <span>{count || "No records imported yet"}</span>
          </button>
          <button onClick={visit}>
            <Icon name="list" /> View my questions <span>{saved}</span>
          </button>
          {status.appointment && (
            <button onClick={() => open(status.appointment!.source)}>
              Next visit · {date(status.appointment.date)} <Icon name="right" />
            </button>
          )}
        </aside>
      )}
    </div>
  );
}

function DocumentEntry({
  s,
  continuation,
  historical,
}: {
  s: Source;
  continuation: boolean;
  historical: boolean;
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
      {!!s.columns?.length && s.cells?.length === s.columns.length && (
        <dl className="field-values">
          {s.columns.map((column, index) => (
            <div key={index}>
              <dt>{column}</dt>
              <dd>{s.cells?.[index]}</dd>
            </div>
          ))}
        </dl>
      )}
      <p className="lines">“{s.excerpt}”</p>
    </>
  );
  return (
    <article className={continuation ? "continuation" : undefined}>
      {!continuation && (
        <time dateTime={s.date || undefined}>{date(s.date)}</time>
      )}
      <strong>{s.section || label[s.label] || s.label}</strong>
      {!historical || s.excerpt.length > 145 ? (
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
    </article>
  );
}

export function Result({
  turns,
  retry,
  askAgain,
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
  turns: Turn[];
  retry: () => void;
  askAgain: (question: string) => void;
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
  const title = useRef<HTMLHeadingElement>(null);
  const [adding, setAdding] = useState(false);
  useLayoutEffect(() => {
    const h = title.current;
    if (!h || document.querySelector("dialog[open]")) return;
    if (
      document.activeElement === document.body ||
      document.activeElement?.id === "ask"
    ) {
      h.focus({ preventScroll: true });
      if (turns.length) {
        const exchange = h.closest(".exchange");
        const bottom = exchange?.getBoundingClientRect().bottom;
        const composer = document
          .querySelector(".ask-more")
          ?.getBoundingClientRect().top;
        const start = h.getBoundingClientRect().top - 78;
        if (bottom !== undefined && composer !== undefined && start > 0) {
          window.scrollBy?.(
            0,
            Math.min(start, Math.max(0, bottom - composer + 12)),
          );
        }
      }
    }
  }, [answer, turns]);
  return (
    <div className="chat chat-active">
      <ConversationHistory
        turns={turns}
        reset={another}
        open={open}
        edit={edit}
      />
      <div className="exchange">
        <h1 className="message-user" ref={title} tabIndex={-1}>
          {q}
        </h1>
        <Reply current answer={answer} open={open} edit={edit} />
        <div className="message-actions">
          {answer.choices?.map((choice) => (
            <button
              className="subtle"
              key={choice}
              onClick={() => askAgain(choice)}
            >
              {choice}
            </button>
          ))}
          {(answer.error || answer.state === "unavailable") && (
            <button className="link" onClick={retry}>
              Try again
            </button>
          )}
          <aside className="stack">
            {answer.state !== "unavailable" &&
              ((!answer.suggested_question || answer.condition === "unknown") &&
              !review &&
              !saved &&
              !adding ? (
                <button
                  type="button"
                  className="link"
                  onClick={() => setAdding(true)}
                >
                  <Icon name="list" /> Add a question for my visit
                </button>
              ) : (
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
                      {review
                        ? "Update reviewed question"
                        : "Save for my visit"}{" "}
                      <Icon name="list" />
                    </button>
                  )}
                </form>
              ))}
          </aside>
        </div>
      </div>
      <form
        className="ask-more"
        onSubmit={(e) => {
          e.preventDefault();
          const q = e.currentTarget.querySelector("input")!.value.trim();
          if (q) askAgain(q);
        }}
      >
        <label className="visually-hidden" htmlFor="next-ask">
          Ask a follow-up
        </label>
        <div className="bar">
          <input
            id="next-ask"
            name="next"
            type="search"
            placeholder="Ask a follow-up…"
            maxLength={350}
            required
          />
          <button className="pana-action" disabled={saving}>
            <span>Ask my records</span> <Icon name="arrow" />
          </button>
        </div>
      </form>
    </div>
  );
}

function ConversationHistory({
  turns,
  reset,
  open,
  edit,
}: Conversation & { reset: () => void }) {
  return (
    <>
      <div className="chat-tools">
        <span>Conversation</span>
        <button type="button" onClick={reset}>
          <Icon name="edit" /> New question
        </button>
      </div>
      {turns.map(({ q, answer }, i) => (
        <div key={i} className="exchange">
          <p className="message-user">{q}</p>
          <Reply answer={answer} open={open} edit={edit} />
        </div>
      ))}
    </>
  );
}

function Reply({
  answer,
  open,
  edit,
  current = false,
}: Pick<Conversation, "open" | "edit"> & {
  answer: Answer;
  current?: boolean;
}) {
  const records = answer.sources.filter((s) => s.doc);
  const historical =
    answer.state === "compare" &&
    new Set(records.map((s) => s.date).filter(Boolean)).size > 1;
  const inline = new Set([
    ...(answer.lead_sources ?? []),
    ...records.map((s) => s.id),
    ...(answer.details ?? []).map((item) => item.source),
  ]);
  const groups = new Map<string, Source[]>();
  for (const id of inline) {
    const s = answer.sources.find((source) => source.id === id);
    if (!s) continue;
    const key = s.note ? "note-" + s.id : s.doc + "-" + s.page;
    const group = groups.get(key);
    if (group) group.push(s);
    else groups.set(key, [s]);
  }
  const lead = answer.lead || answer.explanation;
  const notice = answer.uncertainty !== lead && answer.uncertainty;
  const noteLink = (s: Source) => (
    <button
      type="button"
      className="link citation"
      data-source={s.id}
      onClick={() => edit(s.note!)}
    >
      View my note · {s.title}
    </button>
  );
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
    <div className="result message-pana">
      <div className="byline">
        <img src={mark} alt="" />
        Pana
      </div>
      <section>
        <h2 className="visually-hidden">{answer.heading}</h2>
        {lead && (
          <p className="lead" role={current ? "status" : undefined}>
            {lead}
          </p>
        )}
        {answer.context_scope && (
          <small className="scope-note">
            {answer.context_scope === "library"
              ? "Full record context"
              : answer.context_scope === "episode" ? "Conversation" : answer.context_scope === "relations" ? "Linked records" : answer.context_scope === "semantic" ? "Semantic search"
              : answer.context_scope === "no_match" ? "No close semantic match"
              : answer.context_scope === "focused" ? "Focused context · collection exceeds the window" : "Using focused search"}
            {" · "}
            {answer.mode === "composed" ? "Qwen wording" : answer.mode === "blended" ? "Qwen and verified wording" : answer.mode === "library_generated" || answer.mode === "semantic_generated" ? "Qwen answer" :
              answer.mode === "planned" ? "Qwen analysis with verified facts" : answer.mode === "generated" ? "Focused Qwen wording" : "Record-based answer"}
          </small>
        )}
        {answer.context_scope === "episode" && answer.parts?.length ? (
          <details className="wording">
            <summary>How this answer was written</summary>
            {answer.parts.map((part, idx) => (
              <p key={idx}><strong>{part.origin === "qwen" ? "Qwen wording" : "Application wording"}</strong>{" "}{part.text}</p>
            ))}
          </details>
        ) : null}
        {inline.size > 0 && (
          <div className="answers-links">
            {Array.from(groups, ([key, group]) => {
              const first = group[0];
              if (first.note) return <div key={key}>{noteLink(first)}</div>;
              if (group.length === 1)
                return <Cite key={key} s={first} open={open} />;
              const name = [
                first.title,
                date(first.date),
                "Page " + first.page,
              ].join(" · ");
              return (
                <div
                  role="group"
                  className="source-group"
                  aria-label={name}
                  key={key}
                >
                  <span>{name}</span>
                  {group.map((s, i) => (
                    <Cite
                      key={s.id}
                      s={s}
                      open={open}
                      position={i + 1}
                      count={group.length}
                    />
                  ))}
                </div>
              );
            })}
          </div>
        )}
        {answer.details?.length ? (
          <ul className="answer-detail">
            {answer.details.map((item, i) => (
              <li key={i}>
                <span>{item.text}</span>
              </li>
            ))}
          </ul>
        ) : null}
        {notice && (
          <div className="pana-unknown limit">
            <strong>{guidance}</strong>
            <p>{notice}</p>
          </div>
        )}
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
        {answer.sources
          .filter((s) => s.note && !inline.has(s.id))
          .map((s) => (
            <article className="pana-note" key={s.id}>
              <div className="bar">
                <strong>My history · {s.title}</strong>
                <button
                  className="link"
                  data-source={s.id}
                  onClick={() => edit(s.note!)}
                >
                  <Icon name="edit" />
                  Edit
                </button>
              </div>
              <p className="lines">{s.excerpt}</p>
              {s.date && <small>{date(s.date)}</small>}
            </article>
          ))}
      </section>
      {records.length > 0 && (
        <details className="evidence">
          <summary>View evidence</summary>
          <div className={historical ? "timeline" : "supporting-text"}>
            {records.map((s, i) => (
              <DocumentEntry
                key={s.id}
                historical={historical}
                s={s}
                continuation={
                  records[i - 1]?.doc === s.doc &&
                  records[i - 1]?.date === s.date
                }
              />
            ))}
          </div>
        </details>
      )}
    </div>
  );
}
