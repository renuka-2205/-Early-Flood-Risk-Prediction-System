import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

const ICONS = { Low: '✓', Medium: '!', High: '▲' };
export const SERIES = '#2a78d6';

export const percent = (value, digits = 0) => `${(value * 100).toFixed(digits)}%`;
export const dateTime = (value) => (value ? value.replace('T', ' ').slice(0, 16) : '-');

export function RiskBadge({ level }) {
  return (
    <span className={`badge risk-${level.toLowerCase()}`}>
      <span aria-hidden="true">{ICONS[level]}</span> {level}
    </span>
  );
}

export function Card({ title, note, actions, children, className = '' }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="card-head">
          <div>
            {title && <h2>{title}</h2>}
            {note && <p className="muted">{note}</p>}
          </div>
          {actions}
        </header>
      )}
      {children}
    </section>
  );
}

export function Status({ loading, error }) {
  if (error) return <p className="message error" role="alert">{error}</p>;
  if (loading) return <p className="muted">Loading…</p>;
  return null;
}

/** One measure per chart, so every chart has a single y-axis. */
export function Chart({ title, data, x, y, unit = '', type = 'line', height = 190 }) {
  const Shape = type === 'bar' ? BarChart : LineChart;
  const format = (value) => Number(value).toLocaleString('en-IN', { maximumFractionDigits: 3 });
  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <ResponsiveContainer width="100%" height={height}>
        <Shape data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="#e6e5e0" vertical={false} />
          <XAxis dataKey={x} tick={{ fontSize: 11, fill: '#6b6a64' }} tickLine={false} minTickGap={24} />
          <YAxis tick={{ fontSize: 11, fill: '#6b6a64' }} tickLine={false} axisLine={false} width={52}
            domain={type === 'bar' ? [0, 'auto'] : ['auto', 'auto']} tickFormatter={format} />
          <Tooltip formatter={(value) => [`${format(value)} ${unit}`.trim(), title]} />
          {type === 'bar' ? (
            <Bar dataKey={y} fill={SERIES} radius={[4, 4, 0, 0]} isAnimationActive={false} />
          ) : (
            <Line dataKey={y} stroke={SERIES} strokeWidth={2} dot={false} isAnimationActive={false} />
          )}
        </Shape>
      </ResponsiveContainer>
    </figure>
  );
}

export function ProbabilityMeter({ probability, levels }) {
  return (
    <div className="meter" role="img"
      aria-label={`Flood probability ${percent(probability)}`}>
      <div className="meter-track">
        <span className="zone risk-low" style={{ width: percent(levels.medium, 2) }} />
        <span className="zone risk-medium" style={{ width: percent(levels.high - levels.medium, 2) }} />
        <span className="zone risk-high" style={{ width: percent(1 - levels.high, 2) }} />
        <span className="marker" style={{ left: percent(probability, 2) }} />
      </div>
      <p className="muted">
        Low below {percent(levels.medium)} · Medium from {percent(levels.medium)} · High from{' '}
        {percent(levels.high)}
      </p>
    </div>
  );
}

export function RiskResult({ prediction, subtitle }) {
  const { level, probability, levels, forecast_days: days, model_label: model } = prediction;
  return (
    <section className={`hero hero-${level.toLowerCase()}`}>
      <div className="hero-main">
        <RiskBadge level={level} />
        <p className="hero-number">{percent(probability)}</p>
        <p>chance of a flood within {days} days</p>
      </div>
      <div className="hero-side">
        <p className="hero-headline">{prediction.recommendations.headline}</p>
        <ProbabilityMeter probability={probability} levels={levels} />
        <p className="muted">{subtitle} Model: {model}.</p>
      </div>
    </section>
  );
}

export function Recommendations({ recommendations }) {
  return (
    <div className="grid two">
      {[
        ['For authorities', recommendations.authorities],
        ['For local communities', recommendations.community],
      ].map(([title, items]) => (
        <Card key={title} title={title}>
          <ul className="actions">
            {items.map((item) => <li key={item}>{item}</li>)}
          </ul>
        </Card>
      ))}
    </div>
  );
}
