#!/usr/bin/env python3
"""Load thebe-core only on pages that have something computable on them.

    python3 tools/thebe_gate.py <html-dir>

Ported from eidl-skript (`tools/thebe_gate.py`, where the long version of the reasoning
lives). Run in the `pages` job after `vendor_assets.py` and before `precompress.py`.

Why here: Theme 2.x mounts an `ExecuteScopeProvider` on every page whose effect loads
`thebe-core.min.js` unconditionally -- **1,278 kB decoded, 276 kB on the wire**, measured on
2026-12-03 on `/intro-stochastik/`, a Markdown chapter without a single executed cell, where
it is 37 % of the page's JavaScript (3,483 kB decoded). This site configures no kernel
server, so the script can run nothing anywhere.

The fix is one inserted expression in the one client chunk that contains the effect:

    core || loading || load()
    core || loading || !Object.values(state.pages).some(_c => _c.computable) || load()

`computable` is MyST's own flag (`computables.length > 0 || kind === Notebook`). Pages with
output -- the notebook chapters -- are unchanged: the effect still fires there, and the two
output renderers that call `load()` themselves are not patched. Only the load on pages that
cannot use it is removed.

Why patch a minified bundle: pre-setting `window.thebeCore` to fool the loader forges an API
the page then calls into (white screen or an endless interval), and the real fix is upstream.
The refusal is the important half: the pattern is anchored on structure, not on minified
names, and **a build where it is not found fails** instead of quietly shipping the bytes
again. After the edit the chunk must differ by exactly the inserted expression, and the gate
must appear exactly once; a second run is a no-op.

Verify in a browser: `thebe-core.min.js` absent on a Markdown chapter, present on a notebook
chapter, and the notebook's figures still render.
"""

from __future__ import annotations

import pathlib
import re
import sys

# The component: it destructures core/load/loading off useThebeLoader and takes the
# execute-scope reducer's state. Anchored on that shape, because every name in it is
# minified and none of them is stable across mystmd releases.
COMPONENT = re.compile(
    r"function\s+\w+\(\{state:(?P<state>\w+),dispatch:\w+\}\)\{"
    r"let\{core:(?P<core>\w+),load:(?P<load>\w+),loading:(?P<loading>\w+)\}"
    r"=\(0,\w+\.useThebeLoader\)\(\)"
)


def gate(state: str) -> str:
    """The inserted expression: skip the load when no page in scope is computable."""
    return f"!Object.values({state}.pages).some(_c=>_c.computable)||"


def patch(source: str) -> tuple[str, str]:
    """Returns (patched source, what happened). Raises SystemExit on anything unclear."""
    found = list(COMPONENT.finditer(source))
    if len(found) != 1:
        return source, f"found {len(found)} candidate components, expected exactly 1"

    m = found[0]
    core, load, loading = m["core"], m["load"], m["loading"]
    effect = f"(()=>{{{core}||{loading}||{load}()}},["
    gated = f"(()=>{{{core}||{loading}||{gate(m['state'])}{load}()}},["

    if gated in source:
        return source, "already gated"
    if source.count(effect) != 1:
        return source, (
            f"found {source.count(effect)} copies of the loader effect, expected 1"
        )

    out = source.replace(effect, gated, 1)
    # The postcondition is the file: one gate, and a length that grew by exactly the
    # inserted expression. Anything else means the replacement hit more than it should.
    if out.count(gated) != 1:
        sys.exit("::error::thebe_gate: the gate was inserted more than once")
    if len(out) - len(source) != len(gated) - len(effect):
        sys.exit("::error::thebe_gate: the patched chunk changed by more than the gate")
    return out, "gated"


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    root = pathlib.Path(sys.argv[1])

    # Only the theme's own chunks: thebe-core.min.js and thebe-lite.min.js are the
    # payload being deferred, not the thing that loads it.
    candidates = [
        f
        for f in sorted(root.rglob("*.js"))
        if not f.name.endswith(("thebe-core.min.js", "thebe-lite.min.js"))
        and "useThebeLoader" in f.read_text(encoding="utf-8", errors="replace")
    ]
    if len(candidates) != 1:
        print(
            f"::error::expected exactly one client chunk containing the thebe loader, "
            f"found {len(candidates)}: {[str(f) for f in candidates]}\n"
            f"  The theme's bundling changed. See the docstring: this must fail rather "
            f"than leave 359 kB of thebe-core loading on every page unnoticed."
        )
        return 1

    target = candidates[0]
    source = target.read_text(encoding="utf-8")
    out, what = patch(source)
    if what not in ("gated", "already gated"):
        print(
            f"::error::{target}: {what}.\n"
            f"  The minified shape this patch is anchored on has moved, which a mystmd\n"
            f"  upgrade will do. Re-read the effect in the theme's ExecuteScopeProvider\n"
            f"  and re-anchor COMPONENT in tools/thebe_gate.py, or drop this step and\n"
            f"  accept 359 kB of thebe-core on the twelve pages that cannot use it."
        )
        return 1
    if what == "gated":
        target.write_text(out, encoding="utf-8")
    print(f"✓ thebe_gate: {target.relative_to(root)} {what}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
