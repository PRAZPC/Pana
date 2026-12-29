// @vitest-environment jsdom
import { test, expect, vi, afterEach } from "vitest";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { Ask } from "./Ask";
import { App } from "./App";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function props() {
  return {
    status: {
      case: "2026-12-28",
      demo: false,
      model: "ready",
      appointment: null,
      version: [0, 0],
    },
    busy: false,
    stop: vi.fn(),
    ask: vi.fn(),
    type: vi.fn(),
    visit: vi.fn(),
    open: vi.fn(),
    count: 0,
    saved: 0,
    input: "new question",
  };
}
test("empty and submit", () => {
  const p = props();
  render(<Ask {...p} />);
  screen.getByText("No records imported yet");
  fireEvent.click(screen.getByText("Ask my records"));
  expect(p.ask).toHaveBeenCalledWith("new question");
  fireEvent.click(screen.getByText("What changed in my medicines?"));
  expect(p.ask).toHaveBeenCalledTimes(2);
});
test("busy prevents duplicate requests", () => {
  render(<Ask {...props()} busy />);
  expect((screen.getByText("Checking…") as HTMLButtonElement).disabled).toBe(
    true,
  );
  screen.getByRole("status");
});
test("missing model still allows browsing", () => {
  const p = props();
  p.status.model = "missing";
  render(<Ask {...p} />);
  fireEvent.click(screen.getByText("My documents"));
  expect(p.open).toHaveBeenCalled();
});
test("connection failure is announced", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("Local error")));
  render(<App />);
  await screen.findByRole("alert");
});
