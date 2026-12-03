import { useState } from 'react';
import { api, useApi } from '../api.js';
import { Card, RiskBadge, Status, dateTime } from '../components.jsx';

export default function Notifications() {
  const { data, error, loading, reload } = useApi('/notifications');
  const [filter, setFilter] = useState('all');

  const [failure, setFailure] = useState('');

  async function mark(path) {
    setFailure('');
    try {
      await api.post(path);
      await reload();
      window.dispatchEvent(new Event('alerts-changed'));
    } catch (problem) {
      setFailure(problem.message);
    }
  }

  const shown = (data ?? []).filter((item) =>
    filter === 'all' ? true : filter === 'unread' ? !item.is_read : item.level === filter);

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Notifications</h1>
          <p className="muted">Alerts raised by the system. A copy is written to logs/alerts.log.</p>
        </div>
        <div className="row">
          <label>
            Show
            <select value={filter} onChange={(event) => setFilter(event.target.value)}>
              <option value="all">All</option>
              <option value="unread">Unread</option>
              <option value="High">High</option>
              <option value="Medium">Medium</option>
            </select>
          </label>
          <button type="button" className="secondary" onClick={reload}>Refresh</button>
          <button type="button" onClick={() => mark('/notifications/read-all')}>Mark all read</button>
        </div>
      </header>
      <Status loading={loading} error={error || failure} />
      {data && shown.length === 0 && <Card><p className="muted">No notifications to show.</p></Card>}

      {shown.map((item) => (
        <Card key={item.id} className={`notice notice-${item.level.toLowerCase()} ${item.is_read ? 'read' : ''}`}>
          <div className="card-head">
            <div>
              <RiskBadge level={item.level} /> <strong>{item.title}</strong>
              {!item.is_read && <span className="new">New</span>}
              <p>{item.message}</p>
              <p className="muted small">{dateTime(item.created_at)}</p>
            </div>
            {!item.is_read && (
              <button type="button" className="secondary" onClick={() => mark(`/notifications/${item.id}/read`)}>
                Mark read
              </button>
            )}
          </div>
          <details>
            <summary>Recommended actions</summary>
            <div className="grid two">
              {[['Authorities', item.actions.authorities], ['Communities', item.actions.community]].map(([title, list]) => (
                <div key={title}>
                  <h3>{title}</h3>
                  <ul className="actions">{list.map((text) => <li key={text}>{text}</li>)}</ul>
                </div>
              ))}
            </div>
          </details>
        </Card>
      ))}
    </>
  );
}
