from datetime import datetime
import os
import pandas as pd
import requests
import yfinance as yf


def calculate_atr(df: pd.DataFrame, period: int = 12) -> pd.Series:
  """Berechnet die Average True Range (Wilder's ATR)."""
  high_low = df["High"] - df["Low"]
  high_close = (df["High"] - df["Close"].shift()).abs()
  low_close = (df["Low"] - df["Close"].shift()).abs()
  true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
  return true_range.ewm(alpha=1 / period, adjust=False).mean()


def fetch_twelvedata_spot(
    symbol: str = "XAU/USD", interval: str = "1h", outputsize: int = 120
) -> tuple[pd.DataFrame | None, str | None]:
  """Lädt Spot-Gold (XAU/USD) über Twelve Data, falls TWELVEDATA_API_KEY gesetzt ist."""
  api_key = os.getenv("TWELVEDATA_API_KEY")
  if not api_key:
    return None, None

  url = "https://api.twelvedata.com/time_series"
  params = {
      "symbol": symbol,
      "interval": interval,
      "outputsize": outputsize,
      "apikey": api_key,
  }
  try:
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    payload = resp.json()

    if payload.get("status") == "error":
      print(f"Twelve Data API-Fehler: {payload.get('message')}")
      return None, None

    values = payload.get("values")
    if not values or len(values) < 50:
      print("Twelve Data lieferte zu wenig Kerzen.")
      return None, None

    df = pd.DataFrame(values)
    df["datetime"] = pd.to_datetime(df["datetime"])
    df = df.sort_values("datetime").set_index("datetime")
    for col in ["open", "high", "low", "close"]:
      df[col.capitalize()] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    if len(df) < 50:
      return None, None
    return df, "Gold Spot (XAU/USD - TwelveData)"
  except Exception as e:
    print(f"Fehler bei Twelve Data: {e}")
    return None, None


def get_gold_data(
    interval: str = "1h", period: str = "1mo"
) -> tuple[pd.DataFrame | None, str | None]:
  """Versucht zuerst Twelve Data (XAU/USD), dann Yahoo XAUUSD=X und als Fallback GC=F."""
  td_df, td_label = fetch_twelvedata_spot(symbol="XAU/USD", interval=interval)
  if td_df is not None:
    return td_df, td_label

  candidates = [
      ("XAUUSD=X", "Gold Spot (XAUUSD=X)"),
      ("GC=F", "Gold Futures Fallback (GC=F)"),
  ]

  session = requests.Session()
  session.headers.update({
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
          " (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
      )
  })

  for symbol, label in candidates:
    print(f"Lade Marktdaten fuer {label} ({interval}, {period})...")
    try:
      ticker = yf.Ticker(symbol, session=session)
      df = ticker.history(period=period, interval=interval)

      if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

      required = {"Open", "High", "Low", "Close"}
      if not df.empty and required.issubset(df.columns) and len(df) >= 50:
        return df.dropna(subset=list(required)), label

      print(f"Zu wenig Daten fuer {symbol} (Zeilen: {len(df)}).")
    except Exception as e:
      print(f"Fehler bei {symbol}: {e}")

  return None, None


def evaluate_setup(df: pd.DataFrame, source_label: str) -> dict | None:
  """Bewertet das 1H-Gold-Setup auf Basis der letzten abgeschlossenen Kerze."""
  df = df.copy()
  df["EMA_20"] = df["Close"].ewm(span=20, adjust=False).mean()
  df["EMA_50"] = df["Close"].ewm(span=50, adjust=False).mean()
  df["ATR"] = calculate_atr(df, period=12)

  c_close = float(df["Close"].iloc[-1])
  sig_close = float(df["Close"].iloc[-2])
  sig_open = float(df["Open"].iloc[-2])
  sig_high = float(df["High"].iloc[-2])
  sig_low = float(df["Low"].iloc[-2])
  ema_20 = float(df["EMA_20"].iloc[-2])
  ema_50 = float(df["EMA_50"].iloc[-2])
  atr = float(df["ATR"].iloc[-2])

  if (
      any(
          pd.isna(v)
          for v in [
              c_close,
              sig_close,
              sig_open,
              sig_high,
              sig_low,
              ema_20,
              ema_50,
              atr,
          ]
      )
      or atr <= 0
  ):
    print("Indikatoren enthalten NaN-Werte oder ATR <= 0.")
    return None

  buffer = 0.1 * atr
  bull_candle = sig_close > sig_open and c_close >= sig_close - 0.25 * atr
  bear_candle = sig_close < sig_open and c_close <= sig_close + 0.25 * atr

  if ema_20 > ema_50 and sig_close > ema_20 and bull_candle:
    entry = max(c_close, sig_high) + buffer
    sl = entry - 1.5 * atr
    tp = entry + 3.0 * atr
    return {
        "symbol": source_label,
        "timeframe": "1H",
        "candle_time": str(df.index[-2]),
        "trend": "BULLISH 🟢",
        "signal": "BUY (LONG) 🟢",
        "trade_advice": f"Long ab ${entry:.2f}",
        "price": round(c_close, 2),
        "buy_entry": round(entry, 2),
        "short_entry": None,
        "sl": round(sl, 2),
        "tp": round(tp, 2),
        "ema_20": round(ema_20, 2),
        "ema_50": round(ema_50, 2),
    }

  if ema_20 < ema_50 and sig_close < ema_20 and bear_candle:
    entry = min(c_close, sig_low) - buffer
    sl = entry + 1.5 * atr
    tp = entry - 3.0 * atr
    return {
        "symbol": source_label,
        "timeframe": "1H",
        "candle_time": str(df.index[-2]),
        "trend": "BEARISH 🔴",
        "signal": "SELL (SHORT) 🔴",
        "trade_advice": f"Short ab ${entry:.2f}",
        "price": round(c_close, 2),
        "buy_entry": None,
        "short_entry": round(entry, 2),
        "sl": round(sl, 2),
        "tp": round(tp, 2),
        "ema_20": round(ema_20, 2),
        "ema_50": round(ema_50, 2),
    }

  return {
      "symbol": source_label,
      "timeframe": "1H",
      "candle_time": str(df.index[-2]),
      "trend": "NEUTRAL / ÜBERGANG 🟡",
      "signal": "WAIT / NO TRADE 🟡",
      "trade_advice": "Kein klares Setup – abwarten",
      "price": round(c_close, 2),
      "buy_entry": None,
      "short_entry": None,
      "sl": None,
      "tp": None,
      "ema_20": round(ema_20, 2),
      "ema_50": round(ema_50, 2),
  }


def check_gold_setup() -> dict | None:
  """Lädt Marktdaten und berechnet das aktuelle 1H-Setup."""
  df, source_label = get_gold_data(interval="1h", period="1mo")
  if df is None or source_label is None:
    return None
  return evaluate_setup(df, source_label)


def send_telegram_message(message_text: str) -> None:
  """Sendet die Nachricht an Telegram über Umgebungsvariablen."""
  token = os.getenv("TELEGRAM_TOKEN")
  chat_id = os.getenv("TELEGRAM_CHAT_ID")

  if not token or not chat_id:
    print(
        "Keine Telegram-Secrets gesetzt (TELEGRAM_TOKEN / TELEGRAM_CHAT_ID) -"
        " Ausgabe nur in der Konsole."
    )
    return

  url = f"https://api.telegram.org/bot{token}/sendMessage"
  payload = {"chat_id": chat_id, "text": message_text}
  try:
    response = requests.post(url, json=payload, timeout=10)
    if not response.ok:
      print(f"Telegram API-Fehler ({response.status_code}): {response.text}")
      return
    print("Telegram-Nachricht erfolgreich gesendet.")
  except Exception as e:
    print(f"Telegram-Fehler: {e}")


def format_report(data: dict, current_time: str) -> str:
  """Formatiert den Analysebericht für Konsole und Telegram."""
  lines = [
      "",
      "📊 1H UPDATE: GOLD STATUS 📊",
      "-----------------------------------",
      f"• Asset: {data['symbol']} ({data['timeframe']})",
      f"• Kerze (abgeschlossen): {data['candle_time']}",
      f"• Signal / Status: {data['signal']}",
      f"• Trend: {data['trend']}",
      f"• Empfehlung: {data['trade_advice']}",
      "",
      f"1️⃣ Aktuell: ${data['price']:.2f}",
  ]

  if data["buy_entry"] is not None:
    lines.append(f"2️⃣ Buy-Einstieg: ${data['buy_entry']:.2f}")
  if data["short_entry"] is not None:
    lines.append(f"3️⃣ Short-Einstieg: ${data['short_entry']:.2f}")

  if data["sl"] is not None and data["tp"] is not None:
    lines.append(f"4️⃣ SL / TP: SL ${data['sl']:.2f} | TP ${data['tp']:.2f}")
  else:
    lines.append("4️⃣ SL / TP: Kein aktiver Trade (Neutral)")

  lines.extend([
      "",
      f"• EMA 20: ${data['ema_20']:.2f} | EMA 50: ${data['ema_50']:.2f}",
      f"🕒 Zeit: {current_time}",
  ])
  return "\n".join(lines)


def run_once() -> None:
  current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
  print(f"\n[{current_time}] Starte 1H Gold-Analyse...")

  data = check_gold_setup()
  if data:
    report = format_report(data, current_time)
    print(report)
    send_telegram_message(report)
  else:
    print("Konnte keine Daten abrufen.")
    send_telegram_message(
        "⚠️ 1H Gold-Bot: Warnung - Konnte keine Marktdaten abrufen."
    )


def main() -> None:
  run_once()


if __name__ == "__main__":
  main()
