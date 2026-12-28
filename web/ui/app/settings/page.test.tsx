import { render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import SingleSettingsPage from './page';

vi.mock('@/components/TelegramSettings', () => ({
  TelegramSettings: ({ mode }: { mode: string }) => <div>Telegram settings: {mode}</div>,
}));

it('keeps Telegram settings and provides Errors in Diagnostics', () => {
  render(<SingleSettingsPage />);
  expect(screen.getByText('Telegram settings: single')).toBeInTheDocument();
  const diagnostics = screen.getByRole('region', { name: 'Diagnostics' });
  expect(diagnostics).toHaveAttribute('id', 'diagnostics');
  expect(within(diagnostics).getByRole('link', { name: /Errors/ })).toHaveAttribute('href', '/errors/');
});
