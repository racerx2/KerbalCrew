"""KerbalCrew builder - window version.

Needs only Python's standard library (tkinter). It finds both games and runs build_kerbalcrew.py, showing the
progress here. The build gets its own packages (kerbalcrew.deps): they come with the Windows download, and
are fetched once from PyPI elsewhere.
"""
import os
import queue
import subprocess
import sys
import threading

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from kerbalcrew import paths  # noqa: E402  (standard library only)
from kerbalcrew.build import BUILT_FOR, VERSION  # noqa: E402

WINDOWS = paths.is_windows()
# the build runs in a child process; on Windows use python.exe (pythonw.exe has no console streams)
_console = os.path.join(os.path.dirname(sys.executable), 'python.exe')
PY_CONSOLE = _console if WINDOWS and os.path.isfile(_console) else sys.executable
NO_WINDOW = subprocess.CREATE_NO_WINDOW if WINDOWS else 0


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.proc = None
        self.running = False
        self.installed_to = None
        root.title(f'KerbalCrew builder {VERSION}')
        root.minsize(720, 520)

        outer = ttk.Frame(root, padding=12)
        outer.pack(fill='both', expand=True)
        ttk.Label(outer, text='KerbalCrew', font=('TkDefaultFont', 16, 'bold')).pack(anchor='w')
        ttk.Label(outer, text="Puts Jeb's, Bob's and Val's heads on the Kitten Space Agency crew, "
                              'built from your own KSP and KSA.', wraplength=680).pack(anchor='w', pady=(0, 10))

        form = ttk.Frame(outer)
        form.pack(fill='x')
        form.columnconfigure(1, weight=1)
        self.ksa = tk.StringVar()
        self.ksp = tk.StringVar()
        self.target = tk.StringVar(value='mods')
        self._row(form, 0, 'Kitten Space Agency folder', self.ksa, self.pick_ksa)
        self._row(form, 1, 'Kerbal Space Program folder', self.ksp, self.pick_ksp)

        where = ttk.Frame(outer)
        where.pack(fill='x', pady=(8, 0))
        ttk.Label(where, text='Install to:').pack(side='left')
        # came inside the KerbalCrew mod folder (the Borea download): build into that folder, nowhere else
        self.here = paths.inplace_mod_folder(HERE)
        self.radios = []
        if self.here:
            self.target.set('here')
            r = ttk.Radiobutton(where, text=f'this KerbalCrew mod folder ({self.here})', value='here', variable=self.target)
            r.pack(side='left', padx=(8, 0))
            self.radios.append(r)
        else:
            self.r_mods = ttk.Radiobutton(where, text="KSA's mods folder (recommended)", value='mods', variable=self.target)
            self.r_mods.pack(side='left', padx=(8, 0))
            self.r_content = ttk.Radiobutton(where, text="the game's Content folder", value='content', variable=self.target)
            self.r_content.pack(side='left', padx=(8, 0))
            self.radios += [self.r_mods, self.r_content]

        bar = ttk.Frame(outer)
        bar.pack(fill='x', pady=10)
        self.build_btn = ttk.Button(bar, text='Build and install', command=self.start)
        self.build_btn.pack(side='left')
        self.open_btn = ttk.Button(bar, text='Open mod folder', command=self.open_folder, state='disabled')
        self.open_btn.pack(side='left', padx=(8, 0))
        self.progress = ttk.Progressbar(bar, mode='indeterminate', length=200)
        self.progress.pack(side='left', padx=(12, 0))
        self.status = ttk.Label(bar, text='')
        self.status.pack(side='left', padx=(12, 0))

        self.log = scrolledtext.ScrolledText(outer, height=18, wrap='word', state='disabled',
                                             font=('TkFixedFont', 9))
        self.log.pack(fill='both', expand=True)
        ttk.Label(outer, text=f'Made for KSA {BUILT_FOR} and KSP 1.12.x. The built mod contains art from your own KSP: '
                              'share this builder, not the built mod.', wraplength=680, foreground='#666').pack(anchor='w', pady=(8, 0))

        root.protocol('WM_DELETE_WINDOW', self.close)
        self.write('Looking for your games...\n')
        self.set_busy(True, 'Looking for your games...')
        threading.Thread(target=self.detect, daemon=True).start()
        root.after(100, self.poll)

    # ------------------------------------------------------------------ layout helpers
    def _row(self, parent, r, label, var, browse):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky='w', pady=3)
        e = ttk.Entry(parent, textvariable=var)
        e.grid(row=r, column=1, sticky='ew', padx=8, pady=3)
        b = ttk.Button(parent, text='Browse...', command=browse)
        b.grid(row=r, column=2, pady=3)
        setattr(self, f'_entry{r}', e)
        setattr(self, f'_browse{r}', b)

    def write(self, text):
        self.log.configure(state='normal')
        self.log.insert('end', text)
        self.log.see('end')
        self.log.configure(state='disabled')

    def set_busy(self, busy, msg=''):
        self.running = busy
        state = 'disabled' if busy else 'normal'
        for w in (self.build_btn, self._entry0, self._entry1, self._browse0, self._browse1, *self.radios):
            w.configure(state=state)
        if busy:
            self.progress.start(12)
        else:
            self.progress.stop()
        self.status.configure(text=msg)

    # ------------------------------------------------------------------ detection
    def detect(self):
        try:
            ksa = paths.find_ksa_candidates(HERE)
        except Exception as e:
            ksa = []
            self.q.put(('log', f'  (KSA search failed: {e})\n'))
        try:
            ksp = paths.find_ksp_candidates()
        except Exception as e:
            ksp = []
            self.q.put(('log', f'  (KSP search failed: {e})\n'))
        self.q.put(('detected', (ksa, ksp)))

    def pick_ksa(self):
        d = filedialog.askdirectory(title='Choose your Kitten Space Agency folder (the one containing Content)',
                                    initialdir=self.ksa.get() or os.path.expanduser('~'))
        if d:
            self.ksa.set(os.path.normpath(d))

    def pick_ksp(self):
        d = filedialog.askdirectory(title='Choose your Kerbal Space Program folder',
                                    initialdir=self.ksp.get() or os.path.expanduser('~'))
        if d:
            self.ksp.set(os.path.normpath(d))

    # ------------------------------------------------------------------ build
    def start(self):
        ksa, ksp = self.ksa.get().strip(), self.ksp.get().strip()
        if not paths.ksa_ok(ksa):
            messagebox.showerror('KerbalCrew', 'That is not a Kitten Space Agency folder.\n\n'
                                               'Choose the folder that contains the Content folder.')
            return
        if not paths.ksp_data_dir(ksp):
            messagebox.showerror('KerbalCrew', 'That is not a Kerbal Space Program folder.\n\n'
                                               'Choose the folder that contains KSP_x64_Data (Windows) or KSP_Data (Linux).')
            return
        self.installed_to = None
        self.open_btn.configure(state='disabled')
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')
        self.set_busy(True, 'Working...')
        threading.Thread(target=self.work, args=(ksa, ksp, self.target.get()), daemon=True).start()

    def run(self, cmd, label):
        self.q.put(('log', f'\n== {label}\n'))
        env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8')
        self.proc = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, env=env, creationflags=NO_WINDOW)
        for raw in iter(self.proc.stdout.readline, b''):
            line = raw.decode('utf-8', errors='replace')
            self.q.put(('log', line))
            if line.startswith(('Installed to ', 'Replaced the previous KerbalCrew build in ')):
                self.installed_to = line.split(' to ', 1)[1].strip() if line.startswith('Installed') else \
                    line[len('Replaced the previous KerbalCrew build in '):].strip()
        self.proc.stdout.close()
        rc = self.proc.wait()
        self.proc = None
        return rc

    def work(self, ksa, ksp, target):
        try:
            self.q.put(('status', 'Building (a few minutes the first time)...'))
            rc = self.run([PY_CONSOLE, '-E', '-s', '-X', 'utf8', '-u', os.path.join(HERE, 'build_kerbalcrew.py'), '--ksa', ksa, '--ksp', ksp,
                           '--install-to', target, '--yes'], 'Building KerbalCrew')
            self.q.put(('done', (rc, None)))
        except Exception as e:
            self.q.put(('done', (1, f'{type(e).__name__}: {e}')))

    # ------------------------------------------------------------------ UI loop
    def poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == 'log':
                    self.write(data)
                elif kind == 'status':
                    self.status.configure(text=data)
                elif kind == 'detected':
                    ksa, ksp = data
                    if ksa and not self.ksa.get():
                        self.ksa.set(ksa[0])
                    if ksp and not self.ksp.get():
                        self.ksp.set(ksp[0])
                    self.write(f"  KSA: {ksa[0] if ksa else 'not found - use Browse...'}\n")
                    if len(ksa) > 1:
                        self.write('       (also found: ' + ', '.join(ksa[1:]) + ')\n')
                    self.write(f"  KSP: {ksp[0] if ksp else 'not found - use Browse...'}\n")
                    if len(ksp) > 1:
                        self.write('       (also found: ' + ', '.join(ksp[1:]) + ')\n')
                    self.write('\nCheck the two folders above, then click "Build and install".\n')
                    self.set_busy(False, '')
                elif kind == 'done':
                    rc, msg = data
                    self.set_busy(False, 'Done.' if rc == 0 else 'Failed.')
                    if msg:
                        self.write('\n' + msg + '\n')
                    if rc == 0:
                        if self.installed_to:
                            self.open_btn.configure(state='normal')
                        if self.here:
                            messagebox.showinfo('KerbalCrew', 'KerbalCrew is built.\n\nStart Kitten Space Agency the way you '
                                                              'always do (from your mod manager if it installed KerbalCrew). '
                                                              'KerbalCrew must be on in Settings > Mods.')
                        else:
                            messagebox.showinfo('KerbalCrew', 'KerbalCrew is installed.\n\nStart Kitten Space Agency and click '
                                                              'Enable when the "MOD FOUND" popup asks about KerbalCrew.\n'
                                                              '(If you said No before, turn it on in Settings > Mods.)')
                    else:
                        messagebox.showerror('KerbalCrew', 'The build did not finish. The log in the window says why.')
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def open_folder(self):
        p = self.installed_to
        if not p or not os.path.isdir(p):
            return
        try:
            if WINDOWS:
                os.startfile(p)  # noqa: S606
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', p])
            else:
                subprocess.Popen(['xdg-open', p])
        except Exception as e:
            messagebox.showerror('KerbalCrew', f'Could not open {p}: {e}')

    def close(self):
        if self.running and self.proc is not None:
            if not messagebox.askyesno('KerbalCrew', 'The build is still running. Stop it and close?'):
                return
            try:
                self.proc.terminate()
            except Exception:
                pass
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use('vista' if WINDOWS else 'clam')
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == '__main__':
    main()
