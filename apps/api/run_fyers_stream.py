import logging

from app import create_app
from app.market_data.fyers_stream import start_fyers_websocket

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

if __name__ == "__main__":
    app = create_app(start_paper_scheduler=False)
    start_fyers_websocket(app)
