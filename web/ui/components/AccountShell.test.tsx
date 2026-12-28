import { render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { AccountShell } from "./AccountShell";

const state = vi.hoisted(() => ({ pathname: "/", selected: null as null | {
  key: string; account_id: string | null; instance: string | null;
  kind: "worker" | "unattributed"; running: boolean; dashboard_url: string | null;
} }));
vi.mock("next/navigation", () => ({ usePathname: () => state.pathname }));
vi.mock("next/link", () => ({ default: ({ children, href }: { children: React.ReactNode; href: string }) =>
  <a href={href}>{children}</a> }));
vi.mock("@/lib/AccountSelection", () => ({ useAccountSelection: () => ({
  accounts: state.selected ? [state.selected] : [], selected: state.selected,
  loading: false, error: null, choose: vi.fn(),
}) }));
vi.mock("./RuntimeGate", () => ({ RuntimeGate: ({ children }: { children: React.ReactNode }) =>
  <div data-testid="runtime">{children}</div> }));
vi.mock("./EmulatorRecovery", () => ({ EmulatorRecovery: () => <p>Emulator choices</p> }));
vi.mock("./LegacyWorkspaceRedirect", () => ({ LegacyWorkspaceRedirect: ({ destination }: { destination: string }) =>
  <p>Opening {destination}</p> }));

beforeEach(() => { state.pathname = "/"; state.selected = null; });

test("empty dashboard offers account selection without modes or old live data", () => {
  render(<AccountShell><p>old live data</p></AccountShell>);
  expect(screen.getByText("No account selected")).toBeInTheDocument();
  expect(screen.queryByText("old live data")).not.toBeInTheDocument();
  expect(screen.getByText("Emulator choices")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /reroll/i })).not.toBeInTheDocument();
});

test("single settings remains available without a selected account", () => {
  state.pathname = "/settings/";
  state.selected = null;
  render(<AccountShell><p>Telegram settings</p></AccountShell>);
  expect(screen.getByText("Telegram settings")).toBeInTheDocument();
  expect(screen.queryByText("No account selected")).not.toBeInTheDocument();
});

test("the strategy guide remains readable without a selected account", () => {
  state.pathname = "/strategy/guide/";
  render(<AccountShell><p>Strategy guide</p></AccountShell>);
  expect(screen.getByText("Strategy guide")).toBeInTheDocument();
  expect(screen.queryByText("No account selected")).not.toBeInTheDocument();
});

test("archived account shows history but blocks live content", () => {
  state.pathname = "/control/";
  state.selected = { key: "worker:Air18", account_id: "ABC12345", instance: "Air18",
    kind: "worker", running: false, dashboard_url: null };
  render(<AccountShell><p>private data</p></AccountShell>);
  expect(screen.getByText("No live bot for this account")).toBeInTheDocument();
  expect(screen.queryByText("private data")).not.toBeInTheDocument();
});

test("the overview shows saved evidence for a stopped account", () => {
  state.selected = { key: "worker:Air18", account_id: "ABC12345", instance: "Air18",
    kind: "worker", running: false, dashboard_url: null };
  render(<AccountShell><p>saved account overview</p></AccountShell>);
  expect(screen.getByText("saved account overview")).toBeInTheDocument();
  expect(screen.queryByText("No live bot for this account")).not.toBeInTheDocument();
  expect(screen.queryByTestId("runtime")).not.toBeInTheDocument();
});

test("archived history renders under account selector", () => {
  state.pathname = "/runs/";
  state.selected = { key: "unattributed", account_id: null, instance: null,
    kind: "unattributed", running: false, dashboard_url: null };
  render(<AccountShell><p>scoped runs</p></AccountShell>);
  expect(screen.getByText("scoped runs")).toBeInTheDocument();
  expect(screen.queryByTestId("runtime")).not.toBeInTheDocument();
  expect(screen.getByRole("option", { name: "Unattributed history" })).toBeInTheDocument();
});

test("a running account on another worker opens its own dashboard", () => {
  state.pathname = "/control/";
  state.selected = { key: "worker:Air18", account_id: "ABC12345", instance: "Air18",
    kind: "worker", running: true, dashboard_url: "http://127.0.0.1:10018/" };
  render(<AccountShell><p>main process live data</p></AccountShell>);
  expect(screen.queryByText("main process live data")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Open worker dashboard" })).toHaveAttribute(
    "href", "http://127.0.0.1:10018/");
  expect(screen.getByRole("link", { name: "Open worker Strategy" })).toHaveAttribute(
    "href", "http://127.0.0.1:10018/strategy/");
});

test("the remote worker overview renders without the host runtime gate", () => {
  state.selected = { key: "worker:Air18", account_id: "ABC12345", instance: "Air18",
    kind: "worker", running: true, dashboard_url: "http://127.0.0.1:10018/" };
  render(<AccountShell><p>scoped worker overview</p></AccountShell>);
  expect(screen.getByText("scoped worker overview")).toBeInTheDocument();
  expect(screen.queryByTestId("runtime")).not.toBeInTheDocument();
});

test("the local running worker overview retains its runtime gate", () => {
  state.selected = { key: "worker:Air18", account_id: "ABC12345", instance: "Air18",
    kind: "worker", running: true, dashboard_url: `${window.location.origin}/` };
  render(<AccountShell><p>local account overview</p></AccountShell>);
  expect(screen.getByTestId("runtime")).toHaveTextContent("local account overview");
});

for (const [pathname, destination] of [["/fleet/reroll", "/"], ["/fleet/reroll/", "/"],
  ["/fleet/reroll/strategies/", "/strategy/"], ["/fleet/reroll/progression/", "/milestones/"],
  ["/fleet/reroll/history/", "/history/"], ["/fleet/reroll/settings/", "/settings/"]]) {
  test(`old workspace ${pathname} redirects before mounting fleet content`, () => {
    state.pathname = pathname;
    render(<AccountShell><p>fleet content</p></AccountShell>);
    expect(screen.queryByRole("combobox", { name: "Game account" })).not.toBeInTheDocument();
    expect(screen.queryByText("fleet content")).not.toBeInTheDocument();
    expect(screen.getByText(`Opening ${destination}`)).toBeInTheDocument();
    expect(screen.queryByTestId("runtime")).not.toBeInTheDocument();
  });
}

test("similar route prefix retains the single-account shell", () => {
  state.pathname = "/fleet/rerolling/";
  render(<AccountShell><p>content</p></AccountShell>);
  expect(screen.getByRole("combobox", { name: "Game account" })).toBeInTheDocument();
});

test("the old fleet tracker redirects to the default overview", () => {
  state.pathname = "/fleet/state/";
  render(<AccountShell><p>fleet columns</p></AccountShell>);
  expect(screen.queryByText("fleet columns")).not.toBeInTheDocument();
  expect(screen.getByText("Opening /")).toBeInTheDocument();
  expect(screen.queryByLabelText("Game account")).not.toBeInTheDocument();
});

test.each(["/labs/", "/history/", "/runs/"])("%s reads the selected account's report without requiring local controls", pathname => {
  state.pathname = pathname;
  state.selected = { key: "worker:Air18", account_id: "ABC12345", instance: "Air18",
    kind: "worker", running: true, dashboard_url: "http://127.0.0.1:10018/" };
  render(<AccountShell><p>Selected report</p></AccountShell>);
  expect(screen.getByText("Selected report")).toBeInTheDocument();
  expect(screen.getByRole("combobox", { name: "Game account" })).toBeInTheDocument();
  expect(screen.queryByTestId("runtime")).not.toBeInTheDocument();
});
test('Cards is readable for an archived account',()=>{
 state.pathname='/cards/';state.selected={key:'worker:old',account_id:'old',instance:'old',kind:'worker',running:false,dashboard_url:null};
 render(<AccountShell><p>Archived Cards evidence</p></AccountShell>);
 expect(screen.getByText('Archived Cards evidence')).toBeInTheDocument();
 expect(screen.queryByText('No live bot for this account')).not.toBeInTheDocument();
});

test.each([true, false])("Workshop is readable for remote or stopped accounts: %s", running => {
 state.pathname = "/workshop/";
 state.selected = { key: "worker:A", account_id: "A", instance: "A", kind: "worker", running, dashboard_url: "http://127.0.0.1:10082/" };
 render(<AccountShell><p>Selected Workshop</p></AccountShell>);
 expect(screen.getByText("Selected Workshop")).toBeInTheDocument();
 expect(screen.queryByTestId("runtime")).not.toBeInTheDocument();
});


test.each([true, false])("remote Control links directly to the selected worker when running=%s", running => {
  state.pathname = "/control/";
  state.selected = { key: "worker:Air82", account_id: "ABC12345", instance: "Air82",
    kind: "worker", running, dashboard_url: "http://127.0.0.1:10082/" };
  render(<AccountShell><p>host controls</p></AccountShell>);
  expect(screen.queryByText("host controls")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Bot controls" })).toHaveAttribute("href", "http://127.0.0.1:10082/control/");
});

test("a registered stopped worker can reach its local bot controls", () => {
  state.pathname = "/control/";
  state.selected = { key: "worker:Air82", account_id: "ABC12345", instance: "Air82",
    kind: "worker", running: false, dashboard_url: `${window.location.origin}/` };
  render(<AccountShell><p>worker controls</p></AccountShell>);
  expect(screen.getByText("worker controls")).toBeInTheDocument();
  expect(screen.getByTestId("runtime")).toBeInTheDocument();
});

test("unattributed history cannot unlock stopped local bot controls", () => {
  state.pathname = "/control/";
  state.selected = { key: "unattributed", account_id: null, instance: null,
    kind: "unattributed", running: false, dashboard_url: `${window.location.origin}/` };
  render(<AccountShell><p>host controls</p></AccountShell>);
  expect(screen.queryByText("host controls")).not.toBeInTheDocument();
  expect(screen.getByText("No live bot for this account")).toBeInTheDocument();
});

 test.each(['/planner/','/farming/','/perks/','/ultimate-weapons/'])('progression page %s remains readable for a stopped account',pathname=>{
 state.pathname=pathname;state.selected={key:'worker:Air82',account_id:'A',instance:'Air82',kind:'worker',running:false,dashboard_url:null};
 render(<AccountShell><p>Progression evidence</p></AccountShell>);
 expect(screen.getByText('Progression evidence')).toBeInTheDocument();
 expect(screen.queryByTestId('runtime')).not.toBeInTheDocument();
});
