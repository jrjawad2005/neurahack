# Windows consoles and redirected output default to a legacy code page; force UTF-8 so Bangla text never crashes a write.
import sys as _sys
for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
