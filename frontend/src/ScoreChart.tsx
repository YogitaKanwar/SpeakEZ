import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

interface ScoreChartProps {
  data: { name: string; score: number | null }[];
}

export default function ScoreChart({ data }: ScoreChartProps) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 8, left: -18 }}>
        <CartesianGrid stroke="#edf0f6" strokeDasharray="4 4" vertical={false} />
        <XAxis axisLine={false} dataKey="name" tick={{ fill: "#64748b", fontSize: 12 }} tickLine={false} />
        <YAxis axisLine={false} domain={[0, 100]} tick={{ fill: "#64748b", fontSize: 12 }} tickLine={false} />
        <Tooltip />
        <Bar dataKey="score" fill="var(--chart-accent)" radius={[7, 7, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}
