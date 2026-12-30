import unittest

import pytest

from sphinx_needs.utils import clean_log


class CleanLogTestCase(unittest.TestCase):
    def test_external_needs_clean_log(self):
        self.assertEqual(
            clean_log("http://user:password@host.url/"), "http://****:****@host.url/"
        )
        self.assertEqual(
            clean_log(
                "Downloading file from https://daniel:my_password@server.com now"
            ),
            "Downloading file from https://****:****@server.com now",
        )
        self.assertEqual(
            clean_log(
                "json_path and json_url are both configured, but only one is allowed. "
                "json_path: '/v1/needs.json' json_url: 'www.divstack:pswd@gh.com'."
            ),
            "json_path and json_url are both configured, but only one is allowed. "
            "json_path: '/v1/needs.json' json_url: 'www.****:****@gh.com'.",
        )


@pytest.mark.parametrize(
    ("text", "result"),
    [
        # a ":" after the "://" and an "@" after that: hidden up to the last "@", whatever
        # the login is made of (``test_source_address.py`` has the table of the rule)
        (
            "https://user:p%40ss@h.example.org/n.json?x=1#f",
            "https://****:****@h.example.org/n.json?x=1#f",
        ),
        (
            "https://user:pa$$w!rd@h.example.org/n.json",
            "https://****:****@h.example.org/n.json",
        ),
        (
            "https://user:@h.example.org/n.json",
            "https://****:****@h.example.org/n.json",
        ),
        (
            "https://ghp_TOKEN@h.example.org/n.json",
            "https://****:****@h.example.org/n.json",
        ),
        (
            "https://user:p@ss@h.example.org/n.json",
            "https://****:****@h.example.org/n.json",
        ),
        ("HTTPS://user:pw@h.example.org/", "HTTPS://****:****@h.example.org/"),
        ("https://user:pw@[::1]:80/n.json", "https://****:****@[::1]:80/n.json"),
        # ... a password holding a character that ends an authority
        ("https://u:p/a@host/n.json", "https://****:****@host/n.json"),
        (
            "http://user:se#cret@h.example.org/n.json",
            "http://****:****@h.example.org/n.json",
        ),
        (
            "http://user:12?cret@h.example.org/n.json",
            "http://****:****@h.example.org/n.json",
        ),
        (
            "http://user:se\\cr@et@h.example.org/n.json",
            "http://****:****@h.example.org/n.json",
        ),
        # ... which hides too much of this one, on purpose
        (
            "https://h.example.org:8443/pkg@1.2.3/n.json",
            "https://****:****@1.2.3/n.json",
        ),
        # no ":" with an "@" after it, no "@" in the authority: there is no login
        (
            "https://pkgs.example.org/pkg@1.2.3/needs.json",
            "https://pkgs.example.org/pkg@1.2.3/needs.json",
        ),
        (
            "https://h.example.org/n.json?mail=a@b.org",
            "https://h.example.org/n.json?mail=a@b.org",
        ),
        ("http://user:secret", "http://user:secret"),
        # every address of a text, each to the next white space
        (
            "from 'https://a:b@one.example/x' to https://c:p%40d@two.example/y?r=1.",
            "from 'https://****:****@one.example/x' to "
            "https://****:****@two.example/y?r=1.",
        ),
        (
            "http://h.example:80/n.json, mail a@b.org",
            "http://h.example:80/n.json, mail a@b.org",
        ),
        # a login with no scheme beside an address
        (
            "www.u:pw@one.example and https://two.example/pkg@1/n",
            "www.****:****@one.example and https://two.example/pkg@1/n",
        ),
        # an address that holds a masked one is not masked itself
        (
            "https://a:b@one.example/x?r=http://****:****@two.example/y",
            "https://****:****@two.example/y",
        ),
        ("no address: at 10:30, line 4", "no address: at 10:30, line 4"),
        # a login in front of the scheme of an address
        ("from user:pw@s3://h.example/n.json", "from ****:****@s3://h.example/n.json"),
        (
            "from user:pw@http://h.example/n.json",
            "from ****:****@http://h.example/n.json",
        ),
        ("", ""),
    ],
)
def test_a_login_is_masked(text: str, result: str) -> None:
    assert clean_log(text) == result


def test_masking_twice_masks_no_further() -> None:
    once = clean_log("https://u:p@h.example/n.json and www.u:p@gh.example")
    assert clean_log(once) == once


def test_what_follows_a_mask_in_a_text_is_left() -> None:
    """A limit: an address that starts with the mask is taken for a masked one, so what
    stands after it is shown. An address a reader knows is masked whole before it comes
    into a text (``test_a_known_address_is_masked_to_its_end``)."""
    text = "from http://****:****@u:p@h.example/n.json"
    assert clean_log(text) == text


def test_a_local_path_can_look_like_a_login() -> None:
    """Why a ``needimport`` masks an address only, and never a path: a login without a
    scheme is read as ``name:word@host``, and so is a drive, a directory and its "@"."""
    assert clean_log("C:/repo@1/needs.json") == "****:****@1/needs.json"


if __name__ == "__main__":
    unittest.main()
