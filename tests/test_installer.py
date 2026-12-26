import hashlib, io, json, os, ssl, sys, tempfile, unittest, zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pretend
import network, osinstall, urlcache, util

ROOT = os.path.join(pretend.HERE, "..")
urlcache.time.sleep = lambda *_: None


def read(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


class Downloads(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.urandom(5 * 1024 * 1024 + 777)
        with open(self.tmp.name + "/big.zip", "wb") as f:
            f.write(self.data)

    def tearDown(self):
        self.tmp.cleanup()

    def test_signed_addresses(self):
        s = pretend.Server(self.tmp.name)
        c = urlcache.URLCache(s.url("big.zip"))
        self.assertEqual(c.size, len(self.data))
        c.seek(1234567)
        self.assertEqual(c.read(2000000), self.data[1234567:3234567])

    def test_they_expire_on_the_way(self):
        s = pretend.Server(self.tmp.name, good_for=1)
        c = urlcache.URLCache(s.url("big.zip"))
        c.MIN_READAHEAD = c.readahead = c.MAX_READAHEAD = 1
        c.seek(0)
        self.assertEqual(c.read(), self.data)
        self.assertGreater(s.sig, 3)                # (it really had to ask again)

    def test_another_file_in_the_middle_is_noticed(self):
        s = pretend.Server(self.tmp.name, good_for=1)
        c = urlcache.URLCache(s.url("big.zip"))
        c.MIN_READAHEAD = c.readahead = c.MAX_READAHEAD = 1
        c.read(100)
        with open(self.tmp.name + "/big.zip", "wb") as f:
            f.write(b"something else")
        with self.assertRaises(Exception):
            c.read()

    def test_a_broken_connection_is_tried_again(self):
        s = pretend.Server(self.tmp.name, breaks=2)
        c = urlcache.URLCache(s.url("big.zip"))
        self.assertEqual(c.read(), self.data)
        self.assertEqual(s.breaks, 0)

    def test_nothing_there(self):
        s = pretend.Server(self.tmp.name, good_for=0)
        s.good_for = 5
        with self.assertRaises(Exception):
            urlcache.URLCache("http://127.0.0.1:%d/files/none" % s.server_port)


class Screen(io.StringIO):
    """A terminal that keeps what was written."""
    encoding = "utf-8"

    def isatty(self):
        return True

    def lines(self):
        return [x.split("\033[K")[0] for x in self.getvalue().split("\033[3G")[1:]]


class Bar(unittest.TestCase):
    def test_what_it_says(self):
        p = util.Progress(3826253824)
        p.since -= 60
        p.part = 0.25
        with mock.patch("sys.stdout", Screen()):
            for width in range(1, 200):
                self.assertLess(len(p.line(width)), max(width, 1) + (width < 1))
            self.assertEqual(p.line(100), "\u2588" * 10 + "\u2591" * 30 + "   25%  956.56 MB of 3.83 GB  about 3 min left")
            self.assertTrue(p.line(40).endswith("  25%  956.56 MB of 3.83 GB"))
            self.assertEqual(p.line(6), " 25%")
            sys.stdout.encoding = "ascii"
            self.assertIn("##--", p.line(100))
            p.part = 1.0
            self.assertNotIn("left", p.line(100))

    def test_it_moves_while_a_piece_is_on_its_way(self):
        with tempfile.TemporaryDirectory() as web, mock.patch("sys.stdout", Screen()) as out:
            data = os.urandom(6 * 1024 * 1024)
            with zipfile.ZipFile(web + "/a.zip", "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("one", b"1")
                z.writestr("root.img", data)
            i = util.PackageInstaller()
            i.ucache = urlcache.URLCache(pretend.Server(web, 40, slow=0.02).url("a.zip"))
            i.pkg = zipfile.ZipFile(i.ucache)
            i.ucache.cache.clear()
            with mock.patch.object(util.Progress, "EVERY", 0):
                i.extract_file("root.img", web + "/root")
            with open(web + "/root", "rb") as f:
                self.assertEqual(f.read(), data)
            parts = [int(x.split("%")[0].split()[-1]) for x in out.lines()]
            self.assertEqual(parts, sorted(parts))
            self.assertGreater(len(set(parts)), 15)     # (it is one single request)
            self.assertEqual((parts[-1], parts.count(100)), (100, 1))

    @unittest.skipUnless(sys.platform == "darwin", "macOS packs these files")
    def test_what_macos_packs(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("sys.stdout", Screen()) as out:
            data = os.urandom(300000) + bytes(700000)
            with zipfile.ZipFile(d + "/a.zip", "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("a.dmg", data)
            i = util.PackageInstaller()
            i.ucache = urlcache.URLCache(pretend.Server(d, 40).url("a.zip"))
            i.pkg = zipfile.ZipFile(i.ucache)
            i.copy_compress("a.dmg", d + "/b.dmg")
            with open(d + "/b.dmg", "rb") as f:
                self.assertEqual(f.read(), data)
            self.assertIn("  100%  ", out.lines()[-1])

    def test_one_bar_for_a_folder(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("sys.stdout", Screen()) as out:
            with zipfile.ZipFile(d + "/a.zip", "w") as z:
                z.writestr("esp/", b"")
                for n in range(5):
                    z.writestr("esp/%d" % n, bytes(1000))
                z.writestr("esp/none", b"")
            i = util.PackageInstaller()
            i.ucache, i.pkg = None, zipfile.ZipFile(d + "/a.zip")
            with mock.patch.object(util.Progress, "EVERY", 0):
                i.extract_tree("esp", d + "/to")
            parts = [int(x.split("%")[0].split()[-1]) for x in out.lines()]
            self.assertEqual(parts, [20, 40, 60, 80, 99, 100])
            self.assertEqual(sorted(os.listdir(d + "/to")), ["0", "1", "2", "3", "4", "none"])


class NoNames:
    """The names of the web are not found for the first `times` questions."""
    def __init__(self, times):
        self.times, self.real, self.asked = times, network.socket.getaddrinfo, []

    def __call__(self, host, *a, **k):
        if host == "127.0.0.1":
            return self.real(host, *a, **k)
        self.asked.append(host)
        if len(self.asked) <= self.times:
            raise network.socket.gaierror(8, "nodename nor servname provided, or not known")
        return self.real("127.0.0.1", *a, **k)


class Connection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.urandom(3 * 1024 * 1024 + 5)
        with open(self.tmp.name + "/a", "wb") as f:
            f.write(self.data)
        self.server = pretend.Server(self.tmp.name)
        self.url = self.server.url("a").replace("127.0.0.1", "git.test")
        network.found.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def names(self, times):
        n = NoNames(times)
        p = mock.patch.object(network.socket, "getaddrinfo", n)
        p.start()
        self.addCleanup(p.stop)
        return n

    def test_a_name_that_is_not_found_for_a_while(self):
        n = self.names(5)
        self.assertEqual(urlcache.URLCache(self.url).read(), self.data)
        self.assertGreater(len(n.asked), 5)

    def test_known_addresses(self):
        # (never found by its name; the first address does not answer)
        self.names(10 ** 9)
        with mock.patch.dict(network.ADDRESSES, {"git.test": ["127.0.0.2", "127.0.0.1"]}), mock.patch.object(network, "CONNECT", 1):
            self.assertEqual(urlcache.URLCache(self.url).read(), self.data)

    def test_where_it_was_found_before(self):
        n = self.names(0)
        c = urlcache.URLCache(self.url)
        n.times = 10 ** 9
        c.close_connection()
        self.assertEqual(c.read(), self.data)

    def test_gone_for_good(self):
        self.names(10 ** 9)
        with self.assertRaises(network.NoConnection) as e:
            urlcache.URLCache(self.url)
        self.assertIn("git.test", str(e.exception))

    def test_a_file_that_is_not_there_is_not_waited_for(self):
        n = self.names(0)
        with self.assertRaisesRegex(Exception, "404|403|status"):
            urlcache.URLCache(self.url.replace("/download/a", "/files/none"))
        self.assertEqual(len(n.asked), 1)

    def test_the_addresses_are_the_same_in_both_places(self):
        s = read(ROOT + "/scripts/bootstrap.sh")
        for host, ways in network.ADDRESSES.items():
            said = s.split("--resolve " + host + ":443:")[1].split()[0].strip('"').split(",")
            self.assertTrue(said and set(said) <= set(ways))

    def test_the_certificate_belongs_to_the_name(self):
        c = urlcache.URLCache.__new__(urlcache.URLCache)
        c.url, c.con = urlcache.parse.urlparse("https://github.com/"), None
        con = c.get_con()
        self.assertIs(con._create_connection, network.reach)
        self.assertTrue(con._context.check_hostname and con._context.verify_mode == ssl.CERT_REQUIRED)


class Installing(unittest.TestCase):
    def test_a_package_from_the_web(self):
        with tempfile.TemporaryDirectory() as web, tempfile.TemporaryDirectory() as mac:
            root = os.urandom(3 * 1024 * 1024 + 4096)
            with zipfile.ZipFile(web + "/mb.zip", "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("root.img", root)
                z.writestr("logo.icns", b"icns")
                # (folders have to be in it, before what is in them)
                for d in ("esp/", "esp/m1n1/", "esp/EFI/", "esp/EFI/BOOT/"):
                    z.writestr(d, b"")
                z.writestr("esp/m1n1/boot.bin", b"second stage")
                z.writestr("esp/EFI/BOOT/BOOTAA64.EFI", b"grub")
            t = json.loads(read(ROOT + "/data/installer_data.json"))["os_list"][0]
            t = dict(t, package=pretend.Server(web, 40).url("mb.zip"))
            t["partitions"] = [dict(t["partitions"][0], size="64MiB"), dict(t["partitions"][1], size="%dB" % len(root))]
            disk, ins = pretend.install(t, mac, total=200 * 1024 * 1024)
            efi, sys_ = disk.parts
            self.assertEqual([p.kind for p in disk.parts], ["%EFI%", "%Linux%"])
            self.assertEqual(efi.size + sys_.size, 200 * 1024 * 1024)
            with open(os.path.join(mac, sys_.name), "rb") as f:
                self.assertEqual(f.read(len(root)), root)
            m = disk.mount(efi.name)
            self.assertEqual(read(m + "/m1n1/boot.bin"), "second stage")
            self.assertTrue(os.path.exists(m + "/EFI/BOOT/BOOTAA64.EFI") and os.path.exists(m + "/vendorfw/firmware.cpio"))
            boot = read(mac + "/boot.bin", "rb")
            self.assertIn(b"chainload=" + efi.uuid.lower().encode() + b";m1n1/boot.bin\n", boot)
            self.assertIn(b"chosen.asahi,efi-system-partition=" + efi.uuid.lower().encode(), boot)


class BootObject(unittest.TestCase):
    def test_the_variables_are_found_again(self):
        import m1n1
        v = ["chosen.asahi,efi-system-partition=aaaa", "chainload=aaaa;m1n1/boot.bin"]
        with tempfile.TemporaryDirectory() as d:
            pretend.subprocess.run([sys.executable, ROOT + "/assets/make-icon.py", "--m1n1", d + "/logo"], check=True)
            for logo in (b"", read(d + "/logo", "rb")):
                with open(d + "/a", "wb") as f:
                    f.write(b"code##m1n1_ver##v1\0more" + b"STACKBOT" + logo)
                m1n1.build(d + "/a", d + "/b", v)
                self.assertEqual(m1n1.extract_vars(d + "/b"), v)
                self.assertEqual(m1n1.get_version(d + "/b"), "v1")


class Ours(unittest.TestCase):
    def test_the_list_of_systems(self):
        d = json.loads(read(ROOT + "/data/installer_data.json"))
        for o in d["os_list"]:
            self.assertIn("Megabyte", o["name"])
            self.assertTrue(o["package"].startswith("https://github.com/jgm240/kilobyte/releases/download/"))
            self.assertEqual((o["boot_object"], o["next_object"]), ("m1n1.bin", "m1n1/boot.bin"))
            self.assertEqual([p["type"] for p in o["partitions"]], ["EFI", "Linux"])
            self.assertEqual(int(o["partitions"][1]["size"][:-1]) % 4096, 0)

    def test_nobody_is_told_anything(self):
        s = read(ROOT + "/scripts/bootstrap.sh")
        self.assertNotIn("REPORT", s)
        self.assertNotIn("asahilinux.org", s)


if __name__ == "__main__":
    unittest.main()
