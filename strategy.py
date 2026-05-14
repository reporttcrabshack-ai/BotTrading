"""
Portfolio Strategy
==================
All targets are % of total portfolio equity — scales automatically as portfolio grows.

Target allocations (% of equity):
  25%    QQQ   — Nasdaq-100 growth
  25%    SPY   — S&P 500 core
  12.5%  SCHD  — Dividend/income ETF (US dividend equity)
  12.5%  JEPQ  — Dividend/income ETF (Nasdaq covered-call income)
   5%    each  — 3 large-cap + 1 mid-cap + 1 small-cap high-growth stocks (25% total)

Rebalance rule:
  If any income ETF or individual stock drifts >5% above its target %,
  trim back to target and rotate the excess 50/50 into QQQ + SPY.

Individual stock screener — growth-focused scoring:
  - Revenue growth  (40%)
  - Price momentum  (35%)
  - Profit margin   (15%)
  - Forward EPS     (10%)
"""

import os, math
from dotenv import load_dotenv
import yfinance as yf
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, GetOrdersRequest
from alpaca.trading.enums import OrderSide, TimeInForce, QueryOrderStatus

load_dotenv()

# ── Target allocations (fractions of total portfolio equity) ─────────────────
ALLOC = {
    "QQQ":  0.25,
    "SPY":  0.25,
    "SCHD": 0.125,
    "JEPQ": 0.125,
    # Individual stocks share the remaining 25% equally (5% each for 5 stocks)
    # computed dynamically once picks are known
}
STOCK_ALLOC    = 0.25   # total sleeve for individual stocks
MAX_LARGE_CAP  = 3
MAX_MID_CAP    = 1
MAX_SMALL_CAP  = 1
MAX_STOCKS     = MAX_LARGE_CAP + MAX_MID_CAP + MAX_SMALL_CAP

# Income ETF sleeve weights (must sum to 1.0)
DIVIDEND_ETFS  = {
    "SCHD": 0.50,
    "JEPQ": 0.50,
}

# Large-cap universe ($10B+) — profitable, high-growth, no meme stocks
LARGE_CAP_UNIVERSE = [
    # AI / Semiconductors
    "NVDA", "AMD",  "AVGO", "MRVL", "TSM",  "ASML",
    # Mega-cap Tech / AI platforms
    "MSFT", "GOOGL","META", "AMZN", "AAPL",
    # High-growth Software / Cloud
    "NOW",  "DDOG", "CRWD", "PANW", "FTNT",
    # Payments / Fintech
    "V",    "MA",
    # Biotech / Life Sciences
    "LLY",  "REGN", "VRTX", "ISRG",
    # Consumer / E-commerce
    "MELI", "BKNG", "SHOP", "NFLX",
]

# Mid-cap universe ($2B–$10B) — high-growth, fundamentally sound
MID_CAP_UNIVERSE = [
    # Semiconductor / Hardware
    "AMBA",  "ONTO",  "ACMR", "SITM",
    # Software / AI
    "DUOL",  "CELH",  "HIMS", "GLBE",
    # Defense / Aerospace tech
    "KTOS",  "RKLB",
    # Healthcare innovation
    "TMDX",  "INSP",  "KRYS",
    # Fintech
    "RELY",  "UPST",
    # Consumer growth
    "CAVA",  "BROS",
]

# Small-cap universe ($300M–$2B) — high risk / high reward, fundamentally sound
SMALL_CAP_UNIVERSE = [
    # Semiconductor / EDA
    "AEHR",  "FORM",  "COHU",
    # Software / SaaS
    "ALTR",  "WEAV",  "SMAR",
    # Healthcare / Biotech
    "AXSM",  "PRCT",  "GKOS",
    # Fintech / Payments
    "PAYO",  "TASK",
    # Defense / Space
    "LUNR",  "BWXT",
]

# ── Alpaca client ────────────────────────────────────────────────────────────
client = TradingClient(
    os.getenv("APCA_API_KEY_ID"),
    os.getenv("APCA_API_SECRET_KEY"),
    paper=True
)

# ── Helpers ──────────────────────────────────────────────────────────────────
def get_account_info():
    """Returns (equity, cash) — equity is total portfolio value incl. open positions."""
    acct = client.get_account()
    return float(acct.equity), float(acct.cash)

def current_positions():
    """Returns {symbol: market_value}"""
    return {p.symbol: float(p.market_value) for p in client.get_all_positions()}

def get_price(symbol):
    t = yf.Ticker(symbol)
    hist = t.history(period="1d")
    if hist.empty:
        return None
    return float(hist["Close"].iloc[-1])

# ── Stock screener ────────────────────────────────────────────────────────────
def score_stock(symbol, min_cap=300_000_000, max_cap=None):
    """
    Returns a composite score (higher = better) or None if data missing / fails filters.
    min_cap / max_cap: market cap bounds in dollars for tier filtering.
    """
    try:
        t   = yf.Ticker(symbol)
        inf = t.info

        mkt_cap       = inf.get("marketCap", 0)
        trailing_pe   = inf.get("trailingPE")
        profit_margin = inf.get("profitMargins")
        fwd_eps       = inf.get("forwardEps", 0)
        rev_growth    = inf.get("revenueGrowth", 0) or 0

        # Cap tier filter
        if mkt_cap < min_cap:                 return None
        if max_cap and mkt_cap > max_cap:     return None

        # Quality filters (apply to all tiers)
        if profit_margin is None:             return None
        if profit_margin < 0.04:              return None   # at least 4% margin
        if fwd_eps <= 0:                      return None   # must be fwd profitable
        if trailing_pe is not None and trailing_pe > 150: return None
        if rev_growth < 0:                    return None   # must be growing

        hist = t.history(period="6mo")
        if hist.empty:                        return None
        perf_6mo  = (hist["Close"].iloc[-1] / hist["Close"].iloc[0]) - 1
        hist_1y   = t.history(period="1y")
        perf_1y   = (hist_1y["Close"].iloc[-1] / hist_1y["Close"].iloc[0]) - 1 if not hist_1y.empty else 0

        trailing_eps = inf.get("trailingEps", 0) or 0
        eps_growth   = ((fwd_eps - trailing_eps) / abs(trailing_eps)) if trailing_eps and trailing_eps > 0 else 0

        # Growth-focused scoring
        growth_score   = min(100, max(0, rev_growth * 400))
        momentum_score = min(100, max(0, (perf_6mo + 0.10) * 250))
        margin_score   = min(100, profit_margin * 400)
        eps_score      = min(100, max(0, eps_growth * 200))

        composite = (growth_score   * 0.40 +
                     momentum_score * 0.35 +
                     margin_score   * 0.15 +
                     eps_score      * 0.10)

        return {
            "symbol":    symbol,
            "score":     round(composite, 2),
            "pe":        round(trailing_pe, 1) if trailing_pe else None,
            "margin":    round(profit_margin * 100, 1),
            "growth":    round(rev_growth * 100, 1),
            "perf_6mo":  round(perf_6mo * 100, 1),
            "perf_1y":   round(perf_1y * 100, 1),
            "eps_growth":round(eps_growth * 100, 1),
            "mkt_cap_b": round(mkt_cap / 1e9, 2),
            "price":     round(hist["Close"].iloc[-1], 2),
        }
    except Exception:
        return None

def _run_tier(label, universe, top_n, min_cap, max_cap=None):
    print(f"\n🔍 [{label}] Screening {len(universe)} candidates …")
    results = []
    for sym in universe:
        s = score_stock(sym, min_cap=min_cap, max_cap=max_cap)
        if s:
            results.append(s)
            pe_str = f"{s['pe']}" if s['pe'] else "N/A"
            print(f"   {sym:<6} score={s['score']:>5}  rev={s['growth']:>+5}%  "
                  f"6mo={s['perf_6mo']:>+6}%  margin={s['margin']:>5}%  "
                  f"cap=${s['mkt_cap_b']}B  PE={pe_str}")
        else:
            print(f"   {sym:<6} — filtered out")
    results.sort(key=lambda x: x["score"], reverse=True)
    picks = results[:top_n]
    print(f"   → Top {len(picks)}: {[p['symbol'] for p in picks]}")
    return picks

def screen_stocks():
    large = _run_tier("LARGE CAP $10B+",    LARGE_CAP_UNIVERSE, MAX_LARGE_CAP,
                      min_cap=10_000_000_000)
    mid   = _run_tier("MID CAP $2B–$10B",   MID_CAP_UNIVERSE,   MAX_MID_CAP,
                      min_cap=2_000_000_000, max_cap=10_000_000_000)
    small = _run_tier("SMALL CAP $300M–$2B", SMALL_CAP_UNIVERSE, MAX_SMALL_CAP,
                      min_cap=300_000_000,   max_cap=2_000_000_000)

    picks = large + mid + small
    print(f"\n✅ Final {len(picks)} picks  (3 large + 1 mid + 1 small):")
    for i, p in enumerate(picks, 1):
        tier = "🔵 Large" if p["mkt_cap_b"] >= 10 else ("🟡 Mid" if p["mkt_cap_b"] >= 2 else "🟢 Small")
        pe_str = f"{p['pe']}" if p['pe'] else "N/A"
        print(f"   {i}. {tier}  {p['symbol']:<6}  score={p['score']:>5}  "
              f"rev={p['growth']:>+5}%  6mo={p['perf_6mo']:>+6}%  "
              f"1yr={p['perf_1y']:>+6}%  margin={p['margin']:>5}%  "
              f"PE={pe_str}  cap=${p['mkt_cap_b']}B")
    return picks

# ── Order execution ───────────────────────────────────────────────────────────
def place_order(symbol, dollar_amount, side=OrderSide.BUY):
    price = get_price(symbol)
    if not price:
        print(f"   ⚠️  Could not get price for {symbol}, skipping.")
        return
    shares = math.floor((dollar_amount / price) * 100) / 100  # 2 decimal places
    if shares <= 0:
        print(f"   ⚠️  Insufficient funds for even 1 share of {symbol} (${price:.2f})")
        return

    order = client.submit_order(MarketOrderRequest(
        symbol=symbol,
        qty=shares,
        side=side,
        time_in_force=TimeInForce.DAY
    ))
    print(f"   📥 {side.value.upper()} {shares} {symbol} @ ~${price:.2f} "
          f"(≈${dollar_amount:,.0f})  →  {order.status}")

# ── Main strategy runner ──────────────────────────────────────────────────────
def run_strategy(dry_run=True):
    print("\n" + "═" * 60)
    print("   📈  PORTFOLIO STRATEGY — ALLOCATION RUN")
    print("═" * 60)

    equity, cash = get_account_info()
    positions    = current_positions()
    core_syms    = set(ALLOC.keys())                          # QQQ, SPY, SCHD, JEPQ

    print(f"\n💰 Portfolio equity : ${equity:,.2f}")
    print(f"💵 Available cash   : ${cash:,.2f}")
    print(f"📊 Open positions   : {list(positions.keys()) or 'None'}")

    if cash < 100:
        print("\n⛔ Not enough cash to allocate. Exiting.")
        return

    # ── Screen for current best picks ───────────────────────────────────────
    picks        = screen_stocks()
    new_syms     = {p["symbol"] for p in picks}
    per_stock_pct = STOCK_ALLOC / len(picks) if picks else 0

    # Individual stocks currently held that are NOT in new picks → exit them
    held_stocks  = {s for s in positions if s not in core_syms}
    stale_syms   = held_stocks - new_syms

    # ── Print rotation summary ───────────────────────────────────────────────
    if stale_syms:
        print(f"\n⚠️  ROTATION — exiting stale picks: {', '.join(stale_syms)}")
        print(f"   New picks : {', '.join(new_syms)}")
    else:
        print(f"\n✅ Stock picks unchanged: {', '.join(new_syms)}")

    # ── Build full target map ────────────────────────────────────────────────
    targets = {sym: equity * pct for sym, pct in ALLOC.items()}
    for p in picks:
        targets[p["symbol"]] = equity * per_stock_pct
    # Stale stocks → target 0 (full exit)
    for sym in stale_syms:
        targets[sym] = 0

    # ── Print plan ───────────────────────────────────────────────────────────
    print("\n" + "─" * 60)
    print("📋 ALLOCATION PLAN  (% of current equity)")
    print("─" * 60)
    print(f"  {'Symbol':<8} {'Target%':>7}  {'Target$':>10}  {'Held$':>10}  Action")
    print(f"  {'──────':<8} {'───────':>7}  {'───────':>10}  {'─────':>10}  ──────")

    for sym, target_amt in targets.items():
        already  = positions.get(sym, 0)
        net      = target_amt - already
        pct      = (target_amt / equity * 100) if equity else 0
        if sym in stale_syms:
            action = f"🔴 EXIT  (dropped from picks)"
        elif net > 100:
            action = f"🟢 BUY   ${net:,.0f}"
        elif net < -100:
            action = f"🟡 TRIM  ${abs(net):,.0f}"
        else:
            action = "✅ on target"
        print(f"  {sym:<8} {pct:>6.1f}%  ${target_amt:>10,.0f}  ${already:>10,.0f}  {action}")

    if dry_run:
        print("\n⚠️  DRY RUN — no orders placed. Pass --live to execute.")
        return

    # ── Execute: sell stale first to free cash, then buy new ────────────────
    print("\n" + "─" * 60)
    print("🚀 PLACING ORDERS")
    print("─" * 60)

    # 1. Exit stale stocks first
    for sym in stale_syms:
        pos = client.get_all_positions()
        held = next((p for p in pos if p.symbol == sym), None)
        if held:
            qty = float(held.qty)
            print(f"   🔴 EXIT {sym}  qty={qty}")
            order = client.submit_order(MarketOrderRequest(
                symbol=sym, qty=qty,
                side=OrderSide.SELL, time_in_force=TimeInForce.DAY
            ))
            print(f"      → order {order.id}  status={order.status}")

    # 2. Buy/trim everything else
    for sym, target_amt in targets.items():
        if sym in stale_syms:
            continue
        already = positions.get(sym, 0)
        net     = target_amt - already
        if net > 100:
            place_order(sym, net, side=OrderSide.BUY)
        elif net < -100:
            place_order(sym, abs(net), side=OrderSide.SELL)

    print("\n✅ Orders submitted. Run dashboard.py to see updated positions.")


# ── Rebalancer ────────────────────────────────────────────────────────────────
REBALANCE_THRESHOLD = 0.05          # position drifts >5% above its target % → trim
REBALANCE_TARGETS   = ["QQQ", "SPY"]

def rebalance(dry_run=True):
    """
    For every income ETF and individual stock:
      - Calculate its target $ based on current portfolio equity %
      - If current market value > target $ by more than 5% → sell the excess
      - Rotate excess 50/50 into QQQ + SPY
    """
    print("\n" + "═" * 60)
    print("   🔄  REBALANCE CHECK  (>5% above target % → trim → QQQ+SPY)")
    print("═" * 60)

    equity, cash  = get_account_info()
    all_positions = {p.symbol: p for p in client.get_all_positions()}
    core_etfs     = set(REBALANCE_TARGETS)

    print(f"\n  Portfolio equity: ${equity:,.2f}")

    # Build target % for every non-core position
    # Income ETFs use the fixed ALLOC; individual stocks use per_stock_pct
    stock_syms    = [s for s in all_positions if s not in core_etfs and s not in ALLOC]
    per_stock_pct = STOCK_ALLOC / len(stock_syms) if stock_syms else 0

    position_targets = {}
    for sym in all_positions:
        if sym in core_etfs:
            continue
        if sym in ALLOC:                           # income ETFs (SCHD, JEPQ)
            position_targets[sym] = equity * ALLOC[sym]
        else:                                      # individual stocks
            position_targets[sym] = equity * per_stock_pct

    if not position_targets:
        print("\n  No rebalance candidates.")
        return

    total_trim = 0.0

    print(f"\n  {'Symbol':<8} {'Target%':>7}  {'Target$':>10}  {'Current$':>10}  {'Drift':>7}  {'Trim$':>9}  Action")
    print(f"  {'──────':<8} {'───────':>7}  {'───────':>10}  {'────────':>10}  {'─────':>7}  {'─────':>9}  ──────")

    for sym, target_amt in position_targets.items():
        p             = all_positions[sym]
        mkt_value     = float(p.market_value)
        current_price = float(p.current_price)
        drift         = (mkt_value - target_amt) / target_amt if target_amt else 0
        target_pct    = (target_amt / equity * 100) if equity else 0

        if drift > REBALANCE_THRESHOLD:
            excess         = mkt_value - target_amt
            shares_to_sell = math.floor((excess / current_price) * 10000) / 10000
            trim_value     = shares_to_sell * current_price

            print(f"  {sym:<8} {target_pct:>6.1f}%  ${target_amt:>10,.2f}  "
                  f"${mkt_value:>10,.2f}  {drift*100:>+6.1f}%  ${trim_value:>8,.2f}  "
                  f"✂️  TRIM {shares_to_sell} shares")

            if not dry_run and shares_to_sell > 0:
                order = client.submit_order(MarketOrderRequest(
                    symbol=sym,
                    qty=shares_to_sell,
                    side=OrderSide.SELL,
                    time_in_force=TimeInForce.DAY
                ))
                print(f"           → sell order {order.id}  status={order.status}")

            total_trim += trim_value
        else:
            print(f"  {sym:<8} {target_pct:>6.1f}%  ${target_amt:>10,.2f}  "
                  f"${mkt_value:>10,.2f}  {drift*100:>+6.1f}%  {'—':>9}  ✅ on target")

    if total_trim == 0:
        print("\n  ✅ Nothing to trim — all positions within 5% of target allocation.")
        return

    per_target = total_trim / len(REBALANCE_TARGETS)
    print(f"\n  💰 Total trimmed  : ${total_trim:,.2f}")
    print(f"  📥 Adding ${per_target:,.2f} each → {', '.join(REBALANCE_TARGETS)}")

    if dry_run:
        print("\n  ⚠️  DRY RUN — no orders placed.")
        return

    for sym in REBALANCE_TARGETS:
        place_order(sym, per_target, side=OrderSide.BUY)

    print(f"\n  ✅ Trim complete. Excess rotated into {REBALANCE_TARGETS}.")


if __name__ == "__main__":
    import sys
    live     = "--live"      in sys.argv
    rebal    = "--rebalance" in sys.argv

    if live:
        print("🔴 LIVE MODE — orders will be placed")
    else:
        print("🟡 DRY RUN — pass --live to execute orders")

    if rebal:
        rebalance(dry_run=not live)
    else:
        run_strategy(dry_run=not live)
        print("\n💡 Tip: run with --rebalance to check 5% profit trigger.")
