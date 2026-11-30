#!/usr/bin/env python3
"""Exercise the published Windows 1.0.4 against the live update service."""
import argparse
import os
import shutil
import subprocess
import time
from pathlib import Path
from test_desktop_update import PROBE_MODULE, executable, extract, sha256, write_failure_state

SCRIPT = r'''local clicked = false
local display = displayGeneralBox
local showError = displayErrorBox
local function record(message)
  g_resources.writeFileContentsToWorkDir('zealot-update-flow-state.txt', message .. '\n')
end
function init()
  -- Increase only the network timeout; all URLs, metadata and bytes stay live.
  HTTP.timeout = 300
  displayErrorBox = function(title, message, ...)
    record('ERROR: ' .. tostring(title) .. ': ' .. tostring(message))
    return showError(title, message, ...)
  end
  displayGeneralBox = function(title, message, buttons, ...)
    local box = display(title, message, buttons, ...)
    if title == tr('Client update available') and not clicked then
      clicked = true
      record('update prompt shown')
      scheduleEvent(function()
        for _, button in ipairs(buttons) do
          if button.text == tr('Update automatically') then
            record('automatic update selected')
            button.callback()
            return
          end
        end
        record('ERROR: automatic update button missing')
      end, 250)
    end
    return box
  end
end
'''

p = argparse.ArgumentParser()
p.add_argument('--old-archive', type=Path, required=True)
p.add_argument('--new-archive', type=Path, required=True)
p.add_argument('--work', type=Path, required=True)
p.add_argument('--windows-opengl-dir', type=Path, required=True)
a = p.parse_args()
work = a.work.resolve(); work.mkdir(parents=True, exist_ok=True)
old = extract(a.old_archive.resolve(), work / 'installed', 'windows')
new = extract(a.new_archive.resolve(), work / 'expected', 'windows')
old_sha, new_sha = sha256(executable(old, 'windows')), sha256(executable(new, 'windows'))
if old_sha == new_sha:
    raise SystemExit('Published baseline and target executable are identical')
for name in ('opengl32.dll', 'libgallium_wgl.dll'):
    shutil.copy2(a.windows_opengl_dir / name, old / name)
module = old / 'mods' / 'zealot_update_e2e'
module.mkdir(parents=True)
(module / 'zealot_update_e2e.otmod').write_text(PROBE_MODULE.replace('sandboxed: true', 'sandboxed: false'))
(module / 'probe.lua').write_text(SCRIPT)
marker = old / 'zealot-update-flow-state.txt'
with (work / 'legacy-client.log').open('w') as log:
    process = subprocess.Popen([str(executable(old, 'windows'))], cwd=old, stdout=log, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 330
        while time.monotonic() < deadline:
            process.poll()
            if marker.exists():
                state = marker.read_text(errors='replace').strip()
                if state.startswith('ERROR:'):
                    raise RuntimeError(state)
            if executable(old, 'windows').is_file() and sha256(executable(old, 'windows')) == new_sha:
                backups = list(old.parent.glob(old.name + '.previous.*'))
                if len(backups) != 1 or sha256(executable(backups[0], 'windows')) != old_sha:
                    raise RuntimeError('1.0.4 backup missing or incorrect')
                env = os.environ.copy(); env['ZEALOT_EXPECTED_EXE'] = str(executable(old, 'windows'))
                for _ in range(30):
                    check = subprocess.run(['powershell', '-NoProfile', '-Command',
                        'if (Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -eq $env:ZEALOT_EXPECTED_EXE }) { exit 0 } else { exit 1 }'], env=env)
                    if check.returncode == 0:
                        print('PASS: live 1.0.4 update downloaded 1.0.8, installed, backed up and restarted')
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError('1.0.8 installed but relaunched process not observed')
                break
            if process.returncode is not None and not list(old.parent.glob(old.name + '.previous.*')):
                raise RuntimeError(f'1.0.4 exited before updating: {process.returncode}')
            time.sleep(1)
        else:
            raise RuntimeError('live update timed out')
    except (OSError, RuntimeError):
        write_failure_state(work, old, 'windows')
        raise
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=20)
