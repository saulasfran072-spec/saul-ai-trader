import math

from config import (
    MAX_RISK_PER_TRADE,
    MAX_OPEN_TRADES,
    MAX_DAILY_LOSS,
    MAX_WEEKLY_LOSS,
    TAKE_PROFIT_PCT,
    STOP_LOSS_PCT,
)

from trading.database import (
    get_account,
    open_trade_db,
    close_trade_db,
    get_open_trades,
    get_period_summary,
    set_auto_pilot,
)

from trading.analyzer import (
    get_live_price,
    analyze_asset,
)


def is_valid_number(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def calculate_risk_budget(capital: float) -> float:
    if not is_valid_number(capital) or capital <= 0:
        return 0.0

    if not is_valid_number(MAX_RISK_PER_TRADE):
        return 0.0

    if MAX_RISK_PER_TRADE <= 0:
        return 0.0

    return round(capital * MAX_RISK_PER_TRADE, 2)


def calculate_position_size(capital: float) -> float:
    if not is_valid_number(STOP_LOSS_PCT):
        return 0.0

    if STOP_LOSS_PCT <= 0:
        return 0.0

    risk_amount = calculate_risk_budget(capital)

    if risk_amount <= 0:
        return 0.0

    return round(risk_amount / STOP_LOSS_PCT, 2)


def _evaluate_open_trades():
    open_trades = get_open_trades()
    results = []
    prices_complete = True

    for trade in open_trades:
        live = get_live_price(trade["ticker"])

        if not is_valid_number(live) or live <= 0:
            prices_complete = False
            continue

        entry_price = trade.get("entry_price")
        amount = trade.get("amount")

        if not is_valid_number(entry_price) or entry_price <= 0:
            prices_complete = False
            continue

        if not is_valid_number(amount) or amount <= 0:
            prices_complete = False
            continue

        if trade["side"] == "COMPRAR":
            pct = (live - entry_price) / entry_price

        elif trade["side"] == "VENDER":
            pct = (entry_price - live) / entry_price

        else:
            prices_complete = False
            continue

        floating_pnl = round(amount * pct, 2)

        if pct >= TAKE_PROFIT_PCT:
            close_trade_db(
                trade["id"],
                live,
                reason="Take Profit"
            )

        elif pct <= -STOP_LOSS_PCT:
            close_trade_db(
                trade["id"],
                live,
                reason="Stop Loss"
            )

        else:
            trade["live_price"] = live
            trade["floating_pnl"] = floating_pnl
            trade["floating_pct"] = round(pct * 100, 2)

            results.append(trade)

    return results, prices_complete


def evaluate_open_trades():
    results, _ = _evaluate_open_trades()
    return results


def check_loss_limits(open_trades):
    floating_pnl = sum(
        float(trade.get("floating_pnl", 0))
        for trade in open_trades
    )

    limits = [
        ("daily", MAX_DAILY_LOSS, "DIARIO"),
        ("weekly", MAX_WEEKLY_LOSS, "SEMANAL"),
    ]

    for period_type, limit_pct, label in limits:
        if not is_valid_number(limit_pct) or limit_pct <= 0:
            set_auto_pilot(False)
            return True, f"CONFIGURACIÓN DE LÍMITE {label} INVÁLIDA"

        summary = get_period_summary(period_type)

        if not summary:
            set_auto_pilot(False)
            return True, f"NO SE PUDO VERIFICAR EL LÍMITE {label}"

        starting_equity = summary.get("starting_equity")
        realized_pnl = summary.get("realized_pnl")

        if not is_valid_number(starting_equity) or starting_equity <= 0:
            set_auto_pilot(False)
            return True, f"CAPITAL INICIAL {label} INVÁLIDO"

        if not is_valid_number(realized_pnl):
            set_auto_pilot(False)
            return True, f"RESULTADO REALIZADO {label} INVÁLIDO"

        total_pnl = float(realized_pnl) + floating_pnl
        max_loss = float(starting_equity) * float(limit_pct)

        if total_pnl <= -max_loss:
            set_auto_pilot(False)
            return True, f"LÍMITE DE PÉRDIDA {label} ALCANZADO"

    return False, "Límites de pérdida respetados"


def run_autopilot_cycle(markets: dict):
    acc = get_account()

    if not acc:
        return "No existe una cuenta."

    if acc["emergency_stop"]:
        return "Sistema detenido por emergencia."

    if not acc["auto_pilot"]:
        return "Piloto automático desactivado."

    # Evaluar las operaciones que ya están abiertas.
    open_trades, prices_complete = _evaluate_open_trades()

    # Si faltan precios, no abrir operaciones nuevas.
    if not prices_complete:
       set_auto_pilot(False)
        return (
        "PILOTO DESACTIVADO: no se pudieron verificar "
        "todos los precios de las operaciones abiertas."
    )

    # Comprobar límites diarios y semanales.
    stopped, message = check_loss_limits(open_trades)

    if stopped:
        return message

    if not isinstance(markets, dict):
        return "Configuración de mercados inválida."

    # Buscar nuevas oportunidades.
    for market_name, tickers in markets.items():

        acc = get_account()

        if (
            not acc
            or acc["emergency_stop"]
            or not acc["auto_pilot"]
        ):
            return "Piloto automático detenido."

        open_list = get_open_trades()

        if len(open_list) >= MAX_OPEN_TRADES:
            return "Máximo de operaciones alcanzado."

        if not isinstance(tickers, (list, tuple)):
            continue

        for ticker in tickers:

            acc = get_account()

            if (
                not acc
                or acc["emergency_stop"]
                or not acc["auto_pilot"]
            ):
                return "Piloto automático detenido."

            open_list = get_open_trades()

            if len(open_list) >= MAX_OPEN_TRADES:
                return "Máximo de operaciones alcanzado."

            # Evitar activos duplicados.
            if any(
                trade["ticker"] == ticker
                for trade in open_list
            ):
                continue

            analysis = analyze_asset(ticker)

            if not analysis:
                continue

            signal = analysis.get("signal")

            if signal not in ("COMPRAR", "VENDER"):
                continue

            price = analysis.get("price")

            if not is_valid_number(price) or price <= 0:
                continue

            # Usar el capital libre disponible.
            capital = acc.get("capital", 0)

            if not is_valid_number(capital) or capital <= 0:
                continue

            size = calculate_position_size(capital)

            if size < 10 or size > capital:
                continue

            # La base de datos vuelve a verificar capital,
            # cantidad de operaciones y estado de seguridad.
            open_trade_db(
                ticker,
                signal,
                price,
                size
            )

    return "Ciclo de análisis completado."
