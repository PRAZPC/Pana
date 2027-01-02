// @vitest-environment jsdom
import { test, expect, vi, afterEach } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { App } from "./App";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
const docs = ["March", "July"].map((text, i) => ({
  id: "F" + i,
  title: text + " order",
  pages: 1,
  kind: "document",
  date: "2026-0" + (i ? 7 : 3) + "-05",
}));
const sources = docs.map((d, i) => ({
  ...d,
  id: "s" + i,
  doc: d.id,
  label: d.title,
  excerpt: "Sheet " + i,
  start: 0,
  end: 7,
  page: 1,
  note: null,
  context: "",
}));
const answer = {
  heading: "Two orders",
  sources,
  trend: [],
  state: "compare",
  suggested_question: "Check the samples?",
  uncertainty: "No explanation is recorded.",
};
async function setup(
  ask: () => Promise<Response> = async () => Response.json(answer),
) {
  const saved = {
    id: 2,
    text: "My wording",
    revision: 1,
    done: false,
    links: [],
    stale: true,
    original: "Paper?",
  };
  const log: { path: string; method: string; body: Record<string, unknown> }[] =
    [];
  let notes: unknown[] = [];
  let questions: unknown[] = [];
  vi.stubGlobal("scrollTo", vi.fn());
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) {
      this.setAttribute("open", "");
    },
    close(this: HTMLDialogElement) {
      this.removeAttribute("open");
    },
  });
  HTMLElement.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("fetch", async (url: string, opts: RequestInit) => {
    const path = url.slice(5),
      method = opts.method || "GET",
      body = JSON.parse(String(opts.body || "{}"));
    log.push({ path, method, body });
    if (path === "ask") return ask();
    if (path.startsWith("history") && method !== "GET")
      notes =
        method === "DELETE"
          ? []
          : [{ ...body, id: 1, revision: method === "POST" ? 1 : 2 }];
    if (path === "questions" && method === "POST") {
      questions = [{ ...saved, text: body.text, links: body.links ?? [] }];
      return Response.json(questions[0]);
    }
    if (path === "questions/2" && method === "PATCH")
      return Response.json({
        ...saved,
        ...body,
        revision: Number(body.revision) + 1,
      });
    const data: Record<string, unknown> = {
      status: {
        case: "2026-12-28",
        model: "ready",
        version: [1, 1],
        demo: true,
      },
      history: notes,
      questions,
      documents: docs,
      "documents/F1/pages/1": { text: "Sheet 1 here", lines: "Sheet 1 here" },
    };
    return Response.json(data[path] ?? {});
  });
  render(<App />);
  await screen.findByText("Hello, Maya.");
  return log;
}
const click = (s: string) => fireEvent.click(screen.getByText(s));
const fill = (s: HTMLElement, v: string) =>
  fireEvent.change(s, { target: { value: v } });
test("dates, citations and source panel keep the matching slice", async () => {
  await setup();
  click("What changed in the paper colour?");
  await screen.findByText("Two orders");
  expect(screen.getAllByRole("time")).toHaveLength(2);
  const links = screen.getAllByRole("button", { name: /View source/ });
  expect(links).toHaveLength(2);
  fireEvent.click(links[1]);
  const panel = screen.getByRole("dialog");
  await within(panel).findByText("Sheet 1", { selector: "mark" });
  fireEvent.popState(window);
  expect(screen.queryByRole("dialog")).toBeNull();
  screen.getByText("Two orders");
});
test("history mutations use the returned revision and deletion requires confirmation", async () => {
  const log = await setup();
  click("My history");
  const field = screen.getByLabelText(/like to remember/);
  fill(field, "Spare sheet");
  click("Save to My history");
  await screen.findByText("Spare sheet", { selector: "p" });
  click("Edit");
  fill(field, "Second sheet");
  click("Save changes");
  await screen.findByText("Second sheet", { selector: "p" });
  click("Delete");
  click("Keep it");
  screen.getByText("Second sheet");
  click("Delete");
  fireEvent.click(within(screen.getByRole("alertdialog")).getByText("Delete"));
  await screen.findByText(/When you save a note/);
  expect(
    log
      .filter((x) => x.method !== "GET")
      .map((x) => [x.method, x.body.revision]),
  ).toEqual([
    ["POST", undefined],
    ["PATCH", 1],
    ["DELETE", 2],
  ]);
});
test("stale review retains edited wording and original question", async () => {
  const log = await setup();
  click("What changed in the paper colour?");
  const input = await screen.findByLabelText("A question for your doctor");
  fill(input, "My wording");
  click("Save for my visit");
  await screen.findByText("Saved to your Visit list.");
  click("Visit list");
  await screen.findByText("Review again");
  click("Check my records");
  await screen.findByText("Update reviewed question");
  expect(
    (screen.getByLabelText("A question for your doctor") as HTMLTextAreaElement)
      .value,
  ).toBe("My wording");
  expect(log.filter((x) => x.path === "ask").at(-1)?.body.question).toBe(
    "Paper?",
  );
});
test.each(["unclear", "ask_doctor"])(
  "boundary %s offers a question without fabricated sources",
  async (state) => {
    const heading =
      state === "unclear" ? "Missing information" : "Ask your doctor";
    await setup(async () =>
      Response.json({ ...answer, state, heading, sources: [] }),
    );
    click("What did I write down?");
    await screen.findByText(heading);
    expect(screen.queryByText(/View source/)).toBeNull();
    screen.getByText("Save for my visit");
  },
);
test("a rejected question leaves the draft available", async () => {
  await setup(async () =>
    Response.json({ detail: "Check the notebook" }, { status: 409 }),
  );
  click("Where are my pencils?");
  await screen.findByRole("alert");
  screen.getByDisplayValue("Where are my pencils?");
});
test("one pending request, stop and ignore late completion", async () => {
  let finish!: (r: Response) => void;
  const log = await setup(
    () =>
      new Promise<Response>((resolve) => {
        finish = resolve;
      }),
  );
  const field = screen.getByLabelText(/like to check/);
  fill(field, "Paper?");
  fireEvent.submit(field.closest("form")!);
  fireEvent.submit(field.closest("form")!);
  screen.getByText(/Checking your records/);
  expect(log.filter((x) => x.path === "ask")).toHaveLength(1);
  click("Stop waiting");
  finish(Response.json(answer));
  await waitFor(() => expect(document.activeElement).toBe(field));
  expect(screen.queryByText("Two orders")).toBeNull();
});

test("long quotes expand intact with the qualifier and column labels", async () => {
  const excerpt =
    "The order contains extra paper for the back room. ".repeat(4) +
    "It was not delivered.";
  await setup(async () =>
    Response.json({
      ...answer,
      explanation: "Two orders disagree.",
      sources: [{ ...sources[0], excerpt, context: "Delivery record" }],
    }),
  );
  click("What changed in the paper colour?");
  const action = await screen.findByText("Read the full wording");
  expect(action.getAttribute("aria-label")).toContain(sources[0].title);
  expect(action.getAttribute("aria-label")).toContain("Page 1");
  const details = action.closest("details")!;
  expect(details.open).toBe(false);
  const lead = screen.getByText("Two orders disagree.");
  expect(
    lead.compareDocumentPosition(details) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  fireEvent.click(action);
  expect(details.open).toBe(true);
  expect(details.textContent).toContain(excerpt);
  within(details).getByText("Delivery record");
  fireEvent.click(action);
  expect(details.open).toBe(false);
  screen.getByRole("button", { name: /View source/ });
});
test("general reading stays outside the personal timeline", async () => {
  await setup(async () =>
    Response.json({
      ...answer,
      guide: {
        ...sources[0],
        kind: "leaflet",
        excerpt: "General definitions only.",
      },
    }),
  );
  click("What changed in the paper colour?");
  const guide = await screen.findByText("What does HbA1c mean?");
  fireEvent.click(guide);
  expect(guide.closest(".timeline")).toBeNull();
  within(guide.closest("details")!).getByText(
    "General information from the leaflet",
  );
  expect(screen.getAllByRole("time")).toHaveLength(2);
});
test("a failed recheck cannot silently remove the saved evidence links", async () => {
  let n = 0;
  const log = await setup(async () =>
    Response.json(
      n++
        ? {
            ...answer,
            state: "unclear",
            sources: [],
            heading: "No matching sources",
          }
        : answer,
    ),
  );
  click("What changed in the paper colour?");
  fireEvent.click(await screen.findByText("Save for my visit"));
  await screen.findByText("Saved to your Visit list.");
  click("Visit list");
  fireEvent.click(await screen.findByText("Check my records"));
  await screen.findByText("No matching sources");
  expect(screen.queryByText("Update reviewed question")).toBeNull();
  expect(log.some((r) => r.method === "PATCH")).toBe(false);
});

test("partial answers keep the source and an editable question beside the missing detail", async () => {
  await setup(async () =>
    Response.json({
      ...answer,
      state: "unclear",
      partial: true,
      heading: "What I found",
      explanation: "There is a date on the order.",
      uncertainty: "I couldn’t confirm a delivery time.",
      suggested_question: "When should I collect the paper?",
    }),
  );
  click("What changed in the paper colour?");
  await screen.findByText("What I found");
  screen.getByText("What I couldn’t confirm");
  screen.getByText("There is a date on the order.");
  screen.getByText("I couldn’t confirm a delivery time.");
  expect(screen.getAllByRole("button", { name: /View source/ })).toHaveLength(
    2,
  );
  const draft = screen.getByDisplayValue("When should I collect the paper?");
  fireEvent.change(draft, { target: { value: "Can we confirm pickup?" } });
  screen.getByDisplayValue("Can we confirm pickup?");
});

test("editing a saved suggestion updates the same question at its latest revision", async () => {
  const log = await setup();
  click("What changed in the paper colour?");
  const field = await screen.findByLabelText("A question for your doctor");
  click("Save for my visit");
  for (const wording of ["Second draft", "Final wording"]) {
    await screen.findByText(/Saved · View visit list/);
    fill(field, wording);
    await waitFor(() => {
      expect(
        screen.getByText("Update reviewed question").hasAttribute("disabled"),
      ).toBe(false);
    });
    click("Update reviewed question");
  }
  await screen.findByText(/Saved · View visit list/);
  expect(
    log
      .filter((r) => r.path.startsWith("questions") && r.method !== "GET")
      .map((r) => [r.method, r.path, r.body.revision]),
  ).toEqual([
    ["POST", "questions", undefined],
    ["PATCH", "questions/2", 1],
    ["PATCH", "questions/2", 2],
  ]);
});
test("the direct answer precedes evidence with no warning on a simple lookup", async () => {
  await setup(async () =>
    Response.json({
      ...answer,
      heading: "Order colour",
      lead: "The newer order is blue.",
      lead_sources: ["s1"],
      uncertainty: "",
      suggested_question: "",
    }),
  );
  click("What changed in the paper colour?");
  const lead = await screen.findByText("The newer order is blue.");
  const cite = screen.getAllByRole("button", { name: /View source/ })[0];
  expect(cite.getAttribute("data-source")).toBe("s1");
  expect(
    lead.compareDocumentPosition(cite) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(screen.queryByText("What’s still unclear")).toBeNull();
  expect(screen.queryByRole("textbox")).toBeNull();
  click("Add a question for my visit");
  expect(screen.getByLabelText("A question for your doctor")).toBeTruthy();
});

test("a single answer has one link, expandable evidence and a fresh question field", async () => {
  const log = await setup(async () =>
    Response.json({
      ...answer,
      state: "supported",
      lead: "The fabric was linen.",
      outcome: "supported",
      sources: [sources[0]],
      lead_sources: [sources[0].id],
      details: [{ text: "A sample was included.", source: sources[0].id }],
      suggested_question: "",
      uncertainty: "",
    }),
  );
  click("What changed in the paper colour?");
  await screen.findByText("The fabric was linen.");
  expect(document.querySelector(".timeline")).toBeNull();
  expect(screen.getAllByRole("button", { name: /View source/ })).toHaveLength(
    1,
  );
  expect(
    screen.getByText("Read the full wording").closest("details")!.open,
  ).toBe(false);
  const field = screen.getByRole("searchbox");
  fireEvent.change(field, { target: { value: "Was there a sample?" } });
  click("Ask my records");
  await screen.findByText("Was there a sample?");
  expect(log.filter((x) => x.path === "ask")).toHaveLength(2);
});

test("one page groups its passages and keeps another document on that day distinct", async () => {
  const first = { ...sources[0], section: "Reason for visit" };
  const next = {
    ...first,
    id: "s2",
    excerpt: "Store flat.",
    section: "Handling",
  };
  const separate = { ...sources[1], date: first.date };
  await setup(async () =>
    Response.json({
      ...answer,
      lead: "The first sheet was ivory.",
      lead_sources: [first.id, next.id, separate.id],
      sources: [first, next, separate],
    }),
  );
  click("What changed in the paper colour?");
  await screen.findByText("The first sheet was ivory.");
  const group = screen.getByRole("group", { name: /March order/ });
  expect(
    within(group).getAllByRole("button", { name: /Passage/ }),
  ).toHaveLength(2);
  expect(screen.getAllByRole("button", { name: /View source/ })).toHaveLength(
    3,
  );
  const control = screen.getByText("View evidence");
  expect(control.closest("details")!.open).toBe(false);
  fireEvent.click(control);
  expect(control.closest("details")!.open).toBe(true);
  expect(screen.getByText("Reason for visit")).toBeTruthy();
  expect(screen.getByText("Handling")).toBeTruthy();
  expect(
    within(group)
      .getByRole("button", { name: /Passage 2 of 2/ })
      .getAttribute("data-source"),
  ).toBe("s2");
});

test("prior replies stay readable while only questions and source references travel with a follow-up", async () => {
  let turn = 0;
  const log = await setup(async () =>
    Response.json({
      ...answer,
      state: "supported",
      lead: "Answer " + ++turn,
      sources: [sources[0]],
      lead_sources: ["s0"],
      suggested_question: "",
      uncertainty: "",
    }),
  );
  click("What changed in the paper colour?");
  await screen.findByText("Answer 1");
  for (let i = 2; i <= 5; i++) {
    fill(screen.getByRole("searchbox"), "Follow-up " + i);
    click("Ask my records");
    await screen.findByText("Answer " + i);
  }
  expect(screen.getAllByRole("button", { name: /View source/ })).toHaveLength(
    5,
  );
  expect(screen.getByText("Answer 1").closest("details")).toBeNull();
  const body = log.filter((x) => x.path === "ask").at(-1)!.body;
  expect(body.history).toEqual(["What changed in the paper colour?", "Follow-up 2", "Follow-up 3", "Follow-up 4"]);
  expect(body.prior_sources).toEqual([["s0"], ["s0"], ["s0"], ["s0"]]);
  expect(JSON.stringify(body)).not.toContain("Answer 1");
  click("New question");
  expect(screen.queryByText("Answer 1")).toBeNull();
  click("Where are my pencils?");
  await screen.findByText("Answer 6");
  expect(
    log.filter((x) => x.path === "ask").at(-1)!.body.prior_sources,
  ).toEqual([]);
});

test("an unknown answer invites a follow-up without automatically opening a doctor form", async () => {
  await setup(async () =>
    Response.json({
      ...answer,
      condition: "unknown",
      state: "unclear",
      lead: "Which month do you mean?",
      sources: [],
      suggested_question: "Paper?",
      uncertainty: "",
    }),
  );
  click("Where are my pencils?");
  await screen.findByText("Which month do you mean?");
  expect(screen.queryByText("Save for my visit")).toBeNull();
  expect(screen.getByRole("searchbox")).toBeTruthy();
  click("Add a question for my visit");
  expect(screen.getByDisplayValue("Paper?")).toBeTruthy();
});
