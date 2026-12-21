const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

export function getApiUrl(path) {
  return `${API_BASE}${path}`;
}

export function getStoredToken() {
  return localStorage.getItem('twiggy_token') || '';
}

export function setStoredToken(token) {
  if (token) {
    localStorage.setItem('twiggy_token', token);
  } else {
    localStorage.removeItem('twiggy_token');
  }
}

async function apiFetch(path, options = {}, token = '') {
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };
  const authToken = token || getStoredToken();
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }
  const resp = await fetch(getApiUrl(path), {
    ...options,
    headers,
  });
  let data = null;
  try {
    data = await resp.json();
  } catch {
    data = null;
  }
  if (!resp.ok) {
    const detail = data?.detail;
    const msg =
      typeof detail === 'string'
        ? detail
        : detail?.message || data?.message || `Request failed (${resp.status})`;
    const err = new Error(msg);
    err.status = resp.status;
    err.data = data;
    throw err;
  }
  return data;
}

export const authApi = {
  signup: (payload) =>
    apiFetch('/api/auth/signup', { method: 'POST', body: JSON.stringify(payload) }),
  login: (payload) =>
    apiFetch('/api/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
  me: (token) => apiFetch('/api/me', { method: 'GET' }, token),
  evalToken: (payload) =>
    apiFetch('/api/eval/token', { method: 'POST', body: JSON.stringify(payload) }),
};

export const commerceApi = {
  searchRestaurants: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return apiFetch(`/api/restaurants${suffix}`);
  },
  getMenu: (restaurantId) => apiFetch(`/api/restaurants/${encodeURIComponent(restaurantId)}/menu`),
  getCart: () => apiFetch('/api/cart'),
  addToCart: (dish_id, quantity = 1, replace_cart = false) =>
    apiFetch('/api/cart/items', {
      method: 'POST',
      body: JSON.stringify({ dish_id, quantity, replace_cart }),
    }),
  updateCartItem: (dishId, quantity) =>
    apiFetch(`/api/cart/items/${encodeURIComponent(dishId)}`, {
      method: 'PATCH',
      body: JSON.stringify({ quantity }),
    }),
  removeCartItem: (dishId) =>
    apiFetch(`/api/cart/items/${encodeURIComponent(dishId)}`, { method: 'DELETE' }),
  clearCart: () => apiFetch('/api/cart', { method: 'DELETE' }),
  previewOrder: () => apiFetch('/api/orders/preview', { method: 'POST' }),
  placeOrder: (confirmation_id, high_value_confirmed = false) =>
    apiFetch('/api/orders', {
      method: 'POST',
      body: JSON.stringify({ confirmation_id, high_value_confirmed }),
    }),
  listOrders: () => apiFetch('/api/orders'),
  trackOrder: (orderId) => apiFetch(`/api/orders/${encodeURIComponent(orderId)}`),
  cancelOrder: (orderId) =>
    apiFetch(`/api/orders/${encodeURIComponent(orderId)}/cancel`, { method: 'POST' }),
};

/**
 * Parse an SSE stream from fetch() Response body.
 */
async function consumeSseResponse(resp, onEvent) {
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split('\n\n');
    buffer = blocks.pop() || '';

    for (const block of blocks) {
      const lines = block.split('\n');
      let event = 'message';
      const dataLines = [];
      for (const line of lines) {
        if (line.startsWith(':')) continue;
        if (line.startsWith('event:')) {
          event = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (!dataLines.length) continue;
      const raw = dataLines.join('\n');
      try {
        onEvent(event, JSON.parse(raw));
      } catch {
        onEvent(event, { raw });
      }
    }
  }
}

export async function streamChat({ message, threadId, token, onEvent, signal }) {
  const resp = await fetch(getApiUrl('/api/chat'), {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token || getStoredToken()}`,
    },
    body: JSON.stringify({ message, thread_id: threadId }),
    signal,
  });
  if (!resp.ok || !resp.body) {
    throw new Error(`Chat stream failed (${resp.status})`);
  }
  await consumeSseResponse(resp, onEvent);
}

export async function streamOrderStatus({ orderId, token, onStatus, signal }) {
  const resp = await fetch(getApiUrl(`/api/orders/${encodeURIComponent(orderId)}/stream`), {
    method: 'GET',
    headers: {
      Authorization: `Bearer ${token || getStoredToken()}`,
    },
    signal,
  });
  if (!resp.ok || !resp.body) {
    throw new Error(`Order stream failed (${resp.status})`);
  }
  await consumeSseResponse(resp, (event, data) => {
    if (event === 'status') onStatus(data);
  });
}
