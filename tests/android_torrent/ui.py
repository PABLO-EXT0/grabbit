"""ui.py tap TEXT | has TEXT | dump: looks at the emulator's screen through uiautomator."""

import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET


def nodes():
    for _ in range(5):
        # A dump that fails leaves the last one behind, which would read as the screen still showing it.
        subprocess.run(["adb", "shell", "rm", "-f", "/sdcard/ui.xml"], capture_output=True)
        subprocess.run(["adb", "shell", "uiautomator", "dump", "/sdcard/ui.xml"], capture_output=True)
        xml = subprocess.run(["adb", "exec-out", "cat", "/sdcard/ui.xml"], capture_output=True).stdout
        try:
            return list(ET.fromstring(xml).iter("node"))
        except ET.ParseError:
            time.sleep(2)
    return []


def words(node):
    return node.get("text") or node.get("content-desc") or ""


command, wanted = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""
if command == "dump":
    print(" | ".join(w for w in map(words, nodes()) if w))
    sys.exit()
for _ in range(15):
    for node in nodes():
        if re.fullmatch(wanted, words(node), re.DOTALL):
            if command == "tap":
                x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
                subprocess.run(["adb", "shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2)])
            print("found", words(node))
            sys.exit()
    time.sleep(2)
print("not found:", wanted, "| on screen:", " | ".join(w for w in map(words, nodes()) if w))
sys.exit(1)
