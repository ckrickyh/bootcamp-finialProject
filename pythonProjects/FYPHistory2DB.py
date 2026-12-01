import datetime
import os
from pathlib import Path
import time

import pandas as pd
import requests
from sqlalchemy import create_engine, text


CURRENT_DIR = Path(__file__).resolve().parent
START_UNIX_DATE = "1657237004"
STOCK_LIST = [
    "TSLA", "NVDA", "AAPL", "META", "GOOGL",
    "MSFT", "INTC", "AVGO", "SOUN", "AMD",
    "NFLX", "UBER", "TGT", "BBAI", "OSS",
    "DNUT", "COMP", "OPEN", "MARA", "IOVA",
    "WMT", "HD", "AMZN", "NIO", "COST",
    "PYPL", "ADBE", "CRM", "ORCL", "IBM",
    "CAH", "ACGL", "BALL", "CEG", "CLX",
    "CL", "TECK", "CPRT", "MDLZ",
    "FANG", "EL", "EXC", "LOW", "MAR",
    "GILD", "HAL", "LMT", "MCD", "NKE",
    "LHX", "MET", "MO", "MS", "V",
    "LLY", "JNJ", "PG", "KO",
    "TSM", "PDD", "CRWV", "PLTR", "HOOD",
    "SMCI", "IREN", "WFC", "XOM", "APH",
]
HEADERS = {"User-Agent": "Mozilla/5.0"}


def stock_url(stock, start=START_UNIX_DATE, end=None):
    if end is None:
        end = int(datetime.datetime.now().timestamp())
    return (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{stock}"
        f"?period1={start}&period2={end}&interval=1d&events=history"
    )


def fetch_stock_history(stock, start=START_UNIX_DATE, end=None, get=None):
    if get is None:
        get = requests.get
    response = get(stock_url(stock, start, end), headers=HEADERS, timeout=30)
    response.raise_for_status()
    result = response.json().get("chart", {}).get("result")
    if not result:
        return pd.DataFrame()

    stock_data = result[0]
    quote = stock_data.get("indicators", {}).get("quote", [{}])[0]
    frame = pd.DataFrame(quote)
    frame["code"] = stock
    frame["datetime"] = stock_data.get("timestamp", [])
    return frame


def fetch_history(stock_symbols=STOCK_LIST, start=START_UNIX_DATE, end=None, get=None):
    frames = [
        fetch_stock_history(stock, start=start, end=end, get=get)
        for stock in stock_symbols
    ]
    frames = [frame for frame in frames if not frame.empty]
    if not frames:
        raise ValueError("Yahoo Finance returned no stock history.")

    history = pd.concat(frames, ignore_index=True)
    history["datetime"] = pd.to_datetime(history["datetime"], unit="s").dt.date
    history = history.sort_values(["code", "datetime"]).reset_index(drop=True)
    value_columns = [column for column in history.columns if column not in {"code", "datetime"}]
    history[value_columns] = history.groupby("code", sort=False)[value_columns].ffill()
    return history


def load_stock_logos(path=CURRENT_DIR / "Stock_List.csv"):
    logos = pd.read_csv(path)
    logos["symbol_link"] = (
        "https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/"
        + logos["symbol"]
        + ".png"
    )
    return logos


def prepare_database_frames(history, logos):
    history = history.merge(logos, left_on="code", right_on="symbol")
    history = history.drop(columns=["symbol"])
    history["index"] = history.index
    return history, logos


def get_database_url():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set the DATABASE_URL environment variable.")
    return database_url


def write_to_database(history, logos, database_url):
    if database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://", "postgresql+psycopg2://", 1
        )
    engine = create_engine(database_url)
    try:
        history.to_sql("ohlc_data", engine, index=False, if_exists="replace")
        logos.to_sql("stock_logo", engine, index=False, if_exists="replace")
    finally:
        engine.dispose()


def write_audit_log(
    records_processed: int,
    duration_seconds: float,
    status: str,
    error_message: str | None = None,
    max_attempts: int = 3,
    retry_delay: float = 10.0,
):
    """Write a single execution summary row to Azure SQL when AZURE_SQL_URL is configured."""
    azure_sql_url = os.getenv("AZURE_SQL_URL")
    if not azure_sql_url:
        return

    engine = create_engine(
        azure_sql_url,
        connect_args={"login_timeout": 60},
    )
    payload = {
        "job_name": "FYPHistory2DB",
        "records_processed": records_processed,
        "duration_seconds": round(duration_seconds, 2),
        "status": status,
        "error_message": error_message,
    }
    try:
        for attempt in range(1, max_attempts + 1):
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text(
                            """
                            INSERT INTO sync_audit_log
                                (job_name, records_processed, duration_seconds, status, error_message)
                            VALUES
                                (:job_name, :records_processed, :duration_seconds, :status, :error_message)
                            """
                        ),
                        payload,
                    )
                return
            except Exception as exc:
                if attempt == max_attempts:
                    # Keep the primary Neon sync workflow green even if Azure SQL is paused or unreachable.
                    print(f"Warning: failed to write audit log to Azure SQL: {exc}")
                    return
                if retry_delay > 0:
                    time.sleep(retry_delay)
    finally:
        engine.dispose()


def main():
    from dotenv import load_dotenv

    load_dotenv(dotenv_path=CURRENT_DIR.parent / ".env")
    start_time = time.monotonic()
    records_processed = 0
    status = "SUCCESS"
    error_message = None

    try:
        database_url = get_database_url()
        history = fetch_history()
        logos = load_stock_logos()
        history, logos = prepare_database_frames(history, logos)
        write_to_database(history, logos, database_url)
        records_processed = len(history)
        print(f"Completed! {records_processed} history rows written.")
    except Exception as exc:
        status = "FAILED"
        error_message = str(exc)
        raise
    finally:
        duration_seconds = time.monotonic() - start_time
        write_audit_log(records_processed, duration_seconds, status, error_message)


if __name__ == "__main__":
    main()
