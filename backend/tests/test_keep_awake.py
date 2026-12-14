"""Holding the Mac awake, but only while there is something to collect.

The recorder's two streams are not equally recoverable. Minute bars are
re-fetched a week at a time on every pass, so a laptop shut over a long
weekend backfills itself. The chain is the opposite: open interest, the bid
and ask, and the vol solved from the premium are published live with no
history endpoint behind them. A minute slept through is gone.

launchd restarts a recorder that dies; it cannot stop the Mac idling out from
under one that is perfectly healthy. So the assertion is held by the process
that knows whether it is collecting.

Nothing here starts a real caffeinate. The subprocess is stubbed, and what is
asserted is the shape of the command and the lifecycle around it.
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

from agent import awake


class FakeHelper:
    """A stand-in for the caffeinate process, alive until it is told otherwise."""

    def __init__(self, alive=True):
        self.returncode = None if alive else 0
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


class KeepAwakeTestCase(unittest.TestCase):

    def setUp(self):
        self._was = awake._holder
        awake._holder = None
        self.addCleanup(self._restore)

    def _restore(self):
        awake._holder = self._was

    def started(self, helper=None, exists=True):
        """Patch out the one call that would really hold the machine awake.

        CAFFEINATE is swapped for a path that does or does not exist, rather
        than for a mock: the module asks a Path whether it is there, and a
        test that stubbed the asking would not notice it being asked wrongly.
        """
        helper = helper or FakeHelper()
        popen = mock.patch.object(awake.subprocess, "Popen", return_value=helper)
        where = Path(sys.executable) if exists else Path("/usr/bin/no-caffeinate-here")
        here = mock.patch.object(awake, "CAFFEINATE", where)
        return popen, here, helper


class WhetherToHoldAtAll(unittest.TestCase):

    def test_the_machine_is_held_awake_by_default(self):
        with mock.patch.dict("os.environ", {}, clear=False):
            import os
            os.environ.pop("FO_KEEP_AWAKE", None)
            self.assertTrue(awake.wanted())

    def test_setting_the_switch_to_zero_turns_it_off(self):
        """On a desktop that never sleeps the assertion is pointless, not harmful."""
        for off in ("0", "false", "no", "NO", " false "):
            with mock.patch.dict("os.environ", {"FO_KEEP_AWAKE": off}):
                self.assertFalse(awake.wanted(), off)

    def test_anything_else_leaves_it_on(self):
        for on in ("1", "yes", "true", ""):
            with mock.patch.dict("os.environ", {"FO_KEEP_AWAKE": on}):
                self.assertTrue(awake.wanted(), on)


class HoldingAndReleasing(KeepAwakeTestCase):

    def test_holding_asks_caffeinate_to_stop_idle_sleep(self):
        popen, here, helper = self.started()
        with popen as started, here:
            self.assertTrue(awake.hold())
        command = started.call_args[0][0]
        self.assertIn("-i", command)
        self.assertIn("-s", command)

    def test_the_assertion_is_tied_to_this_process_so_it_cannot_outlive_it(self):
        """A recorder killed outright runs no atexit handler.

        Without -w, an orphaned caffeinate would hold the Mac awake
        indefinitely with nothing left to collect.
        """
        import os
        popen, here, helper = self.started()
        with popen as started, here:
            awake.hold()
        command = started.call_args[0][0]
        self.assertEqual(command[command.index("-w") + 1], str(os.getpid()))

    def test_the_display_is_left_alone(self):
        """Nobody needs to watch a recorder."""
        popen, here, helper = self.started()
        with popen as started, here:
            awake.hold()
        self.assertNotIn("-d", started.call_args[0][0])

    def test_holding_twice_does_not_start_a_second_helper(self):
        popen, here, helper = self.started()
        with popen as started, here:
            self.assertTrue(awake.hold())
            self.assertFalse(awake.hold())
        self.assertEqual(started.call_count, 1)

    def test_a_helper_killed_from_outside_is_replaced_rather_than_believed(self):
        """Self-healing: a dead assertion is not an assertion."""
        dead = FakeHelper(alive=False)
        popen, here, _ = self.started(helper=dead)
        with popen as started, here:
            awake.hold()
            self.assertFalse(awake.held())
            self.assertTrue(awake.hold())
        self.assertEqual(started.call_count, 2)

    def test_nothing_is_held_while_the_switch_is_off(self):
        popen, here, helper = self.started()
        with popen as started, here, \
                mock.patch.dict("os.environ", {"FO_KEEP_AWAKE": "0"}):
            self.assertFalse(awake.hold())
        self.assertEqual(started.call_count, 0)

    def test_a_machine_without_caffeinate_says_so_once_and_carries_on(self):
        """Bars will backfill; the chain will not. That is worth saying -- once."""
        awake._complained = False
        popen, here, helper = self.started(exists=False)
        with popen as started, here, mock.patch.object(awake.logging, "info") as said:
            self.assertFalse(awake.hold())
            self.assertFalse(awake.hold())
        self.assertEqual(started.call_count, 0)
        self.assertEqual(said.call_count, 1)

    def test_a_helper_that_will_not_start_is_logged_and_not_fatal(self):
        """Collecting matters more than sleeping does."""
        here = mock.patch.object(awake, "CAFFEINATE", Path(sys.executable))
        with mock.patch.object(awake.subprocess, "Popen", side_effect=OSError("nope")), here:
            self.assertFalse(awake.hold())
        self.assertFalse(awake.held())

    def test_releasing_lets_the_machine_sleep_again(self):
        popen, here, helper = self.started()
        with popen, here:
            awake.hold()
            self.assertTrue(awake.held())
            self.assertTrue(awake.release())
        self.assertTrue(helper.terminated)
        self.assertFalse(awake.held())

    def test_releasing_when_nothing_is_held_is_safe(self):
        self.assertFalse(awake.release())

    def test_a_helper_that_will_not_stop_is_killed(self):
        import subprocess as real
        popen, here, helper = self.started()
        helper.wait = mock.Mock(side_effect=real.TimeoutExpired("caffeinate", 5))
        with popen, here:
            awake.hold()
            awake.release()
        self.assertTrue(helper.killed)


if __name__ == "__main__":
    unittest.main()
