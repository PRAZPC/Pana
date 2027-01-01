import { useEffect, useState, useRef } from "react";
import {
  api,
  date,
  type Answer,
  type Doc,
  type Note,
  type Question,
  type Source,
  type Status,
} from "./api";
import { Reader, Cite, Icon } from "./shared";
import { Ask, Result, type Turn } from "./Ask";
import mark from "./assets/pana-mark.svg";
const tabs = ["Ask", "My history", "Visit list"];
const categories = [
  "Medicines",
  "Allergies",
  "Symptoms",
  "Past illnesses",
  "Family history",
  "Daily habits",
  "Other",
];
const blank = { category: "Medicines", date: "", text: "", id: 0, revision: 0 };
const custom = { id: 0, revision: 0, text: "", done: false };
// Chrome can scroll just the caret into view while the bottom tabs cover
// the rest of a multiline field. Check the actual edge after native focus.
function revealField(field: EventTarget) {
  if (!(field instanceof HTMLTextAreaElement)) return;
  requestAnimationFrame(() => {
    const nav = document.querySelector("header nav");
    if (
      field === document.activeElement &&
      nav &&
      getComputedStyle(nav).position === "fixed" &&
      field.getBoundingClientRect().bottom > nav.getBoundingClientRect().top
    ) {
      field.scrollIntoView({ block: "center" });
    }
  });
}

export function App() {
  const [wholeLibrary, setWholeLibrary] = useState(false);
  const [tab, setTab] = useState(0),
    [status, setStatus] = useState<Status>(),
    [docs, setDocs] = useState<Doc[]>([]),
    [notes, setNotes] = useState<Note[]>([]),
    [questions, setQuestions] = useState<Question[]>([]);
  const [err, error] = useState(""),
    [info, message] = useState(""),
    [busy, setBusy] = useState(false),
    [saving, setSaving] = useState(false);
  const [reader, read] = useState<Source | null>(),
    [input, type] = useState(""),
    [last, setLast] = useState(""),
    [answer, show] = useState<Answer>();
  const [note, setNote] = useState(blank),
    [question, setQuestion] = useState(custom),
    [review, setReview] = useState<Question>();
  const [draft, setDraft] = useState(""),
    [saved, setSaved] = useState(false),
    [excluded, exclude] = useState<number[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const request = useRef(0);
  const pending = useRef<AbortController | null>(null);
  const [deletion, confirmDeletion] = useState<{
    kind: string;
    id: number;
    revision: number;
  }>();
  const confirmBox = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (deletion) confirmBox.current?.showModal();
  }, [deletion]);
  function fail(e: unknown) {
    error(e instanceof Error ? e.message : "Please try again.");
  }
  function invalidate(clear = true) {
    request.current++;
    pending.current?.abort();
    pending.current = null;
    show(undefined);
    if (clear) setTurns([]);
    setBusy(false);
  }
  async function refresh(loadDocs = true) {
    const [s, d, n, q] = await Promise.all([
      api<Status>("status"),
      loadDocs ? api<Doc[]>("documents") : undefined,
      api<Note[]>("history"),
      api<Question[]>("questions"),
    ]);
    setStatus(s);
    if (d) setDocs(d);
    setNotes(n);
    setQuestions(q);
  }
  useEffect(() => {
    refresh().catch(fail);
  }, []);
  useEffect(() => {
    if (!status) return;
    let active = true;
    const watch = async () => {
      try {
        const s = await api<Status>("status");
        if (!active) return;
        if (s.version.join() !== status.version.join()) {
          invalidate();
          message("Records changed. Check your question again.");
          await refresh();
        } else if (s.model !== status.model) setStatus(s);
      } catch {
        error("Your notebook is unavailable. Please restart Pana.");
      }
    };
    window.addEventListener("focus", watch);
    const timer = setInterval(watch, 8000);
    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener("focus", watch);
    };
  }, [status]);
  function go(n: number) {
    setTab(n);
    message("");
    error("");
    window.scrollTo(0, 0);
  }
  function open(s?: Source) {
    read(s ?? null);
  }
  async function ask(
    raw: string,
    item?: Question,
    follow = false,
    retry = false,
  ) {
    const q = raw.trim();
    if (pending.current || saving) return;
    if (!q) {
      error("Write a question or choose one below.");
      return;
    }
    const context = retry
      ? turns
      : follow && answer
        ? [...turns, { q: last, answer }]
        : [];
    setTurns(context);
    const id = ++request.current;
    pending.current = new AbortController();
    if (!context.length) go(0);
    else {
      setTab(0);
      message("");
      error("");
    }
    show(undefined);
    setBusy(true);
    setLast(q);
    type(q);
    setSaved(false);
    setReview(item);
    try {
      const a = await api<Answer>(
        "ask",
        "POST",
        {
          question: q,
          assistant: true,
          whole_library: wholeLibrary,
          history: context.slice(-24).map((t) => t.q),
          prior_sources: context
            .slice(-24)
            .map(({ answer }) =>
              (answer.lead_sources ?? answer.sources.map((s) => s.id)).slice(
                0,
                24,
              ),
            ),
        },
        pending.current.signal,
      );
      if (id === request.current) {
        show(a);
        setDraft(item?.text || a.suggested_question || q);
      }
    } catch (e) {
      if (id === request.current) fail(e);
    } finally {
      if (id === request.current) {
        pending.current = null;
        setBusy(false);
      }
    }
  }
  async function change<T = unknown>(
    url: string,
    method: string,
    body: unknown,
    success: (result: T) => void,
  ) {
    if (saving) return;
    setSaving(true);
    error("");
    message("");
    try {
      const result = await api<T>(url, method, body);
      success(result);
      await refresh(false);
    } catch (e) {
      fail(e);
    } finally {
      setSaving(false);
    }
  }
  function editNote(id: number) {
    const n = notes.find((x) => x.id === id);
    if (n) {
      setNote({ ...n, date: n.date || "" });
      go(1);
      setTimeout(() => document.getElementById("note")?.focus(), 0);
    }
  }
  function saveNote() {
    if (!note.text.trim()) return;
    change(
      "history" + (note.id ? "/" + note.id : ""),
      note.id ? "PATCH" : "POST",
      {
        category: note.category,
        text: note.text,
        date: note.date || null,
        ...(note.id ? { revision: note.revision } : {}),
      },
      () => {
        invalidate();
        setNote(blank);
        message("Saved to My history.");
      },
    );
  }
  function remove(kind: string, id: number, revision: number) {
    confirmDeletion({ kind, id, revision });
  }
  function deleteItem() {
    if (!deletion) return;
    const { kind, id, revision } = deletion;
    confirmBox.current?.close();
    confirmDeletion(undefined);
    change(kind + "/" + id, "DELETE", { revision }, () => {
      if (kind === "history") {
        invalidate();
        if (note.id === id) setNote(blank);
      } else if (question.id === id) setQuestion(custom);
      message("Deleted.");
    });
  }
  function saveSuggestion() {
    if (review?.links.length && !answer?.sources.length) return;
    const links = answer?.sources.map((s) => s.id);
    change<Question>(
      "questions" + (review ? "/" + review.id : ""),
      review ? "PATCH" : "POST",
      {
        text: draft,
        links,
        ...(review
          ? { revision: review.revision, done: review.done }
          : { original: last }),
      },
      (updated) => {
        setReview(updated);
        setSaved(true);
        message("Saved to your Visit list.");
      },
    );
  }
  function saveCustom() {
    change(
      "questions" + (question.id ? "/" + question.id : ""),
      question.id ? "PATCH" : "POST",
      {
        text: question.text,
        ...(question.id
          ? { revision: question.revision, done: question.done }
          : {}),
      },
      () => {
        setQuestion(custom);
        message("Question saved.");
      },
    );
  }
  const chosen = questions.filter((q) => !excluded.includes(q.id));
  const apt = status?.appointment;
  return (
    <>
      <div className="screen">
        <header>
          <div className="pana-wrap bar">
            <div className="brand">
              <img alt="" src={mark} />
              Pana
            </div>
            <nav aria-label="Notebook">
              {tabs.map((t, i) => (
                <button
                  key={t}
                  aria-current={tab === i ? "page" : undefined}
                  onClick={() => go(i)}
                >
                  <Icon name={["ask", "edit", "list"][i]} />
                  {t}
                </button>
              ))}
            </nav>
            <small className="lock">
              <Icon name="lock" /> On this laptop
            </small>
          </div>
        </header>
        <main
          className="pana-wrap"
          onFocus={(event) => revealField(event.target)}
        >
          {status?.demo && <strong className="demo">Demo data</strong>}
          {err && (
            <p className="pana-unknown" role="alert">
              {err}{" "}
              <button
                onClick={() => {
                  error("");
                  refresh().catch(fail);
                }}
              >
                Reload latest
              </button>
            </p>
          )}
          {info && (
            <p className="feedback" role="status">
              {info}
            </p>
          )}
          {!status && !err && <p role="status">Opening your notebook…</p>}
          {status &&
            tab === 0 &&
            (answer ? (
              <Result
                turns={turns}
                askAgain={(value) => ask(value, undefined, true)}
                retry={() => ask(last, review, false, true)}
                answer={answer}
                q={last}
                open={open}
                another={() => {
                  invalidate();
                  type("");
                  go(0);
                }}
                edit={editNote}
                draft={draft}
                setDraft={(v) => {
                  setDraft(v);
                  setSaved(false);
                }}
                save={saveSuggestion}
                saving={saving}
                saved={saved}
                visit={() => go(2)}
                review={
                  !!review && (!!review.links.length || !!answer.sources.length)
                }
              />
            ) : (
              <Ask
                wholeLibrary={wholeLibrary}
                changeScope={setWholeLibrary}
                turns={turns}
                edit={editNote}
                reset={() => {
                  invalidate();
                  type("");
                  go(0);
                }}
                status={status}
                count={docs.length}
                saved={questions.length}
                input={input}
                type={type}
                ask={(value) => ask(value, undefined, false, turns.length > 0)}
                visit={() => go(2)}
                open={open}
                busy={busy}
                stop={() => {
                  invalidate(false);
                  message(
                    "Stopped waiting. The local check may still be finishing.",
                  );
                  document.getElementById("ask")?.focus();
                }}
              />
            ))}
          {tab === 1 && (
            <>
              <h1>My history</h1>
              <p>Add something you want to remember.</p>
              {last && (
                <button
                  className="link"
                  disabled={busy || saving}
                  onClick={() => ask(last)}
                >
                  Check my records again <Icon name="arrow" />
                </button>
              )}
              <div className="grid forms">
                <form
                  className="pana-evidence stack"
                  onSubmit={(e) => {
                    e.preventDefault();
                    saveNote();
                  }}
                >
                  <label>
                    Category
                    <select
                      value={note.category}
                      onChange={(e) =>
                        setNote({ ...note, category: e.target.value })
                      }
                    >
                      {categories.map((c) => (
                        <option key={c}>{c}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Date (optional)
                    <input
                      type="date"
                      value={note.date}
                      onChange={(e) =>
                        setNote({ ...note, date: e.target.value })
                      }
                    />
                  </label>
                  <label>
                    What would you like to remember?
                    <textarea
                      id="note"
                      required
                      rows={4}
                      maxLength={1000}
                      value={note.text}
                      onChange={(e) =>
                        setNote({ ...note, text: e.target.value })
                      }
                    />
                  </label>
                  <button
                    disabled={saving || !note.text.trim()}
                    className="pana-action"
                  >
                    {note.id ? "Save changes" : "Save to My history"}
                    <Icon name="check" />
                  </button>
                  {note.id !== 0 && (
                    <button type="button" onClick={() => setNote(blank)}>
                      Cancel edit
                    </button>
                  )}
                  <small>Your note stays on this laptop.</small>
                </form>
                <section className="stack">
                  <h2>You wrote</h2>
                  {!notes.length && (
                    <p>When you save a note, it will appear here.</p>
                  )}
                  {notes.map((n) => (
                    <article key={n.id} className="pana-note">
                      <strong>{n.category}</strong>
                      <small>{date(n.date)}</small>
                      <p className="lines">{n.text}</p>
                      <div className="bar">
                        <button onClick={() => editNote(n.id)}>
                          <Icon name="edit" /> Edit
                        </button>
                        <button
                          onClick={() => remove("history", n.id, n.revision)}
                        >
                          Delete
                        </button>
                      </div>
                    </article>
                  ))}
                </section>
              </div>
            </>
          )}
          {tab === 2 && (
            <>
              <h1>Visit list</h1>
              {status?.model !== "ready" &&
                questions.some((q) => q.original) && (
                  <p role="status">
                    You can still edit your questions. Rechecking sources needs
                    the local AI.
                  </p>
                )}
              <div className="grid forms">
                <section className="sheet stack">
                  <h2>Questions for my doctor</h2>
                  {!questions.length && (
                    <p>Save a question from an answer or write your own.</p>
                  )}
                  {questions.map((q) => (
                    <article key={q.id}>
                      <p className="qtext">{q.text}</p>
                      {q.stale && (
                        <div className="pana-unknown">
                          <strong>Review again</strong>
                          <p>
                            A linked note changed or was removed. Check the
                            sources again before your visit. Your wording is
                            saved.
                          </p>
                          <button
                            onClick={() => ask(q.original || q.text, q)}
                            disabled={
                              busy || saving || status?.model !== "ready"
                            }
                          >
                            Check my records <Icon name="arrow" />
                          </button>
                        </div>
                      )}
                      {!q.stale && q.original && q.links.length > 0 && (
                        <button
                          className="link"
                          disabled={busy || saving || status?.model !== "ready"}
                          onClick={() => ask(q.original!, q)}
                        >
                          Check sources again <Icon name="arrow" />
                        </button>
                      )}
                      <div className="bar controls">
                        <label>
                          <input
                            type="checkbox"
                            checked={q.done}
                            disabled={saving}
                            onChange={() =>
                              change(
                                "questions/" + q.id,
                                "PATCH",
                                {
                                  text: q.text,
                                  revision: q.revision,
                                  done: !q.done,
                                },
                                () => message("Visit list updated."),
                              )
                            }
                          />{" "}
                          Discussed
                        </label>
                        <label>
                          <input
                            type="checkbox"
                            checked={!excluded.includes(q.id)}
                            onChange={(e) =>
                              exclude(
                                e.target.checked
                                  ? excluded.filter((x) => x !== q.id)
                                  : [...excluded, q.id],
                              )
                            }
                          />{" "}
                          Print
                        </label>
                        <button
                          onClick={() => {
                            setQuestion(q);
                            document.getElementById("custom")?.focus();
                          }}
                        >
                          <Icon name="edit" />
                          Edit
                        </button>
                        <button
                          onClick={() => remove("questions", q.id, q.revision)}
                        >
                          Delete
                        </button>
                      </div>
                    </article>
                  ))}
                  <button
                    className="pana-action"
                    disabled={!chosen.length}
                    onClick={() => window.print()}
                  >
                    Print my questions <Icon name="print" />
                  </button>
                  <small>Only selected question text will print.</small>
                </section>
                <aside className="stack">
                  {apt && (
                    <section className="pana-note">
                      <small>Next visit</small>
                      <h2>{date(apt.date)}</h2>
                      <p>“{apt.source.excerpt}”</p>
                      <Cite s={apt.source} open={open} />
                    </section>
                  )}
                  <form
                    className="pana-evidence stack"
                    onSubmit={(e) => {
                      e.preventDefault();
                      saveCustom();
                    }}
                  >
                    <label>
                      {question.id ? "Edit question" : "Add a question"}
                      <textarea
                        id="custom"
                        rows={3}
                        maxLength={1000}
                        required
                        value={question.text}
                        onChange={(e) =>
                          setQuestion({ ...question, text: e.target.value })
                        }
                      />
                    </label>
                    <button
                      className="pana-action"
                      disabled={saving || !question.text.trim()}
                    >
                      {question.id ? "Save changes" : "Save question"}
                    </button>
                    {question.id !== 0 && (
                      <button type="button" onClick={() => setQuestion(custom)}>
                        Cancel edit
                      </button>
                    )}
                  </form>
                </aside>
              </div>
            </>
          )}
        </main>
        <footer className="pana-wrap">
          <small>Understand your records. Remember your questions.</small>
          <small>
            Educational prototype with synthetic records. Medical decisions
            belong with your doctor.
          </small>
        </footer>
        {deletion && (
          <dialog
            ref={confirmBox}
            role="alertdialog"
            aria-labelledby="deleteHeading"
            aria-describedby="deleteHelp"
            className="confirmBox"
            onCancel={() => confirmDeletion(undefined)}
          >
            <h2 id="deleteHeading">
              {deletion.kind === "history"
                ? "Delete this history entry?"
                : "Delete this question?"}
            </h2>
            <p id="deleteHelp">
              {deletion.kind === "history"
                ? "It will no longer appear in answers. Linked questions will stay in your Visit list for review."
                : "This removes the question from your Visit list."}
            </p>
            <div className="bar">
              <button
                onClick={() => {
                  confirmBox.current?.close();
                  confirmDeletion(undefined);
                }}
              >
                Keep it
              </button>
              <button className="danger" onClick={deleteItem} disabled={saving}>
                Delete
              </button>
            </div>
          </dialog>
        )}
        {reader !== undefined && (
          <Reader
            initial={reader || undefined}
            docs={docs}
            close={() => read(undefined)}
          />
        )}
      </div>
      <div className="print">
        {tab === 2 &&
          chosen.map((q) => (
            <p data-print-question key={q.id}>
              {q.text}
            </p>
          ))}
      </div>
    </>
  );
}
