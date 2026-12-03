import { useApi } from '../api.js';
import { Card, RiskBadge, Status, dateTime, percent } from '../components.jsx';

export default function History() {
  const { data, error, loading } = useApi('/predictions');

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Prediction history</h1>
          <p className="muted">Stored in the local database, newest first.</p>
        </div>
        <a className="button" href="/api/predictions.csv" download>Export CSV</a>
      </header>
      <Status loading={loading} error={error} />
      {data && (
        <Card>
          {data.length === 0 ? <p className="muted">No predictions yet.</p> : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Made at</th><th>Reading date</th><th>Source</th><th>Model</th>
                    <th className="num">Probability</th><th>Level</th>
                  </tr>
                </thead>
                <tbody>
                  {data.map((row) => (
                    <tr key={row.id}>
                      <td>{dateTime(row.created_at)}</td>
                      <td>{row.reading_date ?? 'Entered by hand'}</td>
                      <td>{row.trigger}</td>
                      <td>{row.model_label}</td>
                      <td className="num">{percent(row.probability, 1)}</td>
                      <td><RiskBadge level={row.level} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </>
  );
}
