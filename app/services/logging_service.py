import logging
from colorama import Fore, Style, init as colorama_init

# Initialize colorama (for cross-platform color support)
colorama_init(autoreset=True)

# Define color map for log levels
LOG_COLORS = {
    'DEBUG': Fore.CYAN,
    'WARNING': Fore.YELLOW,
    'ERROR': Fore.RED,
    'CRITICAL': Fore.RED + Style.BRIGHT
}

# Full format string (without color)
LOG_FORMAT = "%(asctime)s - %(levelname)s - %(name)s.%(funcName)s:%(lineno)d - %(message)s"

# Custom formatter class
class ColoredPrefixFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        level = record.levelname
        color = LOG_COLORS.get(level, "")
        # Format the rest of the message using standard formatting
        message = super().format(record)
        if level != "INFO":
            # For non-INFO levels, color the message
            message = f"{color}{message}{Style.RESET_ALL}"
        return message
        
def get_logger(name: str, level = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)

    if not logger.handlers:
        handler = logging.StreamHandler()

        # Use base formatter for the detailed message (uncolored)
        base_formatter = ColoredPrefixFormatter(LOG_FORMAT)
        handler.setFormatter(base_formatter)

        logger.addHandler(handler)
        logger.propagate = False  # Avoid double logging

    logger.setLevel(level)
    return logger