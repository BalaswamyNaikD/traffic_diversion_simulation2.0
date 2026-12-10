import React from 'react';

export interface StatCardProps {
  label: string;
  value: string;
  sourceNote: string;
  tone?: 'default' | 'cyan' | 'emerald' | 'amber' | 'muted';
}

const VALUE_TONE_CLASSES: Record<NonNullable<StatCardProps['tone']>, string> = {
  default: 'text-slate-900',
  cyan: 'text-sky-700',
  emerald: 'text-emerald-700',
  amber: 'text-amber-700',
  muted: 'text-slate-500',
};

export const StatCard: React.FC<StatCardProps> = ({
  label,
  value,
  sourceNote,
  tone = 'default',
}) => {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-4 py-3.5">
      <div className="text-xs font-medium text-slate-600">{label}</div>
      <div
        className={`mt-1.5 font-mono text-xl font-semibold tracking-tight tabular-nums ${VALUE_TONE_CLASSES[tone]}`}
      >
        {value}
      </div>
      <div className="mt-1.5 text-[11px] text-slate-500">{sourceNote}</div>
    </div>
  );
};
