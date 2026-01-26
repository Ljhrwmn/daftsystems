import logging


def setup_logging(level: str) -> None:
    normalized = str(level or "INFO").upper()
    logging.basicConfig(
        level=normalized,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )
