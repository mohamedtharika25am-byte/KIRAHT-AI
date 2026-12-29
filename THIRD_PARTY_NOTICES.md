# Third-Party Notices

This project (KIRAHT AI) incorporates and adapts selected Windows computer-use,
input-hook, safety, and redaction modules from **Freefall v0.4.0**
(`https://github.com/freefall-org/freefall` / local source `D:\ilavasavalukai\freefall-0.4.0`).

KIRAHT AI preserves its own branding, UI, personality, and architecture.
The reused/adapted modules live under `computer_use/`:

- `computer_use/killswitch.py` (adapted from `src/freefall/safety/killswitch.py`)
- `computer_use/redact.py` (adapted from `src/freefall/redact.py`)
- `computer_use/win_input.py` (adapted from `src/freefall/_win32.py` and `src/freefall/act/windows.py`)
- `computer_use/win_interrupt.py` (adapted from `src/freefall/act/interrupt_win.py`)
- `computer_use/executor.py` (adapted from `src/freefall/act/executor.py`)
- `computer_use/safety_gate.py` (adapted policy concepts from `src/freefall/safety/gate.py`)
- `computer_use/languages.py` (adapted from `src/freefall/audio/languages.py`, extended for Tamil/Tanglish)
- `computer_use/screen_observer.py` (secret-field regex adapted from `src/freefall/elements.py`)

---

## Freefall MIT License

```
MIT License

Copyright (c) 2026 Freefall contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
