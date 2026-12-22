# Guild Web Browser

**A minimalist web browser for Linux that replaces tabs with a navigation map.**

Every page you open becomes a node on a map, connected to the page it came from. Instead of a strip of tabs, you get a tree of where you have been, and you can jump to any branch.

## Requirements

- Linux with Python 3.10 or newer
- The system libraries used by Qt WebEngine
- [PySide6](https://doc.qt.io/qtforpython-6/) 6.12.1 (installed by `requirements.txt`)

## Running

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

python main.py                       # opens the start page
python main.py https://example.com   # opens an address or a search
```

To add Guild to your application menu:

```bash
python -m guild.desktop_entry install   # or: uninstall
```

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The suite has about 1,900 tests. It runs headless (`QT_QPA_PLATFORM=offscreen` is set automatically) and uses real Qt WebEngine pages, local HTTP servers, and temporary databases. The full run uses several GB of RAM. On a small machine, run it in parts (for example `python -m pytest tests/test_map_*.py`).

## Details

- Your data stays on your machine, in the standard XDG data, config, and cache folders. Preferences are in a plain `guild.conf` file.
- Only `http`, `https`, and `file` addresses are saved to history, bookmarks, and sessions.
- Guild does not sync, has no extensions, and does not force dark mode on websites.
