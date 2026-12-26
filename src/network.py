# SPDX-License-Identifier: MIT
"""For internet connections that lose things on the way. A name that is not
found (socket.gaierror) is often only one lost packet, and an installation must
not end in the middle because of that."""
import http.client, logging, socket, sys, time
from urllib.error import HTTPError

from util import *

# GitHub's own addresses (https://api.github.com/meta), for when its name is not
# found. They only say where to knock: the certificate is still checked against
# the name, so nobody else can answer there.
ADDRESSES = {
    "github.com": ["140.82.121.4", "140.82.121.3", "140.82.112.4", "140.82.113.3", "140.82.114.4", "20.205.243.166"],
    "release-assets.githubusercontent.com": ["185.199.108.133", "185.199.109.133", "185.199.110.133", "185.199.111.133"],
}
# Where a name led to earlier (Apple's servers have no fixed addresses).
found = {}
# Seconds that a connection may be away.
PATIENCE = 600
CONNECT = 12

class NoConnection(Exception):
    pass

def reach(address, timeout=None, source_address=None):
    """socket.create_connection, but it also knows its way without the names."""
    host, port = address[:2]
    try:
        infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
        ways = list(dict.fromkeys(i[4][0] for i in infos))
        named = True
    except socket.gaierror as e:
        ways = list(dict.fromkeys(found.get(host, []) + ADDRESSES.get(host, [])))
        logging.warning(f"{host} is not found ({e}), known addresses: {ways}")
        if not ways:
            raise
        named = False
    error = None
    for way in ways:
        try:
            con = socket.create_connection((way, port), min(timeout or CONNECT, CONNECT), source_address)
        except OSError as e:
            logging.warning(f"{host} does not answer at {way}: {e}")
            error = e
            continue
        con.settimeout(timeout)
        if named:
            found[host] = ways
        return con
    raise error

def is_away(e):
    """Whether this says something about the connection, not about the file."""
    return isinstance(e, (OSError, http.client.HTTPException)) and not isinstance(e, HTTPError)

def keep_trying(host, what, before=None):
    """what(), again and again while there is no connection."""
    waited, pause = 0, 1
    while True:
        try:
            result = what()
        except Exception as e:
            if not is_away(e):
                raise
            logging.warning(f"No connection to {host}: {e!r}")
            if waited >= PATIENCE:
                raise NoConnection(host) from e
            if not waited:
                if before is not None:
                    before()
                p_warning(f"No connection to {host}. Trying again until it is back, for up to {PATIENCE // 60} minutes...")
            time.sleep(pause)
            waited += pause
            pause = min(pause + 1, 10)
        else:
            if waited:
                p_message("The connection is back.")
            return result
