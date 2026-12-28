import type { ExportPerks, ExportReportPerks } from '@/lib/gameExport';
import { ArrowLeftRight, CircleHelp, Sparkles, Zap } from 'lucide-react';
import { perkPresentation } from '@/lib/perkPresentation';

const TYPE_ICONS = { standard: Sparkles, ultimate_weapon: Zap, trade_off: ArrowLeftRight, unknown: CircleHelp };

type RunPerksProps = { mode: 'historical'; perks?: ExportReportPerks | null }
  | { mode: 'current'; perks?: ExportPerks | null; observedWave?: number | null; exportedAt?: number | null; active?: boolean | null };

export function RunPerks(props: RunPerksProps): React.JSX.Element {
  const { perks } = props;
  const historical = props.mode === 'historical';
  const observedWave = props.mode === 'historical' ? props.perks?.observed_wave : props.observedWave;
  const observedAt = props.mode === 'historical' ? props.perks?.observed_at : props.exportedAt;
  const picks = perks?.picks.map(pick => ({ pick, presentation: perkPresentation(pick) })) ?? [];
  return <section className="rr-card rr-perks" aria-label={historical ? 'Run perk observations' : 'Current battle perks'}>
    <div className="rr-card-heading"><div><h3>{historical ? 'Recorded perk picks' : 'Current battle perks'}</h3>
      {props.mode === 'current' && <p>{props.active == null ? 'Battle status unknown at export' : props.active ? 'Active at export' : 'No active battle at export'}</p>}
      {historical && perks && <p>Matched from game exports</p>}
    </div></div>
    {(perks || props.mode === 'current') && <div className="rr-perk-observation">
      <p>{observedWave == null ? 'Observed wave unknown' : `Observed through wave ${observedWave.toLocaleString()}`}</p>
      <p>{historical ? 'Observed' : 'Exported'} {observedAt == null ? 'at an unknown time' : <time dateTime={new Date(observedAt * 1000).toISOString()}>{new Date(observedAt * 1000).toLocaleString()}</time>}</p>
    </div>}
    {!perks ? <div className="rr-empty-note"><p>{historical ? 'No perk observations matched to this run' : 'Perk observations unavailable for this export'}</p>
      <p>Perk picks will appear as matching game exports are collected.</p></div> : <>
      {picks.length ? <><p className="rr-hint">{picks.length.toLocaleString()} recorded {picks.length === 1 ? 'pick' : 'picks'}{perks.reported_count == null ? ' · Reported count unknown' : perks.reported_count !== picks.length ? ` · ${perks.reported_count.toLocaleString()} reported` : ''}</p>
        <ol className="rr-perk-picks" aria-label="Recorded perk picks">{picks.map(({ pick, presentation }, index) => {
          const Icon = TYPE_ICONS[presentation.kind];
          return <li key={index} className={`rr-perk-pick rr-perk-${presentation.kind}`}>
            <div className="rr-perk-card-heading"><span className="rr-perk-type"><Icon size={12} aria-hidden="true" />{presentation.typeLabel}</span><span className="rr-perk-wave">Wave {pick.wave.toLocaleString()}</span></div>
            <span className="rr-perk-name">{pick.name?.trim() || 'Unknown perk'}</span>
            {presentation.effects.length ? <div className="rr-perk-effects">
              {presentation.base && <span className="rr-perk-base">Base effect</span>}
              {presentation.effects.map((effect, effectIndex) => <span key={effect} className={effectIndex > 0 ? 'rr-perk-penalty' : 'rr-perk-benefit'}>{effect}</span>)}
            </div> : <p className="rr-perk-unavailable">Details unavailable</p>}
          </li>;
        })}</ol>
        {picks.some(({ presentation }) => presentation.base) && <p className="rr-perk-caution">Base effects exclude research bonuses.</p>}
      </> : <p className="rr-empty-note">{perks.complete ? 'No perks picked at this observation' : 'No readable perk picks in this observation'}</p>}
      {!perks.complete && <p className="rr-perk-caution">The exported pick list could not be confirmed complete.</p>}
      {historical && <p className="rr-perk-caution">Later picks may not have been captured</p>}
    </>}
  </section>;
}
