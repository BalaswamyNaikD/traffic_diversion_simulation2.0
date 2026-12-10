import React from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { RoadClassBreakdown } from '../types/traffic';

export interface RoadCapacityChartProps {
  data: RoadClassBreakdown[];
}

export const RoadCapacityChart: React.FC<RoadCapacityChartProps> = ({ data }) => {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h3 className="font-display text-sm font-semibold text-slate-900">
            Road Class Length &amp; Capacity Profile
          </h3>
          <p className="text-xs text-slate-600">
            OpenStreetMap + OSMnx Network · Length (km) vs. Mean Hourly Capacity (veh/hr)
          </p>
        </div>
        <span className="font-mono text-xs text-slate-500 tabular-nums">
          {data.length} road classes
        </span>
      </div>

      {data.length === 0 ? (
        <div className="flex h-56 items-center justify-center text-sm text-slate-500">
          No road class metrics available.
        </div>
      ) : (
        <div className="h-60 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
              <XAxis
                dataKey="road_class"
                stroke="#475569"
                fontSize={12}
                tickLine={false}
                axisLine={{ stroke: '#CBD5E1' }}
              />
              <YAxis
                yAxisId="left"
                stroke="#0284C7"
                fontSize={11}
                tickLine={false}
                axisLine={false}
                unit=" km"
              />
              <YAxis
                yAxisId="right"
                orientation="right"
                stroke="#059669"
                fontSize={11}
                tickLine={false}
                axisLine={false}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#FFFFFF',
                  borderColor: '#CBD5E1',
                  borderRadius: '0.5rem',
                  fontSize: '12px',
                  color: '#0F172A',
                  boxShadow: '0 4px 12px rgba(15, 23, 42, 0.08)',
                }}
              />
              <Bar
                yAxisId="left"
                dataKey="length_km"
                name="Total Length (km)"
                fill="#0284C7"
                radius={[4, 4, 0, 0]}
                maxBarSize={40}
              />
              <Bar
                yAxisId="right"
                dataKey="avg_capacity_veh_hr"
                name="Avg Capacity (veh/hr)"
                fill="#059669"
                radius={[4, 4, 0, 0]}
                maxBarSize={40}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
};
