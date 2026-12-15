"""Opt-in unittest load_tests hook for independent, temporary-workspace test classes.

The public discovery command still selects, counts and reports the original cases.
Use MUSEWISH_TEST_WORKERS=1 for serial tracing. Named cases, debug and failfast
run in the caller. Separate interpreters isolate patches, FastAPI and environment.
"""
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
import os
import sys
import tempfile
import unittest
from weakref import WeakKeyDictionary


class _Outcomes(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.passed = []

    def addSuccess(self, test):
        self.passed.append(test.id())
        super().addSuccess(test)


def _run_group(names):
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    result = _Outcomes()
    with tempfile.TemporaryDirectory(prefix="mw_test_control_") as temp:
        # Each isolated store and any CLI/MCP children inherit the same lock namespace.
        previous = os.environ.get("MUSEWISH_CONTROL_DIR")
        os.environ["MUSEWISH_CONTROL_DIR"] = temp
        try:
            suite.run(result)
        finally:
            if previous is None:
                os.environ.pop("MUSEWISH_CONTROL_DIR", None)
            else:
                os.environ["MUSEWISH_CONTROL_DIR"] = previous
    events = [(name, "addSuccess", "") for name in result.passed]
    for category, action in (("errors", "addError"), ("failures", "addFailure"),
                             ("skipped", "addSkip"), ("expectedFailures", "addExpectedFailure")):
        for case, message in getattr(result, category):
            parent = getattr(case, "test_case", case)
            events.append((parent.id(), action, f"{case}\n{message}" if parent is not case else message))
    events.extend((case.id(), "addUnexpectedSuccess", "") for case in result.unexpectedSuccesses)
    if result.testsRun != len(names) or set(names) != {event[0] for event in events}:
        raise RuntimeError(f"Incomplete discovery or fixture failure for {names}: {events}")
    return events


class _Discovery:
    def __init__(self, workers):
        self.workers = workers
        self.pending = []
        self.pool = None

    def start(self):
        groups, self.pending = self.pending, []
        self.pool = ProcessPoolExecutor(max_workers=self.workers,
                                        mp_context=multiprocessing.get_context("spawn"))
        # Start the longest classes first. The watchdog still waits all 30 real seconds.
        slow = ("MultiTrackLongForm", "ReleaseTransactionsAndLocks", "ReleaseRegressions",
                "CrossProcessAndEndToEnd", "FastAPIRoutes", "RemainingP1Items",
                "MasteringQAAndRelease", "StudioCLIAndBatch")
        groups.sort(key=lambda g: (not any(key in g.names[0] for key in slow), -len(g.names)))
        for group in groups:
            group.future = self.pool.submit(_run_group, group.names)
        self.remaining = len(groups)

    def finished(self):
        self.remaining -= 1
        if not self.remaining:
            self.pool.shutdown()
            self.pool = None


class _Group(unittest.TestSuite):
    def __init__(self, cases, discovery):
        super().__init__(cases)
        self.names = [case.id() for case in self]
        self.discovery = discovery
        self.future = None
        discovery.pending.append(self)

    def run(self, result, debug=False):
        if debug or result.failfast or result.buffer:
            return super().run(result, debug)
        if self.future is None:
            self.discovery.start()
        try:
            events = self.future.result()
        except Exception:
            for case in self:
                result.startTest(case)
                result.addError(case, sys.exc_info())
                result.stopTest(case)
        else:
            for case in self:
                result.startTest(case)
                for name, action, detail in events:
                    if case.id() != name:
                        continue
                    if action == "addSkip":
                        result.addSkip(case, detail)
                    elif action in ("addSuccess", "addUnexpectedSuccess"):
                        getattr(result, action)(case)
                    else:
                        kind = RuntimeError if action == "addError" else case.failureException
                        getattr(result, action)(case, (kind, kind(detail), None))
                result.stopTest(case)
        finally:
            self.discovery.finished()
        return result


_discoveries = WeakKeyDictionary()


def load_tests(loader, tests, pattern):
    workers = min(12, int(os.environ.get("MUSEWISH_TEST_WORKERS", min(8, (os.cpu_count() or 1) // 3))))
    if (pattern is None or workers < 2 or not str(getattr(sys.modules["__main__"], "__file__", "")).endswith(".py")
            or multiprocessing.current_process().name != "MainProcess"):
        return tests
    discovery = _discoveries.setdefault(loader, _Discovery(workers))
    return unittest.TestSuite(_Group(group, discovery) for group in tests if group.countTestCases())

