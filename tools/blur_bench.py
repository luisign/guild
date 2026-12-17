from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "blur_out"
MARK = "@@RESULT@@"

PAGE = "<!doctype html><meta charset=utf-8><title>Bench</title><style>body{font:18px system-ui;margin:24px 40px;line-height:1.5}" \
       "h2{margin-top:1.4em}</style>" + "".join(
    f"<h2>Seção {i}</h2><p>" + ("casa jardim janela porta telhado parede chão " * 18) + "</p>" for i in range(60))

def _tree_cpu_seconds(root_pid: int) -> float:
    ticks = os.sysconf("SC_CLK_TCK")
    parents, times = {}, {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            data = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            parents[int(entry.name)] = int(data[1])
            times[int(entry.name)] = (int(data[11]) + int(data[12])) / ticks
        except (OSError, IndexError, ValueError):
            continue
    members = {root_pid}
    changed = True
    while changed:
        changed = False
        for pid, ppid in parents.items():
            if ppid in members and pid not in members:
                members.add(pid)
                changed = True
    return sum(times.get(pid, 0.0) for pid in members)

def run_once(variant: str) -> None:
    sys.path.insert(0, str(ROOT))
    from PySide6.QtCore import QElapsedTimer, QTimer, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    from guild.ui.main_window import MainWindow

    page_file = Path(tempfile.mkdtemp()) / "bench.html"
    page_file.write_text(PAGE, encoding="utf-8")

    win = MainWindow()
    win.resize(1200, 800)
    win.show()
    QTest.qWait(500)
    win.view.load(QUrl(page_file.as_uri()))
    for _ in range(100):
        if win.page.title() == "Bench":
            break
        QTest.qWait(100)
    QTest.qWait(800)

    win.open_find_bar()
    win.find_bar.field.setText("casa")
    QTest.qWait(1500)

    clock = QElapsedTimer()
    clock.start()
    lag = {"last": 0, "max": 0}

    def heartbeat():
        now = clock.elapsed()
        if lag["last"]:
            lag["max"] = max(lag["max"], now - lag["last"] - 10)
        lag["last"] = now

    beat = QTimer()
    beat.timeout.connect(heartbeat)
    beat.start(10)

    pid = os.getpid()

    def measure(seconds: float, action=None) -> tuple[float, int]:
        lag["max"], lag["last"] = 0, 0
        cpu0, t0 = _tree_cpu_seconds(pid), time.perf_counter()
        end = t0 + seconds
        while time.perf_counter() < end:
            if action:
                action()
            QTest.qWait(16)
        cpu = _tree_cpu_seconds(pid) - cpu0
        return 100.0 * cpu / (time.perf_counter() - t0), lag["max"]

    idle_cpu, idle_lag = measure(5)

    direction = {"v": 1}
    position = {"y": 0}

    def scroll():
        position["y"] += 14 * direction["v"]
        if position["y"] > 4000 or position["y"] < 0:
            direction["v"] *= -1
        win.page.runJavaScript(f"window.scrollTo(0,{position['y']})")

    scroll_cpu, scroll_lag = measure(6, scroll)
    win.page.runJavaScript("window.scrollTo(0,0)")
    QTest.qWait(600)

    verdict_capture = "n/a (sem blur)"
    stats = {}
    OUT.mkdir(exist_ok=True)
    if win.find_bar.backdrop is not None:
        win.find_bar.backdrop.kick()
        QTest.qWait(400)
        image = win.find_bar.backdrop.image
        stats = win.find_bar.backdrop.stats.summary()
        if image is None:
            verdict_capture = "SEM IMAGEM"
        else:
            samples = [image.pixelColor(x, y) for x in range(0, image.width(), 7) for y in range(0, image.height(), 5)]
            mean = sum((c.red() + c.green() + c.blue()) / 3 for c in samples) / max(1, len(samples))
            alpha = sum(c.alpha() for c in samples) / max(1, len(samples))
            verdict_capture = "OK" if (mean > 120 and alpha > 200) else f"PRETA/VAZIA (brilho médio {mean:.0f}, alfa {alpha:.0f})"
            image.save(str(OUT / "captura-borrada.png"))
    win.grab().save(str(OUT / f"janela-{variant}.png"))

    result = {
        "variante": variant,
        "plataforma": app.platformName(),
        "sessao": os.environ.get("XDG_SESSION_TYPE", "?"),
        "cpu_parado_%": round(idle_cpu, 1),
        "cpu_rolando_%": round(scroll_cpu, 1),
        "atraso_max_parado_ms": idle_lag,
        "atraso_max_rolando_ms": scroll_lag,
        "captura": verdict_capture,
        "stats": stats,
    }
    print(MARK + json.dumps(result))
    beat.stop()
    win.close()

def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "--run":
        run_once(sys.argv[2])
        return 0

    results = []
    for variant, blur in (("sem-blur", "0"), ("com-blur", "1")):
        print(f"\n>>> Medindo: {variant} (leva ~20 s, não mexa na janela)")
        env = dict(os.environ, GUILD_BLUR=blur)
        proc = subprocess.run([sys.executable, __file__, "--run", variant], env=env, capture_output=True, text=True, timeout=180)
        line = next((l for l in proc.stdout.splitlines() if l.startswith(MARK)), None)
        if not line:
            print("FALHOU. Saída do processo:\n", proc.stdout[-1500:], proc.stderr[-1500:])
            return 1
        results.append(json.loads(line[len(MARK):]))

    a, b = results
    print("\n" + "=" * 70)
    print(f"Sessão: {a['sessao']} | plataforma Qt: {a['plataforma']}")
    print("=" * 70)
    print(f"{'':32}{'sem blur':>16}{'com blur':>16}")
    for key, label in (("cpu_parado_%", "CPU parado (%)"), ("cpu_rolando_%", "CPU rolando (%)"),
                       ("atraso_max_parado_ms", "Atraso máx. parado (ms)"), ("atraso_max_rolando_ms", "Atraso máx. rolando (ms)")):
        print(f"{label:32}{a[key]:>16}{b[key]:>16}")
    print(f"\nCaptura da página (com blur): {b['captura']}")
    print(f"Tempos do blur: {b['stats']}")

    problems = []
    if b["captura"] != "OK":
        problems.append("a captura da página saiu vazia/preta: o blur NÃO funciona neste sistema gráfico")
    if b["cpu_parado_%"] - a["cpu_parado_%"] > 3:
        problems.append("o blur aumentou a CPU parada em mais de 3 pontos percentuais")
    if b["atraso_max_rolando_ms"] > 60:
        problems.append("o laço de eventos atrasou mais de 60 ms ao rolar (possível engasgo)")
    print("\nVEREDITO:", "APROVADO nos critérios automáticos (confira as imagens em tools/blur_out/)" if not problems
          else "REPROVADO — " + "; ".join(problems))
    print("Imagens salvas em", OUT)
    return 0

if __name__ == "__main__":
    sys.exit(main())
