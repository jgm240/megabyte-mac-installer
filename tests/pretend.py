"""For the tests here: a server that does what GitHub's releases do, and a disk
that is only a folder. The installer's own code runs, unchanged."""
import builtins, http.server, os, subprocess, sys, threading, time, types
from urllib import parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))


class Server(http.server.ThreadingHTTPServer):
    """/download/NAME goes to /files/NAME?sig=N, and N is only good for a few
    requests; without it there is nothing."""
    daemon_threads = True

    def __init__(self, folder, good_for=5, slow=0, breaks=0):
        super().__init__(("127.0.0.1", 0), Handler)
        self.folder, self.good_for, self.sig, self.left, self.asked = folder, good_for, 0, 0, []
        self.slow, self.breaks = slow, breaks     # seconds for 256 KB; so many answers end too soon
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def url(self, name):
        return "http://127.0.0.1:%d/download/%s" % (self.server_port, name)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def answer(self, body):
        s, u = self.server, parse.urlparse(self.path)
        s.asked.append((self.command, self.path, self.headers.get("Range")))
        if u.path.startswith("/download/"):
            s.sig, s.left = s.sig + 1, s.good_for
            self.send_response(302)
            self.send_header("Location", "/files/%s?sig=%d&x=a%%2Fb" % (os.path.basename(u.path), s.sig))
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if u.query != "sig=%d&x=a%%2Fb" % s.sig or s.left <= 0:
            self.send_response(403)
            self.send_header("Content-Length", "6")
            self.end_headers()
            return body and self.wfile.write(b"denied")
        s.left -= body
        with open(os.path.join(s.folder, os.path.basename(u.path)), "rb") as f:
            data = f.read()
        r = self.headers.get("Range")
        part = data
        if r:
            a, b = r.split("=")[1].split("-")
            part = data[int(a):int(b) + 1]
        self.send_response(206 if r else 200)
        self.send_header("Content-Length", str(len(part)))
        self.end_headers()
        if body and s.breaks:
            s.breaks -= 1
            self.wfile.write(part[:len(part) // 2])
            self.close_connection = True
        elif body:
            for i in range(0, len(part), 256 * 1024):
                self.wfile.write(part[i:i + 256 * 1024])
                time.sleep(s.slow)

    def do_GET(self):
        self.answer(True)

    def do_HEAD(self):
        self.answer(False)


class Disk:
    """What the installer asks diskutil for."""

    def __init__(self, folder):
        self.folder, self.parts = folder, []

    def addPartition(self, prev, kind, fmt, size):
        name = "disk0s%d" % (len(self.parts) + 4)
        with open(os.path.join(self.folder, name), "wb") as f:
            f.truncate(size)
        os.makedirs(os.path.join(self.folder, "mnt-" + name))
        p = types.SimpleNamespace(name=name, uuid="AAAAAAAA-0000-4000-8000-%012d" % len(self.parts), size=size, kind=kind, prev=prev)
        self.parts.append(p)
        return p

    def mount(self, name):
        return os.path.join(self.folder, "mnt-" + name)


def install(template, folder, total=None):
    """Let the installer put `template` on such a disk; (disk, boot object)."""
    import osinstall
    disk, real_open, real_run = Disk(folder), builtins.open, subprocess.run
    osinstall.open = lambda p, *a, **k: real_open(os.path.join(folder, p[6:]) if str(p).startswith("/dev/r") else p, *a, **k)
    osinstall.subprocess = types.SimpleNamespace(run=lambda a, **k: disk.__dict__.setdefault("ran", []).append(a), PIPE=None)
    ins = osinstall.OSInstaller(disk, {}, template)
    ins.load_package()
    ins.partition_disk("disk0s3", total)
    fw = os.path.join(folder, "fw")
    os.makedirs(fw)
    real_open(os.path.join(fw, "firmware.cpio"), "w").close()
    ins.firmware_package = types.SimpleNamespace(path=fw)
    os.makedirs(os.path.join(folder, "boot"), exist_ok=True)
    m1n1 = os.path.join(folder, "boot", "m1n1.bin")
    with real_open(m1n1, "wb") as f:
        f.write(b"m1n1 first stage ##m1n1_ver##test\0")
    stub = types.SimpleNamespace(icon_path=os.path.join(folder, "icon.icns"), boot_obj_path=os.path.join(folder, "boot.bin"))
    was = os.getcwd()
    os.chdir(folder)
    try:
        ins.install(stub)
    finally:
        os.chdir(was)
    return disk, ins
