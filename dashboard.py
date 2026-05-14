import os
from dotenv import load_dotenv
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import GetOrdersRequest
from alpaca.trading.enums import QueryOrderStatus

load_dotenv()

client = TradingClient(
    os.getenv("APCA_API_KEY_ID"),
    os.getenv("APCA_API_SECRET_KEY"),
    paper=True
)

def separator(title=""):
    width = 50
    if title:
        print(f"\n{'─' * 3} {title} {'─' * (width - len(title) - 5)}")
    else:
        print("─" * width)

def show_account():
    acct = client.get_account()
    separator("💼 ACCOUNT")
    print(f"  Status        : {acct.status}")
    print(f"  Portfolio Value: ${float(acct.portfolio_value):>12,.2f}")
    print(f"  Cash           : ${float(acct.cash):>12,.2f}")
    print(f"  Buying Power   : ${float(acct.buying_power):>12,.2f}")
    print(f"  Equity         : ${float(acct.equity):>12,.2f}")
    day_pl = float(acct.equity) - float(acct.last_equity)
    day_pct = (day_pl / float(acct.last_equity)) * 100 if float(acct.last_equity) else 0
    arrow = "▲" if day_pl >= 0 else "▼"
    print(f"  Day P&L        : {arrow} ${abs(day_pl):>10,.2f}  ({day_pct:+.2f}%)")

def show_positions():
    positions = client.get_all_positions()
    separator("📊 OPEN POSITIONS")
    if not positions:
        print("  No open positions.")
        return
    print(f"  {'Symbol':<8} {'Qty':>6} {'Avg Cost':>10} {'Curr Price':>11} {'Mkt Value':>11} {'P&L':>10} {'%':>7}")
    print(f"  {'──────':<8} {'───':>6} {'────────':>10} {'──────────':>11} {'─────────':>11} {'───':>10} {'─':>7}")
    for p in positions:
        pl = float(p.unrealized_pl)
        pct = float(p.unrealized_plpc) * 100
        arrow = "▲" if pl >= 0 else "▼"
        print(
            f"  {p.symbol:<8} {float(p.qty):>6.2f} "
            f"${float(p.avg_entry_price):>9,.2f} "
            f"${float(p.current_price):>10,.2f} "
            f"${float(p.market_value):>10,.2f} "
            f"{arrow}${abs(pl):>8,.2f} "
            f"{pct:>+6.2f}%"
        )

def show_recent_orders(limit=5):
    orders = client.get_orders(GetOrdersRequest(status=QueryOrderStatus.ALL, limit=limit))
    orders = list(orders)[:limit]
    separator(f"📋 RECENT ORDERS (last {limit})")
    if not orders:
        print("  No orders found.")
        return
    print(f"  {'Symbol':<8} {'Side':<6} {'Qty':>5} {'Type':<8} {'Status':<12} {'Submitted'}")
    print(f"  {'──────':<8} {'────':<6} {'───':>5} {'────':<8} {'──────':<12} {'─────────'}")
    for o in orders:
        submitted = o.submitted_at.strftime("%Y-%m-%d %H:%M") if o.submitted_at else "—"
        print(
            f"  {o.symbol:<8} {str(o.side.value):<6} {float(o.qty):>5.0f} "
            f"{str(o.type.value):<8} {str(o.status.value):<12} {submitted}"
        )

if __name__ == "__main__":
    print("\n" + "═" * 50)
    print("         📈  PAPER TRADING DASHBOARD")
    print("═" * 50)
    show_account()
    show_positions()
    show_recent_orders()
    print("\n" + "═" * 50 + "\n")
