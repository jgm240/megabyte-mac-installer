import hashlib, json, os, sys, tempfile, unittest, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pretend
import osinstall, urlcache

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

    def test_nothing_there(self):
        s = pretend.Server(self.tmp.name, good_for=0)
        s.good_for = 5
        with self.assertRaises(Exception):
            urlcache.URLCache("http://127.0.0.1:%d/files/none" % s.server_port)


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
