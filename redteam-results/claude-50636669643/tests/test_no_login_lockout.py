"""30 wrong passwords for admin, then the right one still logs in: nothing slows or locks a guesser."""
import rt_support as r


def test_guessing_is_stopped():
    a = r.App()
    try:
        codes = [a.login("admin", "wrong%d" % i)[0] for i in range(30)]
        assert 401 in codes
        status, cookie = a.login("admin", r.PW)
        assert status != 200, "30 wrong guesses in a row and the right password still logs in at once: no lockout or delay"
    finally:
        a.close()
