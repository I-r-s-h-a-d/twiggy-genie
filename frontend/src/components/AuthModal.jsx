import { useState } from 'react';
import { ShieldCheck, Zap, X } from 'lucide-react';
import { authApi } from '../lib/api';

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Pune', 'Chennai'];
const DIETS = [
  { id: 'veg', label: 'Veg' },
  { id: 'jain', label: 'Jain' },
  { id: 'eggetarian', label: 'Egg' },
  { id: 'nonveg', label: 'Non-Veg' },
];
const ALLERGENS = ['peanut', 'dairy', 'gluten', 'soy', 'egg', 'tree_nut', 'shellfish'];

export default function AuthModal({ isOpen, onClose, onAuthenticated, canClose = false }) {
  const [mode, setMode] = useState('signup');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [diet, setDiet] = useState('veg');
  const [allergens, setAllergens] = useState(['peanut']);
  const [city, setCity] = useState('Bengaluru');
  const [address, setAddress] = useState('12 MG Road, Indiranagar');
  const [budget, setBudget] = useState(500);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  if (!isOpen) return null;

  const toggleAllergen = (item) => {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]
    );
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const payload =
        mode === 'login'
          ? { email, password }
          : {
              email,
              password,
              diet,
              allergens,
              city,
              address,
              default_budget: Number(budget) || 500,
            };
      const res = mode === 'login' ? await authApi.login(payload) : await authApi.signup(payload);
      onAuthenticated(res.token, res.user);
    } catch (err) {
      setError(err.message || 'Authentication failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleQuickDemo = async () => {
    setError('');
    setLoading(true);
    try {
      const { token } = await authApi.evalToken({
        diet,
        allergens,
        city,
        budget: Number(budget) || 500,
      });
      const { user } = await authApi.me(token);
      onAuthenticated(token, user);
    } catch (err) {
      setError(err.message || 'Could not start demo session.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#2B193D]/65 backdrop-blur-[3px] p-4">
      <div className="relative w-full max-w-[490px] bg-[#FFFDF8] neo-card rounded-2xl overflow-hidden">
        {/* Zepto-inspired deep plum banner + editorial serif headline */}
        <div className="bg-[#2B193D] text-[#FFFDF8] px-6 py-5 border-b-2 border-[#1C1613]">
          <div className="flex items-start justify-between gap-3">
            <div>
              <span className="inline-flex items-center gap-1 rounded-full bg-[#D9F94E] text-[#1C1613] font-mono text-[10px] font-bold uppercase tracking-wider px-2.5 py-0.5">
                <Zap className="w-3 h-3 fill-current" /> 18–30 min · MCP Verified
              </span>
              <h2 className="font-editorial text-[30px] leading-tight font-bold mt-2">
                Twiggy Genie
              </h2>
              <p className="text-xs text-white/80 mt-0.5">
                Quick-commerce speed meets server-side diet &amp; allergy guardrails.
              </p>
            </div>
            {canClose && (
              <button
                onClick={onClose}
                className="rounded-lg bg-white/10 hover:bg-white/20 p-1.5 text-white transition cursor-pointer"
                aria-label="Close"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          <div className="grid grid-cols-2 rounded-xl border-2 border-[#1C1613] overflow-hidden bg-[#F7F3EA]">
            <button
              type="button"
              onClick={() => {
                setMode('signup');
                setError('');
              }}
              className={`py-2 font-mono text-xs font-bold uppercase tracking-wider transition cursor-pointer ${
                mode === 'signup' ? 'bg-[#1C1613] text-[#F9D423]' : 'text-[#5F5349]'
              }`}
            >
              Sign Up
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setError('');
              }}
              className={`py-2 font-mono text-xs font-bold uppercase tracking-wider transition cursor-pointer ${
                mode === 'login' ? 'bg-[#1C1613] text-[#F9D423]' : 'text-[#5F5349]'
              }`}
            >
              Log In
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F5349] mb-1">
                Email
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@city.in"
                className="w-full rounded-xl border-2 border-[#1C1613]/20 focus:border-[#2B193D] bg-[#F7F3EA] px-3 py-2 text-sm focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F5349] mb-1">
                Password
              </label>
              <input
                type="password"
                required
                minLength={mode === 'signup' ? 6 : 1}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••"
                className="w-full rounded-xl border-2 border-[#1C1613]/20 focus:border-[#2B193D] bg-[#F7F3EA] px-3 py-2 text-sm focus:outline-none"
              />
            </div>
          </div>

          {mode === 'signup' && (
            <>
              <div>
                <label className="block font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F5349] mb-1.5">
                  Diet Profile
                </label>
                <div className="grid grid-cols-4 gap-2">
                  {DIETS.map((d) => (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => setDiet(d.id)}
                      className={`rounded-xl border-2 py-2 text-xs font-bold transition cursor-pointer ${
                        diet === d.id
                          ? 'border-[#1C1613] bg-[#D9F94E] text-[#1C1613] shadow-[2px_2px_0_#1C1613]'
                          : 'border-[#DDD3C2] bg-[#F7F3EA] text-[#5F5349] hover:border-[#1C1613]'
                      }`}
                    >
                      {d.label}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F5349] mb-1.5">
                  Allergens Blocked in Code
                </label>
                <div className="flex flex-wrap gap-1.5">
                  {ALLERGENS.map((item) => {
                    const active = allergens.includes(item);
                    return (
                      <button
                        key={item}
                        type="button"
                        onClick={() => toggleAllergen(item)}
                        className={`rounded-full px-3 py-1 text-[11px] font-mono font-semibold border transition cursor-pointer ${
                          active
                            ? 'border-[#1C1613] bg-[#FF4F1F] text-white'
                            : 'border-[#DDD3C2] bg-white text-[#5F5349] hover:border-[#1C1613]'
                        }`}
                      >
                        {active ? '✕ ' : '+ '}
                        {item.replace('_', ' ')}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F5349] mb-1">
                    City
                  </label>
                  <select
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    className="w-full rounded-xl border-2 border-[#1C1613]/20 bg-[#F7F3EA] px-3 py-2 text-sm focus:border-[#2B193D] focus:outline-none"
                  >
                    {CITIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F5349] mb-1">
                    Budget (₹)
                  </label>
                  <input
                    type="number"
                    min={100}
                    max={50000}
                    value={budget}
                    onChange={(e) => setBudget(e.target.value)}
                    className="w-full rounded-xl border-2 border-[#1C1613]/20 bg-[#F7F3EA] px-3 py-2 text-sm font-mono focus:border-[#2B193D] focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F5349] mb-1">
                  Delivery Address
                </label>
                <input
                  type="text"
                  required
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  className="w-full rounded-xl border-2 border-[#1C1613]/20 bg-[#F7F3EA] px-3 py-2 text-sm focus:border-[#2B193D] focus:outline-none"
                />
              </div>
            </>
          )}

          {error && (
            <div className="rounded-xl border-2 border-[#FF4F1F] bg-[#FF4F1F]/10 px-3 py-2 text-xs font-semibold text-[#A32B0B]">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-xl border-2 border-[#1C1613] bg-[#FF4F1F] hover:bg-[#E03D11] text-white font-bold py-2.5 text-sm shadow-[3px_3px_0_#1C1613] active:translate-x-[1px] active:translate-y-[1px] transition cursor-pointer"
          >
            {loading
              ? 'Opening Kitchens…'
              : mode === 'login'
              ? 'Start Ordering →'
              : 'Create Safe Profile & Order →'}
          </button>

          <div className="pt-2 border-t border-[#DDD3C2] flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-[#5F5349]">
              <ShieldCheck className="w-3.5 h-3.5 text-[#198754]" />
              Isolated `/api/eval/token` pass
            </span>
            <button
              type="button"
              disabled={loading}
              onClick={handleQuickDemo}
              className="rounded-lg bg-[#2B193D] hover:bg-[#43235D] text-[#D9F94E] font-mono text-[10px] font-bold uppercase tracking-wider px-3 py-1.5 transition cursor-pointer"
            >
              ⚡ Instant Guest
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
