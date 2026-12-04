"""End-to-end test: headless Nuke + bridge + MCP tools.

    NUKE_BIN=/path/to/Nuke .venv/bin/python tests/smoke_test.py [script.nk]

Starts `Nuke -t nuke_side/headless.py [copy of script]` on a spare port, builds
its own test nodes and drives them through the real MCP server object (tool
layer -> client -> socket -> bridge -> nuke). A given script is copied first and
never saved. Without NUKE_BIN, the first `Nuke*` executable on PATH is used.
"""

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def find_nuke():
    if os.environ.get("NUKE_BIN"):
        return os.environ["NUKE_BIN"]
    for d in os.environ.get("PATH", "").split(os.pathsep):
        try:
            names = sorted(os.listdir(d), reverse=True)
        except OSError:
            continue
        for n in names:
            p = os.path.join(d, n)
            if n.startswith("Nuke") and n[4:5].isdigit() and os.access(p, os.X_OK) and os.path.isfile(p):
                return p
    sys.exit("Nuke not found: set NUKE_BIN=/path/to/NukeXX.X")


NUKE = find_nuke()
PORT = 49599

tmp = tempfile.mkdtemp(prefix="nuke_mcp_test_")
src = sys.argv[1] if len(sys.argv) > 1 else None
script = None
if src:
    script = os.path.join(tmp, os.path.basename(src))
    shutil.copy(src, script)

ext_dir = os.path.join(tmp, "ext")
os.makedirs(ext_dir)
env = dict(os.environ, NUKE_MCP_PORT=str(PORT), NUKE_MCP_COMMAND_PATHS=ext_dir)
os.environ.update(NUKE_MCP_PORT=str(PORT))

cmd = [NUKE, "-t", os.path.join(ROOT, "nuke_side", "headless.py")] + ([script] if script else [])
proc = subprocess.Popen(cmd, env=env, stdout=open(os.path.join(tmp, "nuke.log"), "w"), stderr=subprocess.STDOUT)

for _ in range(240):
    try:
        socket.create_connection(("127.0.0.1", PORT), timeout=1).close()
        break
    except OSError:
        if proc.poll() is not None:
            sys.exit("Nuke exited early, see " + os.path.join(tmp, "nuke.log"))
        time.sleep(0.5)
else:
    proc.kill()
    sys.exit("bridge never came up")

sys.path.insert(0, os.path.join(ROOT, "src"))
from nuke_mcp.server import mcp  # noqa: E402

failures = []


def tool(_tool, **args):
    res = asyncio.run(mcp.call_tool(_tool, args))  # mcp v2: CallToolResult
    text = res.content[0].text if res.content else ""
    if res.is_error:
        raise RuntimeError(text)
    if res.structured_content is not None:
        sc = res.structured_content
        return sc["result"] if set(sc) == {"result"} else sc
    try:
        d = json.loads(text)
    except ValueError:
        return text
    return d["result"] if isinstance(d, dict) and set(d) == {"result"} else d


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + (("  -> " + str(detail)) if not cond or os.environ.get("V") else ""))
    if not cond:
        failures.append(label)


def expect_error(label, _tool, **args):
    try:
        r = tool(_tool, **args)
    except Exception as e:  # ToolError surfaces as an exception from call_tool
        check(label, True, e)
        return str(e)
    is_err = isinstance(r, str) and ("Error" in r or "error" in r)
    check(label, is_err, r)
    return r


try:
    p = tool("ping")
    check("ping", p.get("pong") is True and p["gui"] is False, p)

    info = tool("script_info")
    check("script_info", "colour" in info and "format" in info, info)

    k = tool("create_node", node_class="Constant", name="mcp_test_const", knobs={"color": [1.0, 0.14, 0.0, 0.0]})
    K = k["name"]
    check("create_node Constant", k["class"] == "Constant", k)
    check("list_nodes by class", any(n["name"] == K for n in tool("list_nodes", node_class="Constant")))

    n = tool("get_node", name=K, knobs=["color"])
    check("get_node colour", n["knobs"]["color"]["value"] == [1.0, 0.14, 0.0, 0.0], n)

    r = tool("set_knobs", changes={K: {"color": [0.5, 0.25, 0.125]}})
    check("set_knobs RGB keeps alpha", r[K]["color"]["value"] == [0.5, 0.25, 0.125, 0.0], r)

    u = tool("exec_python", code=f"nuke.Undo.undo(); nuke.toNode({K!r})['color'].value()")
    check("undo restores colour (one step)", u["result"] == [1.0, 0.14, 0.0, 0.0], u)

    g = tool("create_node", node_class="Grade", name="mcp_test_grade", inputs=[K], knobs={"white": [2, 1, 1, 1]})
    check("create_node with input", g["inputs"] == [K] and g["class"] == "Grade", g)
    s_ = tool("sample_pixel", name=g["name"])
    check("sample_pixel through Grade (1.0 * white 2)", abs(s_["values"]["rgba.red"] - 2.0) < 1e-4, s_)
    tool("delete_nodes", names=[g["name"]])
    check("delete_nodes", not tool("list_nodes", name_contains="mcp_test_grade"))

    expect_error("batch rolls back on error", "batch", calls=[
        {"cmd": "create_node", "params": {"node_class": "Blur", "name": "mcp_batch_blur"}},
        {"cmd": "get_node", "params": {"name": "does_not_exist"}},
    ])
    check("batch rollback left no node", not tool("list_nodes", name_contains="mcp_batch_blur"))

    expect_error("unknown node -> tool error", "get_node", name="nope_123")
    expect_error("unknown command -> tool error", "call", command="not_a_command")

    c = tool("convert_color", color="#ff2400")
    check("convert_color display -> scene_linear", len(c.get("rgb", [])) == 3, c)
    # Round trip: put the result through the forward view transform, expect the hex back.
    rt = tool("exec_python", code=textwrap.dedent(f"""
        k = nuke.nodes.Constant(); k['color'].setValue({c['rgb'] + [1.0]})
        o = nuke.nodes.OCIODisplay(inputs=[k]); o['display'].setValue({c['display']!r}); o['view'].setValue({c['view']!r})
        v = [o.sample(ch, 100, 100, 1, 1, 1) for ch in ('rgba.red','rgba.green','rgba.blue')]
        nuke.delete(o); nuke.delete(k)
        v
    """))
    want = [1.0, 0x24 / 255, 0.0]
    check("convert_color round-trips to the hex on screen",
          all(abs(a - b) < 2e-3 for a, b in zip(rt["result"], want)), (rt["result"], want))
    print("   #ff2400 ->", c["rgb"], "(display:", c["display"], "/", c["view"] + ")")

    c2 = tool("convert_color", color=[0.18, 0.18, 0.18], source="scene_linear", target="compositing_log")
    check("convert_color colourspace -> colourspace", abs(c2["rgb"][0] - 0.18) > 0.05, c2)

    with open(os.path.join(ext_dir, "hello.py"), "w") as f:
        f.write("from nuke_mcp_bridge import command\n\n@command()\ndef hello(who='world'):\n    'demo'\n    return 'hello ' + who\n")
    rl = tool("reload_commands")
    check("reload_commands picks up extension", not rl["load_errors"], rl)
    check("call extension command", tool("call", command="hello", params={"who": "nuke"}) == "hello nuke")
    check("list_commands shows it", any(x["name"] == "hello" for x in tool("list_commands")["commands"]))

    tool("call", command="shutdown")
    proc.wait(timeout=30)
    check("shutdown exits Nuke", proc.returncode is not None, proc.returncode)
finally:
    if proc.poll() is None:
        proc.kill()

print("\n%d failure(s)" % len(failures) + ("" if not failures else ": " + ", ".join(failures)))
if failures:
    print("log:", os.path.join(tmp, "nuke.log"))
else:
    shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if failures else 0)
