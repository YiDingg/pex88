#!/usr/bin/env python3
"""Loopback peer-uid auth: parsing /proc/net/tcp{,6} and the owner check."""

import tempfile
import unittest
from pathlib import Path

from pex88 import peerauth

HEADER = ("  sl  local_address rem_address   st tx_queue rx_queue tr tm->when "
          "retrnsmt   uid  timeout inode\n")


def table(*rows):
    """Write a fabricated /proc/net/tcp table and return its path."""
    handle = tempfile.NamedTemporaryFile("w", suffix=".tcp", delete=False)
    handle.write(HEADER)
    for row in rows:
        handle.write(row + "\n")
    handle.close()
    return handle.name


def row(local_port, remote_port, state="01", uid=1016):
    return ("   0: 0100007F:%04X 0100007F:%04X %s 00000000:00000000 00:00000000 "
            "00000000 %5d        0 %d 1 0000000000000000 100 0 0 10 0"
            % (local_port, remote_port, state, uid, uid))


class PeerUid(unittest.TestCase):
    def setUp(self):
        self.paths = []

    def tearDown(self):
        for path in self.paths:
            Path(path).unlink(missing_ok=True)

    def table(self, *rows):
        path = table(*rows)
        self.paths.append(path)
        return (path,)

    def test_reads_uid_of_the_client_side_socket(self):
        tables = self.table(row(40000, 8815, uid=1015))
        self.assertEqual(peerauth.peer_uid(40000, 8815, tables=tables), 1015)

    def test_ignores_the_server_side_socket(self):
        # Server side: local 8815, remote 40000 -- owned by the server, not the caller.
        tables = self.table(row(8815, 40000, uid=1015))
        self.assertIsNone(peerauth.peer_uid(40000, 8815, tables=tables))

    def test_ignores_listen_and_time_wait(self):
        tables = self.table(row(40000, 8815, state="0A", uid=1015),
                            row(40001, 8815, state="06", uid=1015))
        self.assertIsNone(peerauth.peer_uid(40000, 8815, tables=tables))

    def test_missing_table_is_not_the_owner(self):
        self.assertIsNone(peerauth.peer_uid(40000, 8815, tables=("/nonexistent/tcp",)))
        self.assertFalse(peerauth.same_user(40000, 8815, uid=1015,
                                            tables=("/nonexistent/tcp",)))

    def test_ipv6_table(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".tcp6", delete=False)
        handle.write(HEADER)
        handle.write("   0: 00000000000000000000000001000000:%04X 0000000000000000"
                     "0000000001000000:%04X 01 00000000:00000000 00:00000000 "
                     "00000000  1015        0 1\n" % (40000, 8815))
        handle.close()
        self.paths.append(handle.name)
        self.assertEqual(peerauth.peer_uid(40000, 8815, tables=(handle.name,)), 1015)

    def test_same_user_compares_uids(self):
        tables = self.table(row(40000, 8815, uid=1015))
        self.assertTrue(peerauth.same_user(40000, 8815, uid=1015, tables=tables))
        self.assertFalse(peerauth.same_user(40000, 8815, uid=1016, tables=tables))

    def test_zeroed_uid_never_matches_a_real_account(self):
        # Kernels that hide other users' sockets report uid 0.
        tables = self.table(row(40000, 8815, uid=0))
        self.assertFalse(peerauth.same_user(40000, 8815, uid=1015, tables=tables))


if __name__ == "__main__":
    unittest.main()
