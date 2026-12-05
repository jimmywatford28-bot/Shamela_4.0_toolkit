#!/usr/bin/env python3
"""Generate ShamelaMaps.java from the app's own engine.py.

ShamelaIndex must analyse text exactly the way the app does, so the char maps
are not hand-written here: they are lifted from the app's `basicMap()` and
`charFilters()` (engine.py) and emitted as Java.  Re-run this whenever a new
Shamela build changes those maps.

usage: gen_maps.py [path/to/engine.py] > ShamelaMaps.java
"""
import pathlib
import sys

DEFAULT_ENGINE = "/home/linuxlite/Documents/shamela/src/engine.py"

src_path = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_ENGINE)
src = src_path.read_text(encoding="utf-8")

# engine.py is decompiled and does not parse as a whole; take just the two
# functions we need and run them against plain-dict stand-ins for the J* types.
start = src.index("def basicMap():")
end = src.index("class Analyzer:")
ns = {"JMap": dict, "JLSet": list, "_basic_map": None,
      "decimalCharacters": lambda: "0123456789" + "\u0660\u0661\u0662\u0663\u0664"
                                   "\u0665\u0666\u0667\u0668\u0669"}
exec(compile(src[start:end], "<engine>", "exec"), ns)

# Analyzer.shamela() == custom(False, False, False)  ->  charFilters(False, False, False)
# Analyzer.quran()  == custom(False, False, False, True)
maps_shamela = ns["charFilters"](False, False, False)
maps_quran = ns["charFilters"](False, False, False, True)


def jstr(s):
    # NO \uXXXX escapes: javac expands them before lexing, so \u0022 would turn
    # into a bare quote and wreck the literal.
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def emit(name, maps):
    out = [f"    static LinkedHashSet<HashMap<String, String>> {name}() {{",
           "        LinkedHashSet<HashMap<String, String>> cm = new LinkedHashSet<>();"]
    for m in maps:
        out.append("        cm.add(map(" + ", ".join(jstr(k) + ", " + jstr(v)
                                                     for k, v in m.items()) + "));")
    out += ["        return cm;", "    }"]
    return "\n".join(out)


print("/*")
print(" * ShamelaMaps - the character maps of the app's own analyzers, generated")
print(f" * from {src_path.name} ({src_path}).  Do not edit by hand:")
print(" * re-run tools/gen_maps.py.  Plain java.util only, so ShamelaIndex can")
print(" * build the app analyzers reflectively and still compile against")
print(" * lucene-core alone.")
print(" */")
print("import java.util.*;")
print()
print("public final class ShamelaMaps {")
print("    static HashMap<String, String> map(String... kv) {")
print("        HashMap<String, String> m = new HashMap<>();")
print("        for (int i = 0; i + 1 < kv.length; i += 2) m.put(kv[i], kv[i + 1]);")
print("        return m;")
print("    }")
print()
print(emit("shamela", maps_shamela))
print()
print(emit("quran", maps_quran))
print()
print("    static LinkedHashSet<HashMap<String, String>> synonyms() {")
print("        LinkedHashSet<HashMap<String, String>> s = new LinkedHashSet<>();")
print('        s.add(map("\u0627\u0628\u0646", "\u0628\u0646"));   /* ابن -> بن  (as the app does) */')
print("        return s;")
print("    }")
print("}")
