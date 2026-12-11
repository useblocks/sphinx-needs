# needs.json files with needs written inside needs

The files `tests/test_needimport_nested.py` imports. Each is a byte-for-byte copy of a file
written by sphinx-needs 9.4.0's `needs` builder (sphinx 9.2.0, myst-parser 5.2.0); the test
asserts their sha256, so a formatter or a hand edit that changes one byte is a red test.

| file | sha256 | what it is |
| --- | --- | --- |
| `needs.json` | `ad47c0113c7d5f13f0fe99efb81d05dfe29fd9315b6882820bab21e42b133df3` | `sphinx-build -b needs -E -W` of `writer/` without `extend.rst` (drop it from the toctree) |
| `needs_extended.json` | `e6e2afa90daf83a13f783917b57f3855dc22cf0718b6ed603a95d8dabdf06c01` | the same build of `writer/` as it is |
| `needs_child_removed.json` | `6e1ecbbfcc303bb6682e3c9ccda556f9f85e10dc7cf8449a5bff6fd972177531` | `needs.json` with the record `S1_B_CHILD` deleted by hand (`json.loads`, `del`, `json.dumps(sort_keys=True)`; `needs_amount` left at 16) |

`writer/` is the project that wrote them. Its needs, one construction each:

- `S1_A_PARENT` holds `S1_B_CHILD`, whose record sorts AFTER its parent's;
- `S2_B_PARENT` holds `S2_A_CHILD`, whose record sorts BEFORE its parent's;
- `S3_A_GRANDPARENT` holds `S3_B_CHILD`, which holds `S3_C_GRANDCHILD` (three levels);
- `S4_A_PARENT` holds `S4_B_CHILD1` and `S4_C_CHILD2`, with text before, between and after;
- `M5_A_PARENT` is the same in MyST (`.md`, a 4-backtick fence around 3-backtick ones);
- `S6_A_PARENT` holds a child written without `:id:` (its record is `S_DD82E`);
- `T0_TARGET` is a need the children link to.

A parent's `content` holds its children's directive text, and each child is a record of
its own whose `parent_needs` names its parent. In `needs_extended.json` a `needextend`
gives every nested child's RECORD the status `from_record` and the tag `rec_tag`, which
its directive text in the parent's content does not carry: a child made from its record
and one made again from its parent's text can be told apart.
