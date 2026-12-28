import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import Page from './page';
const { selection } = vi.hoisted(() => ({ selection: vi.fn() }));
vi.mock('@/lib/AccountSelection', () => ({ useAccountSelection: selection }));
vi.mock('@/components/perks/PerksWorkspace', () => ({ PerksWorkspace: ({ context }: { context: { accountId: string } }) => <p>Perks for {context.accountId}</p> }));
it('requires a verified selected account before opening its preference workspace', () => {
  selection.mockReturnValue({ selected: null, loading: false });
  const view = render(<Page />);
  expect(screen.getByText('Select a verified account to plan perk preferences.')).toBeDefined();
  selection.mockReturnValue({ selected: { key: 'worker:a', account_id: 'a', instance: 'Air82' }, loading: false });
  view.rerender(<Page />);
  expect(screen.getByText('Perks for a')).toBeDefined();
});
