"""PortWatch: porte, connessioni e firewall del tuo computer."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("portwatch")
except PackageNotFoundError:
    __version__ = "1.0.0"


def main():
    from .cli import main as run

    run()
