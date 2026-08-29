import { useEngineSocket } from '../hooks/useEngineSocket'
import TimeSeriesChart from '../charts/TimeSeriesChart'
import AlertFeed from '../components/AlertFeed'

export default function LiveMonitoring() {
  const { state, history } = useEngineSocket(200)
  const s = state || {}
  const chartData = history.map((h, i) => ({ ...h, tick: i }))

  return (
    <div className="flex flex-col gap-stack-md h-full">
      <div className="grid grid-cols-4 gap-gutter">
        <div className="glass-card p-3 text-center">
          <div className="font-label-caps text-label-caps text-on-surface-variant">ANOMALY SCORE</div>
          <div className="font-data-lg text-display-lg text-primary">{s.anomalyScore ?? 0}</div>
        </div>
        <div className="glass-card p-3 text-center">
          <div className="font-label-caps text-label-caps text-on-surface-variant">CURRENT PREDICTION</div>
          <div className="font-data-lg text-headline-md text-primary">{s.faultType || 'NONE'}</div>
        </div>
        <div className="glass-card p-3 text-center">
          <div className="font-label-caps text-label-caps text-on-surface-variant">STATUS</div>
          <div className="font-data-lg text-headline-md text-secondary">{s.status || '--'}</div>
        </div>
        <div className="glass-card p-3 text-center">
          <div className="font-label-caps text-label-caps text-on-surface-variant">SCENARIO</div>
          <div className="font-data-lg text-headline-md text-primary">{s.scenario || 'NORMAL'}</div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-gutter">
        <TimeSeriesChart data={chartData} dataKey="rpm" label="RPM" color="#00dbe9" />
        <TimeSeriesChart data={chartData} dataKey="temperature" label="TEMPERATURE" color="#ffb95f" unit="°C" />
        <TimeSeriesChart data={chartData} dataKey="vibration" label="VIBRATION" color="#ff8a80" unit=" mm/s" />
        <TimeSeriesChart data={chartData} dataKey="pressure" label="PRESSURE" color="#4edea3" unit=" bar" />
        <TimeSeriesChart data={chartData} dataKey="load" label="LOAD" color="#dbfcff" unit="%" />
        <TimeSeriesChart data={chartData} dataKey="anomalyScore" label="ANOMALY SCORE" color="#fff3ea" />
      </div>

      <AlertFeed alerts={s.alerts} />
    </div>
  )
}
