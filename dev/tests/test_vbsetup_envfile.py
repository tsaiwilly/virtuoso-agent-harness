"""Shared .env handling and connection profiles (same text format as the console)."""
import socket
import unittest
from pathlib import Path

import vbsetup_fakes as fakes  # noqa: F401  (puts the installer on sys.path)
from vbsetup_fakes import temp_home

from vbsetup.core.envfile import (
    DEFAULT, add_profile_text, bridge_default_port, discover_profiles, get_ci, is_default, load,
    local_port_free, pick_port_pair, read_env_text, remove_profile_text, save, set_default_text,
    suffix, suggest_name, update_connection_text, update_env_key, validate_name,
)
from vbsetup.core.messages import VbError


class EnvFileTests(unittest.TestCase):
    def test_read_env_text_rules(self):
        text = "# c\n\nNOEQ\n=bad\n A = 1 \nB=x\nb=y\nC==d\n"
        self.assertEqual(read_env_text(text), {"A": "1", "B": "x", "b": "y", "C": "=d"})
        self.assertEqual(read_env_text("K=1\nK=2\n"), {"K": "2"})

    def test_get_ci_and_suffix(self):
        self.assertEqual(get_ci({"Vb_Profile": "v2"}, "VB_PROFILE"), "v2")
        self.assertEqual(get_ci({}, "X", "d"), "d")
        self.assertTrue(is_default(None) and is_default("") and is_default(DEFAULT))
        self.assertFalse(is_default("v2"))
        self.assertEqual(suffix(DEFAULT), "")
        self.assertEqual(suffix("v2"), "_v2")

    def test_update_keeps_other_profiles_comments_and_crlf(self):
        text = "# keep\r\nexport VB_REMOTE_HOST=old.example.com\r\nVB_REMOTE_HOST_v2=eda.example.com\r\n"
        out = update_env_key(text, "VB_REMOTE_HOST", "new.example.com")
        self.assertEqual(out, "# keep\r\nVB_REMOTE_HOST=new.example.com\r\nVB_REMOTE_HOST_v2=eda.example.com\r\n")

    def test_remove_key_and_append_newline_rules(self):
        self.assertEqual(update_env_key("A=1\nB=2\n", "A", None), "B=2\n")
        self.assertEqual(update_env_key("A=1\r\nB=2\r\n", "B", None), "A=1\r\n")
        self.assertEqual(update_env_key("A=1", "A", None), "")
        self.assertEqual(update_env_key("A=1\n", "C", "3"), "A=1\nC=3\n")
        self.assertEqual(update_env_key("A=1", "C", "3"), "A=1\nC=3\n")
        self.assertEqual(update_env_key("A=1\r\n", "C", "3"), "A=1\r\nC=3\r\n")
        self.assertEqual(update_env_key("A=1\r\nB", "C", "3"), "A=1\r\nB\r\nC=3\r\n")
        self.assertEqual(update_env_key("", "C", "3"), "C=3\n")
        self.assertEqual(update_env_key("A=1\nA=2\n", "A", "9"), "A=9\nA=9\n")
        self.assertEqual(update_env_key("A=1\n", "A", "c:\\new\\1"), "A=c:\\new\\1\n")

    def test_discover_profiles_case_insensitive_and_invalid_names_ignored(self):
        env = read_env_text(
            "VB_REMOTE_HOST=h\nVB_REMOTE_HOST_V2=h\nvb_remote_user_v2=u\nVB_LOCAL_PORT_beta=1\n"
            "VB_REMOTE_HOST_default=h\nVB_REMOTE_HOST_a-b=h\nVB_REMOTE_PORT_empty=  \n"
            "VB_REMOTE_HOST_" + "x" * 25 + "=h\nVB_REMOTE_HOST_alpha=h\nVB_REMOTE_HOST_v2=h\n"
        )
        names = discover_profiles(env)
        self.assertEqual(names[0], DEFAULT)
        self.assertEqual([n.lower() for n in names[1:]], ["alpha", "beta", "v2"])

    def test_add_then_remove_profile_round_trip(self):
        base = "# mine\nVB_REMOTE_HOST=eda.example.com\n"
        added = add_profile_text(base, "v2", "eda.example.com", "alice", 65076, 65077)
        self.assertEqual(
            added,
            base + "\n# profile: v2\nVB_REMOTE_HOST_v2=eda.example.com\nVB_REMOTE_USER_v2=alice\n"
            "VB_REMOTE_PORT_v2=65076\nVB_LOCAL_PORT_v2=65077\n",
        )
        self.assertEqual(remove_profile_text(added, "v2"), base)
        with_default = set_default_text(added, "v2")
        self.assertIn("VB_PROFILE=v2", with_default)
        self.assertEqual(remove_profile_text(with_default, "v2"), base)
        quoted = added + 'export VB_PROFILE = "v2" # note\n'
        self.assertEqual(remove_profile_text(quoted, "v2"), base)
        other = added + "VB_PROFILE=v3\n"
        self.assertIn("VB_PROFILE=v3", remove_profile_text(other, "v2"))

    def test_update_connection_text(self):
        text = "VB_REMOTE_HOST=a\nVB_REMOTE_HOST_v2=b\n"
        out = update_connection_text(text, "v2", "eda.example.com", "alice")
        self.assertEqual(out, "VB_REMOTE_HOST=a\nVB_REMOTE_HOST_v2=eda.example.com\nVB_REMOTE_USER_v2=alice\n")
        self.assertEqual(update_connection_text("", DEFAULT, "h", "u"), "VB_REMOTE_HOST=h\nVB_REMOTE_USER=u\n")

    def test_set_default_text(self):
        self.assertEqual(set_default_text("A=1\n", "v2"), "A=1\nVB_PROFILE=v2\n")
        self.assertEqual(set_default_text("VB_PROFILE=v2\nA=1\n", "v3"), "VB_PROFILE=v3\nA=1\n")
        self.assertEqual(set_default_text("VB_PROFILE=v2\nA=1\n", DEFAULT), "A=1\n")

    def test_suggest_name(self):
        self.assertEqual(suggest_name({}), "v2")
        self.assertEqual(suggest_name({"VB_REMOTE_HOST_V2": "h", "VB_LOCAL_PORT_v3": "1"}), "v4")
        env = {"VB_REMOTE_HOST_v%d" % i: "h" for i in range(2, 99)}
        self.assertEqual(suggest_name(env), "v2")

    def test_port_constants(self):
        self.assertEqual(bridge_default_port("alice"), 65350)
        self.assertEqual(bridge_default_port("eda_user"), 65161)
        self.assertEqual(pick_port_pair({}, "alice", "v2", lambda p: True), (65076, 65077))

    def test_pick_port_skips_used_and_busy(self):
        free = lambda p: True  # noqa: E731
        self.assertEqual(pick_port_pair({"VB_REMOTE_PORT_x": "65076"}, "alice", "v2", free), (65078, 65079))
        self.assertEqual(pick_port_pair({"VB_LOCAL_PORT": "65077"}, "alice", "v2", free), (65078, 65079))
        self.assertEqual(pick_port_pair({}, "alice", "v2", lambda p: p != 65077), (65078, 65079))
        self.assertEqual(pick_port_pair({"VB_REMOTE_PORT_x": "junk"}, "alice", "v2", free), (65076, 65077))
        with self.assertRaises(VbError) as ctx:
            pick_port_pair({}, "alice", "v2", lambda p: False)
        self.assertEqual(ctx.exception.msg.code, "profile.no_free_port")

    def test_pick_port_avoids_bridge_defaults(self):
        # Occupy the start pair through the default-port rule: user "bob" whose default lands on 65076.
        env = {"VB_REMOTE_USER": "bob"}
        used = {bridge_default_port("alice"), bridge_default_port("alice") + 1,
                bridge_default_port("bob"), bridge_default_port("bob") + 1}
        got = pick_port_pair(env, "alice", "v2", lambda p: True)
        self.assertFalse(used & set(got))

    def test_bad_profile_names(self):
        for bad in ("default", "DEFAULT", "a-b", "x" * 25, "", "a b", "v2\n", "x" * 24 + "\n"):
            with self.assertRaises(VbError) as ctx:
                validate_name(bad)
            self.assertEqual(ctx.exception.msg.code, "profile.bad_name")
        validate_name("v2")
        validate_name("A_1" + "x" * 21)

    def test_local_port_free(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        try:
            self.assertFalse(local_port_free(port))
        finally:
            s.close()

    def test_save_writes_backup_only_when_changed(self):
        with temp_home() as home:
            path = Path(home) / ".virtuoso-bridge" / ".env"
            self.assertEqual(load(path), ("", {}))
            self.assertIsNone(save(path, "", ""))
            self.assertFalse(path.exists())
            self.assertIsNone(save(path, "", "A=1\n"))
            self.assertEqual(load(path), ("A=1\n", {"A": "1"}))
            self.assertIsNone(save(path, "A=1\n", "A=1\n"))
            backup = save(path, "A=1\n", "A=2\n")
            self.assertIsNotNone(backup)
            self.assertEqual(backup.read_text(encoding="utf-8"), "A=1\n")
            self.assertEqual(path.read_bytes(), b"A=2\n")
            self.assertEqual(len(list(path.parent.glob(".env.bak-*"))), 1)

    def test_load_save_keeps_crlf(self):
        with temp_home() as home:
            path = Path(home) / ".env"
            path.write_bytes(b"# keep\r\nVB_REMOTE_HOST=old\r\nVB_REMOTE_HOST_v2=b\r\n")
            before, env = load(path)
            self.assertIn("\r\n", before)
            save(path, before, update_env_key(before, "VB_REMOTE_HOST", "new"))
            self.assertEqual(path.read_bytes(), b"# keep\r\nVB_REMOTE_HOST=new\r\nVB_REMOTE_HOST_v2=b\r\n")

    def test_load_strips_bom_and_update_does_not_duplicate(self):
        with temp_home() as home:
            path = Path(home) / ".env"
            path.write_bytes(b"\xef\xbb\xbfVB_REMOTE_HOST=old\r\nA=1\r\n")
            before, env = load(path)
            self.assertEqual(env["VB_REMOTE_HOST"], "old")
            self.assertFalse(before.startswith("\ufeff"))
            after = update_env_key(before, "VB_REMOTE_HOST", "new")
            self.assertEqual(after, "VB_REMOTE_HOST=new\r\nA=1\r\n")
            save(path, before, after)
            self.assertEqual(path.read_bytes(), b"VB_REMOTE_HOST=new\r\nA=1\r\n")

    def test_load_non_utf8_raises_a_message(self):
        with temp_home() as home:
            path = Path(home) / ".env"
            path.write_bytes("# café\nVB_REMOTE_HOST=old\n".encode("latin-1"))
            with self.assertRaises(VbError) as ctx:
                load(path)
            self.assertEqual(ctx.exception.msg.code, "env.not_utf8")
            self.assertEqual(ctx.exception.msg.params, {"path": str(path)})

    def test_load_default_path_uses_home(self):
        with temp_home():
            self.assertEqual(load(), ("", {}))


if __name__ == "__main__":
    unittest.main()
