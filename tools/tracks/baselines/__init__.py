"""External solvers behind the output format of `oa-tracks`."""
import json
import os
import sys
import threading


def quiet():
    """The stream for the answer. What a library prints, from C or Python, goes to stderr instead."""
    sys.stdout.flush()
    answer = os.fdopen(os.dup(1), 'w')
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return answer


class Best:
    """The best point so far of a solver that may not stop at its limit. It is printed when the time is over."""

    def __init__(self):
        self.result, self.lock = None, threading.Lock()

    def offer(self, **result):
        self.result = result

    def guard(self, answer, seconds, **base):
        def stop():
            self.emit(answer, base | (self.result or dict(objective=None, solution=None, trace=[]))
                      | dict(stats=dict(status='stopped after the limit')))
        timer = threading.Timer(max(0.0, seconds), stop)
        timer.daemon = True
        timer.start()

    def emit(self, answer, result):
        """Prints once and leaves. SCIP can crash while it frees a solved model, which must not cost it the result."""
        self.lock.acquire()
        print(json.dumps(result), file=answer, flush=True)
        os._exit(0)


BEST = Best()


def watch_scip(model, collect):
    """Hands every new best solution to `BEST`. `collect(solution)` gives the values in input order."""
    from pyscipopt import Eventhdlr, SCIP_EVENTTYPE

    class Watch(Eventhdlr):
        def eventinit(self):
            self.model.catchEvent(SCIP_EVENTTYPE.BESTSOLFOUND, self)

        def eventexit(self):
            self.model.dropEvent(SCIP_EVENTTYPE.BESTSOLFOUND, self)

        def eventexec(self, event):
            s = self.model.getBestSol()
            BEST.offer(objective=self.model.getSolObjVal(s), solution=collect(s), trace=[])

    model.includeEventhdlr(Watch(), 'watch', 'keeps the best solution')
    return model
