import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Clock,
  Lock,
  LogOut,
  Minus,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Store,
  X,
  Zap,
} from 'lucide-react';
import AuthModal from './components/AuthModal';
import ChatPanel from './components/ChatPanel';
import CartPanel from './components/CartPanel';
import OrderTracker from './components/OrderTracker';
import {
  authApi,
  commerceApi,
  getStoredToken,
  setStoredToken,
  streamChat,
  streamOrderStatus,
} from './lib/api';

const CUISINE_BANNER_COLORS = {
  'South Indian': 'bg-[#FFF0B3]',
  Biryani: 'bg-[#FFE1D6]',
  'North Indian': 'bg-[#FDE2CC]',
  Chinese: 'bg-[#E9FBC0]',
  Desserts: 'bg-[#F5E1FF]',
  Healthy: 'bg-[#D8F5E3]',
  'Street Food': 'bg-[#FFE9B8]',
  Seafood: 'bg-[#D9EEFF]',
};

function SpiceMeter({ level = 0 }) {
  return (
    <span className="inline-flex items-center gap-0.5" title={`Spice level ${level}/5`}>
      {[1, 2, 3, 4, 5].map((n) => (
        <span
          key={n}
          className={`w-1.5 h-1.5 rounded-full ${
            n <= level ? 'bg-[#FF4F1F]' : 'bg-[#DDD3C2]'
          }`}
        />
      ))}
    </span>
  );
}

export default function App() {
  const [token, setToken] = useState(getStoredToken());
  const [user, setUser] = useState(null);
  const [authOpen, setAuthOpen] = useState(!getStoredToken());
  const [activeTab, setActiveTab] = useState('browse');
  const [cuisineFilter, setCuisineFilter] = useState('All');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState('rating'); // 'rating' | 'eta'
  const [safeOnly, setSafeOnly] = useState(false);

  const [threadId, setThreadId] = useState(() => `thr-${Math.random().toString(36).slice(2, 10)}`);
  const [messages, setMessages] = useState([]);
  const [isStreaming, setIsStreaming] = useState(false);

  const [cart, setCart] = useState(null);
  const [recentOrders, setRecentOrders] = useState([]);
  const [activeOrder, setActiveOrder] = useState(null);
  const [restaurants, setRestaurants] = useState([]);
  const [selectedRestaurant, setSelectedRestaurant] = useState(null);
  const [menu, setMenu] = useState([]);
  const [browseError, setBrowseError] = useState('');
  const [toast, setToast] = useState(null);

  const orderStreamAbortRef = useRef(null);
  const toastTimerRef = useRef(null);

  const showToast = useCallback((message, tone = 'success') => {
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    setToast({ message, tone, id: Date.now() });
    toastTimerRef.current = setTimeout(() => setToast(null), 2600);
  }, []);

  const loadWorkspace = useCallback(async (authToken) => {
    try {
      const meRes = await authApi.me(authToken);
      setUser(meRes.user);
      setAuthOpen(false);
      const [cartRes, ordersRes, restRes] = await Promise.all([
        commerceApi.getCart(),
        commerceApi.listOrders(),
        commerceApi.searchRestaurants({ city: meRes.user.city, only_open: true, limit: 25 }),
      ]);
      setCart(cartRes);
      setRestaurants(restRes.restaurants || []);
      const orders = ordersRes.orders || [];
      setRecentOrders(orders);
      if (orders.length) {
        setActiveOrder(orders[0]);
      }
    } catch {
      setStoredToken('');
      setToken('');
      setUser(null);
      setAuthOpen(true);
    }
  }, []);

  useEffect(() => {
    if (token) {
      loadWorkspace(token);
    }
  }, [token, loadWorkspace]);

  useEffect(() => {
    if (!activeOrder?.order_id || activeOrder?.terminal || !token) return;
    if (orderStreamAbortRef.current) {
      orderStreamAbortRef.current.abort();
    }
    const controller = new AbortController();
    orderStreamAbortRef.current = controller;

    streamOrderStatus({
      orderId: activeOrder.order_id,
      token,
      signal: controller.signal,
      onStatus: (update) => {
        setActiveOrder((prev) =>
          prev && prev.order_id === update.order_id ? { ...prev, ...update } : prev
        );
        setRecentOrders((prev) =>
          prev.map((o) => (o.order_id === update.order_id ? { ...o, ...update } : o))
        );
      },
    }).catch(() => {});

    return () => controller.abort();
  }, [activeOrder?.order_id, activeOrder?.terminal, token]);

  const cuisines = useMemo(() => {
    const uniq = Array.from(new Set(restaurants.map((r) => r.cuisine))).sort();
    return ['All', ...uniq];
  }, [restaurants]);

  const filteredRestaurants = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    let list = restaurants.filter((r) => {
      if (cuisineFilter !== 'All' && r.cuisine !== cuisineFilter) return false;
      if (q && !`${r.name} ${r.cuisine} ${r.id}`.toLowerCase().includes(q)) return false;
      return true;
    });
    list = [...list].sort((a, b) =>
      sortBy === 'eta' ? a.eta_minutes - b.eta_minutes : b.rating - a.rating
    );
    return list;
  }, [restaurants, cuisineFilter, searchQuery, sortBy]);

  const visibleMenu = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return menu.filter((d) => {
      if (safeOnly && !d.safe_for_user) return false;
      if (q && !`${d.name} ${d.id}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [menu, safeOnly, searchQuery]);

  const fastestEta = useMemo(() => {
    if (!restaurants.length) return 22;
    return Math.min(...restaurants.map((r) => r.eta_minutes || 25));
  }, [restaurants]);

  const cartQtyMap = useMemo(() => {
    const map = {};
    (cart?.items || []).forEach((i) => {
      map[i.dish_id] = i.quantity;
    });
    return map;
  }, [cart]);

  const handleAuthenticated = (newToken, newUser) => {
    setStoredToken(newToken);
    setToken(newToken);
    setUser(newUser);
    setAuthOpen(false);
    setMessages([]);
    setSelectedRestaurant(null);
    setSearchQuery('');
    showToast(`Signed in · ${newUser.city} (${newUser.diet.toUpperCase()})`);
  };

  const handleLogout = () => {
    setStoredToken('');
    setToken('');
    setUser(null);
    setCart(null);
    setActiveOrder(null);
    setRecentOrders([]);
    setMessages([]);
    setAuthOpen(true);
  };

  const handleSendChat = async (text) => {
    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now() + 1}`;

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', content: text },
      { id: assistantMsgId, role: 'assistant', content: '', traces: [] },
    ]);
    setIsStreaming(true);

    try {
      await streamChat({
        message: text,
        threadId,
        token,
        onEvent: (event, data) => {
          if (event === 'tool_call') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? { ...m, traces: [...(m.traces || []), { ...data, result: null }] }
                  : m
              )
            );
          } else if (event === 'tool_result') {
            setMessages((prev) =>
              prev.map((m) => {
                if (m.id !== assistantMsgId) return m;
                const traces = [...(m.traces || [])];
                const idx = traces.findIndex((t) => t.id === data.id && !t.result);
                if (idx >= 0) {
                  traces[idx] = { ...traces[idx], result: data.result };
                } else {
                  traces.push(data);
                }
                return { ...m, traces };
              })
            );
          } else if (event === 'token') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? { ...m, content: `${m.content}${data.text || ''}` }
                  : m
              )
            );
          } else if (event === 'cart_update') {
            setCart(data);
            showToast('Bag updated by Genie');
          } else if (event === 'done') {
            if (data.thread_id) setThreadId(data.thread_id);
            if (data.order) {
              setActiveOrder(data.order);
              setRecentOrders((prev) => [
                data.order,
                ...prev.filter((o) => o.order_id !== data.order.order_id),
              ]);
              showToast(`Order ${data.order.order_id} placed!`);
            }
          }
        },
      });
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? { ...m, content: `Connection error: ${err.message}` }
            : m
        )
      );
      showToast(err.message, 'error');
    } finally {
      setIsStreaming(false);
    }
  };

  const handleOpenMenu = async (rest) => {
    setSelectedRestaurant(rest);
    setActiveTab('browse');
    setSearchQuery('');
    setBrowseError('');
    try {
      const res = await commerceApi.getMenu(rest.id);
      setMenu(res.dishes || []);
    } catch (err) {
      setBrowseError(err.message);
      showToast(err.message, 'error');
    }
  };

  const handleAddDish = async (dish) => {
    setBrowseError('');
    try {
      const res = await commerceApi.addToCart(dish.id, 1);
      setCart(res.cart);
      showToast(`+1 ${dish.name} added`);
    } catch (err) {
      setBrowseError(err.message);
      showToast(err.message, 'error');
    }
  };

  const handleUpdateQty = async (dishId, qty) => {
    const updated = await commerceApi.updateCartItem(dishId, qty);
    setCart(updated);
    if (qty === 0) showToast('Item removed from bag', 'info');
  };

  const handleClearCart = async () => {
    const updated = await commerceApi.clearCart();
    setCart(updated);
    showToast('Bag cleared', 'info');
  };

  const handlePreviewAndPlace = async (action, payload) => {
    if (action === 'preview') {
      const p = await commerceApi.previewOrder();
      showToast(`Locked total · ${p.confirmation_id}`);
      return p;
    }
    const res = await commerceApi.placeOrder(payload.confirmation_id, payload.high_value_confirmed);
    setActiveOrder(res.order);
    setRecentOrders((prev) => [
      res.order,
      ...prev.filter((o) => o.order_id !== res.order.order_id),
    ]);
    const updatedCart = await commerceApi.getCart();
    setCart(updatedCart);
    showToast(`Order ${res.order.order_id} placed!`);
    return res.order;
  };

  const handleCancelOrder = async (orderId) => {
    const res = await commerceApi.cancelOrder(orderId);
    setActiveOrder(res.order);
    setRecentOrders((prev) =>
      prev.map((o) => (o.order_id === orderId ? res.order : o))
    );
    showToast(`Order ${orderId} cancelled`, 'info');
  };

  return (
    <div className="min-h-screen flex flex-col">
      {/* Zepto-inspired Deep Plum Masthead with Live Delivery Timer */}
      <header className="sticky top-0 z-30 bg-[#2B193D] text-white border-b-2 border-[#1C1613]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-[68px] flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => {
                setActiveTab('browse');
                setSelectedRestaurant(null);
              }}
              className="leading-none text-left cursor-pointer"
            >
              <h1 className="font-editorial text-[24px] font-bold tracking-tight text-white">
                Twiggy <span className="text-[#F9D423] italic">Genie</span>
              </h1>
              <p className="font-mono text-[9px] uppercase tracking-[0.2em] text-white/65 mt-0.5">
                Quick-Commerce · MCP
              </p>
            </button>
            <div className="hidden sm:flex items-center gap-1.5 rounded-xl bg-[#D9F94E] text-[#1C1613] border border-[#1C1613] px-3 py-1.5 shrink-0">
              <Zap className="w-3.5 h-3.5 fill-current" />
              <div className="leading-none">
                <span className="font-mono text-[11px] font-extrabold block">
                  {fastestEta} mins
                </span>
                <span className="font-mono text-[9px] font-semibold uppercase block">
                  {user?.city || 'Bengaluru'}
                </span>
              </div>
            </div>
          </div>

          <nav className="flex items-center rounded-xl bg-white/10 p-1 gap-1">
            <button
              type="button"
              onClick={() => setActiveTab('browse')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-mono text-[11px] font-bold uppercase tracking-wide active:scale-95 transition cursor-pointer ${
                activeTab === 'browse'
                  ? 'bg-[#F9D423] text-[#1C1613]'
                  : 'text-white/80 hover:text-white'
              }`}
            >
              <Store className="w-3.5 h-3.5" /> Browse
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('chat')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-mono text-[11px] font-bold uppercase tracking-wide active:scale-95 transition cursor-pointer ${
                activeTab === 'chat'
                  ? 'bg-[#F9D423] text-[#1C1613]'
                  : 'text-white/80 hover:text-white'
              }`}
            >
              <Sparkles className="w-3.5 h-3.5" /> Genie AI
            </button>
          </nav>

          <div className="flex items-center gap-2">
            {user ? (
              <>
                <button
                  type="button"
                  onClick={() => setAuthOpen(true)}
                  title="Switch diet profile or city"
                  className="hidden lg:flex items-center gap-1.5 rounded-xl border border-white/25 bg-white/10 hover:bg-white/20 px-3 py-1.5 font-mono text-[10px] font-bold uppercase transition cursor-pointer"
                >
                  <ShieldCheck className="w-3.5 h-3.5 text-[#D9F94E]" />
                  <span>{user.diet}</span>
                  {user.allergens?.length > 0 && (
                    <span className="ml-1 rounded-full bg-[#FF4F1F] px-2 py-0.5 text-[9px] text-white">
                      No {user.allergens.join(', ')}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="rounded-xl bg-white/10 hover:bg-white/20 p-2 text-white active:scale-95 transition cursor-pointer"
                  title="Sign out"
                >
                  <LogOut className="w-4 h-4" />
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => setAuthOpen(true)}
                className="rounded-xl bg-[#FF4F1F] hover:bg-[#E03D11] px-4 py-2 font-mono text-xs font-bold uppercase text-white transition cursor-pointer"
              >
                Sign In
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Main Layout */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-5 grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-8 space-y-4">
          {activeTab === 'chat' ? (
            <div className="h-[calc(100vh-7.5rem)] min-h-[560px]">
              <ChatPanel
                messages={messages}
                isStreaming={isStreaming}
                onSend={handleSendChat}
                onReset={() => {
                  setMessages([]);
                  setThreadId(`thr-${Math.random().toString(36).slice(2, 10)}`);
                  showToast('Started fresh chat', 'info');
                }}
                user={user}
                quickRestaurants={restaurants}
                onOpenRestaurant={handleOpenMenu}
              />
            </div>
          ) : (
            <div className="space-y-4">
              {!selectedRestaurant && (
                <div className="neo-card rounded-2xl bg-[#FFF0B3] px-5 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <span className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-[#2B193D]">
                      ⚡ Express Bazaar · {user?.city || 'Bengaluru'}
                    </span>
                    <h2 className="font-editorial text-2xl sm:text-[26px] font-bold text-[#1C1613] leading-tight mt-0.5">
                      Safe food, delivered in{' '}
                      <span className="underline decoration-[#FF4F1F] decoration-4">
                        {fastestEta}+ mins
                      </span>
                    </h2>
                  </div>
                  <button
                    type="button"
                    onClick={() => setActiveTab('chat')}
                    className="inline-flex items-center gap-1.5 rounded-xl border-2 border-[#1C1613] bg-[#2B193D] text-[#D9F94E] hover:bg-[#1C1613] active:scale-95 font-mono text-[11px] font-bold uppercase px-4 py-2.5 shrink-0 transition cursor-pointer"
                  >
                    <Sparkles className="w-3.5 h-3.5" /> Ask Genie Instead
                  </button>
                </div>
              )}

              {/* Search + Sort / Safe-only Controls */}
              <div className="flex flex-col sm:flex-row gap-2.5">
                <div className="flex-1 flex items-center gap-2 rounded-xl border-2 border-[#1C1613] bg-[#FFFDF8] px-3 py-2 shadow-[2px_2px_0_#1C1613]">
                  <Search className="w-4 h-4 text-[#5F5349] shrink-0" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder={
                      selectedRestaurant
                        ? `Search dishes in ${selectedRestaurant.name}…`
                        : 'Search kitchens, cuisines, or IDs (e.g. R007)…'
                    }
                    className="flex-1 bg-transparent text-sm text-[#1C1613] placeholder:text-[#8E8073] focus:outline-none"
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={() => setSearchQuery('')}
                      className="text-[#7A6E63] hover:text-[#1C1613] cursor-pointer"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>

                {!selectedRestaurant ? (
                  <div className="inline-flex rounded-xl border-2 border-[#1C1613] bg-[#FFFDF8] overflow-hidden shrink-0 shadow-[2px_2px_0_#1C1613]">
                    <button
                      type="button"
                      onClick={() => setSortBy('rating')}
                      className={`px-3 py-2 font-mono text-[10px] font-bold uppercase transition cursor-pointer ${
                        sortBy === 'rating' ? 'bg-[#1C1613] text-[#F9D423]' : 'text-[#5F5349]'
                      }`}
                    >
                      ★ Rated
                    </button>
                    <button
                      type="button"
                      onClick={() => setSortBy('eta')}
                      className={`px-3 py-2 font-mono text-[10px] font-bold uppercase transition cursor-pointer ${
                        sortBy === 'eta' ? 'bg-[#1C1613] text-[#D9F94E]' : 'text-[#5F5349]'
                      }`}
                    >
                      ⚡ Fastest
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => setSafeOnly((v) => !v)}
                    className={`rounded-xl border-2 border-[#1C1613] px-3.5 py-2 font-mono text-[10px] font-bold uppercase whitespace-nowrap shadow-[2px_2px_0_#1C1613] active:scale-95 transition cursor-pointer ${
                      safeOnly ? 'bg-[#198754] text-white' : 'bg-[#FFFDF8] text-[#1C1613]'
                    }`}
                  >
                    {safeOnly ? '✓ Safe Only' : 'Show Safe Only'}
                  </button>
                )}
              </div>

              {!selectedRestaurant ? (
                <div className="flex items-center gap-2 overflow-x-auto pb-1">
                  {cuisines.map((c) => (
                    <button
                      key={c}
                      type="button"
                      onClick={() => setCuisineFilter(c)}
                      className={`rounded-full border-1.5 border-[#1C1613] px-3.5 py-1.5 font-mono text-[11px] font-bold whitespace-nowrap active:scale-95 transition cursor-pointer ${
                        cuisineFilter === c
                          ? 'bg-[#1C1613] text-[#F9D423]'
                          : 'bg-[#FFFDF8] text-[#1C1613] hover:bg-[#D9F94E]/50'
                      }`}
                    >
                      {c}
                    </button>
                  ))}
                </div>
              ) : (
                <div className="neo-card rounded-2xl bg-[#FFFDF8] px-5 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-md bg-[#2B193D] text-[#D9F94E] font-mono text-[10px] font-bold px-2 py-0.5">
                        {selectedRestaurant.id}
                      </span>
                      <span className="inline-flex items-center gap-1 rounded-md bg-[#E9FBC0] border border-[#1C1613] font-mono text-[10px] font-bold px-2 py-0.5">
                        <Clock className="w-3 h-3" /> {selectedRestaurant.eta_minutes} mins
                      </span>
                      <span className="inline-flex items-center gap-2 font-mono text-[10px] text-[#5F5349] ml-1">
                        <span className="inline-flex items-center gap-1">
                          <span className="w-2 h-2 rounded-sm bg-[#198754] border border-[#1C1613]" /> Veg
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <span className="w-2 h-2 rounded-sm bg-[#F9D423] border border-[#1C1613]" /> Egg
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <span className="w-2 h-2 rounded-sm bg-[#FF4F1F] border border-[#1C1613]" /> Non-Veg
                        </span>
                      </span>
                    </div>
                    <h2 className="font-editorial text-2xl font-bold text-[#1C1613] mt-1">
                      {selectedRestaurant.name}
                    </h2>
                    <p className="text-xs italic text-[#5F5349]">{selectedRestaurant.description}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedRestaurant(null);
                      setMenu([]);
                      setSearchQuery('');
                      setSafeOnly(false);
                      setBrowseError('');
                    }}
                    className="rounded-xl border-2 border-[#1C1613] bg-[#F7F3EA] hover:bg-[#D9F94E] active:scale-95 font-mono text-[11px] font-bold uppercase px-3 py-2 shrink-0 cursor-pointer transition"
                  >
                    ← All
                  </button>
                </div>
              )}

              {browseError && (
                <div className="rounded-xl border-2 border-[#FF4F1F] bg-[#FF4F1F]/10 px-4 py-2.5 text-xs font-semibold text-[#A32B0B]">
                  {browseError}
                </div>
              )}

              {!selectedRestaurant ? (
                filteredRestaurants.length === 0 ? (
                  <div className="neo-card rounded-2xl bg-[#FFFDF8] p-8 text-center">
                    <p className="font-editorial text-lg font-bold text-[#1C1613]">
                      No kitchens match "{searchQuery}"
                    </p>
                    <button
                      type="button"
                      onClick={() => {
                        setSearchQuery('');
                        setCuisineFilter('All');
                      }}
                      className="mt-3 rounded-xl border-2 border-[#1C1613] bg-[#D9F94E] px-4 py-1.5 font-mono text-xs font-bold uppercase cursor-pointer"
                    >
                      Clear Filters
                    </button>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                    {filteredRestaurants.map((r) => {
                      const banner = CUISINE_BANNER_COLORS[r.cuisine] || 'bg-[#F0EAE0]';
                      return (
                        <button
                          key={r.id}
                          type="button"
                          onClick={() => handleOpenMenu(r)}
                          className="neo-card animate-card rounded-2xl bg-[#FFFDF8] overflow-hidden text-left hover:-translate-y-1 hover:shadow-[6px_6px_0_#1C1613] active:translate-y-0 transition-all cursor-pointer flex flex-col"
                        >
                          <div
                            className={`${banner} px-3.5 py-3 border-b-2 border-[#1C1613] flex items-center justify-between gap-2`}
                          >
                            <span className="font-mono text-[10px] font-extrabold uppercase tracking-wider text-[#1C1613]">
                              {r.cuisine}
                            </span>
                            <span className="inline-flex items-center gap-1 rounded-lg bg-[#1C1613] text-[#D9F94E] font-mono text-[11px] font-bold px-2 py-0.5">
                              <Clock className="w-3 h-3" /> {r.eta_minutes}m
                            </span>
                          </div>
                          <div className="p-3.5 flex-1 flex flex-col justify-between gap-2.5">
                            <div>
                              <div className="flex items-start justify-between gap-2">
                                <h3 className="font-editorial text-lg font-bold text-[#1C1613] leading-snug">
                                  {r.name}
                                </h3>
                                <span className="rounded-md bg-[#198754] text-white font-mono text-[10px] font-bold px-1.5 py-0.5 shrink-0">
                                  ★ {r.rating}
                                </span>
                              </div>
                              <p className="text-[11px] italic text-[#695D52] mt-1 line-clamp-2">
                                {r.description}
                              </p>
                            </div>
                            <div className="pt-2 border-t border-dotted border-[#CBBDA8] flex items-center justify-between font-mono text-[10px] font-bold text-[#5F5349]">
                              <span>
                                {r.id} · {'₹'.repeat(r.price_band || 2)}
                              </span>
                              <span className="text-[#FF4F1F]">MENU →</span>
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                  {visibleMenu.map((dish) => {
                    const qty = cartQtyMap[dish.id] || 0;
                    return (
                      <div
                        key={dish.id}
                        className={`rounded-2xl border-2 p-3.5 flex flex-col justify-between gap-3 animate-card transition-all ${
                          dish.safe_for_user
                            ? 'border-[#1C1613] bg-[#FFFDF8] shadow-[3px_3px_0_#1C1613] hover:-translate-y-0.5'
                            : 'border-[#CBBDA8] bg-[#F2ECE1]/80'
                        }`}
                      >
                        <div>
                          <div className="flex items-center justify-between gap-2 mb-1.5">
                            <div className="flex items-center gap-1.5">
                              <span
                                className={`w-3 h-3 rounded-sm border border-[#1C1613] shrink-0 ${
                                  dish.veg_type === 'veg'
                                    ? 'bg-[#198754]'
                                    : dish.veg_type === 'egg'
                                    ? 'bg-[#F9D423]'
                                    : 'bg-[#FF4F1F]'
                                }`}
                              />
                              <span className="font-mono text-[10px] font-bold text-[#695D52]">
                                {dish.id}
                              </span>
                              {dish.jain_friendly && (
                                <span className="rounded bg-[#D9F94E] border border-[#1C1613] px-1.5 py-0.5 font-mono text-[9px] font-bold uppercase">
                                  Jain
                                </span>
                              )}
                            </div>
                            <span className="inline-flex items-center gap-1 font-mono text-[10px] font-bold text-[#2B193D]">
                              <Clock className="w-3 h-3" /> {dish.eta_minutes}m
                            </span>
                          </div>

                          <h3 className="font-editorial text-base font-bold text-[#1C1613] leading-snug">
                            {dish.name}
                          </h3>
                          <div className="flex items-center gap-2 font-mono text-[10px] text-[#695D52] mt-1.5">
                            <SpiceMeter level={dish.spice_level} />
                            {dish.allergens?.length > 0 && (
                              <span>· {dish.allergens.join(', ')}</span>
                            )}
                          </div>

                          {!dish.safe_for_user && (
                            <div className="mt-2 rounded-lg bg-[#FF4F1F]/12 border border-[#FF4F1F]/40 px-2.5 py-1.5 flex items-start gap-1.5 text-[10px] font-mono font-bold text-[#A32B0B]">
                              <Lock className="w-3 h-3 shrink-0 mt-0.5" />
                              <span>
                                {dish.blocked_code}: {dish.blocked_reason}
                              </span>
                            </div>
                          )}
                        </div>

                        <div className="flex items-center justify-between pt-2 border-t border-dotted border-[#CBBDA8]">
                          <span className="font-mono text-base font-extrabold text-[#1C1613]">
                            ₹{dish.price}
                          </span>
                          {dish.safe_for_user ? (
                            qty > 0 ? (
                              <div className="inline-flex items-center rounded-xl border-2 border-[#1C1613] bg-[#198754] text-white overflow-hidden">
                                <button
                                  type="button"
                                  onClick={() => handleUpdateQty(dish.id, qty - 1)}
                                  className="px-2.5 py-1 hover:bg-black/15 active:scale-90 transition cursor-pointer"
                                >
                                  <Minus className="w-3.5 h-3.5" />
                                </button>
                                <span className="px-2 font-mono text-xs font-bold">{qty}</span>
                                <button
                                  type="button"
                                  onClick={() => handleAddDish(dish)}
                                  className="px-2.5 py-1 hover:bg-black/15 active:scale-90 transition cursor-pointer"
                                >
                                  <Plus className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                onClick={() => handleAddDish(dish)}
                                className="inline-flex items-center gap-1 rounded-xl border-2 border-[#1C1613] bg-[#D9F94E] hover:bg-[#198754] hover:text-white active:scale-95 px-4 py-1 font-mono text-xs font-extrabold uppercase transition cursor-pointer"
                              >
                                <Plus className="w-3.5 h-3.5" /> Add
                              </button>
                            )
                          ) : (
                            <span className="rounded-lg border border-[#CBBDA8] bg-white/70 px-2.5 py-1 font-mono text-[10px] font-bold uppercase text-[#8E8073]">
                              Blocked
                            </span>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Sticky Right Column: Your Bag + Live Dispatch */}
        <aside className="lg:col-span-4 lg:sticky lg:top-[84px] space-y-4">
          <CartPanel
            cart={cart}
            onUpdateQty={handleUpdateQty}
            onClear={handleClearCart}
            onPreviewAndPlace={handlePreviewAndPlace}
          />
          <OrderTracker
            order={activeOrder}
            recentOrders={recentOrders}
            onSelectOrder={(o) => setActiveOrder(o)}
            onCancel={handleCancelOrder}
          />
        </aside>
      </main>

      {/* Slide-in Live Toast Notification */}
      {toast && (
        <div
          key={toast.id}
          className={`fixed bottom-5 left-1/2 z-50 animate-toast rounded-full border-2 border-[#1C1613] px-4 py-2 font-mono text-xs font-bold shadow-[3px_3px_0_#1C1613] ${
            toast.tone === 'error'
              ? 'bg-[#FF4F1F] text-white'
              : toast.tone === 'info'
              ? 'bg-[#2B193D] text-[#D9F94E]'
              : 'bg-[#198754] text-white'
          }`}
        >
          {toast.message}
        </div>
      )}

      <AuthModal
        isOpen={authOpen}
        onClose={() => setAuthOpen(false)}
        onAuthenticated={handleAuthenticated}
        canClose={Boolean(user)}
      />
    </div>
  );
}
