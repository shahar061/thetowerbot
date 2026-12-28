import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { DEFAULT_RULES, type LabsRow } from "@/lib/labs";
import { StrategyRules } from "./StrategyRules";

const row = { worker: "Air_38", account_id: "a", strategy_name: "x", read_at: 1, wallet: { coins: 1000, gems: 60 }, state: "ok",
  reason: null, recent: [], plan: { wallet_coins: 1000, jar: 200, slots: [{ slot: 1,
    now: { state: "idle", level: 2, completes_at: null, overdue_seconds: null, read_at: 1, stale: false },
    next: { lab_id: "labs.game-speed", name: "Game Speed", level: 2, price: 2500, seconds: 9000 },
    covered: false, automated: true, why: [], note: null }],
    gems: { wallet: 60, next: null, price: null, have: 60, need: null, automated: false, why: [], steps: [] } } } as LabsRow;

test("four sections, each rule tagged Live or Planned, safety rules locked", () => {
  render(<StrategyRules rules={DEFAULT_RULES} locked={false} rows={[]} labList={false} onChange={vi.fn()} />);
  for (const name of ["Coins: Workshop vs Labs", "Labs", "Gems", "Fixed safety rules"])
    expect(screen.getByRole("group", { name })).toBeInTheDocument();
  expect(within(screen.getByRole("group", { name: "Coins: Workshop vs Labs" })).getAllByText("Live").length).toBe(3);
  expect(within(screen.getByRole("group", { name: "Labs" })).getAllByText("Planned").length).toBeGreaterThan(0);
  expect(screen.getByRole("group", { name: "Fixed safety rules" })).toHaveTextContent("Never rush a lab with gems");
});

test("changing the sharing mode reports new rules and keeps the rest", () => {
  const onChange = vi.fn();
  render(<StrategyRules rules={DEFAULT_RULES} locked={false} rows={[]} labList={false} onChange={onChange} />);
  fireEvent.change(screen.getByLabelText("Lab share mode"), { target: { value: "save_pct" } });
  expect(onChange).toHaveBeenCalledWith({ ...DEFAULT_RULES, coins: { ...DEFAULT_RULES.coins, lab_share: { mode: "save_pct", pct: 10 } } });
  fireEvent.click(screen.getByLabelText("Start labs automatically"));
  expect(onChange.mock.calls.at(-1)![0].labs.auto_start).toBe(false);
});

test("game auto research can be enabled or disabled without changing the bot start policy", () => {
  const onChange = vi.fn();
  const rules = { ...DEFAULT_RULES, labs: { ...DEFAULT_RULES.labs, auto_start: false } };
  render(<StrategyRules rules={rules} locked={false} rows={[]} labList={false} onChange={onChange} />);
  const control = screen.getByRole("combobox", { name: "Auto research next level" });
  expect(control).toHaveValue("unchanged");
  expect(within(control).getByRole("option", { name: "Leave game setting unchanged" })).toBeInTheDocument();
  fireEvent.change(control, { target: { value: "enabled" } });
  expect(onChange).toHaveBeenLastCalledWith({ ...rules, labs: { ...rules.labs, native_repeat: "enabled" } });
  fireEvent.change(control, { target: { value: "disabled" } });
  expect(onChange).toHaveBeenLastCalledWith({ ...rules, labs: { ...rules.labs, native_repeat: "disabled" } });
});

test("a template's rules are read-only", () => {
  render(<StrategyRules rules={DEFAULT_RULES} locked rows={[]} labList={false} onChange={vi.fn()} />);
  expect(screen.getByLabelText("Lab share mode")).toBeDisabled();
  expect(screen.getByLabelText("Keep gems")).toBeDisabled();
  expect(screen.getByRole("combobox", { name: "Auto research next level" })).toBeDisabled();
});

test("previews the wallet split for the selected emulator", () => {
  const saving = { ...DEFAULT_RULES, coins: { ...DEFAULT_RULES.coins, lab_share: { mode: "save_pct" as const, pct: 20 } } };
  const { rerender } = render(<StrategyRules rules={saving} locked={false} rows={[row]} labList={false} onChange={vi.fn()} />);
  const preview = screen.getByRole("complementary", { name: "Wallet split preview" });
  expect(preview).toHaveTextContent("Lab jar 200 / 2500 coins");
  expect(preview).toHaveTextContent("Workshop may spend 800 coins");
  const first = { ...DEFAULT_RULES, coins: { ...DEFAULT_RULES.coins, lab_share: { mode: "labs_first" as const, pct: 25 } } };
  rerender(<StrategyRules rules={first} locked={false} rows={[row]} labList={false} onChange={vi.fn()} />);
  expect(screen.getByRole("complementary", { name: "Wallet split preview" })).toHaveTextContent("Workshop paused until Game Speed starts");
});

test("just in time shows save windows and filler fields", () => {
  const onChange = vi.fn();
  const rules = { ...DEFAULT_RULES, coins: { ...DEFAULT_RULES.coins, lab_share: { mode: "just_in_time" as const, pct: 25 } } };
  render(<StrategyRules rules={rules} locked={false} rows={[]} labList onChange={onChange} />);
  fireEvent.change(screen.getByLabelText("Save window S+ (hours)"), { target: { value: "96" } });
  expect(onChange).toHaveBeenLastCalledWith({ ...rules, labs: { ...rules.labs,
    saving: { ...rules.labs.saving, window_hours: { ...rules.labs.saving.window_hours, "S+": 96 } } } });
  expect(screen.getByLabelText("Filler max price (% of wallet)")).toHaveValue(10);
  expect(screen.getByLabelText("Filler minimum length (hours)")).toHaveValue(1);
});

test("just in time is offered only for a ranked lab list lane", () => {
  const { rerender } = render(<StrategyRules rules={DEFAULT_RULES} locked={false} rows={[]} labList={false} onChange={vi.fn()} />);
  const option = (): HTMLOptionElement => within(screen.getByLabelText("Lab share mode"))
    .getByRole("option", { name: /Just in time/ }) as HTMLOptionElement;
  expect(option()).toBeDisabled();
  expect(option()).toHaveTextContent("needs a ranked lab list");
  rerender(<StrategyRules rules={DEFAULT_RULES} locked={false} rows={[]} labList onChange={vi.fn()} />);
  expect(option()).toBeEnabled();
});

test("general lab reserve is editable and previews savings without a goal while automatic starts are paused", () => {
  const onChange = vi.fn();
  const rules = { ...DEFAULT_RULES, labs: { ...DEFAULT_RULES.labs, auto_start: false },
    coins: { ...DEFAULT_RULES.coins, lab_share: { mode: "reserve_pct" as const, pct: 30 } } };
  render(<StrategyRules rules={rules} locked={false} rows={[row]} labList={false} onChange={onChange} />);
  expect(screen.getByRole("combobox", { name: "Lab share mode" })).toHaveValue("reserve_pct");
  expect(screen.getByRole("option", { name: "General lab reserve" })).toBeEnabled();
  fireEvent.change(screen.getByLabelText("Lab share percent"), { target: { value: "45" } });
  expect(onChange).toHaveBeenLastCalledWith({ ...rules,
    coins: { ...rules.coins, lab_share: { mode: "reserve_pct", pct: 45 } } });
  const preview = screen.getByRole("complementary", { name: "Wallet split preview" });
  expect(preview).toHaveTextContent("General lab reserve 200 coins");
  expect(preview).toHaveTextContent("Workshop may spend 800 coins");
  expect(preview).not.toHaveTextContent("/ ?");
  expect(screen.getByText(/Saves a share of each completed run/)).toHaveTextContent(/automatic lab starts are paused/);
});
