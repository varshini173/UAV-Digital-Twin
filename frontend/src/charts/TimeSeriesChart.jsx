import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts'

export default function TimeSeriesChart({ data, dataKey, label, color = '#00dbe9', unit = '', height = 160 }) {
  return (
    <div className="glass-card p-3">
      <div className="font-label-caps text-label-caps text-on-surface-variant mb-2">{label}</div>
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={data} margin={{ top: 4, right: 8, left: -20, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#3b494b" opacity={0.3} />
          <XAxis dataKey="tick" tick={false} stroke="#3b494b" />
          <YAxis
            tick={{ fill: '#b9cacb', fontSize: 10 }}
            stroke="#3b494b"
            width={40}
          />
          <Tooltip
            contentStyle={{
              background: '#1d2026',
              border: '1px solid #3b494b',
              borderRadius: 6,
              fontSize: 12,
            }}
            labelFormatter={() => ''}
            formatter={(value) => [`${value}${unit}`, label]}
          />
          <Line type="monotone" dataKey={dataKey} stroke={color} dot={false} strokeWidth={2} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
