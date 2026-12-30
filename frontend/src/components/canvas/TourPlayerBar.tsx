import { ChevronLeft, ChevronRight, Compass, X } from 'lucide-react';
import { useWorkspaceStore } from '../../store/useWorkspaceStore';

export function TourPlayerBar() {
  const { activeTour, tourStepIndex, nextTourStep, prevTourStep, exitTour } = useWorkspaceStore();

  if (!activeTour || activeTour.steps.length === 0) return null;
  const step = activeTour.steps[tourStepIndex];
  const isFirst = tourStepIndex === 0;
  const isLast = tourStepIndex === activeTour.steps.length - 1;

  return (
    <div className="absolute bottom-5 left-1/2 z-30 w-[92%] max-w-xl -translate-x-1/2 rounded-2xl border border-emerald-500/40 bg-panel/95 p-3.5 shadow-2xl backdrop-blur">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <div className="rounded-lg bg-emerald-500/15 p-1.5 text-emerald-300">
            <Compass className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="truncate text-xs font-semibold text-emerald-200">
                {activeTour.title}
              </span>
              <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                {tourStepIndex + 1} / {activeTour.steps.length}
              </span>
            </div>
            <div className="truncate text-sm font-bold text-slate-100">{step.title}</div>
          </div>
        </div>

        <button
          type="button"
          onClick={exitTour}
          className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
          title="Exit tour"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <p className="mt-2 text-xs leading-relaxed text-slate-300">{step.narration}</p>

      <div className="mt-3 flex items-center justify-between">
        <span className="text-[10px] uppercase tracking-wide text-slate-400">
          {step.view} • {step.sub_view.replace('_', ' ')}
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={isFirst}
            onClick={() => void prevTourStep()}
            className="inline-flex items-center gap-1 rounded-lg border border-borderSubtle bg-surface px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-800 disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
            Prev
          </button>
          <button
            type="button"
            disabled={isLast}
            onClick={() => void nextTourStep()}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3 py-1 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-40"
          >
            Next
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
