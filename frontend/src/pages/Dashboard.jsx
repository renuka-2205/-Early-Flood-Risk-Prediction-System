import { useState } from 'react';
import { api, useApi } from '../api.js';
import { Card, Chart, Recommendations, RiskResult, Status, dateTime, percent } from '../components.jsx';

const LANDSLIDE = ['Low', 'Moderate', 'High'];
const whole = (value) => Math.round(value).toLocaleString('en-IN');

export function factorText(name, v) {
  switch (name) {
    case 'Rainfall':
      return [`${v.rainfall_mm.toFixed(1)} mm`, `${v.rain_3d.toFixed(0)} mm in 3 days`];
    case 'River level':
      return [`${whole(v.river_discharge)} m³/s`,
        `${v.discharge_change_3d >= 0 ? '+' : ''}${whole(v.discharge_change_3d)} in 3 days`];
    case 'Humidity':
      return [`${v.humidity_pct.toFixed(0)}%`, `3-day average ${v.humidity_3d.toFixed(0)}%`];
    case 'Historical floods':
      return [`${whole(v.floods_past_30d)} of last 30 days`,
        `Flood seen in ${percent(v.season_flood_rate)} of past years at this time`];
    case 'Landslide risk':
      return [LANDSLIDE[v.landslide_index], 'From 3-day rainfall'];
    default:
      return [`${(v.soil_moisture * 100).toFixed(1)}%`, 'Deep soil water content'];
  }
}

export default function Dashboard() {
  const [day, setDay] = useState('');
  // While a year is being typed the field holds values such as 0002; wait for a real one.
  const ready = day >= '1985-01-01';
  const { data, error, loading, reload } = useApi(ready ? `/overview?date=${day}` : '/overview');
  const [message, setMessage] = useState('');

  async function act(task) {
    setMessage('Working…');
    try {
      const result = await task();
      setMessage(result);
      window.dispatchEvent(new Event('alerts-changed'));
      reload();
    } catch (problem) {
      setMessage(problem.message);
    }
  }

  const runNow = () => act(async () => {
    const result = await api.post('/run');
    return result.new
      ? `New prediction stored: ${result.level} risk.`
      : `No new readings since the last check (${result.level} risk).`;
  });

  const record = () => act(async () => {
    const result = await api.post('/predict/date', { date: data.reading_date });
    return result.notification_id
      ? `Saved. A ${result.level} risk notification was raised.`
      : `Saved to history (${result.level} risk). No new notification.`;
  });

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Flood risk dashboard</h1>
          {data && <p className="muted">{data.location} · readings up to {data.reading_date}</p>}
        </div>
        <div className="row">
          <label>
            View date
            <input type="date" value={day || data?.reading_date || ''}
              min={data?.available.first} max={data?.available.last}
              onChange={(event) => setDay(event.target.value)} />
          </label>
          {day && <button type="button" className="secondary" onClick={() => setDay('')}>Latest</button>}
          {day
            ? <button type="button" onClick={record} disabled={!data}>Save and alert</button>
            : <button type="button" onClick={runNow}>Check now</button>}
        </div>
      </header>

      {message && <p className="message" role="status">{message}</p>}
      <Status loading={loading} error={error} />

      {data && (
        <>
          {data.last_fetch_error && data.online_enabled && (
            <p className="message error">{data.last_fetch_error}</p>
          )}
          <RiskResult prediction={data.prediction}
            subtitle={`Based on readings of ${data.reading_date}.`} />

          <div className="grid three">
            {data.prediction.factors.map(({ factor, percentile }) => {
              const [value, detail] = factorText(factor, data.prediction.values);
              return (
                <Card key={factor} className="tile">
                  <h3>{factor}</h3>
                  <p className="tile-value">{value}</p>
                  <p className="muted">{detail}</p>
                  <div className="bar" title={`Higher than ${percentile}% of training days`}>
                    <span style={{ width: `${percentile}%` }} />
                  </div>
                  <p className="muted small">
                    {percentile ? `Higher than ${percentile}% of past days` : 'At the usual minimum'}
                  </p>
                </Card>
              );
            })}
          </div>

          <Card title="Last 90 days"
            note={`Recorded flood days in this period: ${data.series.filter((r) => r.flood).length}`}>
            <div className="grid two">
              <Chart title="Rainfall per day" unit="mm" type="bar" data={data.series} x="date" y="rainfall_mm" />
              <Chart title="River discharge" unit="m³/s" data={data.series} x="date" y="river_discharge" />
              <Chart title="Humidity" unit="%" data={data.series} x="date" y="humidity_pct" />
              <Chart title="Deep soil moisture" unit="m³/m³" data={data.series} x="date" y="soil_moisture" />
            </div>
          </Card>

          <h2 className="section">Recommended actions</h2>
          <Recommendations recommendations={data.prediction.recommendations} />
          <p className="muted small">Last automatic check: {dateTime(data.last_run)}</p>
        </>
      )}
    </>
  );
}
