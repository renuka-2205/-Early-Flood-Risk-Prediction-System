import { useEffect, useState } from 'react';
import { api, useApi } from '../api.js';
import { Card, Chart, Recommendations, RiskBadge, RiskResult, Status, percent } from '../components.jsx';
import { factorText } from './Dashboard.jsx';

const STORE_KEY = 'flood-pincode';
const VALID = /^[1-9][0-9]{5}$/;
const KIND = { past: 'Observed', today: 'Today', forecast: 'Forecast' };
const LANDSLIDE = ['Low', 'Moderate', 'High'];
const shortDate = (day) =>
  new Date(`${day}T00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
const fixed = (value, digits = 1) => (value == null ? '-' : Number(value).toFixed(digits));

export default function PincodeForecast() {
  const settings = useApi('/settings');
  // A link such as /?pin=781001 opens with that pincode already searched.
  const linked = new URLSearchParams(window.location.search).get('pin') || '';
  const [pin, setPin] = useState(() => linked || localStorage.getItem(STORE_KEY) || '');
  const [model, setModel] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (settings.data && !model) setModel(settings.data.active_model || '');
  }, [settings.data]);

  useEffect(() => { if (VALID.test(linked)) search(null, linked); }, []);

  async function search(event, override) {
    event?.preventDefault();
    const code = (override ?? pin).trim();
    if (!VALID.test(code)) {
      setError('Enter a 6-digit Indian pincode, for example 781001.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const query = model ? `?model=${encodeURIComponent(model)}` : '';
      setData(await api.get(`/pincode/${code}/forecast${query}`));
      localStorage.setItem(STORE_KEY, code);
    } catch (problem) {
      setData(null);
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }

  const place = data?.location;
  const outlook = data?.days.filter((d) => d.kind !== 'past') ?? [];
  const chartDays = data?.days.map((d) => ({ ...d, label: shortDate(d.date) })) ?? [];
  const riskDays = outlook.map((d) => ({ label: shortDate(d.date), risk: +(d.probability * 100).toFixed(1) }));

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Flood risk by pincode</h1>
          <p className="muted">
            Enter a pincode. The app finds the place, downloads the last 7 days of weather and the
            7-day forecast, and predicts the flood risk for each day.
          </p>
        </div>
      </header>

      <Card>
        <form className="row" onSubmit={search}>
          <label>
            Pincode
            <input inputMode="numeric" maxLength={6} placeholder="e.g. 781001" autoFocus
              value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} />
          </label>
          {settings.data && (
            <label>
              Model
              <select value={model} onChange={(e) => setModel(e.target.value)}>
                <option value="">Default (best model)</option>
                {Object.entries(settings.data.models).map(([key, label]) => (
                  <option key={key} value={key}>{label}</option>
                ))}
              </select>
            </label>
          )}
          <label>
            &nbsp;
            <button type="submit" disabled={busy}>{busy ? 'Fetching forecast…' : 'Get flood risk'}</button>
          </label>
        </form>
        {busy && <p className="muted small">Looking up the place and downloading the weather. This takes a few seconds.</p>}
      </Card>

      {error && <p className="message error" role="alert">{error}</p>}
      <Status loading={false} error={settings.error} />

      {data && (
        <>
          <Card title={`${place.place}${place.district ? `, ${place.district}` : ''}, ${place.state}`}
            note={`Pincode ${place.pincode} · ${place.latitude}, ${place.longitude} · found by ${place.found_by}`}>
            <ul className="facts">
              <li>Post offices: {place.post_offices.length ? place.post_offices.slice(0, 6).join(', ') : '-'}
                {place.post_offices.length > 6 ? ` and ${place.post_offices.length - 6} more` : ''}</li>
              <li>Map location: {place.display_name}</li>
              <li>Main river cell: {data.river ? `${data.river.distance_km} km away` : 'none found nearby'}</li>
              <li>Past floods on record nearby: {data.flood_records_found}</li>
              <li>Forecast made: {data.generated_at.replace('T', ' ')}</li>
              <li>Model: {data.model_label}</li>
            </ul>
          </Card>

          <RiskResult prediction={data.peak}
            subtitle={data.peak.date === data.today
              ? 'Highest risk in the next 7 days is today.'
              : `Highest risk in the next 7 days, on ${shortDate(data.peak.date)}. Today: ${data.now.level} (${percent(data.now.probability, 1)}).`} />

          <Card title="7-day flood risk outlook"
            note="Each day shows the chance of a flood within the 3 days after it.">
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Date</th><th>Type</th>
                    <th className="num">Rain (mm)</th><th className="num">Rain 3 days (mm)</th>
                    <th className="num">Temp (°C)</th><th className="num">Humidity (%)</th>
                    <th className="num">River (m³/s)</th><th>Landslide</th>
                    <th className="num">Flood chance</th><th>Risk</th>
                  </tr>
                </thead>
                <tbody>
                  {data.days.map((d) => (
                    <tr key={d.date} className={d.kind === 'today' ? 'selected' : ''}>
                      <td>{shortDate(d.date)}</td>
                      <td>{KIND[d.kind]}</td>
                      <td className="num">{fixed(d.rainfall_mm)}</td>
                      <td className="num">{fixed(d.rain_3d)}</td>
                      <td className="num">{fixed(d.temp_min, 0)}–{fixed(d.temp_max, 0)}</td>
                      <td className="num">{fixed(d.humidity_pct, 0)}</td>
                      <td className="num">{Math.round(d.river_discharge).toLocaleString('en-IN')}</td>
                      <td>{LANDSLIDE[d.landslide_index]}</td>
                      <td className="num">{d.level ? percent(d.probability, 1) : '-'}</td>
                      <td>{d.level ? <RiskBadge level={d.level} /> : <span className="muted small">past</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card title="Weather and river: last 7 days and next 7 days">
            <div className="grid two">
              <Chart title="Rainfall per day" unit="mm" type="bar" data={chartDays} x="label" y="rainfall_mm" />
              <Chart title="Flood chance (today and forecast)" unit="%" data={riskDays} x="label" y="risk" />
              <Chart title="River discharge" unit="m³/s" data={chartDays} x="label" y="river_discharge" />
              <Chart title="Humidity" unit="%" data={chartDays} x="label" y="humidity_pct" />
            </div>
          </Card>

          <h2 className="section">Today&apos;s factors</h2>
          <div className="grid three">
            {data.now.factors.map(({ factor, percentile }) => {
              const [value, detail] = factorText(factor, data.now.values);
              return (
                <Card key={factor} className="tile">
                  <h3>{factor}</h3>
                  <p className="tile-value">{value}</p>
                  <p className="muted">{detail}</p>
                  <div className="bar" title={`Higher than ${percentile}% of training days`}>
                    <span style={{ width: `${percentile}%` }} />
                  </div>
                  <p className="muted small">
                    {percentile ? `Higher than ${percentile}% of training days` : 'At the usual minimum'}
                  </p>
                </Card>
              );
            })}
          </div>

          <h2 className="section">Recommended actions</h2>
          <Recommendations recommendations={data.peak.recommendations} />

          <Card title="Notes">
            <ul className="actions">
              {data.notes.map((note) => <li key={note}>{note}</li>)}
            </ul>
          </Card>
        </>
      )}
    </>
  );
}
