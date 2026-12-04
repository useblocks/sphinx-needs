"""Which definitions a function-like declaration pairs with, without a compiler.

A declaration (a prototype, an in-class member declaration) and its definition (the
function with its body) are two entities, often in two files: ``int f(int);`` in
``f.h``, ``int f(int x) { … }`` in ``f.c``. They pair by name and signature: the rule of
ubCode's ``ubc_codelinks::pairing`` (shared there by the coverage report and the needs
minted from Doxygen comments), step for step, so the two tools cannot pair differently.
Here the Doxygen plan (:mod:`~sphinx_codelinks.analyse.doxygen_plan`) asks it: a
definition implements the documented declarations it pairs with.

The candidates :func:`choose` is given already share the declaration's codelinks project
and qualified name; the rule picks among them by signature, then by file.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TypeVar

F = TypeVar("F")
"""A file, as the caller names it."""


# @Pair a declaration with its definitions by signature then file, IMPL_DOXYGEN_PAIRING_1, impl, [FE_DOXYGEN_NEEDS]
def choose(
    own_file: F,
    own_signature: str | None,
    candidates: Sequence[tuple[F, str | None]],
) -> list[int]:
    """The candidates ``own`` pairs with, as indices into ``candidates``, in their order.

    ``own`` is an entity in ``own_file`` with the signature ``own_signature``, and each
    candidate is ``(file, signature)``, an entity of the other side (a definition for a
    declaration, a declaration for a definition) with the same project and qualified
    name. The file is any value ``==`` compares: a path, an index.

    1. The candidates whose signature equals ``own_signature``.
    2. If there are none, those where either signature is ``None``: a C function has no
       overloads, so its signature does not tell candidates apart.
    3. If any of those is in ``own_file``, only those: a declaration and a definition in
       one file belong together over any other file's.

    No candidate is chosen when step 2 finds none either: ``f(int)`` does not pair with
    ``f(double)``.
    """
    chosen = [
        index
        for index, (_, signature) in enumerate(candidates)
        if signature == own_signature
    ]
    if not chosen:
        chosen = [
            index
            for index, (_, signature) in enumerate(candidates)
            if signature is None or own_signature is None
        ]
    if any(candidates[index][0] == own_file for index in chosen):
        chosen = [index for index in chosen if candidates[index][0] == own_file]
    return chosen
