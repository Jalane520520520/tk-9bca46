"""A name that does not exist is answered ~50x faster than a real one (no hash is computed)."""
import time

import rt_support as r


def test_unknown_and_known_names_cost_the_same():
    a = r.App()
    try:
        def cost(name):
            t = time.perf_counter()
            for _ in range(4):
                a.login(name, "x")
            return time.perf_counter() - t
        cost("admin")
        unknown, known = cost("nosuchuser"), cost("admin")
        assert known < unknown * 3, f"unknown {unknown:.3f}s vs real account {known:.3f}s: account names can be listed by timing"
    finally:
        a.close()
