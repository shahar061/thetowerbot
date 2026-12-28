'use client';

import { Dialog } from '@base-ui/react/dialog';
import { ArrowLeft, ChevronLeft, ChevronRight, FileCheck2, X } from 'lucide-react';
import { useLayoutEffect, useRef, type ReactNode, type RefObject } from 'react';
import type { ExportBattle } from '@/lib/gameExport';
import { formatReportCount, formatReportDate } from '@/lib/runReports';
import { RunReportContent } from './RunReportContent';

interface Props {
  open: boolean;
  run: ExportBattle | null;
  reports: ExportBattle[];
  navigation: ExportBattle[];
  returnToHistory: boolean;
  returnLabel: string;
  finalFocus: RefObject<HTMLElement | null>;
  onSelect: (id: string | null) => void;
  onClose: () => void;
  history: ReactNode;
}

const action = 'flex min-h-10 items-center justify-center gap-2 rounded-md border px-3 py-2 text-sm hover:bg-accent disabled:opacity-35';

export function RunReportDialog({ open, run, reports, navigation, returnToHistory, returnLabel,
  finalFocus, onSelect, onClose, history }: Props): React.JSX.Element {
  const closeButton = useRef<HTMLButtonElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const historyScroll = useRef(0);
  const position = run ? navigation.findIndex(report => report.id === run.id) : -1;
  const backToHistory = run !== null && returnToHistory;
  const backLabel = backToHistory ? 'Run history' : returnLabel;
  const reportId = run?.id;

  useLayoutEffect(() => {
    if (scroller.current) scroller.current.scrollTop = reportId ? 0 : historyScroll.current;
  }, [reportId, open]);

  return <Dialog.Root open={open} onOpenChange={value => { if (!value) onClose(); }}>
    <Dialog.Portal>
      <Dialog.Backdrop className="fixed inset-0 z-[60] bg-black/60" />
      <Dialog.Popup initialFocus={closeButton} finalFocus={finalFocus}
        className="fixed inset-0 z-[70] flex h-dvh w-full min-w-0 flex-col overflow-hidden bg-background text-foreground">
        <header className="flex shrink-0 flex-wrap items-center gap-2 border-b bg-background px-3 py-3 sm:gap-4 sm:px-6">
          <button type="button" className={`${action} border-transparent`} aria-label={`Back to ${backLabel}`}
            onClick={() => backToHistory ? onSelect(null) : onClose()}><ArrowLeft size={16} aria-hidden="true" />{backLabel}</button>
          <span className="hidden flex-1 text-xs text-muted-foreground sm:block">Battle history{run ? ' / Run report' : ''}</span>
          <div className="ml-auto flex gap-2">
            {run && <>
              <button type="button" aria-label="Previous completed run" className={action} disabled={position < 0 || position >= navigation.length - 1}
                onClick={() => onSelect(navigation[position + 1].id)}><ChevronLeft size={16} aria-hidden="true" /></button>
              <button type="button" aria-label="Next completed run" className={action} disabled={position <= 0}
                onClick={() => onSelect(navigation[position - 1].id)}><ChevronRight size={16} aria-hidden="true" /></button>
            </>}
            <Dialog.Close ref={closeButton} className={action} aria-label={run ? 'Close run report' : 'Close battle history'}><X size={17} aria-hidden="true" /></Dialog.Close>
          </div>
        </header>
        <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
          onScroll={event => { if (!run) historyScroll.current = event.currentTarget.scrollTop; }}>
          <div className="mx-auto w-full max-w-6xl space-y-6 p-4 sm:p-6 lg:p-8">
            <div hidden={run !== null}>
              {!run && <div className="mb-6 space-y-2"><p className="text-xs uppercase tracking-widest text-muted-foreground">Official game reports</p>
                <Dialog.Title className="text-2xl font-semibold tracking-tight">Battle history</Dialog.Title>
                <Dialog.Description className="text-sm text-muted-foreground">Completed battles for this account. Open a row for its full report.</Dialog.Description></div>}
              {history}
            </div>
            {run && <>
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div><p className="mb-2 text-xs uppercase tracking-widest text-muted-foreground">Completed run</p>
                  <Dialog.Title className="text-2xl font-semibold tracking-tight sm:text-3xl">Tier {formatReportCount(run.tier)} · Wave {formatReportCount(run.wave)}</Dialog.Title>
                  <Dialog.Description className="mt-2 text-xs text-muted-foreground">Finished {formatReportDate(run.battle_at)}{position >= 0 ? ` · Report ${position + 1} of ${navigation.length}` : ''}</Dialog.Description>
                </div>
                <span className="flex items-center gap-2 rounded-md border px-2 py-1 text-xs text-muted-foreground"><FileCheck2 size={14} aria-hidden="true" />Official game report</span>
              </div>
              <RunReportContent key={run.id} run={run} runs={reports} />
            </>}
          </div>
        </div>
      </Dialog.Popup>
    </Dialog.Portal>
  </Dialog.Root>;
}
