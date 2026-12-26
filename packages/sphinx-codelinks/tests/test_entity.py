"""The naming of a definition node, ``describe_entity``, its components and how
they render, and the doc-comment and Doxygen-comment tests.

The extraction fixtures pin the names of the entities a marker is attached to;
these cases call the naming directly, for node kinds and spellings no marker in them
reaches (an operator, an indexer, a file-scoped namespace, a generic receiver).
"""

from pathlib import Path
from typing import Any

import pytest
from tree_sitter import Node as TreeSitterNode

from sphinx_codelinks.analyse.entity import (
    EntityKind,
    EntityName,
    SemanticElement,
    describe_entity,
    is_doc_comment,
    is_doxygen_comment,
    name_chain,
    render_semantic,
    scope_language,
)
from sphinx_codelinks.analyse.utils import init_tree_sitter
from sphinx_codelinks.source_discover.config import CommentType


def _nodes(source: str, comment_type: CommentType, suffix: str) -> list[TreeSitterNode]:
    parser, _ = init_tree_sitter(comment_type, Path(f"case.{suffix}"))
    tree = parser.parse(source.encode("utf-8"))
    found: list[TreeSitterNode] = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        found.append(node)
        stack.extend(reversed(node.children))
    return found


def _s(*components: tuple[str, ...]) -> tuple[SemanticElement, ...]:
    """``semantic`` from ``(kind, name)`` pairs; a third item is a Rust impl's trait."""
    elements: list[SemanticElement] = []
    for kind, name, *trait in components:
        element: SemanticElement = {"kind": kind, "name": name}
        if trait:
            element["trait"] = trait[0]
        elements.append(element)
    return tuple(elements)


def _describe(
    source: str, comment_type: CommentType, suffix: str, kind: str, index: int
) -> EntityName | None:
    nodes = [n for n in _nodes(source, comment_type, suffix) if n.type == kind]
    return describe_entity(nodes[index], comment_type)


@pytest.mark.parametrize(
    ("comment_type", "suffix", "source", "kind", "index", "expected"),
    [
        pytest.param(
            CommentType.cpp,
            "cpp",
            "namespace ns { struct W { W(); ~W(); bool operator==(const W&) const; }; }",
            "field_declaration",
            0,
            EntityName(
                "operator",
                "ns::W::operator==",
                _s(("namespace", "ns"), ("struct", "W"), ("operator", "operator==")),
            ),
            id="cpp-member-operator",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "struct W { W(); ~W(); };",
            "declaration",
            1,
            EntityName(
                "destructor", "W::~W", _s(("struct", "W"), ("destructor", "~W"))
            ),
            id="cpp-in-class-destructor",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "template <typename T> struct Box { template <typename U> void put(U u); };",
            "declaration",
            0,
            EntityName("method", "Box::put", _s(("struct", "Box"), ("method", "put"))),
            id="cpp-member-template-is-a-method",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "namespace { int hidden() { return 1; } }",
            "function_definition",
            0,
            EntityName(
                "function",
                "(anonymous namespace)::hidden",
                _s(("namespace", "(anonymous namespace)"), ("function", "hidden")),
            ),
            id="cpp-anonymous-namespace",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "enum class Color { Red };",
            "enum_specifier",
            0,
            EntityName("enum", "Color", _s(("enum", "Color"))),
            id="cpp-enum",
        ),
        pytest.param(
            CommentType.cs,
            "cs",
            "namespace A.B;\nclass C { public static C operator +(C a, C b) => a; }",
            "operator_declaration",
            0,
            EntityName(
                "operator",
                "A.B.C.operator +",
                _s(
                    ("namespace", "A"),
                    ("namespace", "B"),
                    ("class", "C"),
                    ("operator", "operator +"),
                ),
            ),
            id="csharp-file-scoped-namespace-and-operator",
        ),
        pytest.param(
            CommentType.cs,
            "cs",
            "class C { public int this[int i] => i; ~C() {} }",
            "indexer_declaration",
            0,
            EntityName(
                "indexer", "C.this[]", _s(("class", "C"), ("indexer", "this[]"))
            ),
            id="csharp-indexer",
        ),
        pytest.param(
            CommentType.cs,
            "cs",
            "class C { ~C() {} }",
            "destructor_declaration",
            0,
            EntityName("destructor", "C.~C", _s(("class", "C"), ("destructor", "~C"))),
            id="csharp-destructor",
        ),
        pytest.param(
            CommentType.cs,
            "cs",
            "class C { void M() { int local() => 1; } }",
            "local_function_statement",
            0,
            EntityName(
                "function",
                "C.M.local",
                _s(("class", "C"), ("method", "M"), ("function", "local")),
            ),
            id="csharp-local-function",
        ),
        pytest.param(
            CommentType.go,
            "go",
            "package p\nfunc (w *Widget[T]) Area() int { return 0 }\n",
            "method_declaration",
            0,
            EntityName(
                "method", "Widget.Area", _s(("type", "Widget"), ("method", "Area"))
            ),
            id="go-generic-pointer-receiver",
        ),
        pytest.param(
            CommentType.go,
            "go",
            "package p\ntype (\n\tA int\n\tB struct{}\n)\n",
            "type_declaration",
            0,
            EntityName("type", None, None),
            id="go-grouped-type-declaration-has-no-name",
        ),
        pytest.param(
            CommentType.go,
            "go",
            "package p\ntype I interface { M() int }\n",
            "method_elem",
            0,
            EntityName("method", "I.M", _s(("interface", "I"), ("method", "M"))),
            id="go-interface-method",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "mod m { pub struct G; impl crate::Shape for G { fn area(&self) {} } }",
            "function_item",
            0,
            EntityName(
                "method",
                "<m::G as Shape>::area",
                _s(("module", "m"), ("impl", "G", "Shape"), ("method", "area")),
            ),
            id="rust-trait-impl-in-module",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "impl Widget { fn new() -> Self { fn helper() {} Widget } }",
            "function_item",
            1,
            EntityName(
                "function",
                "Widget::new::helper",
                _s(("impl", "Widget"), ("method", "new"), ("function", "helper")),
            ),
            id="rust-function-in-inherent-method",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "mod a { mod b { trait Tr {} impl Tr for u32 {} impl G { fn new() {} } } }",
            "function_item",
            0,
            EntityName(
                "method",
                "a::b::G::new",
                _s(("module", "a"), ("module", "b"), ("impl", "G"), ("method", "new")),
            ),
            id="rust-impl-in-nested-modules",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "mod a { mod b { trait Tr {} impl Tr for u32 {} impl G { fn new() {} } } }",
            "impl_item",
            0,
            EntityName(
                "impl",
                "<u32 as a::b::Tr>",
                _s(("module", "a"), ("module", "b"), ("impl", "u32", "a::b::Tr")),
            ),
            id="rust-primitive-self-type-in-a-module-is-not-folded",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "mod k { impl crate::Q { fn q() {} } }",
            "function_item",
            0,
            EntityName(
                "method",
                "Q::q",
                _s(("module", "k"), ("impl", "crate::Q"), ("method", "q")),
            ),
            id="rust-crate-rooted-self-type-keeps-its-root",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "impl<T> Shape for Vec<T> {}",
            "impl_item",
            0,
            EntityName("impl", "<Vec<T> as Shape>", _s(("impl", "Vec<T>", "Shape"))),
            id="rust-generic-trait-impl-block",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "trait Shape { fn area(&self) -> f64; }",
            "function_signature_item",
            0,
            EntityName(
                "method", "Shape::area", _s(("trait", "Shape"), ("method", "area"))
            ),
            id="rust-required-trait-method",
        ),
        pytest.param(
            CommentType.python,
            "py",
            "class A:\n    def m(self):\n        def inner():\n            pass\n",
            "function_definition",
            1,
            EntityName(
                "function",
                "A.m.<locals>.inner",
                _s(("class", "A"), ("method", "m"), ("function", "inner")),
            ),
            id="python-locals",
        ),
        pytest.param(
            CommentType.ts,
            "ts",
            "namespace Gfx { export class W { draw(): void {} } }",
            "method_definition",
            0,
            EntityName(
                "method",
                "Gfx.W.draw",
                _s(("namespace", "Gfx"), ("class", "W"), ("method", "draw")),
            ),
            id="typescript-namespace-class-method",
        ),
        pytest.param(
            CommentType.ts,
            "ts",
            "declare var version: string;",
            "variable_declaration",
            0,
            None,
            id="typescript-ambient-value-is-unnamed",
        ),
        # The components of a name (``semantic``), as the data-model reply tabulates
        # them: a qualifier the syntax cannot classify is a ``scope``, the one right
        # before a member its ``class``.
        pytest.param(
            CommentType.cpp,
            "cpp",
            "void ns::W::f() {}",
            "function_definition",
            0,
            EntityName(
                "method",
                "ns::W::f",
                _s(("scope", "ns"), ("class", "W"), ("method", "f")),
            ),
            id="semantic-cpp-out-of-line-member",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "struct ns::W { void f(); };",
            "field_declaration",
            0,
            EntityName(
                "method",
                "ns::W::f",
                _s(("scope", "ns"), ("struct", "W"), ("method", "f")),
            ),
            id="semantic-cpp-qualified-class-name",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "namespace a::b { void f(); }",
            "declaration",
            0,
            EntityName(
                "function",
                "a::b::f",
                _s(("namespace", "a"), ("namespace", "b"), ("function", "f")),
            ),
            id="semantic-cpp-nested-namespace-definition",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "template <typename T> struct Box { T get(); };\n"
            "template <typename T> T Box<T>::get() { return T(); }",
            "function_definition",
            0,
            EntityName("method", "Box::get", _s(("class", "Box"), ("method", "get"))),
            id="semantic-cpp-class-template-member",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "template <> struct Box<bool> {};",
            "struct_specifier",
            0,
            EntityName("struct", "Box<bool>", _s(("struct", "Box<bool>"))),
            id="semantic-cpp-explicit-specialisation",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "void Box<std::string>::get() {}",
            "function_definition",
            0,
            EntityName(
                "method",
                "Box<std::string>::get",
                _s(("class", "Box<std::string>"), ("method", "get")),
            ),
            id="semantic-cpp-no-split-inside-template-arguments",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "W::operator std::string() const { return {}; }",
            "function_definition",
            0,
            EntityName(
                "operator",
                "W::operator std::string",
                _s(("class", "W"), ("operator", "operator std::string")),
            ),
            id="semantic-cpp-conversion-operator-qualifier-is-its-class",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "bool W::operator==(const W&) const { return true; }",
            "function_definition",
            0,
            EntityName(
                "operator",
                "W::operator==",
                _s(("scope", "W"), ("operator", "operator==")),
            ),
            id="semantic-cpp-operator-qualifier-is-a-scope",
        ),
        pytest.param(
            CommentType.cpp,
            "cpp",
            "TEST(LoginTest, RateLimited) { }",
            "function_definition",
            0,
            None,
            id="semantic-cpp-macro-defined-function-is-unnamed",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "impl Shape for Widget { fn area(&self) -> f64 { 0.0 } }",
            "function_item",
            0,
            EntityName(
                "method",
                "<Widget as Shape>::area",
                _s(("impl", "Widget", "Shape"), ("method", "area")),
            ),
            id="semantic-rust-trait-impl",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "impl dyn Shape { fn area(&self) -> f64 { 0.0 } }",
            "function_item",
            0,
            EntityName(
                "method",
                "<dyn Shape>::area",
                _s(("impl", "dyn Shape"), ("method", "area")),
            ),
            id="semantic-rust-impl-of-a-type-that-is-no-path",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "impl Box<dyn Fn(i32) -> u32> { fn call(&self) {} }",
            "function_item",
            0,
            EntityName(
                "method",
                "Box<dyn Fn(i32) -> u32>::call",
                _s(("impl", "Box<dyn Fn(i32) -> u32>"), ("method", "call")),
            ),
            id="semantic-rust-impl-of-a-generic-path",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "mod geo { trait Shape { fn area(&self) -> f64; } }",
            "function_signature_item",
            0,
            EntityName(
                "method",
                "geo::Shape::area",
                _s(("module", "geo"), ("trait", "Shape"), ("method", "area")),
            ),
            id="semantic-rust-trait-in-module",
        ),
        pytest.param(
            CommentType.rust,
            "rs",
            "fn outer() { fn inner() {} }",
            "function_item",
            1,
            EntityName(
                "function",
                "outer::inner",
                _s(("function", "outer"), ("function", "inner")),
            ),
            id="semantic-rust-function-in-function",
        ),
        pytest.param(
            CommentType.python,
            "py",
            "def outer():\n    def inner():\n        pass\n",
            "function_definition",
            1,
            EntityName(
                "function",
                "outer.<locals>.inner",
                _s(("function", "outer"), ("function", "inner")),
            ),
            id="semantic-python-nested-functions",
        ),
        pytest.param(
            CommentType.python,
            "py",
            "def f():\n    class C:\n        def m(self):\n            pass\n",
            "function_definition",
            1,
            EntityName(
                "method",
                "f.<locals>.C.m",
                _s(("function", "f"), ("class", "C"), ("method", "m")),
            ),
            id="semantic-python-class-in-function",
        ),
        pytest.param(
            CommentType.cs,
            "cs",
            "namespace Acme.Gfx { class Widget { void Draw() {} } }",
            "method_declaration",
            0,
            EntityName(
                "method",
                "Acme.Gfx.Widget.Draw",
                _s(
                    ("namespace", "Acme"),
                    ("namespace", "Gfx"),
                    ("class", "Widget"),
                    ("method", "Draw"),
                ),
            ),
            id="semantic-csharp-dotted-namespace",
        ),
        pytest.param(
            CommentType.ts,
            "ts",
            "namespace A.B { function f() {} }",
            "function_declaration",
            0,
            EntityName(
                "function",
                "A.B.f",
                _s(("namespace", "A"), ("namespace", "B"), ("function", "f")),
            ),
            id="semantic-typescript-dotted-namespace",
        ),
        pytest.param(
            CommentType.ts,
            "js",
            "module.exports.f = function () {};",
            "assignment_expression",
            0,
            EntityName(
                "function", "module.exports.f", _s(("function", "module.exports.f"))
            ),
            id="semantic-javascript-assignment-is-one-component",
        ),
        pytest.param(
            CommentType.yaml,
            "yaml",
            "a:\n  - b\n",
            "block_sequence_item",
            0,
            EntityName("item", None, None),
            id="yaml-item",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "filter Get-Odd { $_ }",
            "function_statement",
            0,
            EntityName("function", "Get-Odd", _s(("function", "Get-Odd"))),
            id="powershell-filter-is-a-function",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "class Shape { [int]$Size\n [int] Area() { return 1 } }",
            "class_method_definition",
            0,
            EntityName(
                "method", "Shape.Area", _s(("class", "Shape"), ("method", "Area"))
            ),
            id="powershell-method",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "class Shape { [int]$Size\n [int] Area() { return 1 } }",
            "class_property_definition",
            0,
            EntityName(
                "property", "Shape.Size", _s(("class", "Shape"), ("property", "Size"))
            ),
            id="powershell-property-without-its-dollar",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "enum Mode { Direct }",
            "enum_statement",
            0,
            EntityName("enum", "Mode", _s(("enum", "Mode"))),
            id="powershell-enum",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "Describe 'px' { Pester\\Context ctx { It \"starts $x\" { } } }",
            "command",
            2,
            EntityName(
                "test",
                "px.ctx.starts $x",
                _s(("namespace", "px"), ("namespace", "ctx"), ("test", "starts $x")),
            ),
            id="powershell-pester-blocks-joined-as-pester-joins-them",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "Describe 'px' { Pester\\Context ctx { It \"starts $x\" { } } }",
            "command",
            1,
            EntityName(
                "namespace",
                "px.ctx",
                _s(("namespace", "px"), ("namespace", "ctx")),
            ),
            id="powershell-pester-context-is-a-namespace",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "describe 'px' { }",
            "command",
            0,
            EntityName("namespace", "px", _s(("namespace", "px"))),
            id="powershell-pester-describe-is-a-namespace",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "Write-Host 'x'",
            "command",
            0,
            None,
            id="powershell-plain-command-is-no-entity",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "class Derived : Base {\n Derived([string] $n) : base($n) { }\n}",
            "class_method_definition",
            0,
            EntityName(
                "constructor",
                "Derived.Derived",
                _s(("class", "Derived"), ("constructor", "Derived")),
            ),
            id="powershell-constructor",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "class Derived {\n static derived() { }\n}",
            "class_method_definition",
            0,
            EntityName(
                "constructor",
                "Derived.derived",
                _s(("class", "Derived"), ("constructor", "derived")),
            ),
            id="powershell-static-constructor-in-another-case",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "class Proxy {\n [void] Proxy([int] $x) { }\n}",
            "class_method_definition",
            0,
            EntityName(
                "method", "Proxy.Proxy", _s(("class", "Proxy"), ("method", "Proxy"))
            ),
            id="powershell-method-with-a-return-type-named-as-its-class",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "class Proxy {\n hidden Proxy([string] $s) { }\n}",
            "class_method_definition",
            0,
            EntityName(
                "constructor",
                "Proxy.Proxy",
                _s(("class", "Proxy"), ("constructor", "Proxy")),
            ),
            id="powershell-hidden-constructor",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "function global:Get-Foo { }",
            "function_statement",
            0,
            EntityName("function", "Get-Foo", _s(("function", "Get-Foo"))),
            id="powershell-global-scope-modifier",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "function Script:Get-Foo { }",
            "function_statement",
            0,
            EntityName("function", "Get-Foo", _s(("function", "Get-Foo"))),
            id="powershell-script-scope-modifier-in-another-case",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "filter private:Get-Odd { $_ }",
            "function_statement",
            0,
            EntityName("function", "Get-Odd", _s(("function", "Get-Odd"))),
            id="powershell-private-scope-modifier",
        ),
        pytest.param(
            CommentType.powershell,
            "ps1",
            "function local:Get-Foo { }",
            "function_statement",
            0,
            EntityName("function", "Get-Foo", _s(("function", "Get-Foo"))),
            id="powershell-local-scope-modifier",
        ),
    ],
)
def test_describe_entity(
    comment_type: CommentType,
    suffix: str,
    source: str,
    kind: str,
    index: int,
    expected: EntityName | None,
) -> None:
    """``describe_entity`` names the node: its kind, its name within the file, and
    that name's components, which render to it."""
    assert _describe(source, comment_type, suffix, kind, index) == expected
    if expected is not None:
        language = scope_language(comment_type, Path(f"case.{suffix}"))
        assert render_semantic(expected.semantic, language) == expected.qualified_name


@pytest.mark.parametrize(
    ("language", "semantic", "expected"),
    [
        pytest.param("cpp", None, None, id="no-components"),
        pytest.param(
            "cpp",
            _s(("scope", "ns"), ("class", "W"), ("method", "f")),
            "ns::W::f",
            id="cpp",
        ),
        pytest.param(
            "c",
            _s(("struct", "point"), ("function", "f")),
            "point::f",
            id="c-renders-as-cpp",
        ),
        pytest.param(
            "rust",
            _s(("impl", "a::Widget<T>"), ("method", "new")),
            "a::Widget<T>::new",
            id="rust-path-self-type",
        ),
        pytest.param(
            "rust",
            _s(("impl", "&'a str"), ("method", "len")),
            "<&'a str>::len",
            id="rust-reference-self-type",
        ),
        pytest.param(
            "rust",
            _s(("impl", "[u8]")),
            "<[u8]>",
            id="rust-slice-self-type",
        ),
        pytest.param(
            "rust",
            _s(("impl", "fn(i32) -> i32")),
            "<fn(i32) -> i32>",
            id="rust-function-self-type",
        ),
        pytest.param(
            "rust",
            _s(("impl", "dyn Shape", "Debug"), ("method", "fmt")),
            "<dyn Shape as Debug>::fmt",
            id="rust-trait-impl",
        ),
        pytest.param(
            "rust",
            _s(("module", "a"), ("trait", "impl")),
            "a::impl",
            id="rust-only-an-impl-component-is-bracketed",
        ),
        pytest.param(
            "rust",
            _s(("module", "a"), ("module", "b"), ("impl", "G"), ("method", "new")),
            "a::b::G::new",
            id="rust-modules-fold-into-a-bare-self-type",
        ),
        pytest.param(
            "rust",
            _s(("module", "m"), ("impl", "Vec<T>", "m::Tr")),
            "<m::Vec<T> as m::Tr>",
            id="rust-modules-fold-into-a-generic-self-type",
        ),
        pytest.param(
            "rust",
            _s(("module", "m"), ("impl", "x::P"), ("method", "new")),
            "x::P::new",
            id="rust-a-path-self-type-is-not-folded",
        ),
        pytest.param(
            "rust",
            _s(("module", "m"), ("impl", "u32", "m::Tr")),
            "<u32 as m::Tr>",
            id="rust-a-primitive-self-type-is-not-folded",
        ),
        pytest.param(
            "rust",
            _s(("module", "m"), ("impl", "dyn Shape"), ("method", "f")),
            "<dyn Shape>::f",
            id="rust-a-non-path-self-type-is-not-folded",
        ),
        pytest.param(
            "rust",
            _s(("module", "k"), ("impl", "crate::Q"), ("method", "q")),
            "Q::q",
            id="rust-a-crate-rooted-self-type-drops-its-root",
        ),
        pytest.param(
            "python",
            _s(("class", "A"), ("method", "m"), ("class", "B"), ("function", "g")),
            "A.m.<locals>.B.g",
            id="python-locals-after-a-method",
        ),
        pytest.param(
            "python",
            _s(("function", "f")),
            "f",
            id="python-no-locals-after-the-last",
        ),
        pytest.param(
            "go",
            _s(("type", "Widget"), ("method", "Draw")),
            "Widget.Draw",
            id="go",
        ),
        pytest.param(
            "typescript",
            _s(("namespace", "A"), ("function", "module.exports.f")),
            "A.module.exports.f",
            id="typescript",
        ),
    ],
)
def test_render_semantic(
    language: str,
    semantic: tuple[SemanticElement, ...] | None,
    expected: str | None,
) -> None:
    """Each language's rule for spelling components as a qualified name."""
    assert render_semantic(semantic, language) == expected


@pytest.mark.parametrize(
    ("comment_type", "filename", "expected"),
    [
        (CommentType.cpp, "a.c", "c"),
        (CommentType.cpp, "a.C", "cpp"),
        (CommentType.cpp, "a.h", "cpp"),
        (CommentType.cpp, "a.cpp", "cpp"),
        (CommentType.cpp, "a.hpp", "cpp"),
        (CommentType.cpp, "a.ci", "cpp"),
        (CommentType.cpp, "a.py", "cpp"),
        (CommentType.python, "a.py", "python"),
        (CommentType.cs, "a.cs", "csharp"),
        (CommentType.ts, "a.ts", "typescript"),
        (CommentType.ts, "a.tsx", "typescript"),
        (CommentType.ts, "a.mts", "typescript"),
        (CommentType.ts, "a.cts", "typescript"),
        (CommentType.ts, "a.js", "javascript"),
        (CommentType.ts, "a.jsx", "javascript"),
        (CommentType.ts, "a.mjs", "javascript"),
        (CommentType.ts, "a.cjs", "javascript"),
        (CommentType.ts, "a.JS", "javascript"),
        (CommentType.ts, "a.py", "typescript"),
        (CommentType.rust, "a.rs", "rust"),
        (CommentType.go, "a.go", "go"),
        (CommentType.yaml, "a.yml", "yaml"),
        (CommentType.jsonc, "a.json", "jsonc"),
        (CommentType.bash, "a.sh", "bash"),
        (CommentType.powershell, "a.psm1", "powershell"),
        (CommentType.swift, "a.swift", "swift"),
    ],
)
def test_scope_language(
    comment_type: CommentType, filename: str, expected: str
) -> None:
    """A file's language, by its name, as editors spell it. The comment type gives the
    family and the suffix picks within it: ``c`` for a ``.c`` file (lowercase: compilers
    read ``.C`` as C++), ``cpp`` for every other C and C++ file, a header included;
    ``csharp``; ``javascript`` for a JavaScript suffix in any case and ``typescript``
    for the rest of that comment type; else the comment type. The comment type alone
    names any other suffix: a ``.py`` file is ``cpp`` in a C++ project and
    ``typescript`` in a ``ts`` one."""
    assert scope_language(comment_type, Path(filename)) == expected


def test_name_chain() -> None:
    """A name chain drops the kinds and keeps every other key, sorted, and in Python
    the ``<locals>`` boundary the rendering writes."""
    assert name_chain(None, "cpp") is None
    assert name_chain(_s(("namespace", "ns"), ("method", "f")), "cpp") == (
        (("name", "ns"),),
        (("name", "f"),),
    )
    assert name_chain(_s(("impl", "W", "Shape"), ("method", "area")), "rust") == (
        (("name", "W"), ("trait", "Shape")),
        (("name", "area"),),
    )
    assert name_chain(_s(("namespace", "ns"), ("method", "f")), "cpp") == name_chain(
        _s(("scope", "ns"), ("function", "f")), "cpp"
    )
    nested_class = _s(("class", "A"), ("class", "f"), ("method", "g"))
    in_a_method = _s(("class", "A"), ("method", "f"), ("function", "g"))
    assert name_chain(in_a_method, "python") == (
        (("name", "A"),),
        (("name", "f"),),
        (("name", "<locals>"),),
        (("name", "g"),),
    )
    assert name_chain(nested_class, "python") != name_chain(in_a_method, "python")
    # only Python writes the boundary
    assert name_chain(in_a_method, "rust") == name_chain(nested_class, "rust")
    # a code hop's rendering of the chain, on a component rebuilt from it, is no link
    rebuilt: Any = [{"kind": "class", "name": "A", "qualified_name": "A"}]
    assert name_chain(rebuilt, "python") == ((("name", "A"),),)


@pytest.mark.parametrize(
    ("source", "index", "expected"),
    [
        pytest.param("It 'plain' { }", 0, "plain", id="positional"),
        pytest.param("It -Name 'named' { }", 0, "named", id="name-parameter"),
        pytest.param("Describe -name:'n' { }", 0, "n", id="name-parameter-colon"),
        pytest.param("It -Skip 'skipped' { }", 0, "skipped", id="switch-first"),
        pytest.param("It -Skip:$true 'x' { }", 0, "x", id="switch-with-value"),
        pytest.param(
            "It -Pending -AllowNullOrEmptyForEach 'x' { }", 0, "x", id="two-switches"
        ),
        pytest.param(
            "Describe -AllowNullOrEmptyForEach:$true -ForEach @() 'x' { }",
            0,
            "x",
            id="switch-with-value-then-foreach",
        ),
        pytest.param("It -Test { } 'x'", 0, "x", id="test-parameter"),
        pytest.param("Context -Fixture { } 'x'", 0, "x", id="fixture-parameter"),
        # Pester declares no -Focus: an undeclared parameter may take a value
        pytest.param("It -Focus 'x' { }", 0, None, id="undeclared-parameter"),
        pytest.param(
            "Describe -Tag Unit 'px' { It 'a' { } }", 1, "px.a", id="tag-first"
        ),
        pytest.param("Describe -Tags 'a','b' 'px' { }", 0, "px", id="tag-list"),
        pytest.param("Describe -Tag x,y 'px' { }", 0, "px", id="bareword-tag-list"),
        pytest.param("It -ForEach 1, 2 'each <_>' { }", 0, "each <_>", id="foreach"),
        pytest.param(
            "It -TestCases @(@{ a = 1 }) 'cases' { }", 0, "cases", id="testcases"
        ),
        pytest.param("It 'after' -Tag Unit { }", 0, "after", id="tag-after"),
        pytest.param("It @'\nhere name\n'@ { }", 0, "here name", id="here-string"),
        pytest.param(
            'It @"\r\nhere $x\r\n"@ { }', 0, "here $x", id="expandable-here-string"
        ),
        # a parameter Pester does not declare cannot be read: is a value its own?
        pytest.param("It -Unknown 'x' { }", 0, None, id="unknown-parameter"),
        pytest.param("It $name { }", 0, None, id="variable-name"),
        pytest.param("It ('a' + 'b') { }", 0, None, id="expression-name"),
        # an unnamed block leaves every block in it unnamed: an incomplete path is
        # not the name Pester gives
        pytest.param("Describe $name { It 'a' { } }", 1, None, id="unnamed-ancestor"),
    ],
)
def test_a_pester_block_is_named_as_pester_names_it(
    source: str, index: int, expected: str | None
) -> None:
    """A Pester block's name is its ``-Name`` argument, else its first positional
    argument, past the switches and the parameters with their values Pester
    declares; a string loses its delimiters, a here-string's included."""
    name = _describe(source, CommentType.powershell, "ps1", "command", index)
    assert name is not None
    assert name.qualified_name == expected
    if expected is not None:
        assert render_semantic(name.semantic, "powershell") == expected


#: A Swift type the naming cases below put their members in.
_SWIFT_WIDGET = """struct Widget {
    init(x: Int) {}
    init(y: Int) {}
    init?(_ v: Int, label z: String = "", _ rest: Int...) {}
    init!() {}
    func greet(name: String, _ other: Int) {}
    func greet(_ name: String) {}
    func f() {}
    func k(_: Int) {}
    func g(into v: inout Int) {}
    func h(_ f: @escaping () -> Void, isolation: isolated (any Actor)? = #isolation) {}
    func v<each T>(_ values: repeat each T) {}
    subscript(index: Int) -> Int { 0 }
    subscript(row r: Int, _ c: Int) -> Int { 0 }
    subscript() -> Int { 0 }
    static func == (lhs: Widget, rhs: Widget) -> Bool { true }
    static prefix func - (w: Widget) -> Widget { w }
    deinit {}
    var x = 1
    var a = 1, b = 2
    var (p, q) = (1, 2)
    var computed: Int { 1 }
    typealias Element = Int
}
"""


def _w(kind: EntityKind, name: str) -> EntityName:
    """A member of ``Widget``, named."""
    return EntityName(kind, f"Widget.{name}", _s(("struct", "Widget"), (kind, name)))


@pytest.mark.parametrize(
    ("source", "kind", "index", "expected"),
    [
        # callables: the base name and the argument labels, as Swift spells them
        pytest.param(
            _SWIFT_WIDGET,
            "init_declaration",
            0,
            _w("constructor", "init(x:)"),
            id="init-label-is-its-name",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "init_declaration",
            1,
            _w("constructor", "init(y:)"),
            id="init-overload-by-label",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "init_declaration",
            2,
            _w("constructor", "init(_:label:_:)"),
            id="failable-init-external-default-variadic",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "init_declaration",
            3,
            _w("constructor", "init()"),
            id="implicitly-unwrapped-init-no-parameters",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "function_declaration",
            0,
            _w("method", "greet(name:_:)"),
            id="method-name-and-underscore",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "function_declaration",
            1,
            _w("method", "greet(_:)"),
            id="method-overload-by-label",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "function_declaration",
            2,
            _w("method", "f()"),
            id="method-no-parameters",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "function_declaration",
            3,
            _w("method", "k(_:)"),
            id="method-parameter-named-underscore",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "function_declaration",
            4,
            _w("method", "g(into:)"),
            id="method-inout",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "function_declaration",
            5,
            _w("method", "h(_:isolation:)"),
            id="method-attribute-and-default",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "function_declaration",
            6,
            _w("method", "v(_:)"),
            id="method-parameter-pack",
        ),
        # a subscript's and an operator's parameters have no label unless declared
        pytest.param(
            _SWIFT_WIDGET,
            "subscript_declaration",
            0,
            _w("indexer", "subscript(_:)"),
            id="subscript-unlabelled",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "subscript_declaration",
            1,
            _w("indexer", "subscript(row:_:)"),
            id="subscript-declared-label",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "subscript_declaration",
            2,
            _w("indexer", "subscript()"),
            id="subscript-no-parameters",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "function_declaration",
            7,
            _w("operator", "==(_:_:)"),
            id="infix-operator",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "function_declaration",
            8,
            _w("operator", "-(_:)"),
            id="prefix-operator",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "deinit_declaration",
            0,
            _w("destructor", "deinit"),
            id="deinit",
        ),
        # properties and types: the plain name
        pytest.param(
            _SWIFT_WIDGET,
            "property_declaration",
            0,
            _w("property", "x"),
            id="stored-property",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "property_declaration",
            1,
            EntityName("property", None, None),
            id="several-names-unnamed",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "property_declaration",
            2,
            EntityName("property", None, None),
            id="tuple-pattern-unnamed",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "property_declaration",
            3,
            _w("property", "computed"),
            id="computed-property",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "typealias_declaration",
            0,
            _w("type", "Element"),
            id="member-typealias",
        ),
        pytest.param(
            _SWIFT_WIDGET,
            "class_declaration",
            0,
            EntityName("struct", "Widget", _s(("struct", "Widget"))),
            id="struct",
        ),
        pytest.param(
            "actor A {}",
            "class_declaration",
            0,
            EntityName("class", "A", _s(("class", "A"))),
            id="actor-is-a-class",
        ),
        pytest.param(
            "enum E { case a }",
            "class_declaration",
            0,
            EntityName("enum", "E", _s(("enum", "E"))),
            id="enum",
        ),
        pytest.param(
            "final class C {}",
            "class_declaration",
            0,
            EntityName("class", "C", _s(("class", "C"))),
            id="class",
        ),
        # extensions: the extended type, its generic arguments stripped, a dotted path split
        pytest.param(
            "extension Outer.Inner where T: Equatable { func f() {} }",
            "function_declaration",
            0,
            EntityName(
                "method",
                "Outer.Inner.f()",
                _s(("scope", "Outer"), ("impl", "Inner"), ("method", "f()")),
            ),
            id="dotted-extension-split",
        ),
        pytest.param(
            "extension Array<Int>: P { func dedup() {} }",
            "function_declaration",
            0,
            EntityName(
                "method", "Array.dedup()", _s(("impl", "Array"), ("method", "dedup()"))
            ),
            id="generic-extension-stripped",
        ),
        pytest.param(
            "extension Outer<Int>.Inner {}",
            "class_declaration",
            0,
            EntityName(
                "impl", "Outer.Inner", _s(("scope", "Outer"), ("impl", "Inner"))
            ),
            id="generic-arguments-on-a-path-part",
        ),
        # protocols
        pytest.param(
            "protocol P { func req(for x: Int) }",
            "protocol_function_declaration",
            0,
            EntityName(
                "method", "P.req(for:)", _s(("interface", "P"), ("method", "req(for:)"))
            ),
            id="protocol-requirement",
        ),
        pytest.param(
            "protocol P { var p: Int { get } }",
            "protocol_property_declaration",
            0,
            EntityName("property", "P.p", _s(("interface", "P"), ("property", "p"))),
            id="protocol-property",
        ),
        pytest.param(
            "protocol P { associatedtype T }",
            "associatedtype_declaration",
            0,
            EntityName("type", "P.T", _s(("interface", "P"), ("type", "T"))),
            id="associated-type",
        ),
        pytest.param(
            "protocol P { static func + (a: Self, b: Self) -> Self }",
            "protocol_function_declaration",
            0,
            EntityName(
                "operator", "P.+(_:_:)", _s(("interface", "P"), ("operator", "+(_:_:)"))
            ),
            id="protocol-operator",
        ),
        # free and local functions
        pytest.param(
            "func top<T>(_ v: T, with f: (T) -> Void) async throws -> T { v }",
            "function_declaration",
            0,
            EntityName("function", "top(_:with:)", _s(("function", "top(_:with:)"))),
            id="free-function",
        ),
        pytest.param(
            "class C { func outer() { func local() {} } }",
            "function_declaration",
            1,
            EntityName(
                "function",
                "C.outer().local()",
                _s(("class", "C"), ("method", "outer()"), ("function", "local()")),
            ),
            id="local-function-qualified-by-its-containers",
        ),
        pytest.param(
            "func <=> (l: Int, r: Int) -> Bool { true }",
            "function_declaration",
            0,
            EntityName("operator", "<=>(_:_:)", _s(("operator", "<=>(_:_:)"))),
            id="custom-operator",
        ),
        pytest.param(
            '@freestanding(expression) macro stringify<T>(_ value: T) -> (T, String) = #externalMacro(module: "M", type: "S")',
            "macro_declaration",
            0,
            EntityName("macro", "stringify", _s(("macro", "stringify"))),
            id="macro-plain-name",
        ),
        pytest.param(
            "class C { var a = 1, b = { func f() {} } }",
            "function_declaration",
            0,
            EntityName("function", None, None),
            id="inside-an-unnamed-entity",
        ),
        # variables are no entities
        pytest.param(
            "let x = 1", "property_declaration", 0, None, id="top-level-variable"
        ),
    ],
)
def test_describe_swift(
    source: str, kind: str, index: int, expected: EntityName | None
) -> None:
    """A Swift entity's kind, its full name (callables with their argument labels as
    Swift writes them) and its components, which render to it with ``.``."""
    assert _describe(source, CommentType.swift, "swift", kind, index) == expected
    if expected is not None:
        assert render_semantic(expected.semantic, "swift") == expected.qualified_name


def test_describe_entity_refuses_a_node_that_is_no_entity() -> None:
    """A node no table names (a C++ ``return`` statement) is described as nothing."""
    assert (
        _describe(
            "int f() { return 1; }", CommentType.cpp, "cpp", "return_statement", 0
        )
        is None
    )


@pytest.mark.parametrize(
    ("comment_type", "comment", "expected"),
    [
        (CommentType.cpp, "/// doc", True),
        (CommentType.cpp, "//! doc", True),
        (CommentType.cpp, "///< member", True),
        (CommentType.cpp, "/** doc */", True),
        (CommentType.cpp, "/*! doc */", True),
        (CommentType.cpp, "//// banner", False),
        (CommentType.cpp, "/**/", False),
        (CommentType.cpp, "/*** banner */", False),
        (CommentType.cpp, "// plain", False),
        (CommentType.cs, "/// doc", True),
        (CommentType.cs, "//! not in C#", False),
        (CommentType.rust, "/// doc", True),
        (CommentType.rust, "//! inner doc", True),
        (CommentType.ts, "/** JSDoc */", True),
        (CommentType.ts, "/// <reference path='x' />", False),
        (CommentType.go, "// Package doc", False),
        (CommentType.swift, "/// doc", True),
        (CommentType.swift, "/** doc */", True),
        (CommentType.swift, "//// banner", False),
        (CommentType.swift, "/**/", False),
        (CommentType.swift, "/*** banner */", False),
        (CommentType.swift, "//! not in Swift", False),
        (CommentType.swift, "/*! not in Swift */", False),
        (CommentType.swift, "// plain", False),
    ],
)
def test_is_doc_comment(
    comment_type: CommentType, comment: str, expected: bool
) -> None:
    """The documentation-comment openings of each language, and their look-alikes."""
    suffix = {
        CommentType.cpp: "cpp",
        CommentType.cs: "cs",
        CommentType.rust: "rs",
        CommentType.ts: "ts",
        CommentType.go: "go",
        CommentType.swift: "swift",
    }[comment_type]
    source = (
        f"package p\n{comment}\n" if comment_type == CommentType.go else f"{comment}\n"
    )
    nodes = [
        n
        for n in _nodes(source, comment_type, suffix)
        if n.type in ("comment", "line_comment", "block_comment", "multiline_comment")
    ]
    assert is_doc_comment(nodes[0], comment_type) is expected


@pytest.mark.parametrize(
    ("comment_type", "comment", "expected"),
    [
        *[
            pytest.param(
                comment_type, comment, expected, id=f"{comment_type.value}-{comment}"
            )
            for comment_type in (CommentType.cpp, CommentType.cs, CommentType.go)
            for comment, expected in (
                ("/** doc */", True),
                ("/*! doc */", True),
                ("/// doc", True),
                ("//! doc", True),
                ("/**@param a, b */", True),
                ("/*!@param a, b */", True),
                ("//// banner", False),
                ("/**/", False),
                ("/*** banner */", False),
                ("// plain", False),
                ("/* plain */", False),
            )
        ],
        pytest.param(CommentType.vhdl, "--! doc", True, id="vhdl-doxygen"),
        pytest.param(CommentType.vhdl, "--!! code", False, id="vhdl-double-bang"),
        pytest.param(CommentType.vhdl, "-- plain", False, id="vhdl-plain"),
        # Doxygen does not read these languages: their documentation comments are no
        # Doxygen comments, so the rule never runs there
        pytest.param(CommentType.rust, "/// doc", False, id="rust-doc"),
        pytest.param(CommentType.rust, "/** doc */", False, id="rust-block-doc"),
        pytest.param(CommentType.ts, "/** JSDoc */", False, id="ts-jsdoc"),
        pytest.param(CommentType.swift, "/// doc", False, id="swift-doc"),
        pytest.param(CommentType.python, "# doc", False, id="python"),
    ],
)
def test_is_doxygen_comment(
    comment_type: CommentType, comment: str, expected: bool
) -> None:
    """The comments the ``doxygen_tag`` rule reads (the header of the shared corpus file
    ``doxygen.yaml``): Doxygen's comment blocks for C-like languages in C, C++, C# and Go
    whatever each language's own documentation comment is, and VHDL's ``--!``; their
    look-alikes and every other language's comments are not."""
    assert is_doxygen_comment(comment.encode("utf-8"), comment_type) is expected
