import { useEffect, useState } from 'react';
import { api, useApi } from '../api.js';
import { Card, Recommendations, RiskResult, Status } from '../components.jsx';

const FIELDS = [
  ['Rainfall', [['rainfall_mm', 'Today (mm)'], ['rain_3d', 'Last 3 days total (mm)'], ['rain_7d', 'Last 7 days total (mm)']]],
  ['River level', [['river_discharge', 'Discharge (m³/s)'], ['discharge_change_3d', 'Change over 3 days (m³/s)']]],
  ['Humidity', [['humidity_pct', 'Today (%)'], ['humidity_3d', '3-day average (%)']]],
  ['Historical floods', [['floods_past_30d', 'Flood days in last 30'], ['floods_past_365d', 'Flood days in last 365']]],
  ['Groundwater', [['soil_moisture', 'Deep soil moisture (0-1)'], ['soil_change_7d', 'Change over 7 days']]],
];

export default function Predict() {
  const defaults = useApi('/form-defaults');
  const [form, setForm] = useState({});
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const fill = () => defaults.data && setForm({
    ...defaults.data.values,
    date: new Date().toLocaleDateString('en-CA'),
    model: defaults.data.active_model,
  });
  // Start from the latest stored readings.
  useEffect(() => { fill(); }, [defaults.data]);

  const set = (name) => (event) => setForm({ ...form, [name]: event.target.value });

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      setResult(await api.post('/predict', form));
      window.dispatchEvent(new Event('alerts-changed'));
    } catch (problem) {
      setResult(null);
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Predict from values</h1>
          <p className="muted">Enter conditions to estimate the flood risk. Landslide risk is worked out from the 3-day rainfall.</p>
        </div>
      </header>
      <Status loading={defaults.loading} error={defaults.error} />

      {defaults.data && (
        <Card>
          <form onSubmit={submit}>
            <div className="grid three">
              {FIELDS.map(([group, fields]) => (
                <fieldset key={group}>
                  <legend>{group}</legend>
                  {fields.map(([name, label]) => (
                    <label key={name}>
                      {label}
                      <input type="number" step="any" required value={form[name] ?? ''}
                        min={defaults.data.limits[name][0]} max={defaults.data.limits[name][1]}
                        onChange={set(name)} />
                    </label>
                  ))}
                </fieldset>
              ))}
              <fieldset>
                <legend>Settings</legend>
                <label>
                  Date of these conditions
                  <input type="date" required value={form.date ?? ''} onChange={set('date')} />
                </label>
                <label>
                  Model
                  <select value={form.model ?? ''} onChange={set('model')}>
                    {Object.entries(defaults.data.models).map(([key, label]) => (
                      <option key={key} value={key}>{label}</option>
                    ))}
                  </select>
                </label>
              </fieldset>
            </div>
            <div className="row">
              <button type="submit" disabled={busy}>{busy ? 'Predicting…' : 'Predict risk'}</button>
              <button type="button" className="secondary" onClick={fill}>
                Reset to {defaults.data.reading_date}
              </button>
            </div>
          </form>
        </Card>
      )}

      {error && <p className="message error" role="alert">{error}</p>}
      {result && (
        <>
          <RiskResult prediction={result} subtitle="Based on the values entered above." />
          <Recommendations recommendations={result.recommendations} />
        </>
      )}
    </>
  );
}
