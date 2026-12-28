'use client';
import { useAccountSelection } from '@/lib/AccountSelection';
import { PerksWorkspace } from '@/components/perks/PerksWorkspace';
export default function PerksPage(): React.JSX.Element {
  const { selected, loading } = useAccountSelection();
  if (loading) return <p role="status">Loading account…</p>;
  if (!selected?.account_id) return <p role="status">Select a verified account to plan perk preferences.</p>;
  return <PerksWorkspace key={`${selected.key}:${selected.account_id}:${selected.instance ?? ''}`}
    context={{ scope: selected.key, accountId: selected.account_id }} targetId={selected.instance ?? null} />;
}
