"""The ``remote_url`` an analysis derives from the git remote's URL (#2653).

A link is derived only for a host that is certain -- github.com, gitlab.com and a
self-hosted GitLab, each with its OWN host -- and for any other host the record's
``remote_url`` is ``None`` and the analysis warns ONCE (``codelinks.git_host``), never
once per marker. The Sphinx build derives nothing (its links come from
``remote_url_pattern``), and with a pattern given the analysis fills that instead.
"""

import logging
import random
import re
from pathlib import Path
from typing import Any

import pytest

from sphinx_codelinks.analyse import utils
from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.config import SourceAnalyseConfig

REV = "abc123"

#: two one-line needs, on lines 7 and 9 of ``src/a.c``
SOURCE = "\n" * 6 + "// @First, IMPL_1, impl\nvoid first() {}\n"
SOURCE += "// @Second, IMPL_2, impl\nvoid second() {}\n"

GITHUB = "https://github.com/o/r/blob/abc123/src/a.c#L{line}"
GITLAB = "https://gitlab.com/g/r/-/blob/abc123/src/a.c#L{line}"
SELF_HOSTED = "https://gitlab.example.com/g/r/-/blob/abc123/src/a.c#L{line}"


def _analyse(
    tmp_path: Path, remote: str | None, *, rev: str | None = REV, **kwargs: Any
) -> SourceAnalyse:
    source = tmp_path / "src" / "a.c"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(SOURCE, encoding="utf-8")
    config = SourceAnalyseConfig(
        src_files=[source], src_dir=tmp_path, get_oneline_needs=True
    )
    analyse = SourceAnalyse(config, **kwargs)
    # a tmp_path is not a repository: give the analysis a remote and a commit, and the
    # root the record paths are relative to
    analyse.git_remote_url = remote
    analyse.git_commit_rev = rev
    analyse.project_path = tmp_path
    return analyse


def _git_host_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING
        and "set the project's remote_url_pattern" in record.getMessage()
    ]


@pytest.mark.parametrize(
    ("remote", "link", "host"),
    [
        # the issue's table, row by row: github.com and gitlab.com unchanged (pinned)
        pytest.param("https://github.com/o/r.git", GITHUB, None, id="github-https"),
        pytest.param("git@github.com:o/r.git", GITHUB, None, id="github-ssh"),
        pytest.param("https://gitlab.com/g/r.git", GITLAB, None, id="gitlab-https"),
        # a self-hosted GitLab links to its OWN host, never gitlab.com
        pytest.param(
            "https://gitlab.example.com/g/r.git", SELF_HOSTED, None, id="self-hosted"
        ),
        # Azure DevOps: giturlparse calls it gitlab; no link, one warning
        pytest.param(
            "https://dev.azure.com/org/Project%20Name/_git/repo",
            None,
            "dev.azure.com",
            id="azure-devops",
        ),
        pytest.param(
            "https://example.local/Org/Department%20Name/_git/repo",
            None,
            "example.local",
            id="azure-devops-server",
        ),
        # Bitbucket: no link (not the remote URL presented as one), one warning
        pytest.param(
            "https://bitbucket.org/o/r.git", None, "bitbucket.org", id="bitbucket-https"
        ),
        pytest.param(
            "git@bitbucket.org:o/r.git", None, "bitbucket.org", id="bitbucket-ssh"
        ),
        # beyond the issue's table
        pytest.param("git@gitlab.com:g/r.git", GITLAB, None, id="gitlab-ssh"),
        pytest.param(
            "git@gitlab.example.com:g/r.git", SELF_HOSTED, None, id="self-hosted-ssh"
        ),
        pytest.param(
            "ssh://git@gitlab.example.com:2222/g/r.git",
            SELF_HOSTED,  # the ssh port is not the web server's
            None,
            id="self-hosted-ssh-port",
        ),
        pytest.param(
            "https://gitlab.example.com:8443/g/r.git",
            "https://gitlab.example.com:8443/g/r/-/blob/abc123/src/a.c#L{line}",
            None,
            id="self-hosted-https-port",
        ),
        pytest.param(
            "https://gitlab.com/g/sub/r.git",
            "https://gitlab.com/g/sub/r/-/blob/abc123/src/a.c#L{line}",
            None,
            id="gitlab-subgroup",
        ),
        pytest.param(
            "git@ssh.dev.azure.com:v3/org/Project/repo",
            None,
            "ssh.dev.azure.com",
            id="azure-devops-ssh",
        ),
        pytest.param(
            "https://org.visualstudio.com/Project/_git/repo",
            None,
            "org.visualstudio.com",
            id="azure-devops-visualstudio",
        ),
        # a host giturlparse also calls gitlab, but nothing says it is one
        pytest.param(
            "https://git.example.com/o/r.git", None, "git.example.com", id="unknown"
        ),
        # a group or repository named `_git` on github.com / gitlab.com is not Azure
        # DevOps: linked byte for byte as before
        pytest.param(
            "https://gitlab.com/_git/r.git",
            "https://gitlab.com/_git/r/-/blob/abc123/src/a.c#L{line}",
            None,
            id="gitlab-group-named-_git",
        ),
        pytest.param(
            "https://github.com/o/_git/",
            "https://github.com/o/_git/blob/abc123/src/a.c#L{line}",
            None,
            id="github-repo-named-_git",
        ),
        # ... while on any other host a `/_git/` path is Azure DevOps Server's
        pytest.param(
            "https://gitlab.example.com/org/proj/_git/repo",
            None,
            "gitlab.example.com",
            id="azure-devops-path-on-a-gitlab-host",
        ),
        # the default https port is left out, as before
        pytest.param("https://gitlab.com:443/g/r.git", GITLAB, None, id="gitlab-443"),
        pytest.param("https://github.com:443/o/r.git", GITHUB, None, id="github-443"),
        pytest.param(
            "https://GitHub.com:443/o/r.git", GITHUB, None, id="github-443-mixed-case"
        ),
        # github.com is decided on the host: any letter case, with user information
        pytest.param("https://GitHub.com/o/r", GITHUB, None, id="github-upper-case"),
        pytest.param(
            "https://user@github.com/o/r.git", GITHUB, None, id="github-userinfo"
        ),
        pytest.param(
            "https://www.github.com/o/r.git", None, "www.github.com", id="www-github"
        ),
        # git's spellings of ssh, linked as master linked them
        pytest.param(
            "git+ssh://git@gitlab.com/g/r.git", GITLAB, None, id="git+ssh-gitlab"
        ),
        pytest.param(
            "ssh+git://git@gitlab.com/g/r.git", GITLAB, None, id="ssh+git-gitlab"
        ),
        pytest.param(
            "git+ssh://git@github.com/o/r.git", GITHUB, None, id="git+ssh-github"
        ),
        pytest.param(
            "GIT+SSH://git@GitLab.com/g/r.git", GITLAB, None, id="git+ssh-capitals"
        ),
        # an empty port is the default one (RFC 3986): the host's own link
        pytest.param(
            "https://gitlab.example.com:/g/r.git", SELF_HOSTED, None, id="empty-port"
        ),
        # a numeric owner on github.com is read right by giturlparse: kept
        pytest.param(
            "git@github.com:123/r.git",
            "https://github.com/123/r/blob/abc123/src/a.c#L{line}",
            None,
            id="github-scp-numeric-owner",
        ),
    ],
)
def test_remote_url_per_git_host(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    remote: str,
    link: str | None,
    host: str | None,
) -> None:
    """Each remote's records link to its own host, or carry no link and the analysis
    warns once, naming the host and the cure -- for two markers, not two warnings."""
    analyse = _analyse(tmp_path, remote)
    analyse.run()

    urls = [need.remote_url for need in analyse.oneline_needs]
    assert urls == (
        [None, None] if link is None else [link.format(line=n) for n in (7, 9)]
    )
    warnings = _git_host_warnings(caplog)
    if host is None:
        assert warnings == []
    else:
        assert len(warnings) == 1
        assert f"Unsupported Git host: {host};" in warnings[0]
        assert "remote_url_pattern" in warnings[0]


def test_an_unsupported_host_warns_once_per_analysis(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Every kind of record in two files -- one-line needs, ``@need-ids`` references
    and a multi-line need -- and still exactly one warning."""
    source = tmp_path / "src" / "b.c"
    source.parent.mkdir(parents=True)
    source.write_text(
        "// @need-ids: REQ_1\nvoid a() {}\n"
        "// @need impl: Block need\n// :id: IMPL_BLOCK\n// @endneed\nvoid b() {}\n",
        encoding="utf-8",
    )
    analyse = _analyse(tmp_path, "https://bitbucket.org/o/r.git")
    analyse.analyse_config.src_files.append(source)
    analyse.analyse_config.get_multiline_needs = True
    analyse.run()

    kinds = {type(record).__name__ for record in analyse.all_marked_content}
    assert kinds == {"OneLineNeed", "NeedIdRefs", "MultilineNeed"}
    assert len(analyse.all_marked_content) == 4
    assert [record.remote_url for record in analyse.all_marked_content] == [None] * 4
    assert len(_git_host_warnings(caplog)) == 1


@pytest.mark.parametrize(
    "remote", ["https://bitbucket.org/o/r.git", "https://github.com/o/r.git"]
)
def test_no_derivation_when_it_is_off(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, remote: str
) -> None:
    """``derive_remote_url=False`` (the Sphinx build's): no link and no warning, for a
    supported host and an unsupported one alike."""
    analyse = _analyse(tmp_path, remote, derive_remote_url=False)
    analyse.run()

    assert [need.remote_url for need in analyse.oneline_needs] == [None, None]
    assert _git_host_warnings(caplog) == []


def test_a_pattern_wins_over_the_remote(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """With a ``remote_url_pattern`` the records' ``remote_url`` is the pattern filled
    in -- the remote's host is not looked at, so an unsupported one does not warn."""
    pattern = "https://bitbucket.org/o/r/src/{commit}/{path}#lines-{line}"
    analyse = _analyse(
        tmp_path, "https://bitbucket.org/o/r.git", remote_url_pattern=pattern
    )
    analyse.git_root = tmp_path
    analyse.run()

    assert [need.remote_url for need in analyse.oneline_needs] == [
        f"https://bitbucket.org/o/r/src/abc123/src/a.c#lines-{n}" for n in (7, 9)
    ]
    assert _git_host_warnings(caplog) == []


@pytest.mark.parametrize(("git_root", "rev"), [(False, REV), (True, None)])
def test_a_pattern_forms_no_url_without_a_root_or_a_commit(
    tmp_path: Path, git_root: bool, rev: str | None
) -> None:
    """As in the Sphinx build: the pattern needs a git root and a commit (#2045)."""
    analyse = _analyse(
        tmp_path,
        "https://github.com/o/r.git",
        rev=rev,
        remote_url_pattern="https://example.com/{commit}/{path}#L{line}",
    )
    analyse.git_root = tmp_path if git_root else None
    analyse.run()

    assert [need.remote_url for need in analyse.oneline_needs] == [None, None]


FORM = "The remote URL's form is not one a link is derived from (host {host});"


@pytest.mark.parametrize(
    ("remote", "message"),
    [
        # scp form with a numeric first path segment: giturlparse reads it as a port
        # and the path comes out wrong (`/3/r`, `/5/r`, the group `42` lost)
        pytest.param(
            "git@gitlab.example.com:123/r.git",
            FORM.format(host="gitlab.example.com"),
            id="scp-numeric-self-hosted",
        ),
        pytest.param(
            "git@gitlab.com:12345/r.git",
            FORM.format(host="gitlab.com"),
            id="scp-numeric-gitlab",
        ),
        pytest.param(
            "git@gitlab.com:42/sub/r.git",
            FORM.format(host="gitlab.com"),
            id="scp-numeric-group",
        ),
        # plain http: giturlparse does not split it into owner and repository
        pytest.param(
            "http://gitlab.example.com/g/r.git",
            FORM.format(host="gitlab.example.com"),
            id="http",
        ),
        # a port giturlparse leaves in the host, or refuses the URL for
        # http, also with user information (which giturlparse reads as ssh), and in
        # capitals; any other scheme
        pytest.param(
            "http://u:TOKEN@gitlab.example.com:8080/g/r.git",
            FORM.format(host="gitlab.example.com"),
            id="http-userinfo-port",
        ),
        pytest.param(
            "http://user@github.com/o/r.git",
            FORM.format(host="github.com"),
            id="http-userinfo-github",
        ),
        pytest.param(
            "HTTP://gitlab.com/g/r.git", FORM.format(host="gitlab.com"), id="http-caps"
        ),
        pytest.param(
            "ftp://u:p@gitlab.com/g/r.git", FORM.format(host="gitlab.com"), id="ftp"
        ),
        # a github.com remote naming a port other than https's 443, in any spelling
        pytest.param(
            "https://github.com:8443/o/r",
            FORM.format(host="github.com"),
            id="github-https-port",
        ),
        pytest.param(
            "https://GitHub.com:8443/o/r",
            FORM.format(host="github.com"),
            id="github-https-port-mixed-case",
        ),
        pytest.param(
            "ssh://git@github.com:22/o/r.git",
            FORM.format(host="github.com"),
            id="github-ssh-port",
        ),
        # a port that is not a number, or out of range: never a link with a bogus port
        pytest.param(
            "https://gitlab.example.com:443443/g/r.git",
            FORM.format(host="gitlab.example.com"),
            id="port-out-of-range",
        ),
        pytest.param(
            "https://gitlab.example.com:abc/g/r.git",
            FORM.format(host="gitlab.example.com"),
            id="port-not-a-number",
        ),
        pytest.param(
            "https://gitlab.example.com:-1/g/r.git",
            FORM.format(host="gitlab.example.com"),
            id="port-negative",
        ),
        # a host the URL text cannot be read for: no host named, no exception
        pytest.param(
            "https://[gitlab.example.com]/g/r.git",
            "The remote URL's form is not one a link is derived from;",
            id="bracketed-name",
        ),
        pytest.param(
            "https://[::1/g/r.git",
            "The remote URL's form is not one a link is derived from;",
            id="unclosed-bracket",
        ),
        # an scp remote without a user: master wrote the remote URL itself, no link
        pytest.param(
            "gitlab.com:g/r.git", FORM.format(host="gitlab.com"), id="scp-no-user"
        ),
        # a local repository as the remote
        pytest.param("/srv/repo.git", "The remote URL names no host;", id="local-path"),
    ],
)
def test_no_link_for_a_remote_url_of_another_form(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, remote: str, message: str
) -> None:
    """A remote URL giturlparse does not read reliably gets no link (a missing link
    beats a wrong one), and one warning that names the host without calling a
    supported host unsupported."""
    analyse = _analyse(tmp_path, remote)
    analyse.run()

    assert [need.remote_url for need in analyse.oneline_needs] == [None, None]
    warnings = _git_host_warnings(caplog)
    assert len(warnings) == 1
    assert warnings[0].startswith(message)
    assert "Unsupported" not in warnings[0]
    assert "TOKEN" not in warnings[0]


@pytest.mark.parametrize(
    "remote",
    ["https://oauth2:TOKEN@gitlab.example.com/g/r.git", "https://github.com/o/r.git"],
)
def test_no_url_without_a_commit(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, remote: str
) -> None:
    """Without a commit there is no link, and the remote URL -- which can carry a
    credential -- is never written in its place."""
    analyse = _analyse(tmp_path, remote, rev=None)
    analyse.run()

    assert [need.remote_url for need in analyse.oneline_needs] == [None, None]
    assert _git_host_warnings(caplog) == []


def _spellings(url: str) -> list[str]:
    """``url`` with its scheme and host upper-cased and capitalised: the same remote."""
    scheme, sep, rest = url.partition("://")
    if not sep:  # scp: user@host:path
        head, colon, path = url.partition(":")
        user, at, host = head.rpartition("@")
        return [f"{user}{at}{h}{colon}{path}" for h in (host.upper(), host.title())]
    netloc, slash, path = rest.partition("/")
    user, at, host = netloc.rpartition("@")
    return [
        f"{sc}://{user}{at}{h}{slash}{path}"
        for sc, h in ((scheme.upper(), host.upper()), (scheme.title(), host.title()))
    ]


@pytest.mark.parametrize(
    "remote",
    [
        "https://github.com/o/r.git",
        "git@github.com:o/r.git",
        "ssh://git@github.com/o/r.git",
        "git://github.com/o/r.git",
        "https://github.com:443/o/r.git",
        "https://github.com:8443/o/r",
        "ssh://git@github.com:22/o/r.git",
        "http://user@github.com/o/r.git",
        "https://gitlab.com/g/r.git",
        "git@gitlab.com:g/r.git",
        "ssh://git@gitlab.com:22/g/r.git",
        "https://gitlab.com:443/g/r.git",
        "http://gitlab.com/g/r.git",
        "https://gitlab.example.com/g/r.git",
        "https://gitlab.example.com:8443/g/r.git",
        "ssh://git@gitlab.example.com:2222/g/r.git",
        "git@gitlab.example.com:g/r.git",
        "git@gitlab.example.com:123/r.git",
        "http://u:p@gitlab.example.com:8080/g/r.git",
    ],
)
def test_spelling_does_not_change_the_answer(tmp_path: Path, remote: str) -> None:
    """The letter case of a remote URL's scheme and host decides nothing: every
    spelling gets the same link, or the same refusal naming the same host."""
    expected = (
        utils.git_host(remote),
        utils.form_https_url(remote, REV, tmp_path, tmp_path / "src" / "a.c", 7),
    )
    for spelling in _spellings(remote):
        assert (
            utils.git_host(spelling),
            utils.form_https_url(spelling, REV, tmp_path, tmp_path / "src" / "a.c", 7),
        ) == expected, spelling


#: what the generated remote URLs are made of
_ALPHABET = "[]:/@#?%\\ .-_~" + "abcdefgGHLTUBXYZ" + "0123456789"
_PIECES = [
    "https://",
    "http://",
    "ssh://",
    "git://",
    "git+ssh://",
    "git@",
    "github.com",
    "gitlab.com",
    "gitlab.example.com",
    ":443",
    ":22",
    "/o/r.git",
    "/_git/",
]


def _junk(rng: random.Random, most: int) -> str:
    return "".join(rng.choice(_ALPHABET) for _ in range(rng.randint(0, most)))


def _generated_remotes(count: int) -> list[str]:
    """``count`` remote-URL-like strings, the same on every run (seeded): half a free
    mix of the pieces and the alphabet, half shaped like a remote (scheme, user
    information, a known host in a random letter case, a port, a path) with junk spliced
    into each part, so that some of them do get a link."""
    rng = random.Random(2653)
    remotes = []
    for index in range(count):
        if index % 2:
            parts = [
                rng.choice(_PIECES) if rng.random() < 0.5 else _junk(rng, 6)
                for _ in range(rng.randint(1, 8))
            ]
            remotes.append("".join(parts))
            continue
        host = "".join(
            c.upper() if rng.random() < 0.3 else c
            for c in rng.choice(["github.com", "gitlab.com", "gitlab.example.com"])
        )
        scheme = rng.choice(
            ["https://", "ssh://", "git://", "git+ssh://", "HTTP://", ""]
        )
        user = rng.choice(["", "git@", "u:TOKEN@", _junk(rng, 3) + "@"])
        port = rng.choice(["", "", ":443", ":8443", ":", ":" + _junk(rng, 4)])
        sep = "/" if scheme else ":"
        path = rng.choice(["o/r.git", "g/sub/r", "123/r.git", "o/_git/r"]) + _junk(
            rng, 3
        )
        if rng.random() < 0.3:
            host = host + _junk(rng, 2)
        if rng.random() < 0.4:
            # a credential, planted in user information holding raw `@`, `:` and `/`
            secret = _SECRET.format(rng.randint(0, 9999))
            if rng.random() < 0.5:
                user = (
                    rng.choice(["u", "user@corp.example", "a/b", "x:y", "", "@", ":"])
                    + rng.choice([":", "@", ""])
                    + secret
                    + "@"
                )
            else:
                # the credential first, where a malformed remote has its host read
                # (before scp's first `:`, before a raw `/` ending the authority)
                user = secret + rng.choice([":x-oauth-basic", "/EN", ":p/q", ""]) + "@"
        remotes.append(f"{scheme}{user}{host}{port}{sep}{path}")
    return remotes


#: a planted credential: `S`, `C` and `R` are in no other generated text, so it can only
#: be in a link by coming from the user information
_SECRET = "SCR{:04d}"


def test_git_host_is_total() -> None:
    """No remote URL makes the decision raise, and a link is only ever to the host the
    URL's text names (lower-cased), never to another."""
    for remote in _generated_remotes(600):
        host = utils.git_host(remote)  # must not raise
        if host.template is None:
            continue
        assert host.host, remote
        assert host.host in remote.lower(), remote
        netloc = host.template.removeprefix("https://").split("/", 1)[0]
        assert netloc == host.host or netloc.startswith(f"{host.host}:"), remote
        assert "SCR" not in host.template, remote
    for remote in _generated_remotes(600):
        planted = re.search(r"SCR\d{4}", remote)
        host = utils.git_host(remote)
        if planted is None or host.template is not None:
            continue
        # in any letter case: a warning lower-cases the host it names
        message = utils.unsupported_git_host_message(host).lower()
        assert planted.group().lower() not in message, remote


def test_the_generated_remotes_reach_credentials_in_user_information() -> None:
    """The property test is not vacuous: it plants credentials behind raw `@`, `:` and
    `/` in user information, and some of those remotes do get a link."""
    remotes = [r for r in _generated_remotes(600) if "SCR" in r]
    assert sum("@" in r.split("SCR")[0].split("://")[-1] for r in remotes) > 20
    assert sum(":" in r.split("SCR")[0].split("://")[-1] for r in remotes) > 20
    assert sum("/" in r.split("SCR")[0].split("://")[-1] for r in remotes) > 5
    assert sum(utils.git_host(r).template is not None for r in remotes) > 10


@pytest.mark.parametrize(
    "remote",
    [
        "ssh://user@corp.example:TOKEN@gitlab.com:22/g/r.git",
        "git+ssh://a@b:TOKEN@gitlab.example.com/g/r.git",
        "git://x@y:TOKEN@github.com/o/r.git",
        "user@corp:TOKEN@gitlab.com:g/r.git",
        "https://user@corp.example:TOKEN@gitlab.com/g/r.git",
        # malformed, the credential where the host is read: named by no warning
        "TOKEN:x-oauth-basic@github.com:o/r.git",
        "https://TOK/EN@gitlab.com/g/r.git",
        "https://user:abc/TOKEN@bitbucket.org/o/r.git",
    ],
)
def test_a_credential_never_reaches_a_link(
    caplog: pytest.LogCaptureFixture, remote: str
) -> None:
    """Whatever the user information holds (a raw ``@`` before the token), the token is
    in neither the link nor the warning: the link is assembled from the validated host
    and the text after the authority only, and a last check refuses a link that would
    carry the credential anyway."""
    host = utils.git_host(remote)
    assert "tok" not in (host.template or "").lower()
    assert "tok" not in utils.unsupported_git_host_message(host).lower()


@pytest.mark.parametrize(
    ("remote", "link"),
    [
        ("ssh://user@corp.example:TOKEN@gitlab.com:22/g/r.git", GITLAB),
        ("git+ssh://a@b:TOKEN@gitlab.example.com/g/r.git", SELF_HOSTED),
        ("git://x@y:TOKEN@github.com/o/r.git", GITHUB),
    ],
)
def test_a_user_name_with_an_at_sign_links_cleanly(
    tmp_path: Path, remote: str, link: str
) -> None:
    """The host is what follows the authority's LAST ``@``, and the link is that host's,
    with no part of the user information in it."""
    url = utils.form_https_url(remote, REV, tmp_path, tmp_path / "src" / "a.c", 7)
    assert url == link.format(line=7)


@pytest.mark.parametrize(
    ("userinfo", "secret"),
    [("TOKEN", "TOKEN"), ("user:TOKEN", "TOKEN")],
    ids=["token-only", "password"],
)
def test_the_last_check_refuses_a_link_carrying_the_credential(
    userinfo: str, secret: str
) -> None:
    """The guard behind the canonical URL, on its own: a link whose path holds the
    credential -- the whole user information when it has no ``:``
    (``https://<token>@host``), else the password -- is refused, unless the remote's own
    path holds it too."""
    remote = utils._RemoteText(
        "https", "gitlab.com", None, False, "", userinfo=userinfo, path="g/r.git"
    )
    leaked = utils.GitHost(
        "gitlab.com",
        f"https://gitlab.com/{secret}/r/-/blob/{{rev}}/{{path}}#L{{lineno}}",
    )
    refused = utils._without_userinfo(remote, leaked, "gitlab.com")
    assert refused.template is None
    assert secret not in utils.unsupported_git_host_message(refused)
    # the remote's own path names it: written there, not leaked
    own = utils._RemoteText(
        "https",
        "gitlab.com",
        None,
        False,
        "",
        userinfo=userinfo,
        path=f"{secret}/r.git",
    )
    assert utils._without_userinfo(own, leaked, "gitlab.com") == leaked
