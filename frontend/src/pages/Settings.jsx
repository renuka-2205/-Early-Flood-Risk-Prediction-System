import { useEffect, useState } from 'react';
import { api, useApi } from '../api.js';
import { Card, Status, dateTime } from '../components.jsx';

export default function Settings() {
  const { data, error, loading } = useApi('/settings');
  const [form, setForm] = useState(null);
  const [message, setMessage] = useState(null);

  useEffect(() => { if (data) setForm(data); }, [data]);

  async function submit(event) {
    event.preventDefault();
    try {
      const { online_enabled, auto_enabled, interval_minutes, notify_level, active_model } = form;
      await api.put('/settings', { online_enabled, auto_enabled, interval_minutes, notify_level, active_model });
      setMessage({ text: 'Settings saved.' });
    } catch (problem) {
      setMessage({ text: problem.message, error: true });
    }
  }

  const check = (name) => (event) => setForm({ ...form, [name]: event.target.checked });
  const set = (name) => (event) => setForm({ ...form, [name]: event.target.value });

  return (
    <>
      <header className="page-head"><div><h1>Settings</h1></div></header>
      <Status loading={loading} error={error} />
      {message && <p className={`message ${message.error ? 'error' : ''}`} role="status">{message.text}</p>}
      {form && (
        <form onSubmit={submit}>
          <Card title="Online data" note="Off by default. Nothing leaves this computer while it is off.">
            <label className="check">
              <input type="checkbox" checked={form.online_enabled} onChange={check('online_enabled')} />
              Fetch recent weather and river data from Open-Meteo
            </label>
            <p className="muted small">Only the coordinates of Guwahati are sent. Last fetch: {dateTime(form.last_fetch)}</p>
          </Card>
          <Card title="Automatic monitoring">
            <label className="check">
              <input type="checkbox" checked={form.auto_enabled} onChange={check('auto_enabled')} />
              Check the latest readings automatically
            </label>
            <label>Every (minutes)
              <input type="number" min="5" max="1440" required value={form.interval_minutes} onChange={set('interval_minutes')} />
            </label>
            <p className="muted small">Last check: {dateTime(form.last_run)}</p>
          </Card>
          <Card title="Alerts and model">
            <label>Raise a notification for
              <select value={form.notify_level} onChange={set('notify_level')}>
                <option value="High">High risk only</option>
                <option value="Medium">Medium and High risk</option>
              </select>
            </label>
            <label>Prediction model
              <select value={form.active_model} onChange={set('active_model')}>
                <option value="">Best by cross-validation (default)</option>
                {Object.entries(form.models).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select>
            </label>
          </Card>
          <button type="submit">Save settings</button>
        </form>
      )}
    </>
  );
}
