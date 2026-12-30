# Guild Web Browser

**A minimalist web browser for Linux that replaces tabs with a navigation map.**

Every page you open becomes a node on a map, connected to the page it came from. Instead of a strip of tabs, you get a tree of where you have been, and you can jump to any branch.

## Requirements

- Linux with Python 3.10 or newer
- The system libraries used by Qt WebEngine
- PySide6 6.12.1 (installed by `requirements.txt`)

## Quick install
 
If you prefer one command, `install.sh` does the steps of the next section for you:
 
```bash
bash install.sh
```

It checks your Python version, creates a `venv` folder inside the project, installs `requirements.txt`, checks that Qt WebEngine loads, and adds Guild to your application menu. It is safe to run again.
 
```bash
bash install.sh --no-menu           # do not touch the application menu
bash install.sh --uninstall         # remove the menu entry and icons (the project, venv, and your data stay)
PYTHON=python3.12 bash install.sh   # use a specific Python
```

When it finishes, open Guild from the application menu or run `venv/bin/python main.py`. If you move the project folder, run `bash install.sh` again so the menu entry points to the new place.

Use the `venv` Python (or the menu entry), not the system one: a plain `python3 main.py` fails with `No module named 'PySide6'`, because the dependencies are installed inside `venv`.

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

The suite runs headless (`QT_QPA_PLATFORM=offscreen` is set automatically) and uses real Qt WebEngine pages, local HTTP servers, and temporary databases. The full run uses several GB of RAM. On a small machine, run it in parts (for example `python -m pytest tests/test_map_*.py`).

## Details

- Your data stays on your machine, in the standard XDG data, config, and cache folders. Preferences are in a plain `guild.conf` file.
- Only `http`, `https`, and `file` addresses are saved to history, bookmarks, and sessions.
- Guild does not sync, has no extensions, and does not force dark mode on websites.
