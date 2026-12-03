import { useApi } from '../api.js';
import { Card, Chart, Status } from '../components.jsx';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const NAMES = {
  rainfall_mm: 'Rain today', rain_3d: 'Rain, 3 days', rain_7d: 'Rain, 7 days',
  river_discharge: 'River discharge', discharge_change_3d: 'Discharge change',
  humidity_pct: 'Humidity', humidity_3d: 'Humidity, 3 days',
  floods_past_30d: 'Floods, last 30 days', floods_past_365d: 'Floods, last year',
  season_flood_rate: 'Seasonal flood rate', landslide_index: 'Landslide index',
  soil_moisture: 'Soil moisture', soil_change_7d: 'Soil moisture change', target: 'Flood ahead',
};

// Blue for negative, red for positive, grey in the middle.
function shade(value) {
  const strength = Math.min(Math.abs(value), 1);
  const [r, g, b] = value < 0 ? [42, 120, 214] : [208, 59, 59];
  const mix = (c) => Math.round(240 + (c - 240) * strength);
  return { background: `rgb(${mix(r)}, ${mix(g)}, ${mix(b)})`, color: strength > 0.6 ? '#fff' : '#1c1c1a' };
}

export default function Insights() {
  const { data, error, loading } = useApi('/insights');
  const monthly = data?.monthly.map((row) => ({ ...row, name: MONTHS[row.month - 1] }));

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Patterns in the data</h1>
          <p className="muted">Exploratory analysis of the modelling dataset and the features chosen from it.</p>
        </div>
      </header>
      <Status loading={loading} error={error} />
      {data && (
        <>
          <Card title="Seasonal pattern" note="Averages by calendar month.">
            <div className="grid three">
              <Chart title="Rainfall per month" unit="mm" type="bar" data={monthly} x="name" y="rainfall" />
              <Chart title="River discharge" unit="m³/s" data={monthly} x="name" y="discharge" />
              <Chart title="Recorded flood days" unit="days" type="bar" data={monthly} x="name" y="flood_days" />
            </div>
          </Card>
          <Card title="Year by year">
            <div className="grid two">
              <Chart title="Rainfall per year" unit="mm" type="bar" data={data.yearly} x="year" y="rainfall" />
              <Chart title="Recorded flood days per year" unit="days" type="bar" data={data.yearly} x="year" y="flood_days" />
            </div>
          </Card>

          <Card title="Conditions before floods" note="Average values on days with and without a flood in the following 3 days.">
            <div className="table-wrap">
              <table>
                <thead><tr><th>Factor</th><th className="num">No flood ahead</th><th className="num">Flood ahead</th></tr></thead>
                <tbody>
                  {data.averages.map((row) => (
                    <tr key={row.feature}>
                      <td>{NAMES[row.feature]}</td>
                      <td className="num">{row.no_flood.toLocaleString('en-IN')}</td>
                      <td className="num">{row.flood.toLocaleString('en-IN')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card title="Correlation" note="1 means two values rise together; -1 means one falls as the other rises.">
            <div className="table-wrap">
              <table className="heat">
                <thead>
                  <tr><th />{data.correlation.labels.map((l) => <th key={l}>{NAMES[l]}</th>)}</tr>
                </thead>
                <tbody>
                  {data.correlation.values.map((row, i) => (
                    <tr key={data.correlation.labels[i]}>
                      <th>{NAMES[data.correlation.labels[i]]}</th>
                      {row.map((value, j) => (
                        <td key={data.correlation.labels[j]} style={shade(value)}>{value.toFixed(2)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card title="Feature selection" note="Ranked on the training years. Each of the six factors keeps at least one feature.">
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Feature</th><th>Factor</th><th>Importance</th><th className="num">Mutual information</th><th>Used</th></tr>
                </thead>
                <tbody>
                  {data.ranking.map((row) => (
                    <tr key={row.feature}>
                      <td>{NAMES[row.feature]}</td>
                      <td>{row.factor}</td>
                      <td>
                        <div className="bar inline">
                          <span style={{ width: `${(row.importance / data.ranking[0].importance) * 100}%` }} />
                        </div>
                        {row.importance.toFixed(3)}
                      </td>
                      <td className="num">{row.mutual_info.toFixed(3)}</td>
                      <td>{row.selected ? 'Yes' : 'No'}</td>
                    </tr>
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
