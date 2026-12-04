def check_gold_setup() -> dict | None:
  """Analysiert Gold auf 1H anhand der letzten abgeschlossenen Kerze + Momentum."""
  df, source_label = get_gold_data(interval="1h", period="1mo")
  if df is None or len(df) < 55:
    return None

  df = df.copy()
  df["EMA_20"] = df["Close"].ewm(span=20, adjust=False).mean()
  df["EMA_50"] = df["Close"].ewm(span=50, adjust=False).mean()
  df["ATR"] = calculate_atr(df, period=12)

  # Letzte ABGESCHLOSSENE Kerze (-2) statt laufender Kerze (-1)
  last_closed = df.iloc[-2]
  prev_closed = df.iloc[-3]

  candle_time = str(df.index[-2])
  open_price = float(last_closed["Open"])
  close_price = float(last_closed["Close"])
  prev_close = float(prev_closed["Close"])
  ema_20 = float(last_closed["EMA_20"])
  ema_50 = float(last_closed["EMA_50"])
  atr = float(last_closed["ATR"])

  if any(
      pd.isna(x) for x in [close_price, prev_close, ema_20, ema_50, atr]
  ):
    return None

  # Momentum-Bedingungen: Kerze muss in Trendrichtung schließen
  is_bullish_candle = close_price > open_price and close_price > prev_close
  is_bearish_candle = close_price < open_price and close_price < prev_close

  entry_price = close_price

  if close_price > ema_20 and ema_20 > ema_50 and is_bullish_candle:
    trend = "BULLISH 🟢"
    signal = "BUY (LONG)"
    trade_advice = "JA (Aufwärtstrend + bullische Bestätigung im 1H)"
    stop_loss = entry_price - (1.5 * atr)
    take_profit = entry_price + (3.0 * atr)
  elif close_price < ema_20 and ema_20 < ema_50 and is_bearish_candle:
    trend = "BEARISH 🔴"
    signal = "SELL (SHORT)"
    trade_advice = "JA (Abwärtstrend + bearische Bestätigung im 1H)"
    stop_loss = entry_price + (1.5 * atr)
    take_profit = entry_price - (3.0 * atr)
  else:
    trend = "NEUTRAL / KORREKTUR 🟡"
    signal = "KEIN KLARES SIGNAL (NEUTRAL)"
    trade_advice = "NEIN (Gegenbewegung oder kein klares Momentum)"
    stop_loss = 0.0
    take_profit = 0.0

  return {
      "symbol": f"{source_label} [Kerze: {candle_time}]",
      "timeframe": "1H",
      "trend": trend,
      "signal": signal,
      "trade_advice": trade_advice,
      "price": round(close_price, 2),
      "entry": round(entry_price, 2),
      "sl": round(stop_loss, 2),
      "tp": round(take_profit, 2),
      "ema_20": round(ema_20, 2),
      "ema_50": round(ema_50, 2),
  }
