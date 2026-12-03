import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import fixture from "../test/report.fixture.json";
import { App } from "./App";

function serve(body: unknown, ok = true) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve({ ok, status: ok ? 200 : 404, json: () => Promise.resolve(body) })),
  );
}

afterEach(() => vi.unstubAllGlobals());

test("leads with the spam result and the gates", async () => {
  serve(fixture);
  render(<App />);
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent(/Spam delivered fell/);
  expect(screen.getByRole("list", { name: /Release gates/ })).toBeInTheDocument();
});

test("shows what attackers switched to against each design", async () => {
  serve(fixture);
  render(<App />);
  await screen.findByRole("heading", { level: 1 });
  await userEvent.click(screen.getByRole("button", { name: "Against the status quo" }));
  expect(screen.getAllByText(/Campaign \d+/).length).toBeGreaterThan(0);
});

test("lists every design and the agent's checks", async () => {
  serve(fixture);
  render(<App />);
  await screen.findByRole("heading", { level: 1 });
  expect(screen.getByRole("table", { name: /Every design/ })).toBeInTheDocument();
  expect(screen.getByText(/real signups blocked behind the checks/)).toBeInTheDocument();
});

test("a missing report offers a retry", async () => {
  serve({}, false);
  render(<App />);
  expect(await screen.findByRole("alert")).toHaveTextContent("aag report");
  expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
});
