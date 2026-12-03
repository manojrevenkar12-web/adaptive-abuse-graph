import numpy as np

from aag.detect.context import SignupContext
from aag.graph.components import components
from aag.privacy.minimise import Privacy
from aag.world.table import Table


def test_device_hash_links_within_a_salt_period_only() -> None:
    p = Privacy(7, None)
    dev, day = np.array([42, 42, 42]), np.array([0, 6, 7])
    h = p.device_hash(dev, day, seed=1)
    assert h[0] == h[1] and h[1] != h[2]


def test_laplace_noise_scale() -> None:
    g = np.random.default_rng(0)
    assert np.array_equal(Privacy(7, None).noisy(np.array([3.0, 4.0]), g), [3.0, 4.0])
    x = Privacy(7, 0.5).noisy(np.zeros(20000), g)
    assert abs(x.std() - np.sqrt(2) / 0.5) < 0.1


def test_components_link_devices_and_quiet_prefixes_but_not_busy_ones() -> None:
    dh = np.array([1, 1, 2, 3, 4, 5])
    prefix = np.array([10, 11, 20, 20, 99, 99])
    t = np.array([0.0, 5.0, 1.0, 1.1, 1.0, 1.1])
    quiet = np.array([True, True, True, True, False, False])
    c = components(dh, prefix, t, quiet)
    assert c[0] == c[1]  # same device
    assert c[2] == c[3]  # same quiet prefix, same 15 minutes
    assert c[4] != c[5]  # a busy prefix links nobody


def _hist(n: int) -> Table:
    return Table(t=np.arange(n, dtype=float) * 0.1, prefix=np.full(n, 7), dhash=np.arange(n), label=np.full(n, -1, np.int8), net=np.zeros(n, int))


def test_counts_see_only_the_past() -> None:
    ctx = SignupContext(_hist(10), 1.0, Privacy(7, None), np.random.default_rng(0))
    q = Table(t=np.array([0.95, 1.05]), prefix=np.array([7, 7]), dhash=np.array([100, 100]), net=np.zeros(2, int),
              entropy=np.full(2, 0.3), fill_s=np.full(2, 40.0), fp_consistency=np.full(2, 0.8))  # fmt: skip
    X = ctx.featurize(q, graph=True)
    c1h = np.rint(np.expm1(X[:, 10]))
    assert c1h[0] == 10 and c1h[1] == 10  # 10 past events in the last hour; the second also sees the first query
    assert np.rint(np.expm1(X[:, 13])).tolist() == [0.0, 1.0]  # the device: unseen, then seen once
