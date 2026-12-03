import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { api } from './api.js';
import Dashboard from './pages/Dashboard.jsx';
import DataSources from './pages/DataSources.jsx';
import History from './pages/History.jsx';
import Insights from './pages/Insights.jsx';
import Models from './pages/Models.jsx';
import Notifications from './pages/Notifications.jsx';
import Predict from './pages/Predict.jsx';
import Settings from './pages/Settings.jsx';

const PAGES = [
  ['/', 'Dashboard', Dashboard],
  ['/predict', 'Predict', Predict],
  ['/notifications', 'Notifications', Notifications],
  ['/history', 'History', History],
  ['/data', 'Data', DataSources],
  ['/insights', 'Insights', Insights],
  ['/models', 'Models', Models],
  ['/settings', 'Settings', Settings],
];
const POLL_MS = 15000;

export default function App() {
  const [unread, setUnread] = useState(0);
  const [popup, setPopup] = useState(null);
  const seen = useRef(null);
  const { pathname } = useLocation();

  const checkAlerts = useCallback(() => {
    api.get('/notifications/unread').then(({ count, latest }) => {
      setUnread(count);
      const id = latest?.id ?? 0;
      if (seen.current !== null && id > seen.current) setPopup(latest);
      seen.current = Math.max(seen.current ?? 0, id);
    }).catch(() => {});
  }, []);

  useEffect(() => {
    checkAlerts();
    const timer = setInterval(checkAlerts, POLL_MS);
    window.addEventListener('alerts-changed', checkAlerts);
    return () => {
      clearInterval(timer);
      window.removeEventListener('alerts-changed', checkAlerts);
    };
  }, [checkAlerts, pathname]);

  return (
    <div className="shell">
      <aside className="sidebar">
        <p className="brand">Early Flood Risk<span>Guwahati, Assam</span></p>
        <nav>
          {PAGES.map(([path, label]) => (
            <NavLink key={path} to={path} end={path === '/'}>
              {label}
              {path === '/notifications' && unread > 0 && <span className="count">{unread}</span>}
            </NavLink>
          ))}
        </nav>
      </aside>

      <main>
        <Routes>
          {PAGES.map(([path, , Page]) => <Route key={path} path={path} element={<Page />} />)}
          <Route path="*" element={<Dashboard />} />
        </Routes>
      </main>

      {popup && (
        <div className={`toast hero-${popup.level.toLowerCase()}`} role="alert">
          <strong>{popup.title}</strong>
          <p>{popup.message}</p>
          <div className="row">
            <Link to="/notifications" onClick={() => setPopup(null)}>View</Link>
            <button type="button" className="link" onClick={() => setPopup(null)}>Dismiss</button>
          </div>
        </div>
      )}
    </div>
  );
}
