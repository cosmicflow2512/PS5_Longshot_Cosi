"""The PS5 builder makes the other controllers' button prompts again (on upstream's Rust builder since heydemoura's #98):
without the title folder's prompts/ the game draws the Switch's icons whatever the menu's Button prompts row says.

- longshot-builder has `dev console-prompts`, which reads the romfs as console-lists does and calls build-assets' prompts;
- ps5/builder/pipeline.py runs it after the shader lists (the .nup's index they made) and copies prompts/ into the title;
  a failure leaves the game as it was, with a line saying so;
- ps5/builder/make_kit.py puts what it draws from in the kit's src: assets/prompt_faces and Kenney's two fonts."""
import ast
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []


def check(ok, what):
    if not ok:
        fails.append(what)
        print("FAIL: " + what)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


dev = read("builder/crates/longshot-builder/src/dev/mod.rs")
check('Some("console-prompts") => console_prompts::run(&args[1..])' in dev, "dev/mod.rs dispatches console-prompts")
cmd = read("builder/crates/longshot-builder/src/dev/console_prompts.rs")
check("prompts::make(" in cmd and "Sources::in_checkout(&a.repo)" in cmd, "console_prompts.rs makes the prompts from --repo")
check("console_lists::open_romfs(" in cmd, "console_prompts.rs reads the romfs as console-lists does")

pipe = read("ps5/builder/pipeline.py")
tree = ast.parse(pipe)
fn = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
check("prompts" in fn, "pipeline.py has prompts()")
body = ast.get_source_segment(pipe, fn["build"]) if "build" in fn else ""
check(re.search(r"shader_lists\(kit, work, game, app, builder, [^\n]+\)\n\s+prompts\(kit, work, game, app, builder", body)
      is not None, "build() makes the prompts after the shader lists (their index of the .nup)")
p = ast.get_source_segment(pipe, fn.get("prompts", fn["build"]))
check('"console-prompts"' in p and '"--index", index' in p and 'os.path.join(app, "prompts")' in p,
      "prompts() runs console-prompts on the index and copies prompts/ into the title")
check("Switch's icons" in p and "raise" not in p, "a failed prompts() says so and does not stop the build")

kit = read("ps5/builder/make_kit.py")
for rel in ("assets/prompt_faces", "third_party/kenney_input", "third_party/kenney_input_keyboard"):
    check('"%s"' % rel in kit, "make_kit.py copies %s into the kit's src" % rel)
    check(os.path.isdir(os.path.join(ROOT, rel)), "%s is in the repository" % rel)

print("ps5_builder_prompts: " + ("FAILED" if fails else "OK"))
sys.exit(1 if fails else 0)
