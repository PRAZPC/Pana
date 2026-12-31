import { useEffect, useRef, useState } from "react";
import { api, date, type Doc, type Source } from "./api";
const icons = import.meta.glob("./assets/icons/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
}) as Record<string, string>;
export function Icon({ name }: { name: string }) {
  return (
    <img
      className="icon"
      alt=""
      src={icons["./assets/icons/" + name + ".svg"]}
    />
  );
}
export function Cite({
  s,
  open,
  position,
  count,
}: {
  s: Source;
  open: (s: Source) => void;
  position?: number;
  count?: number;
}) {
  const label = [s.title, date(s.date), `Page ${s.page}`].join(" · ");
  const part =
    position && count && count > 1 ? ` · Passage ${position} of ${count}` : "";
  return (
    <button
      aria-label={`View source · ${label}${part}`}
      title={s.section || label}
      data-source={s.id}
      className="link citation"
      onClick={() => open(s)}
    >
      {position ? (
        <>{position}</>
      ) : (
        <>
          <Icon name="file" /> {label} <Icon name="right" />
        </>
      )}
    </button>
  );
}
export function Reader({
  docs,
  initial,
  close,
}: {
  docs: Doc[];
  initial?: Source;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [doc, setDoc] = useState(docs.find((d) => d.id === initial?.doc));
  const [page, setPage] = useState(initial?.page || 1);
  const [content, setContent] = useState<{ text: string; lines: string }>();
  const [err, setErr] = useState(false);
  useEffect(() => {
    const el = ref.current!;
    const trigger = document.activeElement as HTMLElement;
    el.showModal();
    history.pushState({ reader: true }, "");
    const back = () => {
      el.close();
      close();
      trigger?.focus();
    };
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);
  useEffect(() => {
    let current = true;
    setContent(undefined);
    setErr(false);
    if (doc)
      api<{ text: string; lines: string }>(
        "documents/" + doc.id + "/pages/" + page,
      )
        .then((v) => {
          if (current) setContent(v);
        })
        .catch(() => {
          if (current) setErr(true);
        });
    return () => {
      current = false;
    };
  }, [doc, page]);
  useEffect(() => {
    ref.current?.querySelector("mark")?.scrollIntoView({ block: "center" });
  }, [content]);
  const chars = Array.from(content?.text || "");
  const hit =
    initial?.page === page && initial.doc === doc?.id ? initial : undefined;
  const valid = hit && chars.slice(hit.start, hit.end).join("") === hit.excerpt;
  return (
    <dialog
      ref={ref}
      aria-label="Source reader"
      onCancel={(e) => {
        e.preventDefault();
        history.back();
      }}
    >
      <div className="bar readerhead">
        <button onClick={() => history.back()}>
          <Icon name="back" /> Back
        </button>
        <button aria-label="Close reader" onClick={() => history.back()}>
          <Icon name="close" />
        </button>
      </div>
      {doc ? (
        <div className="stack">
          <h2>{doc.title}</h2>
          <p>
            {date(doc.date)} · Page {page}
          </p>
          {err ? (
            <p role="alert">Couldn’t load this page.</p>
          ) : !content ? (
            <p role="status">Opening page…</p>
          ) : (
            <>
              {valid ? (
                <section className="pana-evidence">
                  {chars.slice(0, hit.start).join("")}
                  <mark>{hit.excerpt}</mark>
                  {chars.slice(hit.end).join("")}
                </section>
              ) : (
                hit && (
                  <p role="alert">
                    The passage no longer matches. Check your records again.
                  </p>
                )
              )}
              <details open={!hit}>
                <summary>Extracted page with line breaks</summary>
                <p className="lines">{content.lines}</p>
              </details>
              <a download href={"/api/documents/" + doc.id + "/original"}>
                Download original PDF
              </a>
            </>
          )}
          {doc.pages > 1 && (
            <div className="bar">
              <button disabled={page === 1} onClick={() => setPage(page - 1)}>
                Previous
              </button>
              <button
                disabled={page === doc.pages}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </div>
          )}
          {!initial && (
            <button onClick={() => setDoc(undefined)}>All documents</button>
          )}
        </div>
      ) : (
        <>
          <h2>My documents</h2>
          {!docs.length && <p>No documents imported yet.</p>}
          {docs.map((d) => (
            <button
              className="row"
              key={d.id}
              onClick={() => {
                setDoc(d);
                setPage(1);
              }}
            >
              <Icon name="file" />
              <span>
                {d.title}
                <small>{date(d.date)}</small>
              </span>
              <Icon name="right" />
            </button>
          ))}
        </>
      )}
    </dialog>
  );
}
