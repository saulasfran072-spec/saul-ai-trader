import math
import yfinance as yf
import pandas as pd


# ==========================================
# CONFIGURACIÓN
# ==========================================

SMA_FAST = 7
SMA_SLOW = 20
RSI_PERIOD = 14

RSI_BUY_LIMIT = 68
RSI_SELL_LIMIT = 32


# ==========================================
# PRECISIÓN DE PRECIOS
# ==========================================

def get_decimals(ticker: str) -> int:
    if "=X" in ticker and "JPY" not in ticker:
        return 4
    if "JPY" in ticker:
        return 3
    return 2


# ==========================================
# NORMALIZAR DATOS
# ==========================================

def download_data(ticker, period, interval):

    try:
        df = yf.download(
            ticker,
            period=period,
            interval=interval,
            progress=False,
            auto_adjust=True,
            threads=False
        )

        if df is None or df.empty:
            return None

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        if "Close" not in df.columns:
            return None

        df = df.dropna(subset=["Close"])

        if df.empty:
            return None

        return df

    except Exception:
        return None


# ==========================================
# PRECIO ACTUAL
# ==========================================

def get_live_price(ticker: str):

    df = download_data(
        ticker,
        period="5d",
        interval="15m"
    )

    if df is None:
        return None

    try:
        price = float(df["Close"].iloc[-1])

        if not math.isfinite(price) or price <= 0:
            return None

        return round(price, get_decimals(ticker))

    except (TypeError, ValueError, IndexError):
        return None


# ==========================================
# CÁLCULO RSI
# ==========================================

def calculate_rsi(close):

    delta = close.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    average_gain = gain.rolling(
        window=RSI_PERIOD
    ).mean().iloc[-1]

    average_loss = loss.rolling(
        window=RSI_PERIOD
    ).mean().iloc[-1]

    if pd.isna(average_gain) or pd.isna(average_loss):
        return None

    if average_gain == 0 and average_loss == 0:
        return 50.0

    if average_loss == 0:
        return 100.0

    if average_gain == 0:
        return 0.0

    rs = average_gain / average_loss

    rsi = 100 - (100 / (1 + rs))

    if not math.isfinite(float(rsi)):
        return None

    return float(rsi)


# ==========================================
# ANALIZADOR PRINCIPAL
# ==========================================

def analyze_asset(ticker: str):

    df = download_data(
        ticker,
        period="10d",
        interval="1h"
    )

    if df is None or len(df) < 35:
        return None

    try:

        close = pd.to_numeric(
            df["Close"],
            errors="coerce"
        ).dropna()

        if len(close) < 35:
            return None

        sma_fast = close.rolling(
            window=SMA_FAST
        ).mean().iloc[-1]

        sma_slow = close.rolling(
            window=SMA_SLOW
        ).mean().iloc[-1]

        rsi = calculate_rsi(close)

        price = float(close.iloc[-1])

        if rsi is None:
            return None

        if not all(math.isfinite(float(x)) for x in [
            sma_fast,
            sma_slow,
            rsi,
            price
        ]):
            return None

        if price <= 0:
            return None

        # ==================================
        # CONFIRMACIÓN DE TENDENCIA
        # ==================================

        previous_fast = close.rolling(
            window=SMA_FAST
        ).mean().iloc[-2]

        previous_slow = close.rolling(
            window=SMA_SLOW
        ).mean().iloc[-2]

        signal = "MANTENER"
        reason = "No hay confirmación suficiente."

        # Compra: tendencia alcista y RSI sin sobrecompra.
        if (
            sma_fast > sma_slow
            and previous_fast > previous_slow
            and rsi < RSI_BUY_LIMIT
        ):

            signal = "COMPRAR"
            reason = (
                "Tendencia alcista confirmada "
                "y RSI dentro del límite."
            )

        # Venta: tendencia bajista y RSI sin sobreventa.
        elif (
            sma_fast < sma_slow
            and previous_fast < previous_slow
            and rsi > RSI_SELL_LIMIT
        ):

            signal = "VENDER"
            reason = (
                "Tendencia bajista confirmada "
                "y RSI dentro del límite."
            )

        else:

            reason = (
                "Esperando confirmación de tendencia "
                "o mejores condiciones del RSI."
            )

        decimals = get_decimals(ticker)

        return {
            "ticker": ticker,
            "price": round(price, decimals),
            "sma_7": round(float(sma_fast), decimals),
            "sma_20": round(float(sma_slow), decimals),
            "rsi": round(float(rsi), 2),
            "signal": signal,
            "reason": reason
        }

    except Exception:
        return None
