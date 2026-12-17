"""contract.verdict(): whether a caller still fits a changed function, and what changed that it depends on.

Calls go through `contract.verdict` (the module attribute) so bench/binds_agree.py can wrap it and grade every case
here a second time with the graph."""
import pytest

from premise import contract
from premise.contract import diff, header, of

OLD = "def classify(doc, floor=0.6):\n    if doc.score < floor:\n        raise LowConfidenceError(doc)\n    return doc.label\n"
NEW = "def classify(doc, floor=0.6):\n    if doc.score < floor:\n        return None\n    return doc.label\n"
CATCHES = "def ingest(d):\n    try:\n        label = classify(d)\n    except LowConfidenceError:\n        review(d)\n"
DEREFS = "def ingest(d):\n    label = classify(d)\n    return label.upper()\n"
IGNORES = "def ingest(d):\n    store(classify(d))\n"
LOWER_DEFAULT = OLD.replace("0.6", "0.3")

# Found by a live run: cw() lost `dtype`; a call still binds, but its 4th argument now lands on `group`.
CW_WAS, CW_NOW = "def cw(b, w, s, dtype, group=128):\n    return b\n", "def cw(b, w, s, group=128):\n    return b\n"
CW_CALL = "def f(l):\n    cw('cpu', l, 1, 'bf16')\n"
# In git's merge (vllm #63711): a call written against the new version by the side that changed cw().
CW_MERGED, CW_MINE = "def f(l):\n    cw('cpu', l, 1, 64)\n", "def f(l):\n    cw('cpu', l, 1, 'bf16', 64)\n    log(l)\n"

# NeMo RL #3668 against #3391: setup now passes `tokenizer` to the function a test mocks and asserts on.
SETUP = "def setup(cfg, tok):\n    actor = spinup(env=cfg.env, name=cfg.name)\n    return actor\n"
SETUP_NOW = SETUP.replace("name=cfg.name)", "name=cfg.name, tokenizer=tok)")
MOCKED = ("def test_setup(monkeypatch):\n    gym = MagicMock()\n    monkeypatch.setattr(mod, 'spinup', gym)\n    setup(cfg, tok)\n"
          "    gym.assert_called_once_with(env=cfg.env, name=cfg.name)\n")

# LitServe #730 against #758: prefill unpacks 5 values from its queue; the test still puts 4-tuples in it.
PREFILL = ("async def prefill(self, pending, api, q):\n    request = await asyncio.to_thread(self.get_request, q)\n"
           "    rid, uid, ts, x = request\n    return pending\n")
PREFILL_NOW = PREFILL.replace("ts, x =", "ts, x, _ =")
FILLS = "async def test(t):\n    q = Queue()\n    q.put((0, 'u', 1.0, 'Hello'))\n    await loop.prefill([], api, q)\n"

# Live run (bench/results/live-contract/unpacks): drain() unpacks 3 values and now returns pairs.
DRAIN = ("def drain(q):\n    results = {}\n    while not q.empty():\n        job_id, payload = q.get()\n"
         "        results[job_id] = run(payload)\n    return results\n")
DRAIN_NOW = DRAIN.replace("payload = q.get()\n", "payload, queued_at = q.get()\n        waited = time.time() - queued_at\n") \
    .replace("= run(payload)", "= (run(payload), waited)")
DRAIN_TEST = "def test_two_jobs(self):\n    q = Queue()\n    q.put((1, 'a'))\n    self.assertEqual(drain(q), {1: 'A'})\n"
UNPACKS_3 = "now unpacks what it reads from `q` into 3 values, not 2"
# Second live run (bench/results/live-contract/second-run/unpacks): the test fills the queue through a helper in
# its own file, which puts each of its arguments on the queue it returns.
MAKE_QUEUE = "def make_queue(*items):\n    q = queue.Queue()\n    for item in items:\n        q.put(item)\n    return q\n"
HELPED_TEST = "def test_two(self):\n    q = make_queue((1, 'a'), (2, 'b'))\n    self.assertEqual(drain(q), {1: 'A', 2: 'B'})\n"

# cosmos-rl #707 against #709: shutdown now calls self.release_packers(); the test calls it through the class on a
# SimpleNamespace built by a helper, without one.
SHUTDOWN = "def shutdown(self):\n    self.signal.set()\n    self.unregister()\n"
SHUTDOWN_NOW = SHUTDOWN.replace("    self.signal", "    self.release_packers()\n    self.signal")
WORKER = "@staticmethod\ndef _worker(order):\n    return SimpleNamespace(signal=Event(), unregister=lambda: order.append('u'))\n"
ORDER_TEST = "def test_order(self):\n    order = []\n    worker = self._worker(order)\n    Worker.shutdown(worker)\n    assert order == ['u']\n"

RUN, RUN_NOW = "def run(self, cfg):\n    return cfg.a\n", "def run(self, cfg):\n    return cfg.a + cfg.b\n"

# A dataclass is called through the __init__ its fields make: a ClassVar, a field(init=False) and what follows
# KW_ONLY are left out of the positional parameters.
DC = ("@dataclass\nclass Order:\n    id: int\n    total: float\n    note: str = ''\n    tags: list = field(default_factory=list)\n"
      "    n: ClassVar[int] = 0\n    seen: bool = field(init=False)\n    _: KW_ONLY\n    who: str = 'me'\n")
ORDER_KW, ORDER_POS = "def f():\n    return Order(id=1, total=5)\n", "def f():\n    return Order(1, 5)\n"
INHERITS = DC.replace("class Order:", "class Order(Base):")  # Base's fields come first: cannot tell
POINT = "class Point(NamedTuple):\n    x: int\n    y: int = 0\n"

# def to async def: a call that is not awaited now gets a coroutine.
LOAD = "def load(p):\n    data = read(p)\n    return parse(data)\n"
LOAD_ASYNC = "async def load(p):\n    data = await aread(p)\n    return parse(data)\n"
AWAITS = ["async def f():\n    return await load()\n"]

# How many values it returns, against a caller that unpacks them.
SPLIT = "def split(s):\n    if not s:\n        return None, None\n    return s[0], s[1:]\n"
SPLIT_NOW = SPLIT.replace("None, None", "None, None, 0").replace("s[1:]\n", "s[1:], len(s)\n")


def case(id, old, new, callers, leaf, want, texts=None, first=None, **kw):
    """`texts`: every change named, in order; `first`: only the first one."""
    return pytest.param(old, new, callers, leaf, kw, want, texts, first, id=id)


CASES = [
    case("stops-raising-caller-catches", OLD, NEW, [CATCHES], "classify", "changed"),
    case("stops-raising-caller-derefs", OLD, NEW, [DEREFS], "classify", "changed"),
    case("stops-raising-caller-passes-on", OLD, NEW, [IGNORES], "classify", "changed elsewhere"),
    case("removed", OLD, None, [IGNORES], "classify", "broken"),
    case("formatting-and-comments-silent", OLD, OLD.replace("floor=0.6", "floor = 0.6").replace("doc.label", "doc.label  # tuned"),
         [CATCHES], "classify", None, texts=[]),
    case("body-changed-nothing-nameable", OLD, OLD.replace("doc.label", "doc.label.strip()"), [CATCHES], "classify", "touched"),
    # default changed: only a caller that leaves it out relies on it
    case("default-changed-left-out", OLD, LOWER_DEFAULT, [IGNORES], "classify", "changed"),
    case("default-changed-passed", OLD, LOWER_DEFAULT, ["def f(d):\n    classify(d, 0.5)\n"], "classify", "changed elsewhere"),
    case("new-required-param", OLD, OLD.replace("doc, floor=0.6", "doc, queue, floor=0.6"), [IGNORES], "classify", "broken",
         first="now requires `queue`"),
    case("vllm-65542-removed-param-still-passed", OLD, OLD.replace("doc, floor=0.6", "doc"), ["def f(d):\n    classify(d, floor=0.5)\n"],
         "classify", "broken", first="no longer takes `floor`"),
    case("live-run-4th-arg-shifts", CW_WAS, CW_NOW, [CW_CALL], "cw", "broken", first="no longer takes `dtype`"),
    case("removed-param-by-keyword", CW_WAS, CW_NOW, ["def f(l):\n    cw('cpu', l, 1, dtype='bf16')\n"], "cw", "broken"),
    case("vllm-63711-merged-call", CW_WAS, CW_NOW, [CW_MERGED], "cw", "broken"),
    # that its 4th argument lands elsewhere than in the old version does not count when the changing side wrote it
    case("vllm-63711-written-by-the-changing-side", CW_WAS, CW_NOW, [CW_MERGED], "cw", "touched", written=[CW_MINE]),
    case("vllm-63711-own-call-shifts", CW_WAS, CW_NOW, [CW_MERGED], "cw", "broken", written=[CW_MERGED]),
    case("new-optional-param", OLD, OLD.replace("floor=0.6", "floor=0.6, queue=None"), [IGNORES], "classify", "touched"),
    # found on a real PR: None moved out of a conditional expression; nothing changed
    case("none-moved-out-of-conditional", "def f(p):\n    return p.read() if p.ok else None\n",
         "def f(p):\n    if not p.ok:\n        return None\n    return p.read()\n", [DEREFS], "f", "touched"),
    # found on jentic #1746: a bare `await f()` statement crashed the grading of return changes
    case("jentic-1746-bare-await", OLD, NEW, ["async def ingest(d):\n    await classify(d)\n"], "classify", "changed elsewhere"),
    case("nemo-rl-3668-mock-asserts-old-call", SETUP, SETUP_NOW, [MOCKED], "setup", "changed",
         texts=["now passes `tokenizer` to `spinup`"]),
    case("nemo-rl-3668-patch-context", SETUP, SETUP_NOW,
         ["def t():\n    with patch('pkg.mod.spinup') as m:\n        setup(1, 2)\n    m.assert_called_with(env=1, name=2)\n"], "setup", "changed"),
    case("nemo-rl-3668-asserts-new-call", SETUP, SETUP_NOW, [MOCKED.replace("name=cfg.name)", "name=cfg.name, tokenizer=tok)")],
         "setup", "touched"),
    case("nemo-rl-3668-mock-of-something-else", SETUP, SETUP_NOW, [MOCKED.replace("gym.assert", "other.assert")], "setup", "touched"),
    case("nemo-rl-3668-no-mock", SETUP, SETUP_NOW, ["def f(c):\n    return setup(c, None)\n"], "setup", "touched"),
    case("litserve-730-test-puts-4-tuples", PREFILL, PREFILL_NOW, [FILLS], "prefill", "changed",
         texts=["now unpacks what it reads from `q` into 5 values, not 4"]),
    case("litserve-730-test-puts-5-tuples", PREFILL, PREFILL_NOW, [FILLS.replace("'Hello')", "'Hello', {})")], "prefill", "touched"),
    case("litserve-730-queue-by-keyword", PREFILL, PREFILL_NOW, ["async def f(q):\n    await loop.prefill([], api, q=q)\n"],
         "prefill", "touched"),
    case("litserve-730-tuples-in-other-param", PREFILL, PREFILL_NOW, ["def f(api):\n    loop.prefill([(0, 'u', 1.0, 'x')], api, [])\n"],
         "prefill", "touched"),
    # The notice for the unpacking also names the change in what it returns; that change alone tells no one.
    case("live-unpacks-names-return-change", DRAIN, DRAIN_NOW, [DRAIN_TEST], "drain", "changed", texts=[
        UNPACKS_3, "changed how it builds what it returns: `results[job_id] = (run(payload), waited)` where it had "
                   "`results[job_id] = run(payload)`"]),
    case("live-return-change-alone", DRAIN, DRAIN.replace("= run(payload)", "= (run(payload), 0)"), [DRAIN_TEST], "drain", "touched"),
    case("second-run-helper-fills-queue", DRAIN, DRAIN_NOW, [HELPED_TEST], "drain", "changed", first=UNPACKS_3, helpers=[MAKE_QUEUE]),
    case("second-run-helper-3-tuples", DRAIN, DRAIN_NOW, [HELPED_TEST.replace("'a')", "'a', 0.0)").replace("'b')", "'b', 0.0)")],
         "drain", "touched", helpers=[MAKE_QUEUE]),
    case("second-run-helper-not-in-file", DRAIN, DRAIN_NOW, [HELPED_TEST], "drain", "touched"),
    case("second-run-two-helpers", DRAIN, DRAIN_NOW, [HELPED_TEST], "drain", "touched",
         helpers=[MAKE_QUEUE, MAKE_QUEUE.replace("q.put(item)", "q.put(item[0])")]),
    *(case(f"second-run-helper-{name}", DRAIN, DRAIN_NOW, [HELPED_TEST], "drain", "touched", helpers=[other]) for name, other in (
        ("puts-nothing", "def make_queue(*items):\n    q = queue.Queue()\n    return q\n"),
        ("puts-something-else", MAKE_QUEUE.replace("q.put(item)", "q.put((item, 0))")),
        ("takes-them-off-again", MAKE_QUEUE.replace("q.put(item)", "q.put(item)\n        q.get()")),
        ("returns-another-queue", MAKE_QUEUE.replace("    return q", "    q = queue.Queue()\n    return q")),
        ("own-put-could-store-else", MAKE_QUEUE.replace("queue.Queue()", "JobQueue()")),
        ("decorator-could-return-anything", MAKE_QUEUE.replace("def make", "@fixture\ndef make")))),
    *(case(f"helper-{name}", DRAIN, DRAIN_NOW, [f"def t():\n    assert drain({call}) == {{1: 'A'}}\n"], "drain", "changed",
           helpers=[other]) for name, other, call in (
        ("one-job-on-queue", "def make_queue(job):\n    q = queue.Queue()\n    q.put(job)\n    return q\n", "make_queue((1, 'a'))"),
        ("returns-list", "def make_queue(*jobs):\n    return list(jobs)\n", "make_queue((1, 'a'))"),
        ("returns-starred-list", "def make_queue(*jobs):\n    return [*jobs]\n", "make_queue((1, 'a'))"))),
    case("cosmos-rl-709-helper-without-attr", SHUTDOWN, SHUTDOWN_NOW, [ORDER_TEST], "shutdown", "changed",
         texts=["now reads `self.release_packers`"], helpers=[WORKER]),
    case("cosmos-rl-709-helper-not-read", SHUTDOWN, SHUTDOWN_NOW, [ORDER_TEST], "shutdown", "touched"),
    case("cosmos-rl-709-helper-has-attr", SHUTDOWN, SHUTDOWN_NOW, [ORDER_TEST], "shutdown", "touched",
         helpers=[WORKER.replace("signal=", "release_packers=print, signal=")]),
    case("cosmos-rl-709-test-sets-attr", SHUTDOWN, SHUTDOWN_NOW,
         [ORDER_TEST.replace("    Worker.", "    worker.release_packers = print\n    Worker.")], "shutdown", "touched", helpers=[WORKER]),
    case("cosmos-rl-709-handed-on-could-gain-it", SHUTDOWN, SHUTDOWN_NOW,
         [ORDER_TEST.replace("    Worker.", "    configure(worker)\n    Worker.")], "shutdown", "touched", helpers=[WORKER]),
    case("cosmos-rl-709-magicmock", SHUTDOWN, SHUTDOWN_NOW, [ORDER_TEST.replace("self._worker(order)", "MagicMock()")], "shutdown",
         "touched", helpers=[WORKER]),
    case("cosmos-rl-709-inline-namespace", SHUTDOWN, SHUTDOWN_NOW,
         [ORDER_TEST.replace("self._worker(order)", "SimpleNamespace(signal=Event(), unregister=print)")], "shutdown", "changed"),
    case("cosmos-rl-709-real-object", SHUTDOWN, SHUTDOWN_NOW, ["def f(w):\n    w.shutdown()\n"], "shutdown", "touched"),
    case("cosmos-rl-709-hasattr-guard", SHUTDOWN,
         SHUTDOWN.replace("    self.signal", "    if hasattr(self, 'release_packers'):\n        self.release_packers()\n    self.signal"),
         [ORDER_TEST], "shutdown", "touched", helpers=[WORKER]),
    case("cosmos-rl-709-try-except", SHUTDOWN,
         SHUTDOWN.replace("    self.signal", "    try:\n        self.release_packers()\n    except Exception:\n        pass\n    self.signal"),
         [ORDER_TEST], "shutdown", "touched", helpers=[WORKER]),
    # any parameter, not only self; a method called through the class moves the others one place
    case("param-read-through-class", RUN, RUN_NOW, ["def t():\n    Job.run(job, SimpleNamespace(a=1))\n"], "run", "changed"),
    case("param-read-on-instance", RUN, RUN_NOW, ["def t(job):\n    job.run(SimpleNamespace(a=1))\n"], "run", "changed"),
    case("param-has-attr", RUN, RUN_NOW, ["def t(job):\n    job.run(cfg=SimpleNamespace(a=1, b=2))\n"], "run", "touched"),
    case("class-without-init", "class A:\n    pass\n", "class A:\n    x = 1\n", [], "A", "unknown"),
    case("dataclass-field-removed", DC, DC.replace("    total: float\n", ""), [ORDER_KW], "Order", "broken",
         texts=["no longer takes `total`"]),
    case("dataclass-field-added", DC, DC.replace("    note:", "    currency: str\n    note:"), [ORDER_POS], "Order", "broken",
         texts=["now requires `currency`"]),
    case("dataclass-kw-only", DC, DC.replace("@dataclass", "@dataclasses.dataclass(kw_only=True)"), [ORDER_POS], "Order", "broken"),
    case("dataclass-field-with-default", DC, DC.replace("    who", "    currency: str = field(default='EUR')\n    who"), [ORDER_POS],
         "Order", "touched"),
    case("dataclass-classvar-and-init-false", DC,
         DC.replace("    n: ClassVar", "    m: ClassVar[int]\n    late: int = field(init=False)\n    n: ClassVar"), [ORDER_POS], "Order", "touched"),
    case("dataclass-field-now-keyword-only", DC,  # still fits
         DC.replace("    who", "    total: float\n    who").replace("    total: float\n    note", "    note"), [ORDER_KW], "Order", "touched"),
    case("dataclass-inherits-fields", INHERITS, INHERITS.replace("    total: float\n", ""), [ORDER_KW], "Order", "unknown"),
    case("namedtuple-field-removed", POINT, POINT.replace("    y: int = 0\n", ""), ["def f():\n    return Point(1, y=2)\n"], "Point", "broken"),
    case("now-async-not-awaited", LOAD, LOAD_ASYNC, ["def f(p):\n    load(p)\n"], "load", "changed",
         texts=["is now `async def`: a call must be awaited"]),
    case("now-async-attrs-read", LOAD, LOAD_ASYNC, ["def f(p):\n    cfg = load(p)\n    return cfg.x + cfg.y\n"], "load", "changed"),
    case("now-async-subscripted", LOAD, LOAD_ASYNC, ["def f(p):\n    for k in load(p)['keys']:\n        print(k)\n"], "load", "changed"),
    *(case(f"now-async-{name}", LOAD, LOAD_ASYNC, [fine], "load", "changed elsewhere") for name, fine in (
        ("awaited", "async def f(p):\n    return (await load(p))['x']\n"),
        ("asyncio-run", "def f(p):\n    return asyncio.run(load(p))\n"),
        ("create-task", "async def f(p):\n    t = asyncio.create_task(load(p))\n    return await t\n"),
        ("handed-back-too", "def f(p):\n    x = load(p)\n    print(x.y)\n    return x\n"),  # cannot tell
        ("method-called", "def f(p):\n    c = load(p)\n    c.close()\n"))),
    case("no-longer-async-awaited", LOAD_ASYNC, LOAD, ["async def f(p):\n    return await load(p)\n"], "load", "changed",
         texts=["is no longer `async def`: a call must not be awaited"]),
    case("no-longer-async-not-awaited", LOAD_ASYNC, LOAD, ["def f(p):\n    return load(p)\n"], "load", "changed elsewhere"),
    case("no-longer-async-returns-awaitable", "async def load():\n    return await self._aload()\n",
         "def load():\n    return self._aload()\n", AWAITS, "load", "touched"),
    case("no-longer-async-decorated", "async def load():\n    return 1\n", "@cache\ndef load():\n    return 1\n", AWAITS, "load", "touched"),
    case("no-longer-async-annotated-awaitable", "async def load():\n    return 1\n", "def load() -> Awaitable[int]:\n    return 1\n",
         AWAITS, "load", "touched"),
    case("generator-to-async-generator", "def load():\n    yield 1\n", "async def load():\n    yield 1\n", ["def f():\n    load()\n"],
         "load", "touched"),
    case("returns-more-values-unpacked", SPLIT, SPLIT_NOW, ["def f(s):\n    head, rest = split(s)\n"], "split", "changed",
         first="now returns 3 values, not 2"),
    case("returns-more-values-awaited", SPLIT, SPLIT_NOW, ["async def f(s):\n    head, rest = await split(s)\n"], "split", "changed"),
    *(case(f"returns-more-values-{name}", SPLIT, SPLIT_NOW, [fine], "split", "changed elsewhere") for name, fine in (
        ("starred", "def f(s):\n    head, *rest = split(s)\n"),
        ("indexed", "def f(s):\n    r = split(s)\n    return r[0]\n"),
        ("three-names", "def f(s):\n    a, b, n = split(s)\n"))),
]


@pytest.mark.parametrize("old, new, callers, leaf, kw, want, texts, first", CASES)
def test_verdict(old, new, callers, leaf, kw, want, texts, first):
    v, ch = contract.verdict(old, new, callers, leaf, **kw)
    assert v == want, ch
    if texts is not None:
        assert [c["text"] for c in ch] == texts, ch
    if first is not None:
        assert ch[0]["text"] == first, ch


def test_diff_names_return_and_raise():
    assert [c["text"] for c in diff(of(OLD), of(NEW))] == ["can now return None", "no longer raises LowConfidenceError"]


def test_param_renamed_in_place_is_not_broken():
    assert contract.verdict(CW_WAS, CW_WAS.replace("dtype", "kind"), [CW_CALL], "cw")[0] != "broken"


def test_module_function_whose_first_param_is_cls():
    """A module-level function whose first parameter is named `cls`, called through its module."""
    o, n, g = "def f(cls, x):\n    return x\n", "def f(cls):\n    return 1\n", ["def g():\n    return m.f(C, 1)\n"]
    assert contract.verdict(o, n, g, "f", plain=True)[0] == "broken"
    assert contract.verdict(o, n, g, "f")[0] != "broken"


def test_dataclass_init_params():
    c = of(DC)
    assert (c["params"], c["kwonly"], c["defaults"]) == (["id", "total", "note", "tags"], ["who"],
                                                         {"note": "''", "tags": "list()", "who": "'me'"})
    assert of(DC.replace("@dataclass", "@dataclass(init=False)")) is None
    assert of("@dataclass\nclass A:\n    x: int = 0\n    y: int\n") is None


def test_arity_only_when_every_return_is_a_tuple():
    assert "arity" not in [c["part"] for c in diff(of(SPLIT), of(SPLIT_NOW.replace("return None, None, 0", "return None")))]
    assert of("def f(x):\n    return (*x, 1)\n")["arity"] is None
    assert of("def f(x):\n    yield 1\n    return 1, 2\n")["arity"] is None


def test_header():
    assert header("@cache\nasync def f(\n    a,  # first\n    b=(1, 2),\n) -> int:\n    return a\n") == "async def f(a, b=(1, 2)) -> int:"
