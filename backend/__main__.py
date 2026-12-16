import argparse
import os
import subprocess
import sys

import uvicorn

from . import config


def main():
    parser = argparse.ArgumentParser(description="PixelPort local game platform")
    parser.add_argument("service", choices=["web", "objects", "both"], default="both", nargs="?")
    service = parser.parse_args().service
    host = os.getenv("BIND", "127.0.0.1")
    if service == "objects":
        uvicorn.run("backend.store:app", host=host, port=config.STORE_PORT, access_log=False)
        return
    process = None
    try:
        if service == "both":
            process = subprocess.Popen([sys.executable, "-m", "backend", "objects"])
        uvicorn.run("backend.api:app", host=host, port=int(os.getenv("PORT", os.getenv("WEB_PORT", "4273"))), access_log=False)
    finally:
        if process and process.poll() is None:
            process.terminate()
            process.wait(timeout=5)


if __name__ == "__main__":
    main()
