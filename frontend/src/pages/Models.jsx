import { useState } from 'react';
import { useApi } from '../api.js';
import { Card, Chart, RiskBadge, Status, percent } from '../components.jsx';

export default function Models() {
  const { data, error, loading } = useApi('/models');
  const [chosen, setChosen] = useState('');
  const key = chosen || data?.selected_model;
  const model = data?.models[key];

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Model evaluation</h1>
          {data && (
            <p className="muted">
              Trained on {data.train_period.join(' to ')}. Tested on {data.test_period.join(' to ')},
              which the models never saw. Floods follow {percent(data.test_flood_share, 1)} of test days.
            </p>
          )}
        </div>
      </header>
      <Status loading={loading} error={error} />
      {data && model && (
        <>
          <Card title="Comparison on the test years"
            note={`Active model: ${data.labels[data.selected_model]}. The default is chosen by cross-validation on the training years. Recall and precision are for alerts at Medium or higher.`}>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Model</th><th className="num">CV PR-AUC</th><th className="num">PR-AUC</th>
                    <th className="num">ROC-AUC</th><th className="num">Recall</th><th className="num">Precision</th>
                    <th className="num">F1 (High)</th><th className="num">New-flood recall</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(data.models).map(([name, m]) => (
                    <tr key={name} className={name === data.selected_model ? 'selected' : ''}>
                      <td>{data.labels[name]}</td>
                      <td className="num">{m.cv_pr_auc.toFixed(3)}</td>
                      <td className="num">{m.pr_auc.toFixed(3)}</td>
                      <td className="num">{m.roc_auc.toFixed(3)}</td>
                      <td className="num">{percent(m.at_medium.recall)}</td>
                      <td className="num">{percent(m.at_medium.precision)}</td>
                      <td className="num">{m.at_high.f1.toFixed(3)}</td>
                      <td className="num">{percent(m.new_flood_recall)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="grid two">
              {[['PR-AUC', 'pr_auc'], ['ROC-AUC', 'roc_auc']].map(([title, field]) => (
                <Chart key={field} title={title} type="bar" x="name" y={field}
                  data={Object.entries(data.models).map(([name, m]) => ({
                    name: data.labels[name].replace('TensorFlow ', ''), [field]: Number(m[field].toFixed(3)),
                  }))} />
              ))}
            </div>
          </Card>

          <label className="inline-label">
            Details for
            <select value={key} onChange={(e) => setChosen(e.target.value)}>
              {Object.keys(data.models).map((name) => <option key={name} value={name}>{data.labels[name]}</option>)}
            </select>
          </label>
          <div className="grid two">
            <Card title="What each risk level meant" note="Share of test days at each level that were followed by a flood.">
              <table>
                <thead><tr><th>Level</th><th className="num">Days</th><th className="num">Followed by flood</th></tr></thead>
                <tbody>
                  {model.bands.map((band) => (
                    <tr key={band.level}>
                      <td><RiskBadge level={band.level} /></td>
                      <td className="num">{band.days}</td>
                      <td className="num">{percent(band.flood_share, 1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
            <Card title="Confusion matrix" note="Alerting at Medium or higher.">
              <table>
                <thead><tr><th /><th className="num">No alert</th><th className="num">Alert</th></tr></thead>
                <tbody>
                  <tr><th>No flood</th><td className="num">{model.at_medium.confusion[0][0]}</td><td className="num">{model.at_medium.confusion[0][1]}</td></tr>
                  <tr><th>Flood</th><td className="num">{model.at_medium.confusion[1][0]}</td><td className="num">{model.at_medium.confusion[1][1]}</td></tr>
                </tbody>
              </table>
              <p className="muted small">
                Tuned settings: {Object.entries(model.params).map(([k, v]) => `${k.split('__').pop()}=${v}`).join(', ')}
              </p>
            </Card>
          </div>

          <Card title="Sample dataset comparison"
            note={`The ${data.sample_csv.rows}-row sample CSV, three classes, repeated 5-fold cross-validation.`}>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Model</th><th className="num">Accuracy</th><th className="num">Macro F1</th>
                    <th className="num">Recall Low</th><th className="num">Recall Medium</th><th className="num">Recall High</th></tr>
                </thead>
                <tbody>
                  {Object.entries(data.sample_csv.models).map(([name, m]) => (
                    <tr key={name}>
                      <td>{data.labels[name]}</td>
                      <td className="num">{percent(m.accuracy, 1)}</td>
                      <td className="num">{m.macro_f1.toFixed(3)}</td>
                      {['Low', 'Medium', 'High'].map((l) => <td key={l} className="num">{percent(m.recall[l])}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="muted small">
              The source of this file is not documented and its labels follow the input values very closely,
              so these scores do not show real forecasting skill. It is not used for live predictions.
            </p>
          </Card>

          <Card title="Limits of these results">
            <ul className="actions">
              <li>Weather and river values come from global models, not local gauges.</li>
              <li>Flood records are much denser in recent years, which is why test scores are higher than cross-validation scores.</li>
              <li>Recent flood history is a strong signal. Record new floods on the Data page, or alerts will be more cautious.</li>
              <li>This is an academic project. It does not replace official warnings.</li>
            </ul>
          </Card>
        </>
      )}
    </>
  );
}
