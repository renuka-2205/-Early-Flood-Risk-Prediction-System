import { useCallback, useEffect, useRef, useState } from 'react';

async function request(path, options = {}) {
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: { 'X-Requested-With': 'flood-app', ...options.headers },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || `Request failed (${response.status})`);
  return body;
}

const withJson = (method) => (path, data = {}) =>
  request(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });

export const api = {
  get: (path) => request(path),
  post: withJson('POST'),
  put: withJson('PUT'),
  upload: (path, file) => {
    const form = new FormData();
    form.append('file', file);
    return request(path, { method: 'POST', body: form });
  },
};

/** Load a GET endpoint and expose a reload function. */
export function useApi(path) {
  const [state, setState] = useState({ data: null, error: '', loading: true });

  const latest = useRef(0);

  const reload = useCallback(() => {
    // Only the newest request may update the page; slower, older replies are ignored.
    latest.current += 1;
    const ticket = latest.current;
    const apply = (next) => ticket === latest.current && setState(next);
    return api
      .get(path)
      .then((data) => apply({ data, error: '', loading: false }))
      .catch((error) => apply({ data: null, error: error.message, loading: false }));
  }, [path]);

  useEffect(() => {
    reload();
  }, [reload]);

  return { ...state, reload };
}
