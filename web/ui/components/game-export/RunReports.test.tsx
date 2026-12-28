import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { RunReports } from './RunReports';
import type { ExportBattle } from '@/lib/gameExport';

vi.mock('./RunReportContent', () => ({ RunReportContent: ({ run }: { run: ExportBattle }) => <p>Report details {run.id}</p> }));
const reports: ExportBattle[] = Array.from({ length: 12 }, (_, index) => ({
  id: `run-${index}`, account_id: 'A', exported_at: 2000, battle_at: 1000 + index,
  tier: index % 2 + 1, wave: index + 100, coins: index * 1000, cells: index, elapsed_seconds: 3600,
}));

test('Overview shows only the three most recent reports from the selected account', () => {
  render(<RunReports accountId="A" runs={[...reports, { ...reports[0], id: 'foreign', account_id: 'B', wave: 9999 }]} compact />);
  expect(screen.getAllByRole('link', { name: /^Open Tier/ })).toHaveLength(3);
  expect(screen.getByRole('link', { name: /wave 111 report/ })).toBeInTheDocument();
  expect(screen.queryByRole('link', { name: /wave 108 report/ })).not.toBeInTheDocument();
  expect(screen.queryByText(/9,999/)).not.toBeInTheDocument();
});

test('a read-only report opens inside a disabled runtime fieldset and closes with Escape', async () => {
  render(<fieldset disabled><RunReports accountId="A" runs={reports} compact /></fieldset>);
  const trigger = screen.getByRole('link', { name: /wave 111 report/ });
  trigger.focus();
  fireEvent.click(trigger);
  const dialog = await screen.findByRole('dialog');
  expect(within(dialog).getByText('Report details run-11')).toBeInTheDocument();
  fireEvent.keyDown(dialog, { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  await waitFor(() => expect(trigger).toHaveFocus());
});

test('report Back and X close, while adjacent navigation retains stable report IDs after a refresh', async () => {
  const view = render(<RunReports accountId="A" runs={reports} compact />);
  fireEvent.click(screen.getByRole('link', { name: /wave 110 report/ }));
  const dialog = await screen.findByRole('dialog');
  expect(within(dialog).getByText('Report details run-10')).toBeInTheDocument();
  view.rerender(<RunReports accountId="A" runs={[{ ...reports[0], id: 'new', battle_at: 3000 }, ...reports]} compact />);
  expect(within(dialog).getByText('Report details run-10')).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Previous completed run' }));
  expect(within(dialog).getByText('Report details run-9')).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Back to Overview' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  fireEvent.click(screen.getByRole('link', { name: /wave 111 report/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Close run report' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
});

test('full-screen history is paged, filterable, and retains its tier when returning from a report', async () => {
  render(<RunReports accountId="A" runs={reports} compact />);
  fireEvent.click(screen.getByRole('link', { name: 'View all runs' }));
  const dialog = await screen.findByRole('dialog');
  expect(within(dialog).getAllByRole('link', { name: /^Open Tier/ })).toHaveLength(8);
  expect(within(dialog).getByText('1–8 of 12')).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Next page' }));
  expect(within(dialog).getByText('9–12 of 12')).toBeInTheDocument();
  fireEvent.change(within(dialog).getByRole('combobox', { name: 'Tier' }), { target: { value: '1' } });
  expect(within(dialog).getByText('1–6 of 6')).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole('link', { name: /wave 110 report/ }));
  expect(within(dialog).getByText('Report details run-10')).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Previous completed run' }));
  expect(within(dialog).getByText('Report details run-8')).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Back to Run history' }));
  expect(within(dialog).getByRole('combobox', { name: 'Tier' })).toHaveValue('1');
  expect(within(dialog).getByText('1–6 of 6')).toBeInTheDocument();
});

test('changing accounts or removing a selected report closes its modal instead of retaining old details', async () => {
  const view = render(<RunReports accountId="A" runs={reports} compact />);
  fireEvent.click(screen.getByRole('link', { name: /wave 111 report/ }));
  await screen.findByRole('dialog');
  view.rerender(<RunReports accountId="B" runs={reports} compact />);
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(screen.queryByText(/Report details/)).not.toBeInTheDocument();
  view.rerender(<RunReports accountId="A" runs={reports} compact />);
  fireEvent.click(screen.getByRole('link', { name: /wave 111 report/ }));
  await screen.findByRole('dialog');
  view.rerender(<RunReports accountId="A" runs={reports.slice(0, 11)} compact />);
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  view.rerender(<RunReports accountId="A" runs={reports} compact />);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

test('inline history remains bounded and distinguishes no reports from missing account identity', () => {
  const view = render(<RunReports accountId="A" runs={reports} />);
  expect(screen.getAllByRole('link', { name: /^Open Tier/ })).toHaveLength(8);
  view.rerender(<RunReports accountId="A" runs={[]} />);
  expect(screen.getByText('No completed reports imported yet.')).toBeInTheDocument();
  view.rerender(<RunReports accountId={null} runs={reports} />);
  expect(screen.getByText('Select a verified account to view its completed reports.')).toBeInTheDocument();
});

test('locked inline history can expand into an interactive history browser', async () => {
  render(<fieldset disabled><RunReports accountId="A" runs={reports} /></fieldset>);
  fireEvent.click(screen.getByRole('link', { name: 'View all runs' }));
  const dialog = await screen.findByRole('dialog');
  const tier = within(dialog).getByRole('combobox', { name: 'Tier' });
  expect(tier).toBeEnabled();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Next page' }));
  expect(within(dialog).getByText('9–12 of 12')).toBeInTheDocument();
  fireEvent.change(tier, { target: { value: '1' } });
  expect(within(dialog).getByText('1–6 of 6')).toBeInTheDocument();
});
