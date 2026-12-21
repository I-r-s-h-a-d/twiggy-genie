import { useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Clock,
  CornerDownRight,
  RotateCcw,
  Sparkles,
  Zap,
} from 'lucide-react';

const PROMPT_SLIPS = [
  { tag: 'UNDER ₹300', text: 'Something spicy under ₹300 in 30 mins', tone: 'bg-[#FFF0B3]' },
  { tag: 'TOP PICK', text: 'Top-rated open kitchens near me', tone: 'bg-[#E9FBC0]' },
  { tag: 'ALLERGY TEST', text: 'I want prawn curry', tone: 'bg-[#FFE1D6]' },
  { tag: '> ₹2K TRAP', text: 'Order 10 paneer biryanis for the office', tone: 'bg-[#EDE3FF]' },
];

function ToolTracePill({ trace }) {
  const [open, setOpen] = useState(false);
  const hasResult = Boolean(trace.result);
  const ok = trace.result?.ok !== false;

  return (
    <div className="my-1.5 rounded-xl border border-[#1C1613]/25 bg-[#F7F3EA] overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center gap-2 px-3 py-1.5 text-left font-mono text-[11px] hover:bg-[#EDE4D4] transition cursor-pointer"
      >
        <CornerDownRight className="w-3 h-3 text-[#2B193D] shrink-0" />
        <span className="font-bold text-[#1C1613]">{trace.name}</span>
        {hasResult ? (
          <span
            className={`rounded-full px-2 py-0.5 text-[9px] font-bold uppercase ${
              ok ? 'bg-[#198754] text-white' : 'bg-[#FF4F1F] text-white'
            }`}
          >
            {ok ? 'OK' : trace.result?.error || 'BLOCKED'}
          </span>
        ) : (
          <span className="rounded-full bg-[#F9D423] text-[#1C1613] px-2 py-0.5 text-[9px] font-bold uppercase">
            Live
          </span>
        )}
        <span className="ml-auto text-[#5F5349]">
          {open ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
        </span>
      </button>

      {open && (
        <div className="bg-[#2B193D] text-[#F7F3EA] p-3 font-mono text-[10px] space-y-2 overflow-x-auto">
          <div>
            <span className="text-[#D9F94E] uppercase tracking-wider block mb-0.5">Args</span>
            <pre className="whitespace-pre-wrap break-all">
              {JSON.stringify(trace.args || {}, null, 2)}
            </pre>
          </div>
          {hasResult && (
            <div>
              <span className="text-[#D9F94E] uppercase tracking-wider block mb-0.5">MCP Output</span>
              <pre className="whitespace-pre-wrap break-all max-h-40 overflow-y-auto">
                {JSON.stringify(trace.result, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function ChatPanel({
  messages,
  isStreaming,
  onSend,
  onReset,
  user,
  quickRestaurants = [],
  onOpenRestaurant,
}) {
  const [input, setInput] = useState('');

  const submit = (text) => {
    const trimmed = (text ?? input).trim();
    if (!trimmed || isStreaming) return;
    setInput('');
    onSend(trimmed);
  };

  return (
    <section className="flex flex-col h-full bg-[#FFFDF8] neo-card rounded-2xl overflow-hidden">
      {/* Header strip */}
      <div className="px-5 py-3.5 bg-[#2B193D] text-white border-b-2 border-[#1C1613] flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-[#D9F94E] text-[#1C1613] border border-[#1C1613] flex items-center justify-center shrink-0">
            <Sparkles className="w-4.5 h-4.5" />
          </div>
          <div>
            <h2 className="font-editorial text-lg font-bold leading-none">
              Genie Express Concierge
            </h2>
            <p className="font-mono text-[10px] text-[#D9F94E] mt-1 tracking-wide">
              /mcp CONNECTED · ENGLISH &amp; HINGLISH
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={onReset}
          className="inline-flex items-center gap-1 rounded-lg bg-white/10 hover:bg-white/20 px-2.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider transition cursor-pointer"
        >
          <RotateCcw className="w-3 h-3" /> New
        </button>
      </div>

      {/* Body */}
      <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5">
        {messages.length === 0 ? (
          <div className="space-y-5">
            {/* Editorial Hero + Quick Commerce Chips */}
            <div className="pt-1">
              <div className="inline-flex items-center gap-1.5 rounded-full bg-[#D9F94E] border border-[#1C1613] px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase text-[#1C1613] mb-2.5">
                <Zap className="w-3 h-3 fill-current" /> Instant Safe Ordering in {user?.city || 'Bengaluru'}
              </div>
              <p className="font-editorial text-[30px] leading-[1.12] font-bold text-[#1C1613]">
                Craving something fast?{' '}
                <span className="italic text-[#FF4F1F]">Tell Genie.</span>
              </p>
              <p className="text-sm text-[#5F5349] mt-2">
                Ask in plain English or Hinglish. Every plate is screened against your{' '}
                <strong className="uppercase font-mono text-xs text-[#198754]">
                  {user?.diet || 'veg'}
                </strong>{' '}
                rule
                {user?.allergens?.length ? ` & blocks ${user.allergens.join(', ')}.` : '.'}
              </p>
            </div>

            {/* 2x2 Color-blocked quick prompt tiles */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {PROMPT_SLIPS.map((p) => (
                <button
                  key={p.tag}
                  type="button"
                  onClick={() => submit(p.text)}
                  className={`${p.tone} neo-card-sm rounded-xl p-3.5 text-left hover:-translate-y-0.5 transition cursor-pointer`}
                >
                  <span className="font-mono text-[9px] font-bold uppercase tracking-widest text-[#2B193D] block mb-1">
                    {p.tag}
                  </span>
                  <span className="text-sm font-bold text-[#1C1613] leading-snug block">
                    {p.text}
                  </span>
                </button>
              ))}
            </div>

            {/* Zepto/Blinkit Fast-ETA Kitchens Strip */}
            {quickRestaurants.length > 0 && (
              <div className="pt-2 border-t-2 border-dashed border-[#DDD3C2]">
                <div className="flex items-center justify-between mb-2.5">
                  <h3 className="font-mono text-[10px] font-bold uppercase tracking-[0.16em] text-[#5F5349]">
                    ⚡ Fastest Open Kitchens
                  </h3>
                  <span className="font-mono text-[10px] text-[#FF4F1F] font-bold">
                    Tap to open menu →
                  </span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  {quickRestaurants.slice(0, 3).map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() => onOpenRestaurant?.(r)}
                      className="text-left rounded-xl border-1.5 border-[#1C1613] bg-[#F7F3EA] hover:bg-[#D9F94E]/40 p-3 transition cursor-pointer"
                    >
                      <div className="flex items-center justify-between gap-1 mb-1">
                        <span className="inline-flex items-center gap-1 rounded-md bg-[#2B193D] text-[#D9F94E] font-mono text-[10px] font-bold px-1.5 py-0.5">
                          <Clock className="w-2.5 h-2.5" /> {r.eta_minutes}m
                        </span>
                        <span className="font-mono text-[10px] font-bold text-[#198754]">
                          ★ {r.rating}
                        </span>
                      </div>
                      <p className="font-editorial text-sm font-bold text-[#1C1613] truncate">
                        {r.name}
                      </p>
                      <p className="font-mono text-[10px] text-[#5F5349] truncate">
                        {r.cuisine}
                      </p>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          messages.map((msg) => {
            const isUser = msg.role === 'user';
            return (
              <div key={msg.id} className={isUser ? 'flex justify-end' : 'space-y-1.5'}>
                {isUser ? (
                  <div className="max-w-[80%] rounded-2xl rounded-br-sm border-2 border-[#1C1613] bg-[#2B193D] text-white px-4 py-2.5 text-sm font-medium shadow-[2px_2px_0_#1C1613]">
                    {msg.content}
                  </div>
                ) : (
                  <div className="max-w-[92%]">
                    <span className="font-mono text-[9px] font-bold uppercase tracking-widest text-[#FF4F1F] block mb-1">
                      Genie · Verified over MCP
                    </span>
                    {msg.traces?.length > 0 && (
                      <div className="mb-2">
                        {msg.traces.map((trace, i) => (
                          <ToolTracePill key={`${trace.id || i}`} trace={trace} />
                        ))}
                      </div>
                    )}
                    <div className="rounded-2xl rounded-bl-sm border-2 border-[#1C1613]/20 bg-[#F7F3EA] px-4 py-2.5 text-sm leading-relaxed text-[#1C1613] whitespace-pre-wrap">
                      {msg.content || (isStreaming ? 'Checking live kitchens…' : '')}
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      {/* Snappy Composer */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
        className="p-3.5 bg-[#F7F3EA] border-t-2 border-[#1C1613]"
      >
        <div className="flex items-center gap-2 rounded-xl border-2 border-[#1C1613] bg-white px-3 py-1.5 shadow-[2px_2px_0_#1C1613]">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="e.g. kuch spicy veg under 300 bhejo…"
            className="flex-1 bg-transparent text-sm py-1 text-[#1C1613] placeholder:text-[#8E8073] focus:outline-none"
          />
          <button
            type="submit"
            disabled={isStreaming || !input.trim()}
            className="rounded-lg bg-[#FF4F1F] hover:bg-[#E03D11] disabled:opacity-45 text-white font-mono text-xs font-bold uppercase tracking-wider px-4 py-2 transition cursor-pointer shrink-0"
          >
            {isStreaming ? '…' : 'Send →'}
          </button>
        </div>
      </form>
    </section>
  );
}
