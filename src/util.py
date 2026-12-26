# SPDX-License-Identifier: MIT
import re, logging, sys, os, stat, shutil, struct, subprocess, threading, zlib, time, hashlib, lzma
from ctypes import *

if sys.platform == 'darwin':
    lzfse = CDLL('libcompression.dylib')
else:
    lzfse = None

COMPRESSION_LZFSE = 0x801
CHUNK_SIZE = 0x10000

DISTRO = os.environ.get("DISTRO", "Megabyte")
DISTRO_DOCS = os.environ.get("DISTRO_DOCS", "https://github.com/jgm240/megabyte-mac-installer#installing")

def ssize(v):
    suffixes = ["B", "KB", "MB", "GB", "TB"]
    for i in suffixes:
        if v < 1000 or i == suffixes[-1]:
            if isinstance(v, int):
                return f"{v} {i}"
            else:
                return f"{v:.2f} {i}"
        v /= 1000

def psize(v, align=None):
    v = v.upper().replace(" ", "")
    base = 1000
    if v[-2] == "I":
        base = 1024
        v = v[:-2] + v[-1]
    suffixes = {"TB": 4, "GB": 3, "MB": 2, "KB": 1, "B": 0, "": 0}
    for suffix, power in suffixes.items():
        if v.endswith(suffix):
            val = int(float(v[:-len(suffix)]) * (base ** power))
            break
    else:
        return None
    if align is not None:
        if isinstance(align, str):
            align = psize(align)
            assert align is not None
        val = align_up(val, align)
    return val

def split_ver(s):
    parts = re.split(r"[-,. ]", s)
    parts2 = []
    for i in parts:
        try:
            parts2.append(int(i))
        except ValueError:
            parts2.append(i)
    if len(parts2) > 3 and parts2[-2] == "beta":
        parts2[-3] -= 1
        parts2[-2] = 99
    return tuple(parts2)

def align_up(v, a=16384):
    return (v + a - 1) & ~(a - 1)

align = align_up

def align_down(v, a=16384):
    return v & ~(a - 1)

BLACK     = 30
RED       = 31
GREEN     = 32
YELLOW    = 33
BLUE      = 34
MAGENTA   = 35
CYAN      = 36
WHITE     = 37

BRIGHT    = 1
DIM       = 2
BLINK     = 5
NBLINK    = 25
NORMAL    = 22
RESET_ALL = 0

def col(*color):
    color = ";".join(map(str, color))
    return f"\033[{color}m"

def p_style(*args, color=[], **kwargs):
    if isinstance(color, int):
        color = [color]
    text = " ".join(map(str, args))
    print(col(*color) + text + col(), **kwargs)
    if "\033" in text:
        text += col()
    logging.info(f"MSG: {text}")

def p_plain(*args):
    p_style(*args)

def p_info(*args):
    p_style(*args, color=(BRIGHT, BLUE))

def p_progress(*args):
    p_style(*args, color=(BRIGHT, MAGENTA))

def p_message(*args):
    p_style(*args, color=BRIGHT)

def p_error(*args):
    p_style(*args, color=(BRIGHT, RED))

def p_warning(*args):
    p_style(*args, color=(BRIGHT, YELLOW))

def p_question(*args):
    p_style(*args, color=(BRIGHT, CYAN))

def p_success(*args):
    p_style(*args, color=(BRIGHT, GREEN))

def p_prompt(*args):
    p_style(*args, color=(BRIGHT, CYAN))

def p_choice(*args):
    p_style(*args)

def input_prompt(*args):
    while True:
        p_style(f"{col(BRIGHT, WHITE)}»{col(BRIGHT, CYAN)}", *args, end="")
        val = input()
        if any (ord(c) < 0x20 for c in val):
            p_error("Invalid input")
            continue
        break
    logging.info(f"INPUT: {val!r}")
    return val

class PBZX:
    def __init__(self, istream, osize):
        self.istream = istream
        self.osize = osize
        self.buf = b""
        self.p = 0
        self.total_read = 0

        hdr = istream.read(12)
        magic, blocksize = struct.unpack(">4sQ", hdr)
        assert magic == b"pbzx"

    def read(self, size):
        if (len(self.buf) - self.p) >= size:
            d = self.buf[self.p:self.p + size]
            self.p += len(d)
            return d

        bp = [self.buf[self.p:]]
        self.p = 0

        avail = len(bp[0])
        while avail < size and self.total_read < self.osize:
            hdr = self.istream.read(16)
            if not hdr:
                raise Exception("End of compressed data but more expected")

            uncompressed_size, compressed_size = struct.unpack(">QQ", hdr)
            blk = self.istream.read(compressed_size)
            if uncompressed_size != compressed_size:
                blk = lzma.decompress(blk, format=lzma.FORMAT_XZ)
            bp.append(blk)
            avail += len(blk)
            self.total_read += len(blk)

        self.buf = b"".join(bp)
        d = self.buf[self.p:self.p + size]
        self.p += len(d)
        return d

class Progress:
    """The line that shows how far a copy is: a bar, how much, how fast, and
    how long it will still take. Of a file that comes from the web it knows
    what has arrived already (`cache`, `start` and `packed`: where in the
    package it is), so that it also moves while a large piece is on its way."""
    EVERY = 0.1

    def __init__(self, size, cache=None, start=0, packed=0):
        self.size, self.cache, self.start, self.packed = size, cache, start, packed
        self.done, self.part, self.shown = 0, 0.0, 0.0
        self.since = time.time()
        if cache is not None:
            cache.bytes_read = cache.have = 0
            cache.on_data = self.show

    def add(self, n):
        self.done += n
        self.show()

    def line(self, width):
        """What it says now, in less than `width` columns."""
        full, empty = "\u2588", "\u2591"
        try:
            (full + empty).encode(sys.stdout.encoding or "ascii")
        except (UnicodeError, LookupError):
            full, empty = "#", "-"
        took = time.time() - self.since
        words = [f"{int(self.part * 100):3d}%", f"{ssize(self.part * self.size)} of {ssize(float(self.size))}"]
        if self.cache is not None and took > 1 and self.part < 1:
            words.append(f"{ssize(self.cache.bytes_read / took)}/s")
        # (the first seconds say little about the rest)
        if took > 5 and 0.01 < self.part < 1:
            left = took / self.part * (1 - self.part)
            words.append(f"about {round(left / 60)} min left" if left >= 90 else "about a minute left" if left > 45 else "less than a minute left")
        # In a narrow window the last words go first, then the bar.
        while len(words) > 1 and width - len("  ".join(words)) - 3 < 10:
            words.pop()
        text = "  ".join(words)
        n = min(40, width - len(text) - 3)
        if n < 5:
            return text[:max(width - 1, 0)]
        k = int(self.part * n)
        return full * k + empty * (n - k) + "  " + text

    def show(self, last=False):
        # (all is there only when it is written, too: see end)
        part = self.done / self.size if self.size else 1.0
        if self.packed and self.cache.have:
            part = max(part, (self.cache.have - self.start) / self.packed)
        self.part = 1.0 if last else min(max(self.part, part), 0.999)
        now = time.time()
        if not sys.stdout.isatty() or not last and now - self.shown < self.EVERY:
            return
        self.shown = now
        # (the first two columns belong to the spinner of URLCache)
        columns = shutil.get_terminal_size().columns - 2
        sys.stdout.write(f"\033[3G{self.line(columns)}\033[K")
        sys.stdout.flush()

    def end(self):
        if self.cache is not None:
            self.cache.on_data = None
        self.show(last=True)
        if not sys.stdout.isatty():
            sys.stdout.write("100% ")

class PackageInstaller:
    def __init__(self):
        self.verbose = "-v" in sys.argv
        self.printed_progress = False
        self.progress = None

    def path(self, path):
        return path

    def flush_progress(self):
        if self.ucache and self.ucache.flush_progress():
            self.printed_progress = False
            return
        if self.printed_progress:
            sys.stdout.write("\n")
            self.printed_progress = False

    def extract(self, src, dest):
        dest_path = os.path.join(dest, src)
        dest_dir = os.path.split(dest_path)[0]
        os.makedirs(dest_dir, exist_ok=True)
        self.extract_file(src, dest_path)

    def start_progress(self, infos, size=None):
        """infos: the files of the package that are copied. (Before the first
        of them is opened: that already loads some megabytes.)"""
        self.printed_progress = True
        if size is None:
            size = sum(i.file_size for i in infos)
        start = min((i.header_offset for i in infos), default=0)
        packed = max((i.header_offset + i.compress_size for i in infos), default=0) - start
        # (what has arrived says something only if they are next to each other)
        if not self.ucache or sum(i.compress_size for i in infos) < packed * 0.9:
            packed = 0
        elif infos:
            # (nothing smaller than this is ever loaded)
            packed = max(packed, min(self.ucache.MIN_READAHEAD * self.ucache.BLOCKSIZE, self.ucache.size - start))
        return Progress(size, self.ucache, start, packed)

    def fdcopy(self, info, dfd):
        BLOCK = 16 * 1024 * 1024
        # (one bar for a whole folder: extract_tree)
        progress = self.progress or self.start_progress([info])
        with self.pkg.open(info) as sfd:
            while True:
                d = sfd.read(BLOCK)
                if not d:
                    break
                dfd.write(d)
                progress.add(len(d))
        if self.progress is None:
            progress.end()

    def copy_recompress(self, src, path):
        # For BXDIFF50 stuff in OTA images
        info = self.pkg.getinfo(src)
        progress = self.start_progress([info])
        bxstream = self.pkg.open(src)
        assert bxstream.read(8) == b"BXDIFF50"
        bxstream.read(8)
        size, csize, zxsize = struct.unpack("<3Q", bxstream.read(24))
        assert csize == 0
        sha1 = bxstream.read(20)
        progress.size = size
        istream = PBZX(bxstream, size)
        self.stream_compress(istream, size, path, sha1=sha1, progress=progress)

    def copy_compress(self, src, path, aea_key=None, dec_size=0):
        info = self.pkg.getinfo(src)
        size = info.file_size
        progress = self.start_progress([info], dec_size if aea_key is not None else size)
        istream = self.pkg.open(src)
        self.stream_compress(istream, size, path, crc=info.CRC, aea_key=aea_key, dec_size=dec_size, progress=progress)

    def null_filter(self, stream, size, chunk_size):
        done = 0
        while done < size:
            data = stream.read(chunk_size)
            done += len(data)
            yield data

    def feed_aea(self, stream, size, chunk_size, aea):
        done = 0
        while done < size:
            data = stream.read(chunk_size)
            done += len(data)
            aea.stdin.write(data)
        aea.stdin.close()
    def aea_filter(self, stream, size, chunk_size, aea_key, dec_size):
        aea = subprocess.Popen(
            ["aea", "decrypt", "-key-value", "base64:" + aea_key],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE)
        th = threading.Thread(target=self.feed_aea, args=(stream, size, chunk_size, aea), daemon=True)
        th.start()
        done = 0
        while done < dec_size:
            data = aea.stdout.read(chunk_size)
            yield data
        aea.wait()
        th.join()

    def stream_compress(self, istream, size, path, crc=None, sha1=None, aea_key=None, dec_size=0, progress=None):
        with open(path, 'wb'):
            pass
        if aea_key is None:
            istream = self.null_filter(istream, size, CHUNK_SIZE)
        else:
            istream = self.aea_filter(istream, size, CHUNK_SIZE, aea_key, dec_size)
            size = dec_size
            crc = None
        num_chunks = (size + CHUNK_SIZE - 1) // CHUNK_SIZE
        cur_pos = (num_chunks + 1) * 4
        table = []
        scratch = bytes(lzfse.compression_encode_scratch_buffer_size(COMPRESSION_LZFSE))
        outbuf = bytes(CHUNK_SIZE)
        with open(path + '/..namedfork/rsrc', 'wb') as res_fork:
            res_fork.write(b'\0' * cur_pos)
            for i in range(num_chunks):
                table.append(cur_pos)
                inbuf = next(istream)
                progress.add(len(inbuf))
                while 1:
                    csize = lzfse.compression_encode_buffer(outbuf, len(outbuf), inbuf, len(inbuf), scratch, COMPRESSION_LZFSE)
                    if csize == 0:
                        outbuf = bytes(len(outbuf) * 2)
                    else:
                        break
                res_fork.write(outbuf[:csize])
                cur_pos += csize
            table.append(cur_pos)
            res_fork.seek(0)
            for v in table:
                res_fork.write(struct.pack('<I', v))
        subprocess.run(["xattr", "-wx", "com.apple.decmpfs",
                        "66706D630C000000" + "".join(f"{((size >> 8*i) & 0xff):02x}" for i in range(8)),
                        path], check=True)
        os.chflags(path, stat.UF_COMPRESSED)

        if sha1 is not None:
            sha = hashlib.sha1()
            with open(path, 'rb') as result_file:
                while 1:
                    data = result_file.read(CHUNK_SIZE)
                    if len(data) == 0:
                        break
                    sha.update(data)
            if sha.digest() != sha1:
                raise Exception('Internal error: failed to recompress file: SHA1 mismatch')
        elif crc is not None:
            calc_crc = 0
            with open(path, 'rb') as result_file:
                while 1:
                    data = result_file.read(CHUNK_SIZE)
                    if len(data) == 0:
                        break
                    calc_crc = zlib.crc32(data, calc_crc)
            if crc != calc_crc:
                raise Exception('Internal error: failed to compress file: crc mismatch')

        progress.end()

    def extract_file(self, src, dest, optional=False):
        src = self.path(src)
        self._extract_file(src, dest, optional)

    def _extract_file(self, src, dest, optional=False):
        logging.info(f"  {src} -> {dest}")
        try:
            info = self.pkg.getinfo(src)
            with open(dest, "wb") as dfd:
                logging.info(f"  {src} -> {dest}")
                self.fdcopy(info, dfd)
        except KeyError:
            if not optional:
                raise
            logging.info(f"    (SKIPPED)")
        if self.verbose:
            self.flush_progress()

    def extract_tree(self, src, dest):
        src = self.path(src)
        if src[-1] != "/":
            src += "/"
        logging.info(f"  {src}* -> {dest}")

        infolist = self.pkg.infolist()
        if self.verbose:
            self.flush_progress()

        if not self.verbose:
            self.progress = self.start_progress([i for i in infolist if i.filename.startswith(src) and not i.is_dir()])
        try:
            self._extract_all(infolist, src, dest)
            if self.progress is not None:
                self.progress.end()
        finally:
            self.progress = None

    def _extract_all(self, infolist, src, dest):
        for info in infolist:
            name = info.filename
            if not name.startswith(src):
                continue
            subpath = name[len(src):]
            assert subpath[0:1] != "/"

            destpath = os.path.join(dest, subpath)

            if info.is_dir():
                os.makedirs(destpath, exist_ok=True)
            elif stat.S_ISLNK(info.external_attr >> 16):
                link = self.pkg.open(info.filename).read()
                if os.path.lexists(destpath):
                    os.unlink(destpath)
                os.symlink(link, destpath)
            else:
                self._extract_file(name, destpath)

            if self.verbose:
                self.flush_progress()
c_fsctl = None
def fsctl_apfs_bootable(path, cmd):
    global c_fsctl
    if c_fsctl is None:
        sysdll = CDLL("libSystem.B.dylib", use_errno=True)
        func = sysdll.fsctl
        func.restype = c_int
        func.argtypes = (c_char_p, c_ulong, POINTER(c_int), c_uint)
        c_fsctl = func
    c_cmd = c_int(cmd)
    APFSIOC_VOL_BOOTABLE = 0xc0044a57 # _IOWR('J', 'W', int32_t)
    err = c_fsctl(path.encode(), APFSIOC_VOL_BOOTABLE, byref(c_cmd), 0)
    if err == -1:
        raise Exception(f'fsctl call failed, errno: {get_errno()}')
    return c_cmd.value

def fsctl_is_bootable(path):
    return fsctl_apfs_bootable(path, 0) == 1
def fsctl_set_bootable(path, val):
    fsctl_apfs_bootable(path, 1 if val else -1)
