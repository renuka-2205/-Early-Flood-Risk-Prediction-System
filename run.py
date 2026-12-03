"""
Start the application: python run.py [--open]

--open shows it in the default browser once the server is ready.
"""
import json
import logging
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

HOST, PORT = "127.0.0.1", 5000
URL = f"http://{HOST}:{PORT}"


def port_in_use():
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex((HOST, PORT)) == 0


def is_this_application():
    try:
        with urllib.request.urlopen(f"{URL}/api/settings", timeout=5) as response:
            return "online_enabled" in json.load(response)
    except (OSError, ValueError):
        return False


def open_when_ready(attempts=120, pause=0.5):
    for _ in range(attempts):
        if port_in_use():
            webbrowser.open(URL)
            return True
        time.sleep(pause)
    return False


def main(arguments):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    show = "--open" in arguments

    # Windows lets two servers share a port, so check before starting a second one.
    if port_in_use():
        if not is_this_application():
            print(f"Port {PORT} is being used by another program. Close it and try again.")
            return 1
        print(f"The application is already running at {URL}")
        if show:
            webbrowser.open(URL)
        return 0

    print("Starting, please wait...")
    from backend.api import create_app
    from backend.monitoring import start_scheduler

    app = create_app()
    start_scheduler()
    if show:
        threading.Thread(target=open_when_ready, daemon=True).start()
    print(f"Open {URL} in a browser. Press Ctrl+C or close this window to stop.")
    # Bound to this computer only.
    app.run(host=HOST, port=PORT, debug=False, threaded=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
