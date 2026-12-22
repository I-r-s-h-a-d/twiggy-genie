const STEPS = [
  { key: 'PLACED', code: '1', label: 'Placed' },
  { key: 'ACCEPTED', code: '2', label: 'Accepted' },
  { key: 'PREPARING', code: '3', label: 'Cooking' },
  { key: 'OUT_FOR_DELIVERY', code: '4', label: 'On the way' },
  { key: 'DELIVERED', code: '5', label: 'Delivered' },
];

export default function OrderTracker({ order, recentOrders = [], onSelectOrder, onCancel }) {
  if (!order) {
    return (
      <div className="bg-[#FFFDF8] border-2 border-dashed border-[#CBBDA8] rounded-2xl p-4">
        <p className="font-mono text-[10px] font-bold uppercase tracking-widest text-[#7A6E63]">
          Live Dispatch
        </p>
        <h3 className="font-editorial text-base font-bold text-[#1C1613] mt-0.5">
          Order Tracker
        </h3>
        <p className="text-xs text-[#7A6E63] mt-1">
          Real-time SSE steps stream here once your bag is placed.
        </p>
      </div>
    );
  }

  const isCancelled = order.status === 'CANCELLED';
  const currentIdx = STEPS.findIndex((s) => s.key === order.status);
  const canCancel = order.status === 'PLACED' || order.status === 'ACCEPTED';
  const progressPct = isCancelled
    ? 0
    : order.status === 'DELIVERED'
    ? 100
    : Math.max(12, ((currentIdx + 1) / STEPS.length) * 100);

  return (
    <div className="bg-[#FFFDF8] neo-card rounded-2xl overflow-hidden animate-card">
      <div className="px-4 py-3 bg-[#FFF0B3] border-b-2 border-[#1C1613] flex items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="font-mono text-[9px] font-bold uppercase tracking-widest text-[#2B193D] flex items-center gap-1.5">
            {!isCancelled && order.status !== 'DELIVERED' && (
              <span className="relative flex h-2 w-2">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-[#FF4F1F] opacity-75" />
                <span className="relative inline-flex rounded-full h-2 w-2 bg-[#FF4F1F]" />
              </span>
            )}
            Live Dispatch
          </p>
          <p className="font-mono text-xs font-bold text-[#1C1613] truncate">{order.order_id}</p>
        </div>
        {!isCancelled && order.status !== 'DELIVERED' && (
          <span className="rounded-lg bg-[#2B193D] text-[#D9F94E] font-mono text-[11px] font-bold px-2.5 py-0.5 shrink-0">
            {order.eta_minutes}m
          </span>
        )}
      </div>

      {/* Smooth live progress bar */}
      {!isCancelled && (
        <div className="h-2 w-full bg-[#EFE7D8] border-b border-[#1C1613]/15 overflow-hidden">
          <div
            className={`h-full transition-all duration-700 ease-out ${
              order.status === 'DELIVERED' ? 'bg-[#198754]' : 'bg-[#FF4F1F]'
            }`}
            style={{ width: `${progressPct}%` }}
          />
        </div>
      )}

      <div className="p-4 space-y-3.5">
        {isCancelled ? (
          <div className="rounded-xl border border-[#FF4F1F] bg-[#FF4F1F]/10 px-3 py-2 font-mono text-xs font-bold uppercase text-[#A32B0B]">
            Order Cancelled
          </div>
        ) : (
          <ol className="space-y-2.5">
            {STEPS.map((step, idx) => {
              const done = idx < currentIdx || order.status === 'DELIVERED';
              const active = idx === currentIdx && order.status !== 'DELIVERED';
              return (
                <li key={step.key} className="flex items-center gap-2.5">
                  <span
                    className={`w-6 h-6 rounded-full border-1.5 border-[#1C1613] font-mono text-[10px] font-bold flex items-center justify-center shrink-0 transition-all duration-300 ${
                      done
                        ? 'bg-[#198754] text-white'
                        : active
                        ? 'bg-[#FF4F1F] text-white scale-110 shadow-[0_0_0_3px_rgba(255,79,31,0.22)]'
                        : 'bg-[#F7F3EA] text-[#8E8073]'
                    }`}
                  >
                    {done ? '✓' : step.code}
                  </span>
                  <span
                    className={`text-xs transition-colors ${
                      done
                        ? 'text-[#198754] font-semibold'
                        : active
                        ? 'text-[#1C1613] font-bold'
                        : 'text-[#8E8073]'
                    }`}
                  >
                    {step.label}
                  </span>
                  {active && (
                    <span className="ml-auto rounded-full bg-[#D9F94E] border border-[#1C1613] px-2 py-0.5 font-mono text-[9px] font-bold uppercase">
                      Now
                    </span>
                  )}
                </li>
              );
            })}
          </ol>
        )}

        <div className="pt-2.5 border-t border-dashed border-[#CBBDA8] flex items-center justify-between text-xs">
          <div>
            <p className="font-bold text-[#1C1613]">{order.restaurant_name}</p>
            <p className="font-mono text-[11px] text-[#5F5349]">₹{order.total_amount}</p>
          </div>
          {canCancel && (
            <button
              type="button"
              onClick={() => onCancel(order.order_id)}
              className="rounded-lg border-1.5 border-[#1C1613] bg-white hover:bg-[#FF4F1F] hover:text-white active:scale-95 font-mono text-[10px] font-bold uppercase px-2.5 py-1.5 transition cursor-pointer"
            >
              Cancel
            </button>
          )}
        </div>

        {/* Interactive Recent Orders switcher */}
        {recentOrders.length > 1 && (
          <div className="pt-2 border-t border-[#E6DCCB]">
            <p className="font-mono text-[9px] font-bold uppercase tracking-wider text-[#7A6E63] mb-1.5">
              Recent Orders
            </p>
            <div className="flex gap-1.5 overflow-x-auto pb-0.5">
              {recentOrders.slice(0, 4).map((o) => (
                <button
                  key={o.order_id}
                  type="button"
                  onClick={() => onSelectOrder?.(o)}
                  className={`rounded-lg border px-2 py-1 font-mono text-[9px] font-bold whitespace-nowrap transition cursor-pointer ${
                    o.order_id === order.order_id
                      ? 'border-[#1C1613] bg-[#2B193D] text-[#D9F94E]'
                      : 'border-[#DDD3C2] bg-[#F7F3EA] text-[#5F5349] hover:border-[#1C1613]'
                  }`}
                >
                  {o.order_id.slice(-6)} · {o.status.slice(0, 6)}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
