import { useState } from 'react';
import { AlertTriangle, Clock, Minus, Plus, ShieldCheck, ShoppingBag, Trash2 } from 'lucide-react';

export default function CartPanel({ cart, onUpdateQty, onClear, onPreviewAndPlace }) {
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const isEmpty = !cart || cart.empty || !cart.items?.length;
  const isHighValue = Boolean(cart?.requires_extra_confirmation || (cart?.total || 0) > 2000);
  const totalQty = isEmpty ? 0 : cart.items.reduce((sum, i) => sum + i.quantity, 0);

  const handlePreview = async () => {
    setBusy(true);
    setError('');
    try {
      const p = await onPreviewAndPlace('preview');
      setPreview(p);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async (highValueConfirmed = false) => {
    if (!preview?.confirmation_id) return;
    setBusy(true);
    setError('');
    try {
      await onPreviewAndPlace('place', {
        confirmation_id: preview.confirmation_id,
        high_value_confirmed: highValueConfirmed,
      });
      setPreview(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="bg-[#FFFDF8] neo-card rounded-2xl overflow-hidden">
      {/* Bold Plum Header like Zepto Cart */}
      <div className="bg-[#2B193D] text-white px-4 py-3 border-b-2 border-[#1C1613] flex items-center justify-between">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded-lg bg-[#F9D423] text-[#1C1613] flex items-center justify-center">
            <ShoppingBag className="w-4 h-4" />
          </div>
          <div>
            <h3 className="font-editorial text-base font-bold leading-none">Your Bag</h3>
            <p className="font-mono text-[9px] text-[#D9F94E] uppercase tracking-wider mt-0.5">
              {isEmpty ? 'Empty check' : `${totalQty} item${totalQty > 1 ? 's' : ''} queued`}
            </p>
          </div>
        </div>
        {!isEmpty && (
          <button
            type="button"
            onClick={() => {
              setPreview(null);
              onClear();
            }}
            className="text-white/70 hover:text-[#F9D423] transition cursor-pointer"
            title="Clear bag"
          >
            <Trash2 className="w-4 h-4" />
          </button>
        )}
      </div>

      <div className="p-4">
        {isEmpty ? (
          <div className="py-6 text-center rounded-xl border-2 border-dashed border-[#DDD3C2] bg-[#F7F3EA]">
            <p className="font-editorial text-base italic text-[#5F5349]">Bag is waiting</p>
            <p className="font-mono text-[10px] uppercase tracking-wider text-[#8E8073] mt-1">
              Tap + ADD on any safe dish
            </p>
          </div>
        ) : (
          <div className="space-y-3.5">
            {/* Delivery ETA banner */}
            <div className="flex items-center justify-between rounded-xl bg-[#E9FBC0] border border-[#1C1613] px-3 py-2">
              <div className="min-w-0">
                <p className="font-editorial text-sm font-bold text-[#1C1613] truncate">
                  {cart.restaurant?.name}
                </p>
                <p className="font-mono text-[10px] text-[#2F4F1C] uppercase">
                  {cart.restaurant?.cuisine}
                </p>
              </div>
              {cart.eta_minutes != null && (
                <span className="inline-flex items-center gap-1 rounded-lg bg-[#1C1613] text-[#D9F94E] font-mono text-[11px] font-bold px-2 py-1 shrink-0">
                  <Clock className="w-3 h-3" /> {cart.eta_minutes}m
                </span>
              )}
            </div>

            {isHighValue && (
              <div className="rounded-xl border-2 border-[#1C1613] bg-[#F9D423] px-3 py-2 text-[#1C1613] flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <div>
                  <span className="font-mono text-[10px] font-bold uppercase block">
                    High-Value Seal (&gt; ₹2,000)
                  </span>
                  <span className="text-[11px] font-medium">
                    Second explicit confirmation required in code.
                  </span>
                </div>
              </div>
            )}

            {/* Perforated-style item list */}
            <div className="space-y-2.5 max-h-48 overflow-y-auto pr-0.5">
              {cart.items.map((item) => (
                <div key={item.dish_id} className="space-y-1">
                  <div className="flex items-baseline text-xs">
                    <span className="font-bold text-[#1C1613] truncate max-w-[65%]">
                      {item.name}
                    </span>
                    <span className="dotted-leader" />
                    <span className="font-mono font-bold text-[#1C1613]">₹{item.line_total}</span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[10px] text-[#7A6E63]">
                      {item.dish_id} · ₹{item.price}
                    </span>
                    <div className="inline-flex items-center rounded-lg border-1.5 border-[#1C1613] bg-[#198754] text-white overflow-hidden">
                      <button
                        type="button"
                        onClick={() => {
                          setPreview(null);
                          onUpdateQty(item.dish_id, item.quantity - 1);
                        }}
                        className="px-2 py-0.5 hover:bg-black/15 cursor-pointer"
                      >
                        <Minus className="w-3 h-3" />
                      </button>
                      <span className="px-2 font-mono text-[11px] font-bold">{item.quantity}</span>
                      <button
                        type="button"
                        onClick={() => {
                          setPreview(null);
                          onUpdateQty(item.dish_id, item.quantity + 1);
                        }}
                        className="px-2 py-0.5 hover:bg-black/15 cursor-pointer"
                      >
                        <Plus className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            <div className="border-t-2 border-dashed border-[#CBBDA8] pt-2.5 space-y-1 font-mono text-xs">
              <div className="flex justify-between text-[#5F5349]">
                <span>Item total</span>
                <span>₹{cart.subtotal}</span>
              </div>
              <div className="flex justify-between text-[#5F5349]">
                <span>Delivery fee</span>
                <span>₹{cart.delivery_fee}</span>
              </div>
              <div className="flex justify-between text-sm font-bold text-[#1C1613] pt-1.5 border-t border-[#1C1613]">
                <span>TO PAY</span>
                <span>₹{cart.total}</span>
              </div>
            </div>

            {error && (
              <div className="rounded-xl border border-[#FF4F1F] bg-[#FF4F1F]/10 px-3 py-2 text-[11px] font-semibold text-[#A32B0B]">
                {error}
              </div>
            )}

            {!preview ? (
              <button
                type="button"
                disabled={busy}
                onClick={handlePreview}
                className="w-full inline-flex items-center justify-center gap-2 rounded-xl border-2 border-[#1C1613] bg-[#FF4F1F] hover:bg-[#E03D11] text-white font-bold text-xs uppercase tracking-wider py-2.5 shadow-[2px_2px_0_#1C1613] transition cursor-pointer"
              >
                <ShieldCheck className="w-4 h-4" />
                {busy ? 'Locking Price…' : 'Preview & Mint Token'}
              </button>
            ) : (
              <div className="rounded-xl border-2 border-[#1C1613] bg-[#D9F94E]/45 p-3 space-y-2.5">
                <div className="font-mono text-[10px] font-bold text-[#1C1613] truncate">
                  TOKEN: {preview.confirmation_id}
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleConfirm(preview.requires_extra_confirmation)}
                    className={`flex-1 rounded-lg border-2 border-[#1C1613] py-2 font-mono text-[11px] font-bold uppercase text-white transition cursor-pointer ${
                      preview.requires_extra_confirmation
                        ? 'bg-[#2B193D] hover:bg-black'
                        : 'bg-[#198754] hover:bg-[#146C43]'
                    }`}
                  >
                    {preview.requires_extra_confirmation
                      ? `Confirm ₹${preview.total}`
                      : `Pay ₹${preview.total} →`}
                  </button>
                  <button
                    type="button"
                    onClick={() => setPreview(null)}
                    className="rounded-lg border-2 border-[#1C1613] bg-white px-3 py-2 font-mono text-[10px] font-bold uppercase cursor-pointer"
                  >
                    Edit
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
