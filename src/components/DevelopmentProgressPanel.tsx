import React from 'react';
import { CheckCircle2, Clock, Wrench } from 'lucide-react';
import type { DevelopmentProgressPayload } from '../types/traffic';

export interface DevelopmentProgressPanelProps {
  progress: DevelopmentProgressPayload | null;
}

const STATUS_LABELS: Record<string, { label: string; colorClass: string }> = {
  completed: { label: 'Completed', colorClass: 'text-emerald-700' },
  completed_pending_approval: { label: 'Ready for Review', colorClass: 'text-sky-700' },
  in_progress: { label: 'In Progress', colorClass: 'text-amber-700' },
  pending: { label: 'Pending', colorClass: 'text-slate-500' },
};

export const DevelopmentProgressPanel: React.FC<DevelopmentProgressPanelProps> = ({
  progress,
}) => {
  if (!progress) {
    return (
      <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600">
        Loading development progress from backend...
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-200 pb-3">
        <div>
          <h3 className="font-display text-sm font-semibold text-slate-900">
            Stage-by-Stage Development Progress
          </h3>
          <p className="text-xs text-slate-600">
            Active: {progress.current_stage_name} · Preview:{' '}
            {progress.preview_available ? 'Available on Port 3000' : 'Unavailable'}
          </p>
        </div>
        <span className="font-mono text-xs text-slate-500 tabular-nums">
          Stage {progress.current_stage} of {progress.stages.length}
        </span>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="space-y-2 lg:col-span-2">
          <div className="text-xs font-medium text-slate-700">8-Stage Implementation Plan</div>
          <div className="divide-y divide-slate-200 rounded-md border border-slate-200 bg-slate-50">
            {progress.stages.map((stage) => {
              const statusMeta = STATUS_LABELS[stage.status] ?? STATUS_LABELS.pending;
              const isCurrent = stage.stage_number === progress.current_stage;
              return (
                <div
                  key={stage.stage_number}
                  className={`flex items-start justify-between gap-3 px-3.5 py-2.5 text-xs ${
                    isCurrent ? 'bg-sky-50/80' : ''
                  }`}
                >
                  <div className="flex items-start gap-2.5">
                    {stage.status === 'completed' || stage.status === 'completed_pending_approval' ? (
                      <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-sky-600" aria-hidden="true" />
                    ) : (
                      <Clock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
                    )}
                    <div>
                      <div className="font-medium text-slate-900">
                        Stage {stage.stage_number}. {stage.name}
                      </div>
                      <div className="mt-0.5 text-slate-600">{stage.summary}</div>
                    </div>
                  </div>
                  <span className={`font-medium whitespace-nowrap shrink-0 ${statusMeta.colorClass}`}>
                    {statusMeta.label}
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        <div className="space-y-4">
          <div>
            <div className="text-xs font-medium text-slate-700">Current Focus</div>
            <p className="mt-1 text-xs leading-relaxed text-slate-600">{progress.current_task}</p>
          </div>

          <div className="border-t border-slate-200 pt-3">
            <div className="text-xs font-medium text-slate-700">Testing &amp; Verification Status</div>
            <dl className="mt-2 space-y-1.5 text-xs">
              {Object.entries(progress.testing_status).map(([key, val]) => (
                <div key={key} className="flex items-center justify-between gap-2">
                  <dt className="text-slate-600">{key.replace(/_/g, ' ')}</dt>
                  <dd className="font-mono text-emerald-700">{val}</dd>
                </div>
              ))}
            </dl>
          </div>

          <div className="border-t border-slate-200 pt-3">
            <div className="flex items-center gap-1.5 text-xs font-medium text-slate-700">
              <Wrench className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
              Environment Log
            </div>
            <ul className="mt-2 space-y-2 text-xs text-slate-600">
              {progress.errors_and_fixes.map((entry) => (
                <li key={entry.id}>
                  <span className="font-mono text-slate-800">{entry.id}</span> · {entry.resolution}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
};
