import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { Sidebar } from "./Sidebar";
const state = vi.hoisted(() => ({ pathname: "/", errors: vi.fn() }));
vi.mock("next/navigation", () => ({ usePathname: () => state.pathname }));
vi.mock("@/lib/AccountSelection", () => ({ useAccountSelection: () => ({ selected: { key: "worker:A", running: true } }) }));
vi.mock("@/lib/api", () => ({ fetchErrors: state.errors }));
vi.mock("@/lib/useEventStream", () => ({ useConnected: () => true }));
vi.mock("@/components/ThemeToggle", () => ({ ThemeToggle: () => <button>Theme</button> }));
beforeEach(() => { state.pathname = "/"; vi.clearAllMocks(); state.errors.mockReturnValue(new Promise(() => {})); });

test.each(["/", "/fleet/reroll/", "/fleet/reroll/labs/", "/fleet/state/"])("primary navigation stays available at %s without a mode switch", async pathname => {
  state.pathname = pathname;
  render(<Sidebar />);
  for (const [name, href] of [
    ["Overview", "/"], ["Runs", "/runs/"], ["Stats", "/stats/"],
    ["Ledger", "/ledger/"], ["Account", "/account/"], ["Workshop", "/workshop/"],
    ["Labs", "/labs/"], ["History", "/history/"], ["Milestones", "/milestones/"],
    ["Director", "/director/"], ["Cards", "/cards/"], ["Strategy Studio", "/strategy/"],
    ["Planner", "/planner/"], ["Farming", "/farming/"], ["Perks", "/perks/"], ["Ultimate Weapons", "/ultimate-weapons/"], ["Control", "/control/"], ["Settings", "/settings/"], ["Guide", "/guide/"],
  ]) expect(screen.getByRole("link", { name })).toHaveAttribute("href", href);
  expect(screen.queryByLabelText("Workspace")).not.toBeInTheDocument();
  expect(screen.queryByText(/single emulator|reroll fleet|fleet workspace|emulator workspace/i)).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Fleet Live" })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Errors" })).not.toBeInTheDocument();
  expect(screen.getAllByText("live")).toHaveLength(2);
  await waitFor(() => expect(state.errors).toHaveBeenCalledWith(100));
});

test.each(["/settings/", "/labs/", "/history/", "/cards/", "/workshop/"])("primary page %s has one active navigation link", pathname => {
  state.pathname = pathname;
  render(<Sidebar />);
  const current = screen.getAllByRole("link").filter(link => link.getAttribute("aria-current") === "page");
  expect(current).toHaveLength(1);
  expect(current[0]).toHaveAttribute("href", pathname);
});

test("account errors point to Settings diagnostics without a primary Errors link", async () => {
  state.errors.mockResolvedValue([{}, {}]);
  render(<Sidebar />);
  await waitFor(() => expect(screen.getByRole("link", { name: /^Settings/ })).toHaveTextContent("Settings2"));
  expect(screen.getByRole("link", { name: "2 errors" })).toHaveAttribute("href", "/settings/#diagnostics");
  expect(screen.queryByRole("link", { name: /^Errors/ })).not.toBeInTheDocument();
  expect(screen.getAllByRole("link").some(link => link.getAttribute("href") === "/errors/")).toBe(false);
});

test("phone menu names the current page, toggles the list, and closes on navigation", () => {
  state.pathname = "/runs/";
  const view = render(<Sidebar />);
  const toggle = screen.getByRole("button", { name: "Open menu" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(toggle.nextElementSibling).toHaveTextContent("Runs");
  expect(document.getElementById("nav-panel")).toHaveClass("hidden");
  fireEvent.click(toggle);
  expect(screen.getByRole("button", { name: "Close menu" })).toHaveAttribute("aria-expanded", "true");
  expect(document.getElementById("nav-panel")).not.toHaveClass("hidden");
  state.pathname = "/stats/";
  view.rerender(<Sidebar />);
  expect(screen.getByRole("button", { name: "Open menu" })).toHaveAttribute("aria-expanded", "false");
});
