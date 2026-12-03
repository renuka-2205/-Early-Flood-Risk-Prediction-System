import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api, useApi } from '../api.js';
import { Card, Status, dateTime } from '../components.jsx';

const today = () => new Date().toLocaleDateString('en-CA');
const READING_FIELDS = [
  ['rainfall_mm', 'Rainfall (mm)'],
  ['humidity_pct', 'Humidity (%)'],
  ['soil_moisture', 'Deep soil moisture (0-1)'],
  ['river_discharge', 'River discharge (m³/s)'],
];

export default function DataSources() {
  const { data, error, loading, reload } = useApi('/data/summary');
  const [message, setMessage] = useState(null);
  const [reading, setReading] = useState({ date: today() });
  const [flood, setFlood] = useState({ start_date: today(), end_date: today(), note: '' });

  async function act(event, task) {
    event.preventDefault();
    setMessage({ text: 'Working…' });
    try {
      setMessage({ text: await task() });
      window.dispatchEvent(new Event('alerts-changed'));
      reload();
    } catch (problem) {
      setMessage({ text: problem.message, error: true });
    }
  }

  const fetchOnline = (event) => act(event, async () => {
    const result = await api.post('/data/fetch');
    return `Fetched ${result.saved} days from the data service.`;
  });
  const saveReading = (event) => act(event, async () => {
    const result = await api.post('/data/readings', reading);
    return `Reading saved. Latest risk: ${result.check.level}.`;
  });
  const saveFlood = (event) => act(event, async () => {
    await api.post('/data/floods', flood);
    return 'Flood recorded. It now counts as flood history.';
  });
  const importFile = (event) => {
    const file = event.target.files[0];
    if (!file) return;
    act(event, async () => {
      const result = await api.upload('/data/import', file);
      return `Imported ${result.saved} days (${result.report.duplicates_removed} duplicates removed).`;
    });
    event.target.value = '';
  };

  const preparation = data?.preparation;

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Data collection</h1>
          <p className="muted">Weather, river, flood-history and landslide data held on this computer.</p>
        </div>
      </header>
      <Status loading={loading} error={error} />
      {message && <p className={`message ${message.error ? 'error' : ''}`} role="status">{message.text}</p>}

      {data && (
        <>
          <div className="grid two">
            <Card title="Online data"
              note={data.online_enabled ? `Switched on. Last fetch: ${dateTime(data.last_fetch)}` : 'Switched off. The application is working offline.'}>
              {data.online_enabled
                ? <button type="button" onClick={fetchOnline}>Fetch latest readings</button>
                : <p>Turn it on in <Link to="/settings">Settings</Link> to fetch recent weather and river data.</p>}
              {data.last_fetch_error && <p className="message error">{data.last_fetch_error}</p>}
            </Card>
            <Card title="Import a CSV file"
              note="Columns: date, rainfall_mm, humidity_pct, soil_moisture, river_discharge">
              <input type="file" accept=".csv,text/csv" onChange={importFile} aria-label="CSV file" />
            </Card>
            <Card title="Add a daily reading" note="For gauge or station readings.">
              <form onSubmit={saveReading}>
                <label>Date
                  <input type="date" required max={today()} value={reading.date}
                    onChange={(e) => setReading({ ...reading, date: e.target.value })} />
                </label>
                {READING_FIELDS.map(([name, label]) => (
                  <label key={name}>{label}
                    <input type="number" step="any" required value={reading[name] ?? ''}
                      onChange={(e) => setReading({ ...reading, [name]: e.target.value })} />
                  </label>
                ))}
                <button type="submit">Save reading</button>
              </form>
            </Card>
            <Card title="Record an observed flood" note="Keeps flood history up to date.">
              <form onSubmit={saveFlood}>
                <label>Start date
                  <input type="date" required max={today()} value={flood.start_date}
                    onChange={(e) => setFlood({ ...flood, start_date: e.target.value })} />
                </label>
                <label>End date
                  <input type="date" required max={today()} value={flood.end_date}
                    onChange={(e) => setFlood({ ...flood, end_date: e.target.value })} />
                </label>
                <label>Note
                  <input type="text" maxLength="300" value={flood.note}
                    onChange={(e) => setFlood({ ...flood, note: e.target.value })} />
                </label>
                <button type="submit">Record flood</button>
              </form>
            </Card>
          </div>

          <Card title="Stored readings">
            <div className="table-wrap">
              <table>
                <thead><tr><th>Source</th><th className="num">Days</th><th>From</th><th>To</th></tr></thead>
                <tbody>
                  {data.readings.map((row) => (
                    <tr key={row.source}>
                      <td>{row.source}</td><td className="num">{row.rows}</td><td>{row.first}</td><td>{row.last}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card title="Cleaning and preparation report" note="From the last training run.">
            <ul className="facts">
              <li>Rows collected: {preparation.cleaning.rows_in}</li>
              <li>Unreadable timestamps: {preparation.cleaning.bad_timestamps}</li>
              <li>Duplicate days removed: {preparation.cleaning.duplicates_removed}</li>
              <li>Impossible values removed: {Object.values(preparation.cleaning.impossible_values).reduce((a, b) => a + b, 0)}</li>
              <li>Days dropped for long gaps: {preparation.cleaning.rows_dropped_long_gaps} (mostly years before the river series begins)</li>
              <li>Extreme but valid values kept: {Object.values(preparation.cleaning.extreme_values_kept).reduce((a, b) => a + b, 0)}</li>
              <li>Modelling rows: {preparation.dataset_rows} ({preparation.first_date} to {preparation.last_date})</li>
              <li>Rows followed by a flood: {preparation.positive_rows}</li>
              <li>Landslide rainfall limits: {preparation.landslide_thresholds.moderate_mm} mm and {preparation.landslide_thresholds.high_mm} mm over 3 days ({preparation.landslide_thresholds.events_used} landslide records)</li>
            </ul>
          </Card>

          <Card title="Flood history" note={`${data.event_count} records. Latest 20 shown.`}>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Start</th><th>End</th><th>Source</th><th>Note</th></tr></thead>
                <tbody>
                  {data.events.map((row) => (
                    <tr key={row.id}><td>{row.start_date}</td><td>{row.end_date}</td><td>{row.source}</td><td>{row.note}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </>
  );
}
